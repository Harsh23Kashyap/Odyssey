//! Nonrecursive, bounded SDK-attempt evidence for the recorder's own chunk uploads.
//! This module must never emit granular-trace events: its journal is a finite export artifact.
use aws_sdk_s3::{
    config::{
        interceptors::{
            BeforeDeserializationInterceptorContextRef, BeforeTransmitInterceptorContextRef,
            FinalizerInterceptorContextRef,
        },
        ConfigBag, Intercept, RuntimeComponents,
    },
    Client,
};
use granular_trace::ChunkRecord;
use serde::{Serialize, Serializer};
use serde_json::{json, Value};
use std::{
    fs::{File, OpenOptions},
    io::{self, BufRead, Read, Write},
    path::Path,
    sync::{Arc, Mutex},
    time::Instant,
};

const MAX_EVENTS: usize = 64;
pub const JOURNAL_LIMIT: u64 = 16 * 1024 * 1024;
const MAX_LINE: usize = 128 * 1024;
type BoxError = Box<dyn std::error::Error + Send + Sync>;

#[derive(Clone, Copy, Debug)]
struct Text<const N: usize> {
    bytes: [u8; N],
    len: usize,
}
impl<const N: usize> Default for Text<N> {
    fn default() -> Self {
        Self {
            bytes: [0; N],
            len: 0,
        }
    }
}
impl<const N: usize> Text<N> {
    fn set(&mut self, value: &str) -> bool {
        let mut n = value.len().min(N);
        while !value.is_char_boundary(n) {
            n -= 1;
        }
        self.bytes[..n].copy_from_slice(&value.as_bytes()[..n]);
        self.len = n;
        value.len() <= N
    }
    fn as_str(&self) -> &str {
        std::str::from_utf8(&self.bytes[..self.len]).expect("bounded UTF8")
    }
}
impl<const N: usize> Serialize for Text<N> {
    fn serialize<S: Serializer>(&self, serializer: S) -> Result<S::Ok, S::Error> {
        serializer.serialize_str(self.as_str())
    }
}
#[derive(Clone, Copy, Debug, Serialize)]
struct Event {
    operation: &'static str,
    phase: &'static str,
    attempt: u16,
    offset_ns: u64,
    attempt_elapsed_ns: Option<u64>,
    status: Option<u16>,
    success: Option<bool>,
    endpoint: Text<256>,
    request_id: Text<128>,
    extended_request_id: Text<256>,
}
impl Default for Event {
    fn default() -> Self {
        Self {
            operation: "",
            phase: "",
            attempt: 0,
            offset_ns: 0,
            attempt_elapsed_ns: None,
            status: None,
            success: None,
            endpoint: Text::default(),
            request_id: Text::default(),
            extended_request_id: Text::default(),
        }
    }
}
struct State {
    events: [Event; MAX_EVENTS],
    used: usize,
    dropped: u64,
    metadata_overflow: bool,
    put_attempts: u16,
    head_attempts: u16,
    get_attempts: u16,
    put_started: u64,
    head_started: u64,
    get_started: u64,
}
#[derive(Clone)]
pub struct Capture {
    start: Instant,
    state: Arc<Mutex<State>>,
}
impl Capture {
    pub fn new() -> Self {
        Self {
            start: Instant::now(),
            state: Arc::new(Mutex::new(State {
                events: [Event::default(); MAX_EVENTS],
                used: 0,
                dropped: 0,
                metadata_overflow: false,
                put_attempts: 0,
                head_attempts: 0,
                get_attempts: 0,
                put_started: 0,
                head_started: 0,
                get_started: 0,
            })),
        }
    }
    fn hook(
        &self,
        operation: &'static str,
        phase: &'static str,
        status: Option<u16>,
        success: Option<bool>,
        endpoint: Option<&str>,
        request_id: Option<&str>,
        extended_id: Option<&str>,
    ) {
        let now = self.start.elapsed().as_nanos().min(u64::MAX as u128) as u64;
        let mut s = self.state.lock().expect("collector capture mutex");
        if phase == "before_attempt" {
            match operation {
                "PUT" => {
                    s.put_attempts = s.put_attempts.saturating_add(1);
                    s.put_started = now;
                }
                "HEAD" => {
                    s.head_attempts = s.head_attempts.saturating_add(1);
                    s.head_started = now;
                }
                "GET" => {
                    s.get_attempts = s.get_attempts.saturating_add(1);
                    s.get_started = now;
                }
                _ => unreachable!("validated operation"),
            }
        }
        let (attempt, started) = match operation {
            "PUT" => (s.put_attempts, s.put_started),
            "HEAD" => (s.head_attempts, s.head_started),
            "GET" => (s.get_attempts, s.get_started),
            _ => unreachable!("validated operation"),
        };
        if s.used == MAX_EVENTS {
            s.dropped += 1;
            return;
        }
        let mut e = Event {
            operation,
            phase,
            attempt,
            offset_ns: now,
            status,
            success,
            attempt_elapsed_ns: if phase == "after_attempt" {
                Some(now.saturating_sub(started))
            } else {
                None
            },
            ..Default::default()
        };
        let mut complete = true;
        if let Some(v) = endpoint {
            complete &= e.endpoint.set(v);
        }
        if let Some(v) = request_id {
            complete &= e.request_id.set(v);
        }
        if let Some(v) = extended_id {
            complete &= e.extended_request_id.set(v);
        }
        s.metadata_overflow |= !complete;
        let i = s.used;
        s.events[i] = e;
        s.used += 1;
    }
    pub fn interceptor(&self, operation: &'static str) -> AttemptInterceptor {
        assert!(matches!(operation, "PUT" | "HEAD" | "GET"));
        AttemptInterceptor {
            capture: self.clone(),
            operation,
        }
    }
    fn complete(&self) -> bool {
        let s = self.state.lock().unwrap();
        s.dropped == 0 && !s.metadata_overflow
    }
}
#[derive(Clone)]
pub struct AttemptInterceptor {
    capture: Capture,
    operation: &'static str,
}
impl std::fmt::Debug for AttemptInterceptor {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        f.write_str("CollectorS3AttemptCapture")
    }
}
fn endpoint_only(uri: &str) -> Option<&str> {
    let (_, tail) = uri.split_once("://")?;
    let authority = tail.split(['/', '?', '#']).next()?;
    // Never persist credentials, signed query strings, object paths or authorization headers.
    if authority.is_empty() || authority.contains('@') {
        None
    } else {
        Some(authority)
    }
}
impl Intercept for AttemptInterceptor {
    fn name(&self) -> &'static str {
        "CollectorS3AttemptCapture"
    }
    fn read_before_attempt(
        &self,
        _: &BeforeTransmitInterceptorContextRef<'_>,
        _: &RuntimeComponents,
        _: &mut ConfigBag,
    ) -> Result<(), BoxError> {
        self.capture.hook(
            self.operation,
            "before_attempt",
            None,
            None,
            None,
            None,
            None,
        );
        Ok(())
    }
    fn read_before_transmit(
        &self,
        c: &BeforeTransmitInterceptorContextRef<'_>,
        _: &RuntimeComponents,
        _: &mut ConfigBag,
    ) -> Result<(), BoxError> {
        self.capture.hook(
            self.operation,
            "before_transmit",
            None,
            None,
            endpoint_only(c.request().uri()),
            None,
            None,
        );
        Ok(())
    }
    fn read_before_deserialization(
        &self,
        c: &BeforeDeserializationInterceptorContextRef<'_>,
        _: &RuntimeComponents,
        _: &mut ConfigBag,
    ) -> Result<(), BoxError> {
        self.capture.hook(
            self.operation,
            "response_headers",
            Some(c.response().status().as_u16()),
            None,
            None,
            c.response().headers().get("x-amz-request-id"),
            c.response().headers().get("x-amz-id-2"),
        );
        Ok(())
    }
    fn read_after_attempt(
        &self,
        c: &FinalizerInterceptorContextRef<'_>,
        _: &RuntimeComponents,
        _: &mut ConfigBag,
    ) -> Result<(), BoxError> {
        self.capture.hook(
            self.operation,
            "after_attempt",
            c.response().map(|v| v.status().as_u16()),
            Some(c.output_or_error().is_some_and(|r| r.is_ok())),
            None,
            c.response()
                .and_then(|v| v.headers().get("x-amz-request-id")),
            c.response().and_then(|v| v.headers().get("x-amz-id-2")),
        );
        Ok(())
    }
}

