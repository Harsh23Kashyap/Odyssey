//! Raw platform telemetry: bounded durable intake, independent export, and replay.
//! An HTTP ACK means local fsync, not remote archival or complete AWS delivery.
use anyhow::{bail, Context, Result};
#[path = "../collector_s3.rs"]
mod collector_s3;
#[path = "remote_trace_session.rs"]
mod remote_trace_session;
#[path = "../worker_chunk_ipc.rs"]
mod worker_chunk_ipc;
use granular_trace::{
    PoolClass, PoolLease, TelemetryMemoryPool, COLLECTOR_STATE_BYTES, PARSER_BYTES,
    PLATFORM_UPLOAD_BYTES,
};
use serde::{ser::SerializeSeq, Deserialize, Serialize, Serializer};
use serde_json::value::RawValue;
use serde_json::{json, Value};
use std::{
    fmt,
    io::{Read, Write},
    net::{TcpListener, TcpStream},
    path::{Path, PathBuf},
    sync::{
        atomic::{AtomicBool, AtomicU64, Ordering},
        mpsc::{self, Receiver},
        Arc, Condvar, Mutex,
    },
    thread,
    time::{Duration, Instant, SystemTime, UNIX_EPOCH},
};

#[path = "telemetry_extension_allocator.rs"]
pub(crate) mod telemetry_extension_allocator;

// Keep intake aligned with the Telemetry API subscription's maxBytes below.
// This bounds raw JSON before parsing; parser allocator overhead remains outside
// a hard allocator-level cap and is documented in the v1 pool manifest.
const BATCH_CAP: usize = 256 * 1024;
const EVENT_COUNT_CAP: usize = 1000;
const PLATFORM_RECORD_CAP: usize = 1024 * 1024;
const MAX_ARTIFACT_PREFIX_BYTES: usize = 512;
const MAX_REQUEST_ID_BYTES: usize = 128;
const CORRELATION_FILE_CAP: u64 = 4096;
const REGISTRATION_RESPONSE_CAP: u64 = 16 * 1024;
const RUNTIME_EVENT_RESPONSE_CAP: u64 = 16 * 1024;
const SPOOL_CAP: u64 = 64 * 1024 * 1024;
const FILE_CAP: usize = 2048;
const STATUS_INTERVAL: Duration = Duration::from_secs(1);
const COMPLETION_GRACE: Duration = Duration::from_secs(10);

#[derive(Deserialize)]
struct TelemetryEvent<'a> {
    #[serde(rename = "type", borrow)]
    event_type: Option<&'a str>,
    #[serde(borrow)]
    record: Option<TelemetryEventRecord<'a>>,
}

#[derive(Deserialize)]
struct TelemetryEventRecord<'a> {
    #[serde(rename = "requestId", borrow)]
    request_id: Option<&'a str>,
}

#[derive(Deserialize)]
struct CorrelationRecord<'a> {
    #[serde(borrow)]
    artifact_prefix: Option<&'a str>,
}

fn bounded_owned(value: &str, cap: usize, label: &str) -> Result<String> {
    if value.len() > cap {
        bail!("{label} exceeds bounded telemetry metadata capacity")
    }
    let mut output = String::new();
    output
        .try_reserve_exact(value.len())
        .map_err(|_| anyhow::anyhow!("{label} allocation failed within the telemetry bound"))?;
    output.push_str(value);
    Ok(output)
}

fn read_file_capped(path: &Path, cap: usize) -> Result<Vec<u8>> {
    let file = std::fs::File::open(path)?;
    let file_size = file.metadata()?.len();
    let cap_u64 = u64::try_from(cap).context("bounded telemetry read capacity does not fit u64")?;
    if file_size > cap_u64 {
        bail!("file exceeds bounded telemetry read capacity")
    }
    let initial_size =
        usize::try_from(file_size).context("bounded telemetry file size does not fit usize")?;
    let reserve_size = initial_size
        .checked_add(1)
        .filter(|size| cap.checked_add(1).is_some_and(|limit| *size <= limit))
        .context("bounded telemetry read capacity overflow")?;
    let mut bytes = Vec::new();
    bytes
        .try_reserve_exact(reserve_size)
        .map_err(|error| anyhow::anyhow!("bounded file buffer allocation failed: {error}"))?;
    let read_limit = cap
        .checked_add(1)
        .context("bounded telemetry read capacity overflow")?;
    file.take(
        u64::try_from(read_limit).context("bounded telemetry read capacity does not fit u64")?,
    )
    .read_to_end(&mut bytes)?;
    if bytes.len() > cap {
        bail!("file exceeds bounded telemetry read capacity")
    }
    Ok(bytes)
}

/// Inline, fixed-capacity UTF-8 storage for per-event grouping keys. Keeping
/// these keys inline avoids two independently growing `String` allocations
/// for every platform event in a batch. The type stores only strings that have
/// already passed the source-specific byte and character checks below.
#[derive(Clone, Copy, Eq, PartialEq, Ord, PartialOrd)]
struct FixedText<const N: usize> {
    bytes: [u8; N],
    len: usize,
}

impl<const N: usize> FixedText<N> {
    fn new(value: &str, label: &str) -> Result<Self> {
        if value.len() > N {
            bail!("{label} exceeds fixed telemetry text capacity")
        }
        let mut output = Self {
            bytes: [0; N],
            len: value.len(),
        };
        output.bytes[..value.len()].copy_from_slice(value.as_bytes());
        Ok(output)
    }

    fn as_str(&self) -> &str {
        // SAFETY: construction copies bytes only from a valid `&str`, and the
        // stored length is exactly the copied UTF-8 byte length.
        unsafe { std::str::from_utf8_unchecked(&self.bytes[..self.len]) }
    }

    fn formatted(arguments: fmt::Arguments<'_>, label: &str) -> Result<Self> {
        let mut output = Self {
            bytes: [0; N],
            len: 0,
        };
        fmt::write(&mut output, arguments)
            .map_err(|_| anyhow::anyhow!("{label} exceeds fixed telemetry text capacity"))?;
        Ok(output)
    }
}

impl<const N: usize> fmt::Write for FixedText<N> {
    fn write_str(&mut self, value: &str) -> fmt::Result {
        let end = self.len.checked_add(value.len()).ok_or(fmt::Error)?;
        if end > N {
            return Err(fmt::Error);
        }
        self.bytes[self.len..end].copy_from_slice(value.as_bytes());
        self.len = end;
        Ok(())
    }
}

impl<const N: usize> fmt::Display for FixedText<N> {
    fn fmt(&self, formatter: &mut fmt::Formatter<'_>) -> fmt::Result {
        formatter.write_str(self.as_str())
    }
}

fn correlation_prefix(
    request: &str,
    campaign: &str,
) -> Option<FixedText<MAX_ARTIFACT_PREFIX_BYTES>> {
    if request == "unattributed" {
        return None;
    }
    let path = format!("/tmp/granular-correlations/{request}.json");
    let size = std::fs::metadata(&path).ok()?.len();
    if size > CORRELATION_FILE_CAP {
        return None;
    }
    let bytes = read_file_capped(Path::new(&path), CORRELATION_FILE_CAP as usize).ok()?;
    let correlation = serde_json::from_slice::<CorrelationRecord>(&bytes).ok()?;
    let prefix = correlation.artifact_prefix?;
    let campaign_prefix = format!("campaigns/{campaign}/");
    if prefix.len() > MAX_ARTIFACT_PREFIX_BYTES
        || !prefix.starts_with(&campaign_prefix)
        || !prefix.is_ascii()
        || prefix.split('/').any(|segment| segment == "..")
        || !prefix
            .bytes()
            .all(|b| b.is_ascii_alphanumeric() || b"/-_.".contains(&b))
    {
        return None;
    }
    FixedText::new(prefix, "artifact prefix").ok()
}

fn contains_ascii_case_insensitive(text: &str, needle: &str) -> bool {
    text.as_bytes().windows(needle.len()).any(|window| {
        window
            .iter()
            .zip(needle.as_bytes())
            .all(|(left, right)| left.eq_ignore_ascii_case(right))
    })
}

struct GroupedEvent<'a> {
    artifact_prefix: FixedText<MAX_ARTIFACT_PREFIX_BYTES>,
    request_id: FixedText<MAX_REQUEST_ID_BYTES>,
    raw: &'a RawValue,
}
const GROUPED_EVENT_STORAGE_CAP_BYTES: usize =
    std::mem::size_of::<GroupedEvent<'static>>() * EVENT_COUNT_CAP;