pub async fn put_chunk(
    client: &Client,
    bucket: &str,
    key: &str,
    path: &Path,
    chunk: &ChunkRecord,
    capture: &Capture,
) -> io::Result<String> {
    let checksum_sha256 = edinburgh_granular_v3::s3::sha256_checksum_header(&chunk.sha256)?;
    let body = aws_sdk_s3::primitives::ByteStream::from_path(path)
        .await
        .map_err(io::Error::other)?;
    let uploaded = client
        .put_object()
        .bucket(bucket)
        .key(key)
        .if_none_match("*")
        .metadata("sha256", &chunk.sha256)
        .checksum_sha256(checksum_sha256)
        .body(body)
        .customize()
        .interceptor(capture.interceptor("PUT"))
        .send()
        .await;
    let (version, reconciled) = match uploaded {
        Ok(r) => (r.version_id().map(str::to_string), false),
        Err(error) => {
            let existing = client
                .head_object()
                .bucket(bucket)
                .key(key)
                .customize()
                .interceptor(capture.interceptor("HEAD"))
                .send()
                .await
                .map_err(io::Error::other)?;
            if existing.content_length() != Some(chunk.bytes as i64)
                || existing.metadata().and_then(|m| m.get("sha256")) != Some(&chunk.sha256)
            {
                return Err(io::Error::other(error));
            }
            // HEAD metadata is only a claim supplied by the uploader. Verify
            // the stored bytes before treating an ambiguous conditional PUT
            // as a successful reconciliation.
            let stored = client
                .get_object()
                .bucket(bucket)
                .key(key)
                .set_version_id(existing.version_id().map(str::to_owned))
                .set_if_match(existing.e_tag().map(str::to_owned))
                .customize()
                .interceptor(capture.interceptor("GET"))
                .send()
                .await
                .map_err(io::Error::other)?;
            if stored.content_length() != Some(chunk.bytes as i64) {
                return Err(io::Error::other("COLLECTOR_REMOTE_BODY_LENGTH_CHANGED"));
            }
            edinburgh_granular_v3::s3::verify_sha256_body(stored.body, &chunk.sha256, chunk.bytes)
                .await
                .map_err(io::Error::other)?;
            (existing.version_id().map(str::to_string), true)
        }
    };
    Ok(json!({"bucket":bucket,"key":key,"sha256":chunk.sha256,"bytes":chunk.bytes,"version_id":version,
        "reconciled_existing":reconciled}).to_string())
}
struct SizeWriter(u64);
impl Write for SizeWriter {
    fn write(&mut self, b: &[u8]) -> io::Result<usize> {
        self.0 += b.len() as u64;
        Ok(b.len())
    }
    fn flush(&mut self) -> io::Result<()> {
        Ok(())
    }
}
#[derive(Serialize)]
struct Record<'a> {
    schema_version: u32,
    chunk: &'a str,
    chunk_sha256: &'a str,
    logical_success: bool,
    logical_elapsed_ns: u64,
    clock: &'static str,
    put_attempts: u16,
    head_attempts: u16,
    get_attempts: u16,
    events: &'a [Event],
    capture_complete: bool,
    events_not_retained: u64,
    metadata_overflow: bool,
    scratch_bytes: usize,
    unavailable: &'static str,
}
/// This completes before the sink returns its ACK. Failure retains the unacknowledged chunk.
pub fn append(
    path: &Path,
    chunk: &ChunkRecord,
    capture: &Capture,
    logical_success: bool,
) -> io::Result<()> {
    append_with_cap(path, chunk, capture, logical_success, JOURNAL_LIMIT)
}
fn append_with_cap(
    path: &Path,
    chunk: &ChunkRecord,
    capture: &Capture,
    logical_success: bool,
    limit: u64,
) -> io::Result<()> {
    let s = capture.state.lock().unwrap();
    let record = Record {
        schema_version: 3,
        chunk: &chunk.filename,
        chunk_sha256: &chunk.sha256,
        logical_success,
        logical_elapsed_ns: capture.start.elapsed().as_nanos().min(u64::MAX as u128) as u64,
        clock: "monotonic offset from this logical persist call; ns",
        put_attempts: s.put_attempts,
        head_attempts: s.head_attempts,
        get_attempts: s.get_attempts,
        events: &s.events[..s.used],
        capture_complete: s.dropped == 0 && !s.metadata_overflow,
        events_not_retained: s.dropped,
        metadata_overflow: s.metadata_overflow,
        scratch_bytes: std::mem::size_of::<State>(),
        unavailable: "DNS/TLS/socket-exclusive/SDK backoff decomposition unavailable; attempt intervals include overlapping SDK work",
    };
    let mut size = SizeWriter(0);
    serde_json::to_writer(&mut size, &record).map_err(io::Error::other)?;
    let before = match std::fs::metadata(path) {
        Ok(v) => v.len(),
        Err(e) if e.kind() == io::ErrorKind::NotFound => 0,
        Err(e) => return Err(e),
    };
    if before.saturating_add(size.0).saturating_add(1) > limit {
        return Err(io::Error::other("COLLECTOR_S3_JOURNAL_CAP_EXCEEDED"));
    }
    let parent = path
        .parent()
        .ok_or_else(|| io::Error::other("collector journal has no parent"))?;
    let mut output = OpenOptions::new().create(true).append(true).open(path)?;
    serde_json::to_writer(&mut output, &record).map_err(io::Error::other)?;
    output.write_all(b"\n")?;
    output.sync_all()?;
    drop(output);
    File::open(parent)?.sync_all()?;
    if !record.capture_complete {
        return Err(io::Error::other("COLLECTOR_S3_CAPTURE_INCOMPLETE"));
    }
    Ok(())
}
/// Bounded read after the uploader has joined; no per-chunk records kept in the observation.
pub fn journal_status(path: &Path, logical_uploads: Option<usize>) -> io::Result<Value> {
    if !path.exists() {
        return Ok(
            json!({"availability":if logical_uploads==Some(0){"NOT_APPLICABLE"}else{"MISSING"},
        "complete":logical_uploads==Some(0),"records":0,"put_attempts":0,"head_attempts":0,"get_attempts":0,"bytes":0}),
        );
    }
    let bytes = std::fs::metadata(path)?.len();
    if bytes > JOURNAL_LIMIT {
        return Err(io::Error::other("COLLECTOR_S3_JOURNAL_CAP_EXCEEDED"));
    }
    let mut reader = io::BufReader::new(File::open(path)?);
    let mut records = 0u64;
    let mut put = 0u64;
    let mut head = 0u64;
    let mut get = 0u64;
    let mut complete = true;
    loop {
        let mut line = Vec::new();
        let n = reader
            .by_ref()
            .take((MAX_LINE + 1) as u64)
            .read_until(b'\n', &mut line)?;
        if n == 0 {
            break;
        }
        if n > MAX_LINE || line.last() != Some(&b'\n') {
            return Err(io::Error::other("COLLECTOR_S3_INVALID_JOURNAL_LINE"));
        }
        let v: Value = serde_json::from_slice(&line).map_err(io::Error::other)?;
        complete &= v["schema_version"] == 3 && v["capture_complete"] == true;
        put += v["put_attempts"]
            .as_u64()
            .ok_or_else(|| io::Error::other("missing PUT attempts"))?;
        head += v["head_attempts"]
            .as_u64()
            .ok_or_else(|| io::Error::other("missing HEAD attempts"))?;
        get += v["get_attempts"].as_u64().unwrap_or(0);
        records += 1;
    }
    complete &= logical_uploads.is_some_and(|n| n as u64 == records);
    Ok(
        json!({"availability":"MEASURED","complete":complete,"records":records,"put_attempts":put,"head_attempts":head,"get_attempts":get,
        "bytes":bytes,"journal_cap_bytes":JOURNAL_LIMIT,"maximum_events_per_chunk":MAX_EVENTS,
        "scratch_bytes":std::mem::size_of::<State>(),"memory_accounting":"fixed capture within recorder sink/control reservation; event payloads are not trace events"}),
    )
}