// Keep the admission ceiling, but reserve only for events actually received.
// The borrowed input cannot grow while grouping, so one slot per event suffices.
fn grouping_storage<'a>(event_count: usize) -> Result<Vec<GroupedEvent<'a>>> {
    if event_count > EVENT_COUNT_CAP {
        bail!("platform grouping event count exceeds subscription bound")
    }
    if GROUPED_EVENT_STORAGE_CAP_BYTES > PARSER_BYTES {
        bail!("fixed platform grouping table exceeds parser memory allocation")
    }
    let mut groups = Vec::new();
    groups.try_reserve_exact(event_count)?;
    if groups.capacity() > EVENT_COUNT_CAP {
        bail!("platform grouping allocation exceeded its fixed capacity")
    }
    Ok(groups)
}

struct RawEventList<'a>(&'a [GroupedEvent<'a>]);
impl Serialize for RawEventList<'_> {
    fn serialize<S: Serializer>(&self, serializer: S) -> std::result::Result<S::Ok, S::Error> {
        let mut sequence = serializer.serialize_seq(Some(self.0.len()))?;
        for event in self.0 {
            sequence.serialize_element(event.raw)?;
        }
        sequence.end()
    }
}

#[derive(Serialize)]
struct PlatformRecord<'a> {
    schema_version: u32,
    environment_id: &'a str,
    events: RawEventList<'a>,
    source: &'static str,
    contains_original_platform_units: bool,
    raw_batch_key: &'a str,
    delivery_status: &'static str,
    global_capture_complete: bool,
}

#[derive(Debug)]
struct BoundedRawEvents<'a>(Vec<&'a RawValue>);
impl<'de> Deserialize<'de> for BoundedRawEvents<'de> {
    fn deserialize<D: serde::Deserializer<'de>>(
        deserializer: D,
    ) -> std::result::Result<Self, D::Error> {
        struct EventsVisitor;
        impl<'de> serde::de::Visitor<'de> for EventsVisitor {
            type Value = BoundedRawEvents<'de>;
            fn expecting(&self, formatter: &mut fmt::Formatter<'_>) -> fmt::Result {
                formatter.write_str("a bounded array of raw telemetry events")
            }
            fn visit_seq<A: serde::de::SeqAccess<'de>>(
                self,
                mut sequence: A,
            ) -> std::result::Result<Self::Value, A::Error> {
                let mut events = Vec::new();
                events
                    .try_reserve_exact(EVENT_COUNT_CAP)
                    .map_err(serde::de::Error::custom)?;
                if events.capacity() > EVENT_COUNT_CAP {
                    return Err(serde::de::Error::custom(
                        "telemetry event index allocation exceeded its fixed capacity",
                    ));
                }
                while let Some(event) = sequence.next_element::<&'de RawValue>()? {
                    if events.len() == EVENT_COUNT_CAP {
                        return Err(serde::de::Error::custom(
                            "telemetry event count exceeds subscription bound",
                        ));
                    }
                    events.push(event);
                }
                Ok(BoundedRawEvents(events))
            }
        }
        deserializer.deserialize_seq(EventsVisitor)
    }
}
fn now_ms() -> u64 {
    SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .unwrap_or_default()
        .as_millis() as u64
}

#[derive(Clone, Serialize, Default)]
struct Status {
    schema_version: u32,
    environment_id: String,
    updated_unix_ms: u64,
    revision: u64,
    status_write_errors: u64,
    accepted_batches: u64,
    exported_batches: u64,
    remote_status_errors: u64,
    last_exported_raw_batch: Option<Value>,
    runtime_done_archived_requests: Vec<String>,
    #[serde(default)]
    helper_capture_archived_requests: Vec<String>,
    #[serde(default)]
    helper_capture_incomplete_requests: Vec<String>,
    #[serde(default)]
    helper_capture_complete_requests: Vec<String>,
    invocation_drain_failures: u64,
    pending_files: usize,
    pending_bytes: u64,
    spool_high_water_bytes: u64,
    orphan_files: usize,
    archived_orphan_files: u64,
    receive_errors: u64,
    export_errors: u64,
    malformed_batches: u64,
    unjoined_events: u64,
    aws_drop_notifications: u64,
    upload_elapsed_ns: u64,
    last_errors: Vec<String>,
    shutdown_requested: bool,
    shutdown_flush_complete: bool,
}
struct Shared {
    status: Mutex<Status>,
    remote_status_revision: AtomicU64,
    orphans: Mutex<Vec<PathBuf>>,
    changed: Condvar,
    stop: Arc<AtomicBool>,
    receiver_done: AtomicBool,
    deadline_ms: AtomicU64,
    wake: tokio::sync::Notify,
    status_path: PathBuf,
    _pool_reservations: Vec<PoolLease>,
}
impl Shared {
    fn update(&self, change: impl FnOnce(&mut Status)) {
        let mut status = self.status.lock().unwrap();
        change(&mut status);
        status.updated_unix_ms = now_ms();
        status.revision = status.revision.saturating_add(1);
        let temp = self.status_path.with_extension("writing");
        let saved = (|| -> Result<()> {
            let mut file = std::fs::File::create(&temp)?;
            serde_json::to_writer(&mut file, &*status)?;
            file.sync_all()?;
            std::fs::rename(temp, &self.status_path)?;
            Ok(())
        })();
        if let Err(error) = saved {
            status.status_write_errors += 1;
            eprintln!("GRANULAR_TELEMETRY_STATUS_WRITE_FAILED {error:#}");
        }
        self.changed.notify_all();
    }
    fn error(&self, scope: &str, error: impl std::fmt::Display) {
        let mut message = BoundedMessage::new();
        let _ = fmt::write(&mut message, format_args!("{scope}: {error}"));
        let message = message.finish();
        self.update(|s| {
            if scope == "receive" {
                s.receive_errors += 1
            } else {
                s.export_errors += 1
            }
            if s.last_errors.len() == 8 {
                s.last_errors.remove(0);
            }
            s.last_errors.push(message.clone());
        });
        eprintln!(
            "GRANULAR_TELEMETRY_INCOMPLETE {}",
            json!({"scope":scope,"message":message})
        );
    }
    fn deadline_remaining(&self) -> Duration {
        if !self.stop.load(Ordering::Acquire) {
            return Duration::from_secs(4);
        }
        Duration::from_millis(
            self.deadline_ms
                .load(Ordering::Acquire)
                .saturating_sub(now_ms())
                .min(4000),
        )
    }
}

struct BoundedMessage(String);
impl BoundedMessage {
    fn new() -> Self {
        let mut output = String::new();
        let _ = output.try_reserve_exact(512);
        Self(output)
    }
    fn finish(self) -> String {
        self.0
    }
}
impl fmt::Write for BoundedMessage {
    fn write_str(&mut self, value: &str) -> fmt::Result {
        let remaining = 512usize.saturating_sub(self.0.len());
        if remaining == 0 {
            return Ok(());
        }
        let mut end = value.len().min(remaining);
        while !value.is_char_boundary(end) {
            end -= 1;
        }
        self.0.push_str(&value[..end]);
        Ok(())
    }
}

fn pending(root: &Path) -> Result<Vec<PathBuf>> {
    let mut files = Vec::with_capacity(FILE_CAP.min(64));
    for entry in std::fs::read_dir(root)? {
        let entry = entry?;
        if entry.file_type()?.is_file()
            && entry
                .file_name()
                .to_string_lossy()
                .ends_with(".pending.json")
        {
            if files.len() == FILE_CAP {
                bail!("persisted telemetry file inventory exceeds the fixed descriptor cap")
            }
            files.push(entry.path());
        }
    }
    files.sort();
    if files.len() > FILE_CAP {
        bail!("persisted telemetry file inventory exceeds the fixed descriptor cap")
    }
    Ok(files)
}

fn orphan_paths(root: &Path) -> Result<Vec<PathBuf>> {
    let mut output = Vec::with_capacity(FILE_CAP.min(64));
    let mut examined = 0usize;
    for entry in std::fs::read_dir(root)? {
        let entry = entry?;
        if !entry.file_type()?.is_file() {
            continue;
        }
        examined += 1;
        if examined > FILE_CAP {
            bail!("telemetry spool inventory exceeds fixed descriptor cap")
        }
        if !entry
            .file_name()
            .to_string_lossy()
            .ends_with(".pending.json")
        {
            output.push(entry.path());
        }
    }
    Ok(output)
}

struct LimitedVec {
    bytes: Vec<u8>,
    cap: usize,
}
impl Write for LimitedVec {
    fn write(&mut self, bytes: &[u8]) -> std::io::Result<usize> {
        if self.bytes.len().saturating_add(bytes.len()) > self.cap {
            return Err(std::io::Error::new(
                std::io::ErrorKind::OutOfMemory,
                "bounded telemetry serialization capacity exhausted",
            ));
        }
        self.bytes.extend_from_slice(bytes);
        Ok(bytes.len())
    }
    fn flush(&mut self) -> std::io::Result<()> {
        Ok(())
    }
}
struct CappedCounter {
    bytes: usize,
    cap: usize,
}
impl Write for CappedCounter {
    fn write(&mut self, bytes: &[u8]) -> std::io::Result<usize> {
        let next = self.bytes.saturating_add(bytes.len());
        if next > self.cap {
            return Err(std::io::Error::new(
                std::io::ErrorKind::OutOfMemory,
                "bounded telemetry serialization capacity exhausted",
            ));
        }
        self.bytes = next;
        Ok(bytes.len())
    }
    fn flush(&mut self) -> std::io::Result<()> {
        Ok(())
    }
}
fn bounded_json(value: &impl Serialize, cap: usize) -> Result<Vec<u8>> {
    let mut counter = CappedCounter { bytes: 0, cap };
    serde_json::to_writer(&mut counter, value)?;
    let mut output = LimitedVec {
        bytes: Vec::new(),
        cap,
    };
    output
        .bytes
        .try_reserve_exact(counter.bytes)
        .map_err(std::io::Error::other)?;
    serde_json::to_writer(&mut output, value)?;
    if output.bytes.len() != counter.bytes {
        bail!("bounded telemetry serializer produced inconsistent length")
    }
    Ok(output.bytes)
}
fn bounded_serialize(value: &impl Serialize, cap: usize) -> Result<Vec<u8>> {
    bounded_json(value, cap)
}
fn initial_status(root: &Path, environment_id: String) -> Result<Status> {
    let mut status = Status {
        schema_version: 4,
        environment_id,
        ..Default::default()
    };
    for entry in std::fs::read_dir(root)? {
        let entry = entry?;
        if entry.file_type()?.is_file() {
            status.pending_bytes += entry.metadata()?.len();
            if entry
                .file_name()
                .to_string_lossy()
                .ends_with(".pending.json")
            {
                status.pending_files += 1
            } else {
                status.orphan_files += 1
            }
        }
    }
    status.spool_high_water_bytes = status.pending_bytes;
    Ok(status)
}

fn intake(socket: &mut TcpStream, root: &Path, shared: &Shared) -> Result<()> {
    socket.set_read_timeout(Some(Duration::from_millis(500)))?;
    socket.set_write_timeout(Some(Duration::from_millis(500)))?;
    let start = Instant::now();
    let mut header = Vec::with_capacity(1024);
    while !header.ends_with(b"\r\n\r\n") {
        if header.len() >= 16384 || start.elapsed() > Duration::from_millis(500) {
            bail!("HTTP header bound exceeded")
        }
        let mut byte = [0];
        socket.read_exact(&mut byte)?;
        header.push(byte[0]);
    }
    let headers = std::str::from_utf8(&header)?;
    let length = headers
        .lines()
        .find_map(|line| {
            line.split_once(':')
                .filter(|(key, _)| key.eq_ignore_ascii_case("content-length"))
                .and_then(|(_, value)| value.trim().parse::<usize>().ok())
        })
        .context("Content-Length required")?;
    if length > BATCH_CAP {
        bail!("telemetry batch exceeds configured bound")
    }
    let mut bytes = vec![0; length];
    socket.read_exact(&mut bytes)?;
    persist_received(&bytes, root, shared)?;
    socket.write_all(b"HTTP/1.1 200 OK\r\nContent-Length: 2\r\nConnection: close\r\n\r\nOK")?;
    Ok(())
}