#[cfg(test)]
mod tests {
    use super::*;
    fn chunk() -> ChunkRecord {
        serde_json::from_value(json!({"ordinal":0,"filename":"chunk.gtrace","bytes":4,"sha256":edinburgh_granular_v3::sha256(b"data"),"events":0,"first_sequence":0,"last_sequence":0})).unwrap()
    }
    fn dir() -> std::path::PathBuf {
        let p = std::env::temp_dir().join(format!("collector-s3-{}", uuid::Uuid::new_v4()));
        std::fs::create_dir(&p).unwrap();
        p
    }
    #[test]
    fn fixed_capture_overflow_is_explicit_and_durable() {
        let p = dir();
        let c = Capture::new();
        for _ in 0..MAX_EVENTS + 1 {
            c.hook("PUT", "before_attempt", None, None, None, None, None);
        }
        assert!(std::mem::size_of::<State>() < 64 * 1024);
        assert!(!c.complete());
        assert!(append(&p.join("collector-s3.jsonl"), &chunk(), &c, false).is_err());
        let status = journal_status(&p.join("collector-s3.jsonl"), Some(1)).unwrap();
        assert_eq!(status["complete"], false);
        assert_eq!(status["put_attempts"], 65);
        std::fs::remove_dir_all(p).unwrap();
    }
    #[test]
    fn bounded_journal_and_safe_metadata_do_not_recurse() {
        let p = dir();
        let recorder = granular_trace::Recorder::start(
            granular_trace::TraceConfig {
                invocation_id: "collector-nonrecursive-fixture".into(),
                ..Default::default()
            },
            p.join("trace"),
        )
        .unwrap();
        let context = recorder.context();
        let enter = context.enter();
        let c = Capture::new();
        c.hook("PUT", "before_attempt", None, None, None, None, None);
        c.hook(
            "PUT",
            "before_transmit",
            None,
            None,
            endpoint_only("https://bucket.s3.amazonaws.com/private?secret=redacted"),
            None,
            None,
        );
        c.hook(
            "PUT",
            "response_headers",
            Some(200),
            None,
            None,
            Some("request-1"),
            None,
        );
        c.hook(
            "PUT",
            "after_attempt",
            Some(200),
            Some(true),
            None,
            None,
            None,
        );
        let path = p.join("collector-s3.jsonl");
        assert!(append_with_cap(&path, &chunk(), &c, true, 1).is_err());
        assert!(!path.exists());
        append(&path, &chunk(), &c, true).unwrap();
        drop(enter);
        let summary = recorder.finish().unwrap();
        assert_eq!(summary.attempted_events, 0);
        assert!(summary.complete);
        let text = std::fs::read_to_string(&path).unwrap();
        assert!(!text.contains("private"));
        assert!(!text.contains("secret"));
        assert!(text.contains("bucket.s3.amazonaws.com"));
        assert_eq!(journal_status(&path, Some(1)).unwrap()["complete"], true);
        assert_eq!(
            journal_status(&p.join("absent"), Some(0)).unwrap()["availability"],
            "NOT_APPLICABLE"
        );
        assert_eq!(
            journal_status(&p.join("absent"), Some(1)).unwrap()["complete"],
            false
        );
        assert!(endpoint_only("https://user:password@example.com/path").is_none());
        std::fs::remove_dir_all(p).unwrap();
    }
    #[test]
    fn metadata_overflow_cannot_be_admitted() {
        let p = dir();
        let c = Capture::new();
        c.hook(
            "PUT",
            "response_headers",
            Some(200),
            None,
            None,
            Some(&"x".repeat(1024)),
            None,
        );
        assert!(!c.complete());
        assert!(append(&p.join("collector-s3.jsonl"), &chunk(), &c, true).is_err());
        std::fs::remove_dir_all(p).unwrap();
    }
    #[tokio::test]
    async fn file_backed_put_sends_checksum_header_and_replays_raw_64k_body() {
        use aws_sdk_s3::config::{retry::RetryConfig, BehaviorVersion, Credentials, Region};
        use tokio::io::{AsyncReadExt, AsyncWriteExt};
        let listener = tokio::net::TcpListener::bind("127.0.0.1:0").await.unwrap();
        let address = listener.local_addr().unwrap();
        let payload = vec![0x5a; 64 * 1024];
        let hash = edinburgh_granular_v3::sha256(&payload);
        let checksum = edinburgh_granular_v3::s3::sha256_checksum_header(&hash).unwrap();
        let server_payload = payload.clone();
        let server_hash = hash.clone();
        let server_checksum = checksum.clone();
        let server = tokio::spawn(async move {
            for attempt in 0..2 {
                let (mut stream, _) = listener.accept().await.unwrap();
                let mut request = Vec::new();
                let mut scratch = [0u8; 4096];
                let header_end = loop {
                    let n = stream.read(&mut scratch).await.unwrap();
                    assert!(n > 0);
                    request.extend_from_slice(&scratch[..n]);
                    if let Some(i) = request.windows(4).position(|w| w == b"\r\n\r\n") {
                        break i + 4;
                    }
                };
                let headers_raw = String::from_utf8_lossy(&request[..header_end]).into_owned();
                let headers = headers_raw.to_ascii_lowercase();
                let content_length = headers
                    .lines()
                    .find_map(|line| {
                        line.strip_prefix("content-length:")
                            .map(|v| v.trim().parse::<usize>().unwrap())
                    })
                    .expect("file-backed PUT must provide content length");
                while request.len() < header_end + content_length {
                    let n = stream.read(&mut scratch).await.unwrap();
                    assert!(n > 0);
                    request.extend_from_slice(&scratch[..n]);
                }
                assert!(headers.starts_with("put "));
                assert_eq!(content_length, server_payload.len());
                let observed_checksum = headers_raw.lines().find_map(|line| {
                    let (name, value) = line.split_once(':')?;
                    name.eq_ignore_ascii_case("x-amz-checksum-sha256")
                        .then(|| value.trim())
                });
                assert_eq!(observed_checksum, Some(server_checksum.as_str()));
                assert!(headers.contains("if-none-match: *"));
                assert!(!headers.contains("content-encoding: aws-chunked"));
                assert!(!headers.contains("x-amz-trailer:"));
                let body = &request[header_end..header_end + content_length];
                assert_eq!(body, server_payload);
                assert_eq!(edinburgh_granular_v3::sha256(body), server_hash);
                if attempt == 0 {
                    let error_body = b"<Error><Code>SlowDown</Code></Error>";
                    let response = format!("HTTP/1.1 503 Slow Down\r\nContent-Length: {}\r\nContent-Type: application/xml\r\nConnection: close\r\n\r\n", error_body.len());
                    stream.write_all(response.as_bytes()).await.unwrap();
                    stream.write_all(error_body).await.unwrap();
                } else {
                    stream.write_all(b"HTTP/1.1 200 OK\r\nContent-Length: 0\r\nx-amz-version-id: checksum-fixture-v1\r\nETag: \"checksum-fixture-etag\"\r\nConnection: close\r\n\r\n").await.unwrap();
                }
                stream.shutdown().await.unwrap();
            }
        });
        let client = Client::from_conf(
            aws_sdk_s3::Config::builder()
                .behavior_version(BehaviorVersion::latest())
                .region(Region::new("fixture-region"))
                .credentials_provider(Credentials::new(
                    "fixture", "fixture", None, None, "fixture",
                ))
                .endpoint_url(format!("http://{address}"))
                .force_path_style(true)
                .retry_config(RetryConfig::standard().with_max_attempts(2))
                .build(),
        );
        let p = dir();
        let file = p.join("chunk.gtrace");
        std::fs::write(&file, &payload).unwrap();
        let chunk: ChunkRecord = serde_json::from_value(json!({
            "ordinal":0,"filename":"chunk.gtrace","bytes":payload.len(),"sha256":hash,
            "events":0,"first_sequence":0,"last_sequence":0
        }))
        .unwrap();
        let capture = Capture::new();
        let result = tokio::time::timeout(
            std::time::Duration::from_secs(15),
            put_chunk(&client, "fixture", "chunk", &file, &chunk, &capture),
        )
        .await
        .unwrap()
        .unwrap();
        server.await.unwrap();
        assert_eq!(
            serde_json::from_str::<Value>(&result).unwrap()["reconciled_existing"],
            false
        );
        assert!(capture.complete());
        std::fs::remove_dir_all(p).unwrap();
    }
    // The legacy fixture below continues to cover 503, conditional conflict,
    // HEAD and GET reconciliation using a small file-backed body.
    fn decode_aws_chunks(mut framed: &[u8]) -> Vec<u8> {
        let mut payload = Vec::new();
        loop {
            let header_end = framed
                .windows(2)
                .position(|v| v == b"\r\n")
                .expect("chunk header CRLF");
            let header = std::str::from_utf8(&framed[..header_end]).unwrap();
            let size = usize::from_str_radix(header.split(';').next().unwrap(), 16).unwrap();
            framed = &framed[header_end + 2..];
            if size == 0 {
                // SDK checksum/signature trailers are transport metadata; this
                // fixture checks payload bytes, not cryptographic signature validity.
                assert!(framed == b"\r\n" || framed.ends_with(b"\r\n\r\n"));
                break;
            }
            assert!(framed.len() >= size + 2);
            payload.extend_from_slice(&framed[..size]);
            assert_eq!(&framed[size..size + 2], b"\r\n");
            framed = &framed[size + 2..];
        }
        payload
    }
    #[tokio::test]
    async fn local_sdk_retry_and_reconcile_keep_distinct_attempts() {
        use aws_sdk_s3::config::{retry::RetryConfig, BehaviorVersion, Credentials, Region};
        use tokio::io::{AsyncReadExt, AsyncWriteExt};
        let listener = tokio::net::TcpListener::bind("127.0.0.1:0").await.unwrap();
        let address = listener.local_addr().unwrap();
        let hash = edinburgh_granular_v3::sha256(b"data");
        let server_hash = hash.clone();
        let server = tokio::spawn(async move {
            for i in 0..4 {
                let (mut stream, _) = listener.accept().await.unwrap();
                let mut bytes = Vec::new();
                let mut buf = [0; 1024];
                let end = loop {
                    let n = stream.read(&mut buf).await.unwrap();
                    assert!(n > 0);
                    bytes.extend_from_slice(&buf[..n]);
                    if let Some(i) = bytes.windows(4).position(|v| v == b"\r\n\r\n") {
                        break i + 4;
                    }
                    assert!(bytes.len() < 65536);
                };
                let headers = String::from_utf8_lossy(&bytes[..end]).to_lowercase();
                let length = headers
                    .lines()
                    .find_map(|v| {
                        v.strip_prefix("content-length:")
                            .map(|v| v.trim().parse::<usize>().unwrap())
                    })
                    .unwrap_or(0);
                while bytes.len() < end + length {
                    let n = stream.read(&mut buf).await.unwrap();
                    assert!(n > 0);
                    bytes.extend_from_slice(&buf[..n]);
                }
                assert!(headers.starts_with(match i {
                    0 | 1 => "put ",
                    2 => "head ",
                    _ => "get ",
                }));
                if i == 3 {
                    assert!(headers
                        .lines()
                        .next()
                        .unwrap()
                        .contains("versionid=fixture-version"));
                    assert!(headers.contains("if-match: \"fixture-etag\""));
                }
                if i < 2 {
                    let body = &bytes[end..end + length];
                    let payload = if headers.lines().any(|line| {
                        line.starts_with("content-encoding:") && line.contains("aws-chunked")
                    }) {
                        decode_aws_chunks(body)
                    } else {
                        body.to_vec()
                    };
                    assert_eq!(payload, b"data");
                    assert_eq!(edinburgh_granular_v3::sha256(&payload), server_hash);
                }
                let (status, body) = if i == 0 {
                    ("503 Slow Down", "<Error><Code>SlowDown</Code></Error>")
                } else if i == 1 {
                    (
                        "412 Precondition Failed",
                        "<Error><Code>PreconditionFailed</Code></Error>",
                    )
                } else if i == 2 {
                    ("200 OK", "")
                } else {
                    ("200 OK", "data")
                };
                let length = if i == 2 { 4 } else { body.len() };
                let response = format!(
                    "HTTP/1.1 {status}\r\nContent-Length: {length}\r\nContent-Type: application/xml\r\nx-amz-request-id: collector-fixture-{i}\r\nx-amz-meta-sha256: {server_hash}\r\nx-amz-version-id: fixture-version\r\nETag: \"fixture-etag\"\r\nConnection: close\r\n\r\n{body}"
                );
                stream.write_all(response.as_bytes()).await.unwrap();
                stream.shutdown().await.unwrap();
            }
        });
        let config = aws_sdk_s3::Config::builder()
            .behavior_version(BehaviorVersion::latest())
            .region(Region::new("us-west-1"))
            .credentials_provider(Credentials::new(
                "fixture",
                "fixture",
                None,
                None,
                "local-fixture",
            ))
            .endpoint_url(format!("http://{address}"))
            .force_path_style(true)
            .retry_config(RetryConfig::standard().with_max_attempts(3))
            .build();
        let p = dir();
        let file = p.join("chunk.gtrace");
        std::fs::write(&file, b"data").unwrap();
        let c = Capture::new();
        let chunk = chunk();
        let result = tokio::time::timeout(
            std::time::Duration::from_secs(15),
            put_chunk(
                &Client::from_conf(config),
                "fixture",
                "chunk",
                &file,
                &chunk,
                &c,
            ),
        )
        .await
        .unwrap()
        .unwrap();
        server.await.unwrap();
        assert_eq!(
            serde_json::from_str::<Value>(&result).unwrap()["reconciled_existing"],
            true
        );
        append(&p.join("collector-s3.jsonl"), &chunk, &c, true).unwrap();
        let status = journal_status(&p.join("collector-s3.jsonl"), Some(1)).unwrap();
        assert_eq!(status["put_attempts"], 2);
        assert_eq!(status["head_attempts"], 1);
        assert_eq!(status["get_attempts"], 1);
        assert_eq!(status["complete"], true);
        let record: Value =
            serde_json::from_str(&std::fs::read_to_string(p.join("collector-s3.jsonl")).unwrap())
                .unwrap();
        let events = record["events"].as_array().unwrap();
        assert_eq!(events.len(), 16);
        assert_eq!(
            events
                .iter()
                .filter(|e| e["phase"] == "response_headers")
                .map(|e| e["status"].as_u64().unwrap())
                .collect::<Vec<_>>(),
            vec![503, 412, 200, 200]
        );
        assert!(events
            .windows(2)
            .all(|w| w[0]["offset_ns"].as_u64() <= w[1]["offset_ns"].as_u64()));
        if let Some(dir) = std::env::var_os("CAPTURE_FIXTURE_EVIDENCE_DIR") {
            let target = Path::new(&dir).join(format!("collector-s3-sdk-{}", uuid::Uuid::new_v4()));
            std::fs::create_dir_all(&target).unwrap();
            std::fs::copy(
                p.join("collector-s3.jsonl"),
                target.join("collector-s3.jsonl"),
            )
            .unwrap();
            std::fs::write(target.join("scenario-checks.json"),serde_json::to_vec_pretty(&json!({"collector_sdk_retry":true,"collector_sdk_put_head_distinct":true,"collector_status_request_id_retained":true,"collector_file_backed_body":true,"collector_decoded_payload_exact":true,"collector_payload_sha256_verified":true})).unwrap()).unwrap();
            std::fs::write(
                target.join("fixture-passed.json"),
                b"{\"passed\":true,\"scope\":\"local HTTP fixture, not AWS\"}\n",
            )
            .unwrap();
            println!("RETAINED_FIXTURE {}", target.display());
        }
        std::fs::remove_dir_all(p).unwrap();
    }
}