fn persist_received(bytes: &[u8], root: &Path, shared: &Shared) -> Result<()> {
    if bytes.len() > BATCH_CAP {
        bail!("telemetry batch exceeds configured bound")
    }
    let length = bytes.len();
    let environment = {
        let mut s = shared.status.lock().unwrap();
        if s.pending_files + s.orphan_files >= FILE_CAP
            || s.pending_bytes.saturating_add(length as u64) > SPOOL_CAP
        {
            bail!("TELEMETRY_SPOOL_CAP: receiver did not ACK")
        };
        s.pending_files += 1;
        s.pending_bytes += length as u64;
        s.spool_high_water_bytes = s.spool_high_water_bytes.max(s.pending_bytes);
        s.environment_id.clone()
    };
    let id = uuid::Uuid::new_v4().to_string();
    let writing = root.join(format!("{environment}-{id}.writing"));
    let ready = root.join(format!("{environment}-{id}.pending.json"));
    let mut became_pending = false;
    let saved = (|| -> Result<()> {
        let mut file = std::fs::OpenOptions::new()
            .create_new(true)
            .write(true)
            .open(&writing)?;
        file.write_all(&bytes)?;
        file.sync_all()?;
        std::fs::rename(&writing, &ready)?;
        became_pending = true;
        std::fs::File::open(root)?.sync_all()?;
        Ok(())
    })();
    if let Err(error) = saved {
        // A failed directory fsync may leave a fully written pending file. Keep it
        // in the regular queue. Only closed failed writes enter the orphan list.
        if !became_pending {
            let orphan = writing.exists();
            let actual = writing.metadata().map(|m| m.len()).unwrap_or(0);
            if orphan {
                shared.orphans.lock().unwrap().push(writing);
            }
            shared.update(|s| {
                s.pending_files = s.pending_files.saturating_sub(1);
                if orphan {
                    s.orphan_files += 1;
                    s.pending_bytes = s
                        .pending_bytes
                        .saturating_sub((length as u64).saturating_sub(actual))
                } else {
                    s.pending_bytes = s.pending_bytes.saturating_sub(length as u64)
                }
            });
        }
        return Err(error);
    }
    shared.update(|s| s.accepted_batches += 1);
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::sync::atomic::AtomicUsize;

    static BLOCKING_TEST_ACTIVE: AtomicUsize = AtomicUsize::new(0);
    fn scratch() -> (PathBuf, PathBuf, Shared) {
        let base = std::env::temp_dir().join(format!("v3-telemetry-{}", uuid::Uuid::new_v4()));
        let root = base.join("spool");
        std::fs::create_dir_all(&root).unwrap();
        let shared = Shared {
            status: Mutex::new(initial_status(&root, uuid::Uuid::new_v4().to_string()).unwrap()),
            remote_status_revision: AtomicU64::new(0),
            orphans: Mutex::new(vec![]),
            changed: Condvar::new(),
            stop: Arc::new(AtomicBool::new(false)),
            receiver_done: AtomicBool::new(false),
            deadline_ms: AtomicU64::new(u64::MAX),
            wake: tokio::sync::Notify::new(),
            status_path: base.join("status.json"),
            _pool_reservations: vec![],
        };
        (base, root, shared)
    }
    #[test]
    fn fixed_text_bounds_inline_group_keys_without_heap_storage() {
        let value = FixedText::<8>::new("abc-123", "test").unwrap();
        assert_eq!(value.as_str(), "abc-123");
        assert_eq!(format!("{value}"), "abc-123");
        assert!(FixedText::<6>::new("abc-123", "test").is_err());
        assert!(GROUPED_EVENT_STORAGE_CAP_BYTES < PARSER_BYTES);
        assert!(GROUPED_EVENT_STORAGE_CAP_BYTES <= 1024 * 1024);
        assert!(contains_ascii_case_insensitive(
            "platform.logsDropped",
            "drop"
        ));
        assert!(!contains_ascii_case_insensitive("platform.report", "drop"));
    }

    #[test]
    fn grouping_storage_reserves_actual_count_without_reducing_coverage() {
        assert_eq!(std::mem::size_of::<GroupedEvent<'static>>(), 672);
        for count in [0, 1, 3, EVENT_COUNT_CAP] {
            let groups = grouping_storage(count).unwrap();
            assert_eq!(groups.capacity(), count);
            assert!(groups.is_empty());
        }
        assert!(grouping_storage(EVENT_COUNT_CAP + 1).is_err());
    }

    #[test]
    fn bounded_json_reserves_record_size_and_enforces_exact_cap() {
        let value = serde_json::json!({"status":"ok","count":3});
        let expected = serde_json::to_vec(&value).unwrap();
        let encoded = bounded_json(&value, expected.len()).unwrap();
        assert_eq!(encoded, expected);
        assert_eq!(encoded.len(), expected.len());
        assert!(encoded.capacity() < PLATFORM_RECORD_CAP);
        assert!(bounded_json(&value, expected.len() - 1).is_err());
    }

    #[test]
    fn durable_intake_preserves_exact_bytes_and_replay_inventory() {
        let (base, root, shared) = scratch();
        let bytes = b"[ {\"type\": \"platform.report\", \"record\": {\"requestId\": \"abc\"} } ]\n";
        persist_received(bytes, &root, &shared).unwrap();
        let files = pending(&root).unwrap();
        assert_eq!(files.len(), 1);
        assert_eq!(std::fs::read(&files[0]).unwrap(), bytes);
        let loaded = initial_status(&root, "restart".into()).unwrap();
        assert_eq!(loaded.pending_files, 1);
        assert_eq!(loaded.pending_bytes, bytes.len() as u64);
        assert_eq!(shared.status.lock().unwrap().accepted_batches, 1);
        assert!(shared.orphans.lock().unwrap().is_empty());
        std::fs::remove_dir_all(base).unwrap();
    }
    #[test]
    fn full_spool_refuses_intake_without_silent_deletion() {
        let (base, root, shared) = scratch();
        shared.status.lock().unwrap().pending_bytes = SPOOL_CAP;
        assert!(persist_received(b"[]", &root, &shared).is_err());
        assert!(pending(&root).unwrap().is_empty());
        assert_eq!(shared.status.lock().unwrap().accepted_batches, 0);
        std::fs::remove_dir_all(base).unwrap();
    }
    #[test]
    fn invocation_requires_runtime_done_helper_archive_and_remote_status() {
        let (base, _root, shared) = scratch();
        let (tx, rx) = std::sync::mpsc::channel();
        let upload = thread::spawn(move || {
            rx.recv().unwrap();
            Ok(())
        });
        shared.update(|s| s.runtime_done_archived_requests.push("earlier".into()));
        assert!(wait_for_invocation_drain("current", now_ms(), &shared, &upload).is_err());
        assert_eq!(shared.status.lock().unwrap().invocation_drain_failures, 1);
        shared.update(|s| s.runtime_done_archived_requests.push("current".into()));
        // Runtime completion alone cannot prove helper-owned telemetry was archived.
        assert!(wait_for_invocation_drain("current", now_ms(), &shared, &upload).is_err());
        shared.update(|s| s.helper_capture_archived_requests.push("current".into()));
        // Archival alone cannot prove the remote status itself was published.
        assert!(wait_for_invocation_drain("current", now_ms(), &shared, &upload).is_err());
        let revision = shared.status.lock().unwrap().revision;
        shared
            .remote_status_revision
            .store(revision, Ordering::Release);
        assert!(wait_for_invocation_drain("current", now_ms() + 1000, &shared, &upload).is_ok());
        tx.send(()).unwrap();
        upload.join().unwrap().unwrap();
        std::fs::remove_dir_all(base).unwrap();
    }
    #[test]
    fn startup_orphans_are_visible_and_shutdown_deadline_is_finite() {
        let (base, root, shared) = scratch();
        std::fs::write(root.join("closed-old.writing"), b"partial").unwrap();
        let loaded = initial_status(&root, "restart".into()).unwrap();
        assert_eq!(loaded.orphan_files, 1);
        assert_eq!(loaded.pending_bytes, 7);
        shared.stop.store(true, Ordering::Release);
        shared
            .deadline_ms
            .store(now_ms().saturating_sub(1), Ordering::Release);
        assert!(shared.deadline_remaining().is_zero());
        std::fs::remove_dir_all(base).unwrap();
    }

    #[test]
    fn bounded_event_parser_preserves_unknown_raw_events_without_value_tree() {
        let bytes = br#"[{"type":"future.platform.event","record":{"newField":7}},{"type":"platform.runtimeDone","record":{"requestId":"abc-123"}}]"#;
        let parsed: BoundedRawEvents<'_> = serde_json::from_slice(bytes).unwrap();
        assert_eq!(parsed.0.len(), 2);
        assert_eq!(
            parsed.0[0].get(),
            r#"{"type":"future.platform.event","record":{"newField":7}}"#
        );
        let runtime: TelemetryEvent<'_> = serde_json::from_str(parsed.0[1].get()).unwrap();
        assert_eq!(runtime.event_type, Some("platform.runtimeDone"));
        assert_eq!(runtime.record.unwrap().request_id, Some("abc-123"));
    }

    #[test]
    fn bounded_event_parser_rejects_over_limit_without_materializing_all_events() {
        let bytes = format!(
            "[{}]",
            std::iter::repeat_n("null", EVENT_COUNT_CAP + 1)
                .collect::<Vec<_>>()
                .join(",")
        );
        let error = serde_json::from_str::<BoundedRawEvents<'_>>(&bytes).unwrap_err();
        assert!(error
            .to_string()
            .contains("telemetry event count exceeds subscription bound"));
    }

    #[test]
    fn bounded_owned_rejects_oversized_metadata() {
        assert!(bounded_owned("abcdef", 5, "metadata").is_err());
        assert_eq!(bounded_owned("abc", 3, "metadata").unwrap(), "abc");
    }

    #[test]
    fn capped_file_reader_rejects_growth_beyond_its_buffer_limit() {
        let (base, _, _) = scratch();
        let path = base.join("bounded.bin");
        std::fs::write(&path, b"12345").unwrap();
        assert_eq!(read_file_capped(&path, 5).unwrap(), b"12345");
        assert!(read_file_capped(&path, 4).is_err());
        std::fs::remove_dir_all(base).unwrap();
    }

    #[test]
    fn capped_file_reader_reserves_from_actual_small_file_size() {
        let (base, _, _) = scratch();
        let path = base.join("small.bin");
        std::fs::write(&path, b"tiny").unwrap();
        let bytes = read_file_capped(&path, 256 * 1024).unwrap();
        assert_eq!(bytes, b"tiny");
        assert!(bytes.capacity() < 256 * 1024);
        std::fs::remove_dir_all(base).unwrap();
    }

    #[test]
    fn capped_file_reader_accepts_empty_zero_cap_and_reports_metadata_errors() {
        let (base, _, _) = scratch();
        let empty = base.join("empty.bin");
        std::fs::write(&empty, b"").unwrap();
        assert!(read_file_capped(&empty, 0).unwrap().is_empty());
        let absent = base.join("does-not-exist.bin");
        assert!(read_file_capped(&absent, 10).is_err());
        std::fs::remove_dir_all(base).unwrap();
    }

    #[test]
    fn uploader_runtime_serializes_bounded_file_io_on_one_blocking_thread() {
        let (base, _, _) = scratch();
        let runtime = uploader_runtime().unwrap();
        let peak = Arc::new(AtomicUsize::new(0));
        let paths = runtime.block_on(async {
            tokio::time::timeout(Duration::from_secs(5), async {
                let mut tasks = tokio::task::JoinSet::new();
                for index in 0..8usize {
                    let path = base.join(format!("io-{index}.txt"));
                    let peak = peak.clone();
                    tasks.spawn(async move {
                        tokio::task::spawn_blocking(move || {
                            let active = BLOCKING_TEST_ACTIVE.fetch_add(1, Ordering::AcqRel) + 1;
                            peak.fetch_max(active, Ordering::AcqRel);
                            std::thread::sleep(Duration::from_millis(5));
                            std::fs::write(&path, b"bounded-file-io")?;
                            BLOCKING_TEST_ACTIVE.fetch_sub(1, Ordering::AcqRel);
                            Ok::<_, std::io::Error>(path)
                        })
                        .await
                        .unwrap()
                    });
                }
                let mut paths = Vec::new();
                while let Some(result) = tasks.join_next().await {
                    paths.push(result.unwrap().unwrap());
                }
                paths
            })
            .await
            .expect("bounded blocking-pool file operations timed out")
        });
        assert_eq!(paths.len(), 8);
        assert_eq!(peak.load(Ordering::Acquire), 1);
        assert_eq!(BLOCKING_TEST_ACTIVE.load(Ordering::Acquire), 0);
        for path in paths {
            assert_eq!(std::fs::read(path).unwrap(), b"bounded-file-io");
        }
        std::fs::remove_dir_all(base).unwrap();
    }

    #[test]
    fn error_messages_are_capped_without_splitting_utf8() {
        let mut message = BoundedMessage::new();
        let _ = fmt::write(&mut message, format_args!("{}", "a".repeat(510)));
        let _ = fmt::write(&mut message, format_args!("{}", "éééé"));
        let value = message.finish();
        assert!(value.len() <= 512);
        assert!(value.is_char_boundary(value.len()));
    }
}

async fn immutable(
    client: &aws_sdk_s3::Client,
    bucket: &str,
    key: &str,
    bytes: Vec<u8>,
) -> Result<Value> {
    if bytes.len() > PLATFORM_RECORD_CAP {
        bail!("platform upload object exceeds bounded staging capacity")
    }
    let hash = edinburgh_granular_v3::sha256(&bytes);
    let size = bytes.len();
    match client
        .put_object()
        .bucket(bucket)
        .key(key)
        .if_none_match("*")
        .metadata("sha256", &hash)
        .body(bytes.into())
        .send()
        .await
    {
        Ok(result) => Ok(
            json!({"bucket":bucket,"key":key,"sha256":hash,"bytes":size,"version_id":result.version_id()}),
        ),
        Err(error) => {
            // Reconcile an earlier ambiguous success; never overwrite a different object.
            let object = client.head_object().bucket(bucket).key(key).send().await;
            if let Ok(object) = object {
                if object.content_length() == Some(size as i64)
                    && object.metadata().and_then(|m| m.get("sha256")) == Some(&hash)
                {
                    return Ok(
                        json!({"bucket":bucket,"key":key,"sha256":hash,"bytes":size,"version_id":object.version_id()}),
                    );
                }
            }
            Err(error.into())
        }
    }
}

async fn put(
    client: &aws_sdk_s3::Client,
    bucket: &str,
    key: &str,
    bytes: Vec<u8>,
    shared: &Shared,
) -> Result<Value> {
    let remaining = shared.deadline_remaining();
    if remaining.is_zero() {
        bail!("extension shutdown deadline reached")
    }
    let operation = tokio::time::timeout(remaining, immutable(client, bucket, key, bytes));
    tokio::select! {result=operation=>result.context("telemetry export timeout")?,_=shared.wake.notified(),if !shared.stop.load(Ordering::Acquire)=>bail!("export interrupted for finite shutdown")}
}

async fn export_batch(
    client: &aws_sdk_s3::Client,
    bucket: &str,
    campaign: &str,
    path: &Path,
    shared: &Shared,
    trace_runtime_done: &mpsc::SyncSender<String>,
) -> Result<()> {
    let length = std::fs::metadata(path)?.len();
    if length > BATCH_CAP as u64 {
        bail!("persisted telemetry batch exceeds the frozen intake bound")
    }
    let name = path
        .file_name()
        .and_then(|n| n.to_str())
        .context("spool filename")?
        .trim_end_matches(".pending.json");
    if name.len() != 73 || !name.bytes().all(|b| b.is_ascii_hexdigit() || b == b'-') {
        bail!("unknown spool filename retained for reconciliation")
    }
    let environment = &name[..36];
    let id = &name[37..];
    let started = Instant::now();
    let raw_key = format!("campaigns/{campaign}/platform-raw/{environment}/{id}.json");
    // Move the bounded upload buffer into the SDK request. Re-read the same
    // capped spool file only after upload completes instead of keeping a second
    // full raw-batch clone alive during network transmission.
    let upload_bytes = read_file_capped(path, BATCH_CAP)?;
    if upload_bytes.len() as u64 != length || upload_bytes.len() > BATCH_CAP {
        bail!("telemetry spool changed or exceeded its frozen intake bound")
    }
    let raw = put(client, bucket, &raw_key, upload_bytes, shared).await?;
    let bytes = read_file_capped(path, BATCH_CAP)?;
    if bytes.len() as u64 != length || bytes.len() > BATCH_CAP {
        bail!("telemetry spool changed or exceeded its frozen intake bound")
    }
    let events = match serde_json::from_slice::<BoundedRawEvents<'_>>(&bytes) {
        Ok(v) => v,
        Err(error) => {
            if error
                .to_string()
                .contains("telemetry event count exceeds subscription bound")
            {
                bail!(
                    "telemetry event count exceeds subscription bound; durable raw batch retained"
                )
            }
            let error_record = json!({"schema_version":3,"error":"MALFORMED_TELEMETRY_BATCH","message":error.to_string(),"raw_batch":raw,"capture_complete":false});
            put(
                client,
                bucket,
                &format!("campaigns/{campaign}/platform-errors/{environment}/{id}.json"),
                bounded_json(&error_record, PLATFORM_RECORD_CAP)?,
                shared,
            )
            .await?;
            std::fs::remove_file(path)?;
            shared.update(|s| {
                s.malformed_batches += 1;
                s.exported_batches += 1;
                s.last_exported_raw_batch = Some(raw.clone());
                s.pending_files = s.pending_files.saturating_sub(1);
                s.pending_bytes = s.pending_bytes.saturating_sub(length);
            });
            return Ok(());
        }
    };
    let mut groups = grouping_storage(events.0.len())?;
    let mut unjoined = 0u64;
    let mut dropped = 0u64;
    let mut runtime_done = Vec::<String>::new();
    runtime_done.try_reserve_exact(32)?;
    for event in events.0 {
        let parsed = serde_json::from_str::<TelemetryEvent<'_>>(event.get()).ok();
        let event_type = parsed.as_ref().and_then(|event| event.event_type);
        let request_id = parsed
            .as_ref()
            .and_then(|event| event.record.as_ref())
            .and_then(|record| record.request_id)
            .filter(|request| {
                !request.is_empty()
                    && request.len() <= MAX_REQUEST_ID_BYTES
                    && request
                        .bytes()
                        .all(|b| b.is_ascii_alphanumeric() || b == b'-')
            });
        if event_type.is_some_and(|t| contains_ascii_case_insensitive(t, "drop")) {
            dropped += 1;
        }
        if event_type == Some("platform.runtimeDone") {
            if let Some(request) = request_id {
                if runtime_done.len() < 32 && !runtime_done.iter().any(|seen| seen == request) {
                    runtime_done.push(bounded_owned(request, MAX_REQUEST_ID_BYTES, "request ID")?);
                }
            }
        }
        let correlation = request_id.and_then(|request| correlation_prefix(request, campaign));
        let prefix = match correlation {
            Some(prefix) => prefix,
            None => {
                unjoined += 1;
                FixedText::formatted(
                    format_args!("campaigns/{campaign}/platform-unjoined/{environment}"),
                    "unjoined artifact prefix",
                )?
            }
        };
        groups.push(GroupedEvent {
            artifact_prefix: prefix,
            request_id: FixedText::new(request_id.unwrap_or("unattributed"), "request ID")?,
            raw: event,
        });
    }
    groups.sort_by(|a, b| {
        (&a.artifact_prefix, &a.request_id).cmp(&(&b.artifact_prefix, &b.request_id))
    });
    let mut first = 0;
    while first < groups.len() {
        let mut end = first + 1;
        while end < groups.len()
            && groups[end].artifact_prefix == groups[first].artifact_prefix
            && groups[end].request_id == groups[first].request_id
        {
            end += 1;
        }
        let prefix = &groups[first].artifact_prefix;
        let request = &groups[first].request_id;
        let record = PlatformRecord {
            schema_version: 3,
            environment_id: environment,
            events: RawEventList(&groups[first..end]),
            source: "AWS_TELEMETRY_API",
            contains_original_platform_units: true,
            raw_batch_key: &raw_key,
            delivery_status: "ARCHIVED_THIS_BATCH_ONLY",
            global_capture_complete: false,
        };
        let encoded = bounded_serialize(&record, PLATFORM_RECORD_CAP)?;
        put(
            client,
            bucket,
            &format!("{prefix}/platform/{id}-{request}.json"),
            encoded,
            shared,
        )
        .await?;
        first = end;
    }
    std::fs::remove_file(path)?;
    let duration = edinburgh_granular_v3::elapsed(started);
    shared.update(|s| {
        s.exported_batches += 1;
        s.pending_files = s.pending_files.saturating_sub(1);
        s.pending_bytes = s.pending_bytes.saturating_sub(length);
        s.unjoined_events += unjoined;
        s.aws_drop_notifications += dropped;
        s.upload_elapsed_ns += duration;
        s.last_exported_raw_batch = Some(raw.clone());
        for request in runtime_done {
            let _ = trace_runtime_done.try_send(request.clone());
            if !s.runtime_done_archived_requests.contains(&request) {
                if s.runtime_done_archived_requests.len() == 32 {
                    s.runtime_done_archived_requests.remove(0);
                }
                s.runtime_done_archived_requests.push(request);
            }
        }
    });
    Ok(())
}

async fn publish_status(
    client: &aws_sdk_s3::Client,
    bucket: &str,
    campaign: &str,
    shared: &Shared,
) -> Result<()> {
    let status = shared.status.lock().unwrap().clone();
    let key = format!(
        "campaigns/{campaign}/platform-status/{}/{}.json",
        status.environment_id,
        uuid::Uuid::new_v4()
    );
    put(
        client,
        bucket,
        &key,
        bounded_json(&status, PLATFORM_RECORD_CAP)?,
        shared,
    )
    .await?;
    shared
        .remote_status_revision
        .fetch_max(status.revision, Ordering::Release);
    shared.changed.notify_all();
    Ok(())
}

// Runtime completion is independent of application success. The worker writes
// this marker before returning either Ok or Err to the Rust runtime. It starts
// a finite grace period; only AWS runtimeDone proves the runtime boundary.
fn worker_completion_marker(request: &str) -> PathBuf {
    PathBuf::from(format!("/tmp/granular-correlations/{request}.done.json"))
}
fn wait_for_invocation_drain(
    request: &str,
    deadline_ms: u64,
    shared: &Shared,
    upload: &thread::JoinHandle<Result<()>>,
) -> Result<()> {
    let mut completion_seen = None;
    let mut drain_revision = None;
    loop {
        let now = Instant::now();
        if worker_completion_marker(request).exists() && completion_seen.is_none() {
            completion_seen = Some(now);
        }
        let status = shared.status.lock().unwrap();
        let runtime_done = status
            .runtime_done_archived_requests
            .iter()
            .any(|id| id == request);
        let helper_archived = status
            .helper_capture_archived_requests
            .iter()
            .any(|id| id == request);
        if runtime_done && helper_archived && status.pending_files == 0 && status.orphan_files == 0
        {
            let revision = *drain_revision.get_or_insert(status.revision);
            if shared.remote_status_revision.load(Ordering::Acquire) >= revision {
                return Ok(());
            }
        } else {
            drain_revision = None;
        }
        if runtime_done && completion_seen.is_none() {
            completion_seen = Some(now);
        }
        if now_ms() >= deadline_ms.saturating_sub(100)
            || completion_seen.is_some_and(|start| now.duration_since(start) >= COMPLETION_GRACE)
            || upload.is_finished()
        {
            drop(status);
            shared.update(|s| s.invocation_drain_failures += 1);
            bail!(
                "current runtimeDone/archive/status did not complete within invocation deadline or 10-second post-worker grace"
            )
        }
        let _ = shared
            .changed
            .wait_timeout(status, Duration::from_millis(25))
            .unwrap();
    }
}

fn persist_worker_chunk(
    client: &aws_sdk_s3::Client,
    runtime: &tokio::runtime::Runtime,
    bucket: &str,
    campaign: &str,
    request: &worker_chunk_ipc::WorkerChunkUpload,
) -> std::io::Result<String> {
    use sha2::{Digest, Sha256};
    use std::os::unix::fs::{MetadataExt, OpenOptionsExt};

    worker_chunk_ipc::validate_metadata(request, campaign)?;
    let trace_dir = request.path.parent().expect("validated trace parent");
    let attempt_dir = trace_dir.parent().expect("validated attempt parent");
    for directory in [attempt_dir, trace_dir] {
        let metadata = std::fs::symlink_metadata(directory)?;
        if !metadata.file_type().is_dir() {
            return Err(std::io::Error::other(
                "IPC_TRACE_DIRECTORY_NOT_REAL_DIRECTORY",
            ));
        }
    }
    let canonical_attempt = std::fs::canonicalize(attempt_dir)?;
    let canonical_trace = std::fs::canonicalize(trace_dir)?;
    let canonical_file = std::fs::canonicalize(&request.path)?;
    if canonical_trace.parent() != Some(canonical_attempt.as_path())
        || canonical_file.parent() != Some(canonical_trace.as_path())
        || canonical_file.file_name() != request.path.file_name()
    {
        return Err(std::io::Error::other("IPC_CANONICAL_PATH_MISMATCH"));
    }
    let before = std::fs::symlink_metadata(&request.path)?;
    if !before.file_type().is_file() || before.len() != request.chunk.bytes {
        return Err(std::io::Error::other(
            "IPC_CHUNK_FILE_TYPE_OR_SIZE_MISMATCH",
        ));
    }
    let mut file = std::fs::OpenOptions::new()
        .read(true)
        .custom_flags(libc::O_NOFOLLOW | libc::O_CLOEXEC)
        .open(&request.path)?;
    let mut hasher = Sha256::new();
    let copied = std::io::copy(&mut file, &mut HashingWriter(&mut hasher))?;
    let actual_hash = format!("{:x}", hasher.finalize());
    if copied != request.chunk.bytes || actual_hash != request.chunk.sha256 {
        return Err(std::io::Error::other("IPC_CHUNK_HASH_OR_SIZE_MISMATCH"));
    }
    let after_hash = file.metadata()?;
    if after_hash.ino() != before.ino()
        || after_hash.dev() != before.dev()
        || after_hash.len() != before.len()
    {
        return Err(std::io::Error::other("IPC_CHUNK_CHANGED_DURING_VALIDATION"));
    }

    let capture = collector_s3::Capture::new();
    let result = runtime.block_on(collector_s3::put_chunk(
        client,
        bucket,
        &request.key,
        &request.path,
        &request.chunk,
        &capture,
    ));
    let journal = trace_dir.join("collector-s3.jsonl");
    collector_s3::append(&journal, &request.chunk, &capture, result.is_ok())?;
    result
}

fn persist_worker_artifact(
    client: &aws_sdk_s3::Client,
    runtime: &tokio::runtime::Runtime,
    bucket: &str,
    campaign: &str,
    request: &worker_chunk_ipc::WorkerArtifactUpload,
) -> std::io::Result<String> {
    use sha2::{Digest, Sha256};
    use std::os::unix::fs::{MetadataExt, OpenOptionsExt};
    worker_chunk_ipc::validate_artifact_metadata(request, campaign)?;
    let attempt_root = PathBuf::from(format!("/tmp/harsh-granular-v3-{}", request.attempt_id));
    let correlations = PathBuf::from("/tmp/granular-correlations");
    let allowed_root = if request.path.starts_with(&correlations) {
        correlations
    } else {
        attempt_root
    };
    let canonical_root = std::fs::canonicalize(allowed_root)?;
    let canonical_path = std::fs::canonicalize(&request.path)?;
    if !canonical_path.starts_with(&canonical_root) {
        return Err(std::io::Error::other(
            "IPC_CANONICAL_ARTIFACT_PATH_MISMATCH",
        ));
    }
    let before = std::fs::symlink_metadata(&request.path)?;
    if !before.file_type().is_file() || before.len() != request.bytes {
        return Err(std::io::Error::other(
            "IPC_ARTIFACT_FILE_TYPE_OR_SIZE_MISMATCH",
        ));
    }
    let mut file = std::fs::OpenOptions::new()
        .read(true)
        .custom_flags(libc::O_NOFOLLOW | libc::O_CLOEXEC)
        .open(&request.path)?;
    let mut hasher = Sha256::new();
    let copied = std::io::copy(&mut file, &mut HashingWriter(&mut hasher))?;
    let actual_hash = format!("{:x}", hasher.finalize());
    if copied != request.bytes || actual_hash != request.sha256 {
        return Err(std::io::Error::other("IPC_ARTIFACT_HASH_OR_SIZE_MISMATCH"));
    }
    let after = file.metadata()?;
    if after.ino() != before.ino() || after.dev() != before.dev() || after.len() != before.len() {
        return Err(std::io::Error::other(
            "IPC_ARTIFACT_CHANGED_DURING_VALIDATION",
        ));
    }
    drop(file);

    let artifact = runtime
        .block_on(edinburgh_granular_v3::s3::put_immutable_path(
            client,
            bucket,
            &request.key,
            &request.path,
        ))
        .map_err(std::io::Error::other)?;
    let reference = serde_json::to_string(&artifact).map_err(std::io::Error::other)?;
    append_artifact_ack_journal(request, &reference)?;
    Ok(reference)
}

fn append_artifact_ack_journal(
    request: &worker_chunk_ipc::WorkerArtifactUpload,
    reference: &str,
) -> std::io::Result<()> {
    use std::io::Write;
    use std::os::unix::fs::OpenOptionsExt;
    let path = PathBuf::from("/tmp/granular-correlations").join(format!(
        "{}.extension-artifact-acks.jsonl",
        request.attempt_id
    ));
    std::fs::create_dir_all(path.parent().expect("fixed journal parent"))?;
    let mut file = std::fs::OpenOptions::new()
        .create(true)
        .append(true)
        .mode(0o600)
        .custom_flags(libc::O_NOFOLLOW | libc::O_CLOEXEC)
        .open(path)?;
    let record = serde_json::json!({
        "schema_version": 1,
        "attempt_id": request.attempt_id,
        "key": request.key,
        "bytes": request.bytes,
        "sha256": request.sha256,
        "artifact_reference": reference,
        "status": "IMMUTABLE_UPLOAD_VERIFIED"
    });
    serde_json::to_writer(&mut file, &record).map_err(std::io::Error::other)?;
    file.write_all(b"\n")?;
    file.sync_all()
}

struct HashingWriter<'a>(&'a mut sha2::Sha256);
impl std::io::Write for HashingWriter<'_> {
    fn write(&mut self, bytes: &[u8]) -> std::io::Result<usize> {
        use sha2::Digest;
        self.0.update(bytes);
        Ok(bytes.len())
    }
    fn flush(&mut self) -> std::io::Result<()> {
        Ok(())
    }
}

fn uploader(
    root: PathBuf,
    shared: Arc<Shared>,
    bucket: String,
    campaign: String,
    worker_uploads: Receiver<worker_chunk_ipc::ExtensionUploadCommand>,
    trace_runtime_done: mpsc::SyncSender<String>,
) -> Result<()> {
    let runtime = uploader_runtime()?;
    let config =
        runtime.block_on(aws_config::defaults(aws_config::BehaviorVersion::latest()).load());
    let client = aws_sdk_s3::Client::new(&config);
    let mut backoff = 50u64;
    let mut last_status_attempt = None;
    loop {
        if shared.stop.load(Ordering::Acquire) && shared.deadline_remaining().is_zero() {
            break;
        }
        match worker_uploads.try_recv() {
            Ok(command) => {
                let result = match &command.request {
                    worker_chunk_ipc::WorkerUploadRequest::Chunk(request) => {
                        persist_worker_chunk(&client, &runtime, &bucket, &campaign, request)
                    }
                    worker_chunk_ipc::WorkerUploadRequest::Artifact(request) => {
                        persist_worker_artifact(&client, &runtime, &bucket, &campaign, request)
                    }
                };
                let _ = command.reply.send(result);
                continue;
            }
            Err(mpsc::TryRecvError::Disconnected) => {}
            Err(mpsc::TryRecvError::Empty) => {}
        }
        let revision = shared.status.lock().unwrap().revision;
        if revision > shared.remote_status_revision.load(Ordering::Acquire)
            && last_status_attempt.is_none_or(|last: Instant| last.elapsed() >= STATUS_INTERVAL)
        {
            last_status_attempt = Some(Instant::now());
            if let Err(error) =
                runtime.block_on(publish_status(&client, &bucket, &campaign, &shared))
            {
                shared.update(|s| s.remote_status_errors += 1);
                eprintln!("GRANULAR_TELEMETRY_STATUS_RETRY {error:#}");
            }
        }
        let files = pending(&root)?;
        if files.is_empty() {
            let orphan = shared.orphans.lock().unwrap().first().cloned();
            if let Some(orphan) = orphan {
                let result = (|| -> Result<()> {
                    if orphan.metadata()?.len() > BATCH_CAP as u64 {
                        bail!("oversized orphan retained locally")
                    };
                    let bytes = read_file_capped(&orphan, BATCH_CAP)?;
                    let size = bytes.len();
                    let key = format!(
                        "campaigns/{campaign}/platform-orphans/{}/{}",
                        shared.status.lock().unwrap().environment_id,
                        edinburgh_granular_v3::sha256(
                            orphan
                                .file_name()
                                .context("orphan filename")?
                                .to_string_lossy()
                                .as_bytes()
                        )
                    );
                    runtime.block_on(put(&client, &bucket, &key, bytes, &shared))?;
                    std::fs::remove_file(&orphan)?;
                    shared.orphans.lock().unwrap().retain(|p| p != &orphan);
                    shared.update(|s| {
                        s.orphan_files = s.orphan_files.saturating_sub(1);
                        s.archived_orphan_files += 1;
                        s.pending_bytes = s.pending_bytes.saturating_sub(size as u64);
                    });
                    Ok(())
                })();
                if let Err(error) = result {
                    shared.error("orphan export", error);
                    let wait = Duration::from_millis(100).min(shared.deadline_remaining());
                    if !wait.is_zero() {
                        thread::sleep(wait)
                    }
                }
                continue;
            }
            if shared.stop.load(Ordering::Acquire) && shared.receiver_done.load(Ordering::Acquire) {
                break;
            }
            let guard = shared.status.lock().unwrap();
            let _ = shared
                .changed
                .wait_timeout(guard, Duration::from_millis(100))
                .unwrap();
            continue;
        }
        match runtime.block_on(export_batch(
            &client,
            &bucket,
            &campaign,
            &files[0],
            &shared,
            &trace_runtime_done,
        )) {
            Ok(()) => backoff = 50,
            Err(error) => {
                shared.error("export", error);
                let wait = Duration::from_millis(backoff).min(shared.deadline_remaining());
                if !wait.is_zero() {
                    let guard = shared.status.lock().unwrap();
                    let _ = shared.changed.wait_timeout(guard, wait).unwrap();
                }
                backoff = (backoff * 2).min(2000);
            }
        }
    }
    shared.update(|s| {
        s.shutdown_flush_complete = shared.receiver_done.load(Ordering::Acquire)
            && s.pending_files == 0
            && s.orphan_files == 0
            && s.archived_orphan_files == 0
            && s.malformed_batches == 0
            && s.aws_drop_notifications == 0
            && s.receive_errors == 0
            && s.status_write_errors == 0
            && s.invocation_drain_failures == 0
    });
    let status = shared.status.lock().unwrap().clone();
    if let Err(error) = runtime.block_on(publish_status(&client, &bucket, &campaign, &shared)) {
        eprintln!("GRANULAR_TELEMETRY_FINAL_STATUS_NOT_REMOTE {error:#}");
    }
    eprintln!(
        "GRANULAR_TELEMETRY_FINAL_STATUS {}",
        serde_json::to_string(&status)?
    );
    Ok(())
}

fn uploader_runtime() -> Result<tokio::runtime::Runtime> {
    Ok(tokio::runtime::Builder::new_current_thread()
        .max_blocking_threads(1)
        .thread_stack_size(512 * 1024)
        .thread_name("granular-extension-blocking")
        .enable_all()
        .build()?)
}

/// Internal extensions cannot subscribe to SHUTDOWN. The runtime owns these
/// threads; already-exported batches survive a crash, the unexported suffix may not.
pub fn start_internal(pool: Arc<TelemetryMemoryPool>) -> Result<thread::JoinHandle<Result<()>>> {
    // Reserve each internal collector class before it can accept telemetry.
    // The pool is shared with the query recorder and sampler in this process.
    let reservations = vec![
        pool.reserve(PoolClass::CollectorState, COLLECTOR_STATE_BYTES)?,
        pool.reserve(PoolClass::Parser, PARSER_BYTES)?,
        pool.reserve(PoolClass::PlatformUpload, PLATFORM_UPLOAD_BYTES)?,
    ];
    let (ready_tx, ready_rx) = std::sync::mpsc::sync_channel(1);
    let failed_tx = ready_tx.clone();
    let handle = thread::Builder::new()
        .name("granular-internal-extension".into())
        .stack_size(1024 * 1024)
        .spawn(move || {
            let result = run_extension(true, Some(ready_tx), reservations);
            if let Err(error) = &result {
                let message = format!("{error:#}");
                let _ = failed_tx.try_send(Err(message.clone()));
                eprintln!("GRANULAR_INTERNAL_EXTENSION_FAILED {message}");
            }
            result
        })?;
    match ready_rx.recv_timeout(Duration::from_secs(8)) {
        Ok(Ok(())) => Ok(handle),
        Ok(Err(message)) => bail!("internal collector initialization: {message}"),
        Err(error) => bail!("internal collector initialization did not complete: {error}"),
    }
}

pub fn run_standalone(
    allocator: &telemetry_extension_allocator::CappedSystemAllocator,
) -> Result<()> {
    configure_rust_allocator_cap(allocator)?;
    report_rust_allocator(allocator, "startup");
    let result = run_extension(false, None, vec![]);
    report_rust_allocator(allocator, "shutdown");
    result
}

fn configure_rust_allocator_cap(
    allocator: &telemetry_extension_allocator::CappedSystemAllocator,
) -> Result<()> {
    let Some(raw) = std::env::var_os(telemetry_extension_allocator::CAP_ENV) else {
        return Ok(());
    };
    let raw = raw
        .to_str()
        .context("telemetry extension Rust allocator cap must be UTF-8")?;
    let cap = raw
        .parse::<usize>()
        .context("telemetry extension Rust allocator cap must be an integer byte count")?;
    allocator
        .set_limit_before_threads(cap)
        .map_err(anyhow::Error::msg)?;
    Ok(())
}

fn report_rust_allocator(
    allocator: &telemetry_extension_allocator::CappedSystemAllocator,
    boundary: &str,
) {
    // This is requested Rust GlobalAlloc byte accounting, not native allocator
    // overhead, stack, mmap, fragmentation, or process RSS measurement.
    allocator.write_report(boundary);
}

fn registration(internal: bool) -> (&'static str, &'static [u8]) {
    if internal {
        ("bootstrap", br#"{"events":["INVOKE"]}"#)
    } else {
        ("granular-telemetry", br#"{"events":["INVOKE","SHUTDOWN"]}"#)
    }
}

fn run_extension(
    internal: bool,
    ready: Option<std::sync::mpsc::SyncSender<std::result::Result<(), String>>>,
    pool_reservations: Vec<PoolLease>,
) -> Result<()> {
    let endpoint = std::env::var("AWS_LAMBDA_RUNTIME_API")?;
    let base = format!("http://{endpoint}");
    let bucket = std::env::var("CAMPAIGN_BUCKET")?;
    let campaign = std::env::var("CAMPAIGN_ID")?;
    let agent = ureq::Agent::config_builder()
        .timeout_global(None)
        .build()
        .new_agent();
    let (extension_name, registration_body) = registration(internal);
    let mut response = agent
        .post(&format!("{base}/2020-01-01/extension/register"))
        .header("Lambda-Extension-Name", extension_name)
        .header("Content-Type", "application/json")
        .send(registration_body)?;
    let id = response
        .headers()
        .get("Lambda-Extension-Identifier")
        .context("missing extension id")?
        .to_str()?
        .to_string();
    let _ = response
        .body_mut()
        .with_config()
        .limit(REGISTRATION_RESPONSE_CAP)
        .read_to_vec()?;
    let root = PathBuf::from("/tmp/granular-telemetry-spool");
    std::fs::create_dir_all(&root)?;
    let status = initial_status(&root, uuid::Uuid::new_v4().to_string())?;
    if status.pending_bytes > SPOOL_CAP || status.pending_files + status.orphan_files > FILE_CAP {
        bail!(
            "existing telemetry spool exceeds frozen byte/file bounds; preserving it for reconciliation"
        )
    }
    let orphans = orphan_paths(&root)?;
    let shared = Arc::new(Shared {
        status: Mutex::new(status),
        remote_status_revision: AtomicU64::new(0),
        orphans: Mutex::new(orphans),
        changed: Condvar::new(),
        stop: Arc::new(AtomicBool::new(false)),
        receiver_done: AtomicBool::new(false),
        deadline_ms: AtomicU64::new(u64::MAX),
        wake: tokio::sync::Notify::new(),
        status_path: PathBuf::from("/tmp/granular-telemetry-status.json"),
        _pool_reservations: pool_reservations,
    });
    shared.update(|_| {});
    let (worker_upload_tx, worker_upload_rx) = mpsc::sync_channel(1);
    let (trace_control_tx, trace_control_rx) = mpsc::sync_channel(4);
    let worker_chunk_server = worker_chunk_ipc::WorkerChunkServer::start_with_trace_control(
        campaign.clone(),
        worker_upload_tx.clone(),
        trace_control_tx,
        shared.stop.clone(),
    )?;
    let (runtime_done_tx, runtime_done_rx) = mpsc::sync_channel(32);
    let trace_stop = shared.stop.clone();
    let trace_uploads = worker_upload_tx.clone();
    let trace_shared = shared.clone();
    let trace_sessions = thread::Builder::new()
        .name("remote-trace-session-owner".into())
        .stack_size(512 * 1024)
        .spawn(move || {
            remote_trace_session::run(
                trace_control_rx,
                runtime_done_rx,
                trace_uploads,
                trace_stop,
                trace_shared,
            )
        })?;
    let listener = TcpListener::bind("0.0.0.0:4243")?;
    listener.set_nonblocking(true)?;
    let receiver_shared = shared.clone();
    let receiver_root = root.clone();
    let receiver = thread::Builder::new()
        .name("granular-extension-receiver".into())
        .stack_size(512 * 1024)
        .spawn(move || {
            while !receiver_shared.stop.load(Ordering::Acquire) {
                match listener.accept() {
                    Ok((mut socket, _)) => {
                        if let Err(error) = intake(&mut socket, &receiver_root, &receiver_shared) {
                            let _=socket.write_all(b"HTTP/1.1 503 Service Unavailable\r\nContent-Length: 0\r\nConnection: close\r\n\r\n");
                            receiver_shared.error("receive", error);
                        }
                    }
                    Err(error) if error.kind() == std::io::ErrorKind::WouldBlock => {
                        thread::sleep(Duration::from_millis(5))
                    }
                    Err(error) => {
                        receiver_shared.error("receive", error);
                        thread::sleep(Duration::from_millis(50));
                    }
                }
            }
            receiver_shared.receiver_done.store(true, Ordering::Release);
            receiver_shared.changed.notify_all();
        })?;
    let upload_shared = shared.clone();
    let upload = thread::Builder::new()
        .name("granular-extension-uploader".into())
        .stack_size(1024 * 1024)
        .spawn(move || {
            uploader(
                root,
                upload_shared,
                bucket,
                campaign,
                worker_upload_rx,
                runtime_done_tx,
            )
        })?;
    let subscription = serde_json::to_vec(
        &json!({"schemaVersion":"2025-01-29","types":["platform"],"buffering":{"maxItems":1000,"maxBytes":262144,"timeoutMs":1000},"destination":{"protocol":"HTTP","URI":"http://sandbox.localdomain:4243"}}),
    )?;
    agent
        .put(&format!("{base}/2022-07-01/telemetry"))
        .header("Lambda-Extension-Identifier", &id)
        .header("Content-Type", "application/json")
        .send(subscription.as_slice())?;
    if let Some(ready) = ready {
        ready
            .send(Ok(()))
            .map_err(|_| anyhow::anyhow!("runtime abandoned collector initialization"))?;
    }
    loop {
        let mut response = agent
            .get(&format!("{base}/2020-01-01/extension/event/next"))
            .header("Lambda-Extension-Identifier", &id)
            .call()?;
        let event_bytes = response
            .body_mut()
            .with_config()
            .limit(RUNTIME_EVENT_RESPONSE_CAP)
            .read_to_vec()?;
        let event: Value = serde_json::from_slice(&event_bytes)?;
        if event["eventType"] == "SHUTDOWN" {
            let deadline = event["deadlineMs"]
                .as_u64()
                .unwrap_or_else(|| now_ms() + 1500)
                .saturating_sub(50);
            shared.deadline_ms.store(deadline, Ordering::Release);
            shared.stop.store(true, Ordering::Release);
            shared.update(|s| s.shutdown_requested = true);
            shared.wake.notify_one();
            shared.changed.notify_all();
            break;
        }
        if event["eventType"] == "INVOKE" {
            let request = event["requestId"]
                .as_str()
                .context("INVOKE requestId missing")?;
            if request.len() > 128
                || !request
                    .bytes()
                    .all(|b| b.is_ascii_alphanumeric() || b == b'-')
            {
                bail!("unsafe INVOKE requestId")
            }
            let deadline = event["deadlineMs"]
                .as_u64()
                .context("INVOKE deadlineMs missing")?;
            if let Err(error) = wait_for_invocation_drain(request, deadline, &shared, &upload) {
                shared.error("invocation drain", error);
            }
            // platform.report is emitted after extension completion; waiting for
            // that report here would deadlock the invocation. The controller can
            // join it from CloudWatch or a later exported telemetry batch.
        }
        if upload.is_finished() {
            shared.error(
                "export",
                "uploader terminated; extension capture incomplete",
            );
            shared.deadline_ms.store(now_ms(), Ordering::Release);
            shared.stop.store(true, Ordering::Release);
            break;
        }
    }
    while (!receiver.is_finished() || !upload.is_finished())
        && !shared.deadline_remaining().is_zero()
    {
        thread::sleep(Duration::from_millis(5));
    }
    if receiver.is_finished() {
        let _ = receiver.join();
    } else {
        shared.error("receive", "shutdown deadline left receiver unfinished");
    }
    if upload.is_finished() {
        upload
            .join()
            .map_err(|_| anyhow::anyhow!("telemetry uploader panicked"))??;
    } else {
        shared.error(
            "export",
            "shutdown deadline left acknowledged batches pending; local status retained",
        );
    }
    worker_chunk_server.shutdown()?;
    let _ = trace_sessions.join();
    Ok(())
}

#[cfg(test)]
mod internal_registration_tests {
    use super::*;
    #[test]
    fn internal_registration_never_requests_shutdown() {
        let (name, body) = registration(true);
        assert_eq!(name, "bootstrap");
        let request: Value = serde_json::from_slice(body).unwrap();
        assert_eq!(request["events"], json!(["INVOKE"]));
        let (_, body) = registration(false);
        let request: Value = serde_json::from_slice(body).unwrap();
        assert_eq!(request["events"], json!(["INVOKE", "SHUTDOWN"]));
    }
}
