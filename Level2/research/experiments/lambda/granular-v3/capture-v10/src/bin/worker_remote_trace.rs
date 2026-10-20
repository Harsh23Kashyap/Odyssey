//! Worker-side bounded producer bridge to the extension-owned trace ring.
//! The extension remains the authority for helper readiness, durability and
//! terminal completeness. This module never treats IPC transport success as a
//! durable trace acknowledgement.
use crate::worker_chunk_ipc::{
    self, TRACE_FINALIZATION_CAP, TraceBegin, TraceControlReply, TraceControlRequest, TraceFault,
    TracePolicy, TraceSeal, TraceStatus,
};
use anyhow::{Context, Result, bail};
use granular_trace::{RemoteClockOrigin, RemoteProducer, RemoteProducerConfig, TraceContext};
use serde_json::{Value, json};
use sha2::{Digest, Sha256};
use std::{
    fs::{File, OpenOptions},
    io::{self, BufRead, BufReader, Read, Write},
    os::unix::fs::{MetadataExt, OpenOptionsExt},
    path::{Path, PathBuf},
    time::{Duration, Instant, SystemTime, UNIX_EPOCH},
};
use telemetry_shared_ring::Ring;

const PRODUCER_ARENA_BYTES: usize = 4 * 1024 * 1024;
const CONTROL_RESERVE_BYTES: usize = 2 * 1024 * 1024;
const NODE_CAPACITY: usize = 4096;
const BOUNDARY_CAPACITY: usize = 1024;
const PRODUCER_WAIT_MS: u64 = 100;
const FINALIZATION_WAIT_MS: u64 = 60_000;
const INDEX_BYTES_CAP: u64 = 4 * 1024 * 1024;
const STATUS_WAIT: Duration = Duration::from_secs(110);

pub struct RemoteTrace {
    producer: Option<RemoteProducer>,
    context: Option<TraceContext>,
    attempt_id: String,
    aws_request_id: String,
    artifact_prefix: String,
    fault_case: Option<TraceFault>,
    worker_pid: u32,
    worker_start_ticks: u64,
    enabled: bool,
    trace_dir_handle: File,
}

pub struct RemoteTraceResult {
    pub index: Value,
    pub helper_manifest: Value,
    pub artifact_refs: Value,
    pub collector_s3_status: Value,
    pub upload_status: Value,
    pub trace_complete: bool,
    pub complete: bool,
    pub archive_complete: bool,
    pub status: String,
    pub durable_chunks: Option<u32>,
    pub durable_bytes: Option<u64>,
    pub failure: Option<String>,
    pub seal_ns: u64,
}

struct BoundedHashWriter {
    file: File,
    hash: Sha256,
    bytes: u64,
}

impl BoundedHashWriter {
    fn create(path: &Path) -> io::Result<Self> {
        let file = OpenOptions::new()
            .write(true)
            .create_new(true)
            .mode(0o600)
            .custom_flags(libc::O_NOFOLLOW | libc::O_CLOEXEC)
            .open(path)?;
        Ok(Self {
            file,
            hash: Sha256::new(),
            bytes: 0,
        })
    }

    fn finish(mut self) -> io::Result<(u32, String)> {
        self.file.flush()?;
        self.file.sync_all()?;
        let bytes = u32::try_from(self.bytes).map_err(|_| {
            io::Error::new(io::ErrorKind::InvalidData, "TRACE_FINALIZATION_TOO_LARGE")
        })?;
        Ok((bytes, format!("{:x}", self.hash.finalize())))
    }
}

impl Write for BoundedHashWriter {
    fn write(&mut self, bytes: &[u8]) -> io::Result<usize> {
        if self.bytes.saturating_add(bytes.len() as u64) > TRACE_FINALIZATION_CAP {
            return Err(io::Error::new(
                io::ErrorKind::InvalidData,
                "TRACE_FINALIZATION_TOO_LARGE",
            ));
        }
        let written = self.file.write(bytes)?;
        self.hash.update(&bytes[..written]);
        self.bytes = self.bytes.saturating_add(written as u64);
        Ok(written)
    }

    fn flush(&mut self) -> io::Result<()> {
        self.file.flush()
    }
}

impl RemoteTrace {
    pub fn begin(
        attempt_id: &str,
        aws_request_id: &str,
        artifact_prefix: &str,
        enabled: bool,
        worker_pid: u32,
        worker_start_ticks: u64,
    ) -> Result<Self> {
        Self::begin_with_fault(
            attempt_id,
            aws_request_id,
            artifact_prefix,
            enabled,
            worker_pid,
            worker_start_ticks,
            None,
        )
    }

    pub fn begin_with_fault(
        attempt_id: &str,
        aws_request_id: &str,
        artifact_prefix: &str,
        enabled: bool,
        worker_pid: u32,
        worker_start_ticks: u64,
        fault_case: Option<TraceFault>,
    ) -> Result<Self> {
        worker_chunk_ipc::validate_trace_fault_prefix(artifact_prefix, fault_case)?;
        let work_dir = PathBuf::from(format!("/tmp/harsh-granular-v3-{attempt_id}"));
        let trace_dir = work_dir.join("trace");
        let reply = worker_chunk_ipc::trace_control(&TraceControlRequest::Begin(TraceBegin {
            attempt_id: attempt_id.to_owned(),
            aws_request_id: aws_request_id.to_owned(),
            artifact_prefix: artifact_prefix.to_owned(),
            enabled,
            fault_case,
            worker_pid,
            worker_start_ticks,
            policy: TracePolicy::WORKER_V1,
        }))?;
        if reply.state != "ready" {
            bail!(
                "TRACE_HELPER_NOT_READY: helper returned state {}",
                reply.state
            )
        }
        validate_workspace(&work_dir, &trace_dir)?;
        let work_dir_handle = OpenOptions::new()
            .read(true)
            .custom_flags(libc::O_DIRECTORY | libc::O_NOFOLLOW | libc::O_CLOEXEC)
            .open(&work_dir)?;
        let trace_dir = PathBuf::from(format!(
            "/proc/self/fd/{}/trace",
            std::os::fd::AsRawFd::as_raw_fd(&work_dir_handle)
        ));
        let trace_dir_handle = OpenOptions::new()
            .read(true)
            .custom_flags(libc::O_DIRECTORY | libc::O_NOFOLLOW | libc::O_CLOEXEC)
            .open(&trace_dir)?;
        let anchored_dir = PathBuf::from(format!(
            "/proc/self/fd/{}",
            std::os::fd::AsRawFd::as_raw_fd(&trace_dir_handle)
        ));
        let ring_path = anchored_dir.join("ring.bin");
        let ring_meta =
            std::fs::symlink_metadata(&ring_path).context("TRACE_RING_NOT_CREATED_BY_HELPER")?;
        if !ring_meta.file_type().is_file() {
            bail!("TRACE_RING_NOT_REGULAR_FILE")
        }
        // The helper created the unique ring and acknowledged its consumer claim.
        // No truncation or replacement is allowed after that readiness ACK.
        let ring = unsafe { Ring::open(&ring_path) }.context("TRACE_RING_OPEN_FAILED")?;
        let initial = ring.snapshot();
        if initial.capacity != TracePolicy::WORKER_V1.ring_slots
            || initial.reserved != 0
            || initial.consumed != 0
            || initial.producer_closed
            || initial.overflow
            || initial.incomplete
        {
            bail!("TRACE_RING_INITIAL_STATE_INVALID")
        }
        let clock_origin = RemoteClockOrigin {
            monotonic: Instant::now(),
            unix_epoch_ns: SystemTime::now()
                .duration_since(UNIX_EPOCH)
                .unwrap_or_default()
                .as_nanos()
                .to_string(),
        };
        let producer = RemoteProducer::new(
            ring,
            clock_origin,
            PRODUCER_ARENA_BYTES,
            RemoteProducerConfig {
                invocation_id: attempt_id.to_owned(),
                enabled,
                control_reserve_bytes: CONTROL_RESERVE_BYTES,
                node_capacity: NODE_CAPACITY,
                boundary_capacity: BOUNDARY_CAPACITY,
                producer_wait_ms: PRODUCER_WAIT_MS,
                finalization_wait_ms: FINALIZATION_WAIT_MS,
                thread_cpu: true,
            },
        )
        .context("TRACE_REMOTE_PRODUCER_START_FAILED")?;
        let context = producer.context();
        Ok(Self {
            producer: Some(producer),
            context: Some(context),
            attempt_id: attempt_id.to_owned(),
            aws_request_id: aws_request_id.to_owned(),
            artifact_prefix: artifact_prefix.to_owned(),
            fault_case,
            worker_pid,
            worker_start_ticks,
            enabled,
            trace_dir_handle,
        })
    }

    pub fn context(&self) -> TraceContext {
        self.context
            .as_ref()
            .expect("remote trace context already released")
            .clone()
    }

    pub fn finish(mut self) -> RemoteTraceResult {
        let started = Instant::now();
        let producer = self
            .producer
            .take()
            .expect("remote producer already sealed");
        let finalization = match producer.seal() {
            Ok(finalization) => finalization,
            Err(error) => {
                return RemoteTraceResult::incomplete(
                    "seal_failed",
                    error.to_string(),
                    elapsed(started),
                );
            }
        };
        drop(self.context.take());
        let sidecar = self.anchored_trace_dir().join("finalization.json");
        let mut writer = match BoundedHashWriter::create(&sidecar) {
            Ok(writer) => writer,
            Err(error) => {
                return RemoteTraceResult::incomplete(
                    "seal_failed",
                    error.to_string(),
                    elapsed(started),
                );
            }
        };
        if let Err(error) = serde_json::to_writer(&mut writer, &finalization) {
            return RemoteTraceResult::incomplete(
                "seal_failed",
                error.to_string(),
                elapsed(started),
            );
        }
        let (bytes, sha256) = match writer.finish() {
            Ok(identity) => identity,
            Err(error) => {
                return RemoteTraceResult::incomplete(
                    "seal_failed",
                    error.to_string(),
                    elapsed(started),
                );
            }
        };
        if let Err(error) = self.trace_dir_handle.sync_all() {
            return RemoteTraceResult::incomplete(
                "seal_failed",
                error.to_string(),
                elapsed(started),
            );
        }
        let request = TraceControlRequest::Seal(TraceSeal {
            attempt_id: self.attempt_id.clone(),
            worker_pid: self.worker_pid,
            worker_start_ticks: self.worker_start_ticks,
            finalization_path: PathBuf::from("trace/finalization.json"),
            bytes,
            sha256,
        });
        if let Err(error) = worker_chunk_ipc::trace_control(&request) {
            return RemoteTraceResult::incomplete(
                "seal_failed",
                error.to_string(),
                elapsed(started),
            );
        }
        drop(finalization);
        self.wait_for_terminal(started)
    }

    fn wait_for_terminal(&self, started: Instant) -> RemoteTraceResult {
        let deadline = Instant::now() + STATUS_WAIT;
        let mut latest: Option<String> = None;
        while Instant::now() < deadline {
            let remaining = deadline.saturating_duration_since(Instant::now());
            let response = worker_chunk_ipc::trace_control_with_timeout(
                &TraceControlRequest::Status(TraceStatus {
                    attempt_id: self.attempt_id.clone(),
                    worker_pid: self.worker_pid,
                    worker_start_ticks: self.worker_start_ticks,
                }),
                remaining.min(Duration::from_secs(5)),
            );
            match response {
                Ok(reply) if reply.state == "complete" || reply.state == "incomplete" => {
                    return self.load_terminal_index(reply, elapsed(started));
                }
                Ok(reply) if reply.state == "draining" || reply.state == "ready" => {
                    latest = Some(format!("last helper state {}", reply.state))
                }
                Ok(reply) => {
                    return RemoteTraceResult::incomplete_with_reply(
                        "status_invalid",
                        format!("unexpected helper state {}", reply.state),
                        elapsed(started),
                        &reply,
                    );
                }
                Err(error) => latest = Some(format!("last status error: {error}")),
            }
            std::thread::sleep(Duration::from_millis(100));
        }
        let detail = latest
            .map(|value| format!("status timed out; {value}"))
            .unwrap_or_else(|| {
                "trace helper status unavailable or did not reach terminal state".into()
            });
        RemoteTraceResult::incomplete("status_timeout", detail, elapsed(started))
    }

    fn load_terminal_index(&self, reply: TraceControlReply, seal_ns: u64) -> RemoteTraceResult {
        let path = self.anchored_trace_dir().join("trace-index.json");
        let index = read_bounded_json_nofollow(&path, INDEX_BYTES_CAP);
        match index {
            Ok(index) => {
                if index["invocation_id"].as_str() != Some(&self.attempt_id)
                    || index["enabled"].as_bool() != Some(self.enabled)
                {
                    return RemoteTraceResult::incomplete_with_reply(
                        "index_identity_mismatch",
                        "trace index invocation or enabled identity mismatch".into(),
                        seal_ns,
                        &reply,
                    );
                }
                let helper_summary_complete = index["complete"].as_bool().unwrap_or(false);
                let manifest_path = self
                    .anchored_trace_dir()
                    .join("helper-trace-artifacts.json");
                let mut manifest = match read_bounded_json_nofollow(&manifest_path, INDEX_BYTES_CAP)
                {
                    Ok(value) => value,
                    Err(error) => {
                        return RemoteTraceResult::incomplete_with_reply(
                            "helper_manifest_unavailable",
                            error.to_string(),
                            seal_ns,
                            &reply,
                        );
                    }
                };
                if manifest["schema_version"].as_u64() != Some(1)
                    || manifest["attempt_id"].as_str() != Some(&self.attempt_id)
                    || manifest["aws_request_id"].as_str() != Some(&self.aws_request_id)
                    || manifest["artifact_prefix"].as_str() != Some(&self.artifact_prefix)
                    || manifest["fault_case"].as_str() != self.fault_case.map(TraceFault::as_str)
                {
                    return RemoteTraceResult::incomplete_with_reply(
                        "helper_manifest_identity_mismatch",
                        "helper artifact manifest identity mismatch".into(),
                        seal_ns,
                        &reply,
                    );
                }
                let collector_s3_status = manifest["collector_s3_status"].clone();
                let artifact_refs = manifest
                    .as_object_mut()
                    .and_then(|object| object.remove("artifacts"))
                    .unwrap_or(Value::Null);
                let manifest_complete = manifest["trace_complete"].as_bool() == Some(true);
                let upload_status = validate_manifest_artifacts(
                    &artifact_refs,
                    &self.artifact_prefix,
                    &index,
                    &self.anchored_trace_dir(),
                    manifest_complete,
                );
                let collector_complete = collector_s3_status["complete"].as_bool() == Some(true);
                let archive_complete = upload_status["complete"].as_bool() == Some(true)
                    && manifest["archive_complete"].as_bool() == Some(true);
                let trace_complete = reply.state == "complete"
                    && reply.complete
                    && helper_summary_complete
                    && manifest_complete;
                let complete = trace_complete && archive_complete;
                let failure = if complete {
                    None
                } else {
                    Some(
                        json!({
                            "trace_index":index["failure_reasons"],
                            "manifest_complete":manifest_complete,
                            "collector_s3_complete":collector_complete,
                            "upload_status":upload_status.clone(),
                        })
                        .to_string(),
                    )
                };
                RemoteTraceResult {
                    index,
                    helper_manifest: manifest,
                    artifact_refs,
                    collector_s3_status,
                    upload_status,
                    trace_complete,
                    complete,
                    archive_complete,
                    status: reply.state,
                    durable_chunks: Some(reply.durable_chunks),
                    durable_bytes: Some(reply.durable_bytes),
                    failure,
                    seal_ns,
                }
            }
            Err(error) => RemoteTraceResult::incomplete_with_reply(
                "index_unavailable",
                error.to_string(),
                seal_ns,
                &reply,
            ),
        }
    }

    fn anchored_trace_dir(&self) -> PathBuf {
        PathBuf::from(format!(
            "/proc/self/fd/{}",
            std::os::fd::AsRawFd::as_raw_fd(&self.trace_dir_handle)
        ))
    }
}

impl RemoteTraceResult {
    fn incomplete(status: &str, failure: String, seal_ns: u64) -> Self {
        Self {
            index: json!({"availability":"UNAVAILABLE","complete":false,"failure_reasons":[failure.clone()]}),
            helper_manifest: json!({"availability":"UNAVAILABLE","complete":false}),
            artifact_refs: json!({"availability":"UNAVAILABLE","complete":false}),
            collector_s3_status: json!({"availability":"UNAVAILABLE","complete":false}),
            upload_status: json!({"availability":"UNAVAILABLE","complete":false}),
            trace_complete: false,
            complete: false,
            archive_complete: false,
            status: status.to_owned(),
            durable_chunks: None,
            durable_bytes: None,
            failure: Some(failure),
            seal_ns,
        }
    }

    fn incomplete_with_reply(
        status: &str,
        failure: String,
        seal_ns: u64,
        reply: &TraceControlReply,
    ) -> Self {
        Self {
            index: json!({"availability":"UNAVAILABLE","complete":false,"failure_reasons":[failure.clone()]}),
            helper_manifest: json!({"availability":"UNAVAILABLE","complete":false}),
            artifact_refs: json!({"availability":"UNAVAILABLE","complete":false}),
            collector_s3_status: json!({"availability":"UNAVAILABLE","complete":false}),
            upload_status: json!({"availability":"UNAVAILABLE","complete":false}),
            trace_complete: false,
            complete: false,
            archive_complete: false,
            status: status.to_owned(),
            durable_chunks: Some(reply.durable_chunks),
            durable_bytes: Some(reply.durable_bytes),
            failure: Some(failure),
            seal_ns,
        }
    }
}

fn validate_manifest_artifacts(
    artifacts: &Value,
    prefix: &str,
    index: &Value,
    trace_dir: &Path,
    trace_complete: bool,
) -> Value {
    let Some(entries) = artifacts.as_array() else {
        return json!({"availability":"MEASURED","complete":false,"reason":"ARTIFACT_LIST_MISSING"});
    };
    let Some(chunks) = index["chunks"].as_array() else {
        return json!({"availability":"MEASURED","complete":false,"reason":"INDEX_CHUNK_LIST_MISSING"});
    };
    let mut keys = std::collections::BTreeSet::new();
    let mut valid = true;
    for entry in entries {
        let key = entry["key"].as_str();
        let sha = entry["sha256"].as_str();
        let bytes = entry["bytes"].as_u64();
        let reference = entry["artifact_reference"].as_str();
        let identity_ok = key.is_some_and(|value| value.starts_with(&format!("{prefix}/")))
            && sha.is_some_and(|value| {
                value.len() == 64
                    && value
                        .bytes()
                        .all(|byte| byte.is_ascii_hexdigit() && !byte.is_ascii_uppercase())
            })
            && bytes.is_some()
            && reference.is_some_and(|value| !value.is_empty() && value.len() <= 4096);
        if !identity_ok || !keys.insert(key.unwrap_or_default().to_owned()) {
            valid = false;
        }
    }
    let mut required = vec![
        format!("{prefix}/trace/trace-index.json"),
        format!("{prefix}/trace/chunks.jsonl"),
        format!("{prefix}/trace/uploads.jsonl"),
        format!("{prefix}/trace/collector-s3.jsonl"),
        format!("{prefix}/trace/retained-chunks.jsonl"),
    ];
    if trace_complete {
        required.push(format!("{prefix}/trace/finalization.json"));
    }
    // Chunk acknowledgements live in the hashed index; the flat manifest
    // contains control artifacts only so its size does not grow with chunks.
    let acknowledgements = index["sink_acknowledgements"].as_array();
    let uploads = index["sink_uploads"].as_array();
    let mut acknowledged = std::collections::BTreeMap::new();
    if let Some(entries) = acknowledgements {
        for entry in entries {
            let parsed = entry
                .as_str()
                .and_then(|value| serde_json::from_str::<Value>(value).ok());
            match parsed {
                Some(reference) => {
                    let key = reference["key"].as_str().unwrap_or_default().to_owned();
                    if key.is_empty() || acknowledged.insert(key, reference).is_some() {
                        valid = false;
                    }
                }
                None => valid = false,
            }
        }
    } else {
        valid = false;
    }
    if uploads.map_or(true, |rows| rows.len() != chunks.len()) {
        valid = false;
    }
    let retained_ref = entries.iter().find(|entry| {
        entry["key"].as_str() == Some(format!("{prefix}/trace/retained-chunks.jsonl").as_str())
    });
    let retained = retained_ref
        .map(|reference| validate_retained_journal(trace_dir, reference, prefix, index));
    if retained
        .as_ref()
        .is_none_or(|result| result["complete"].as_bool() != Some(true))
    {
        valid = false;
    }
    let mut upload_counts = std::collections::BTreeMap::<u64, usize>::new();
    if let Some(rows) = uploads {
        for row in rows {
            if let Some(ordinal) = row["ordinal"].as_u64() {
                *upload_counts.entry(ordinal).or_default() += 1;
            } else {
                valid = false;
            }
        }
    }
    for chunk in chunks {
        match chunk["filename"].as_str() {
            Some(filename) if !filename.is_empty() && !filename.contains('/') => {
                let key = format!("{prefix}/trace/{filename}");
                let normal_matches = acknowledged.get(&key).is_some_and(|reference| {
                    reference["sha256"].as_str().is_some()
                        && reference["sha256"] == chunk["sha256"]
                        && reference["bytes"].as_u64().is_some()
                        && reference["bytes"] == chunk["bytes"]
                        && reference["bucket"]
                            .as_str()
                            .is_some_and(|value| !value.is_empty())
                });
                let matching_uploads = uploads.map_or(0, |rows| {
                    rows.iter()
                        .filter(|row| {
                            row["ordinal"] == chunk["ordinal"]
                                && row["outcome"] == "ACKNOWLEDGED_AND_DELETED"
                                && row["error"].is_null()
                        })
                        .count()
                });
                let retained_match = retained.as_ref().is_some_and(|status| {
                    status["accounted_ordinals"]
                        .as_array()
                        .is_some_and(|ordinals| {
                            ordinals.iter().any(|value| value == &chunk["ordinal"])
                        })
                });
                if upload_counts.get(&chunk["ordinal"].as_u64().unwrap_or(u64::MAX)) != Some(&1)
                    || ((!normal_matches || matching_uploads != 1) && !retained_match)
                {
                    valid = false;
                }
            }
            _ => valid = false,
        }
    }
    let missing: Vec<String> = required
        .into_iter()
        .filter(|key| !keys.contains(key))
        .collect();
    json!({
        "availability":"MEASURED",
        "complete":valid && missing.is_empty(),
        "artifact_count":entries.len(),
        "expected_artifact_count":if trace_complete {6} else {5},
        "indexed_chunk_count":chunks.len(),
        "acknowledged_chunk_count":acknowledged.len(),
        "retained_chunk_status":retained.unwrap_or(Value::Null),
        "missing_keys":missing,
    })
}

fn validate_retained_journal(
    trace_dir: &Path,
    artifact: &Value,
    prefix: &str,
    index: &Value,
) -> Value {
    const JOURNAL_CAP: u64 = 16 * 1024 * 1024;
    const LINE_CAP: usize = 16 * 1024;
    let path = trace_dir.join("retained-chunks.jsonl");
    let result = (|| -> Result<Vec<u64>> {
        let before = std::fs::symlink_metadata(&path)?;
        if !before.file_type().is_file()
            || before.len() > JOURNAL_CAP
            || artifact["bytes"].as_u64() != Some(before.len())
        {
            bail!("RETAINED_JOURNAL_SIZE_OR_TYPE_INVALID")
        }
        let file = OpenOptions::new()
            .read(true)
            .custom_flags(libc::O_NOFOLLOW | libc::O_CLOEXEC)
            .open(&path)?;
        let opened = file.metadata()?;
        if !opened.file_type().is_file()
            || opened.dev() != before.dev()
            || opened.ino() != before.ino()
            || opened.len() != before.len()
        {
            bail!("RETAINED_JOURNAL_CHANGED_DURING_OPEN")
        }
        let mut reader = BufReader::new(file);
        let mut hasher = Sha256::new();
        let mut total = 0u64;
        let mut expected = std::collections::BTreeMap::<u64, &Value>::new();
        for chunk in index["chunks"]
            .as_array()
            .context("INDEX_CHUNK_LIST_MISSING")?
        {
            let ordinal = chunk["ordinal"]
                .as_u64()
                .context("INDEX_CHUNK_ORDINAL_INVALID")?;
            if expected.insert(ordinal, chunk).is_some() {
                bail!("INDEX_CHUNK_ORDINAL_DUPLICATE")
            }
        }
        let mut seen = std::collections::BTreeSet::new();
        let mut accounted = Vec::with_capacity(expected.len());
        let mut line = Vec::with_capacity(LINE_CAP);
        loop {
            line.clear();
            let mut had_bytes = false;
            loop {
                let buffer = reader.fill_buf()?;
                if buffer.is_empty() {
                    break;
                }
                let newline = buffer.iter().position(|byte| *byte == b'\n');
                let take = newline.map_or(buffer.len(), |position| position + 1);
                if line.len().saturating_add(take) > LINE_CAP {
                    bail!("RETAINED_JOURNAL_LINE_TOO_LARGE")
                }
                line.extend_from_slice(&buffer[..take]);
                hasher.update(&buffer[..take]);
                total = total.saturating_add(take as u64);
                if total > JOURNAL_CAP {
                    bail!("RETAINED_JOURNAL_TOO_LARGE")
                }
                had_bytes = true;
                reader.consume(take);
                if newline.is_some() {
                    break;
                }
            }
            if !had_bytes {
                break;
            }
            if line.last() != Some(&b'\n') {
                bail!("RETAINED_JOURNAL_FINAL_LINE_UNTERMINATED")
            }
            line.pop();
            let row: Value =
                serde_json::from_slice(&line).context("RETAINED_JOURNAL_ROW_INVALID")?;
            let ordinal = row["ordinal"]
                .as_u64()
                .context("RETAINED_ROW_ORDINAL_INVALID")?;
            let Some(chunk) = expected.get(&ordinal) else {
                bail!("RETAINED_ROW_ORDINAL_UNKNOWN")
            };
            if !seen.insert(ordinal)
                || row["original_filename"] != chunk["filename"]
                || row["expected_bytes"] != chunk["bytes"]
                || row["expected_sha256"] != chunk["sha256"]
                || row["matches_index"].as_bool() != Some(true)
            {
                bail!("RETAINED_ROW_INDEX_MISMATCH")
            }
            match row["outcome"].as_str() {
                Some("RETAINED_UPLOAD") => {
                    let expected_key_prefix =
                        format!("{prefix}/trace/retained-chunks/{ordinal:08}-");
                    let key = row["key"].as_str().context("RETAINED_ROW_KEY_MISSING")?;
                    let sha = row["sha256"].as_str().context("RETAINED_ROW_SHA_MISSING")?;
                    let bytes = row["bytes"]
                        .as_u64()
                        .context("RETAINED_ROW_BYTES_MISSING")?;
                    let bucket = row["bucket"]
                        .as_str()
                        .filter(|value| !value.is_empty())
                        .context("RETAINED_ROW_BUCKET_MISSING")?;
                    let reference = row["artifact_reference"]
                        .as_str()
                        .context("RETAINED_ROW_REFERENCE_MISSING")?;
                    if !key.starts_with(&expected_key_prefix)
                        || !key.ends_with(&format!("-{sha}.gtrace"))
                        || bytes == 0
                        || bytes > crate::worker_chunk_ipc::CHUNK_CAP
                        || !valid_sha256(sha)
                    {
                        bail!("RETAINED_UPLOAD_IDENTITY_INVALID")
                    }
                    let parsed: Value = serde_json::from_str(reference)
                        .context("RETAINED_UPLOAD_REFERENCE_INVALID")?;
                    if parsed["key"].as_str() != Some(key)
                        || parsed["bucket"].as_str() != Some(bucket)
                        || parsed["bytes"].as_u64() != Some(bytes)
                        || parsed["sha256"].as_str() != Some(sha)
                    {
                        bail!("RETAINED_UPLOAD_REFERENCE_MISMATCH")
                    }
                    accounted.push(ordinal);
                }
                Some("ORIGINAL_ACKNOWLEDGED") => {
                    let key = row["key"].as_str().context("ORIGINAL_ACK_KEY_MISSING")?;
                    let bucket = row["bucket"]
                        .as_str()
                        .filter(|value| !value.is_empty())
                        .context("ORIGINAL_ACK_BUCKET_MISSING")?;
                    let bytes = row["bytes"]
                        .as_u64()
                        .context("ORIGINAL_ACK_BYTES_MISSING")?;
                    let sha = row["sha256"].as_str().context("ORIGINAL_ACK_SHA_MISSING")?;
                    let reference = row["artifact_reference"]
                        .as_str()
                        .context("ORIGINAL_ACK_REFERENCE_MISSING")?;
                    let acked = index["sink_acknowledgements"]
                        .as_array()
                        .is_some_and(|rows| {
                            rows.iter()
                                .filter_map(Value::as_str)
                                .filter_map(|encoded| serde_json::from_str::<Value>(encoded).ok())
                                .any(|ack| {
                                    ack["key"].as_str() == Some(key)
                                        && ack["bucket"].as_str() == Some(bucket)
                                        && ack["bytes"].as_u64() == Some(bytes)
                                        && ack["sha256"].as_str() == Some(sha)
                                        && serde_json::to_string(&ack).ok().as_deref()
                                            == Some(reference)
                                })
                        });
                    let deleted = index["sink_uploads"].as_array().is_some_and(|rows| {
                        rows.iter()
                            .filter(|upload| upload["ordinal"] == ordinal)
                            .count()
                            == 1
                            && rows.iter().any(|upload| {
                                upload["ordinal"] == ordinal
                                    && upload["outcome"] == "ACKNOWLEDGED_AND_DELETED"
                                    && upload["error"].is_null()
                            })
                    });
                    if key
                        != format!(
                            "{prefix}/trace/{}",
                            row["original_filename"].as_str().unwrap_or_default()
                        )
                        || bytes != row["expected_bytes"].as_u64().unwrap_or(u64::MAX)
                        || sha != row["expected_sha256"].as_str().unwrap_or_default()
                        || !acked
                        || !deleted
                    {
                        bail!("ORIGINAL_ACKNOWLEDGEMENT_NOT_VERIFIED")
                    }
                    accounted.push(ordinal);
                }
                _ => bail!("RETAINED_ROW_NOT_DURABLE"),
            }
        }
        if seen.len() != expected.len() {
            bail!("RETAINED_JOURNAL_COVERAGE_MISMATCH")
        }
        let hash = format!("{:x}", hasher.finalize());
        if total != before.len()
            || artifact["sha256"].as_str() != Some(hash.as_str())
            || artifact["key"].as_str()
                != Some(format!("{prefix}/trace/retained-chunks.jsonl").as_str())
        {
            bail!("RETAINED_JOURNAL_HASH_MISMATCH")
        }
        Ok(accounted)
    })();
    match result {
        Ok(ordinals) => {
            json!({"availability":"MEASURED","complete":true,"accounted_ordinals":ordinals})
        }
        Err(error) => {
            json!({"availability":"MEASURED","complete":false,"reason":error.to_string()})
        }
    }
}

fn valid_sha256(value: &str) -> bool {
    value.len() == 64
        && value
            .bytes()
            .all(|byte| byte.is_ascii_hexdigit() && !byte.is_ascii_uppercase())
}

fn validate_workspace(work_dir: &Path, trace_dir: &Path) -> Result<()> {
    let work_meta =
        std::fs::symlink_metadata(work_dir).context("TRACE_HELPER_WORKSPACE_MISSING")?;
    let trace_meta =
        std::fs::symlink_metadata(trace_dir).context("TRACE_HELPER_TRACE_DIRECTORY_MISSING")?;
    if !work_meta.file_type().is_dir() || !trace_meta.file_type().is_dir() {
        bail!("TRACE_HELPER_WORKSPACE_NOT_DIRECTORY")
    }
    Ok(())
}

fn read_bounded_json_nofollow(path: &Path, cap: u64) -> Result<Value> {
    let before = std::fs::symlink_metadata(path).context("TRACE_INDEX_MISSING")?;
    if !before.file_type().is_file() || before.len() == 0 || before.len() > cap {
        bail!("TRACE_INDEX_INVALID_SIZE_OR_TYPE")
    }
    let mut file = OpenOptions::new()
        .read(true)
        .custom_flags(libc::O_NOFOLLOW | libc::O_CLOEXEC)
        .open(path)?;
    let opened = file.metadata()?;
    if !opened.file_type().is_file()
        || opened.dev() != before.dev()
        || opened.ino() != before.ino()
        || opened.len() != before.len()
    {
        bail!("TRACE_INDEX_CHANGED_DURING_OPEN")
    }
    let mut bytes = Vec::with_capacity(before.len() as usize);
    file.take(cap + 1).read_to_end(&mut bytes)?;
    if bytes.len() as u64 != before.len() || bytes.len() as u64 > cap {
        bail!("TRACE_INDEX_CHANGED_OR_OVERSIZED")
    }
    Ok(serde_json::from_slice(&bytes).context("TRACE_INDEX_JSON_INVALID")?)
}

fn elapsed(started: Instant) -> u64 {
    started.elapsed().as_nanos().min(u64::MAX as u128) as u64
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn manifest_uses_indexed_chunk_acknowledgements_without_duplicating_chunks() {
        let prefix = "campaigns/campaign-1/attempt-1";
        let dir = std::env::temp_dir().join(format!("retained-index-test-{}", std::process::id()));
        let _ = std::fs::remove_dir_all(&dir);
        std::fs::create_dir(&dir).unwrap();
        let filename = "chunk-00000000.gtrace";
        let chunk_sha = "b".repeat(64);
        let ack = json!({"key":format!("{prefix}/trace/{filename}"),"bucket":"bucket","bytes":184,"sha256":chunk_sha});
        let index = json!({"chunks":[{"filename":filename,"ordinal":0,"bytes":184,"sha256":chunk_sha}],
            "sink_acknowledgements":[serde_json::to_string(&ack).unwrap()],"sink_uploads":[{"ordinal":0,"outcome":"ACKNOWLEDGED_AND_DELETED","error":null}]});
        let row = json!({"ordinal":0,"original_filename":filename,"expected_bytes":184,"expected_sha256":chunk_sha,
            "outcome":"ORIGINAL_ACKNOWLEDGED","key":ack["key"],"bucket":"bucket","bytes":184,"sha256":chunk_sha,
            "artifact_reference":serde_json::to_string(&ack).unwrap(),"matches_index":true});
        let retained_bytes = format!("{}\n", row).into_bytes();
        std::fs::write(dir.join("retained-chunks.jsonl"), &retained_bytes).unwrap();
        let retained_sha = format!("{:x}", Sha256::digest(&retained_bytes));
        let mut refs: Vec<Value> = ["trace-index.json","chunks.jsonl","uploads.jsonl","collector-s3.jsonl","finalization.json"]
            .iter().map(|name| json!({"key":format!("{prefix}/trace/{name}"),"bytes":1,"sha256":"a".repeat(64),"artifact_reference":"durable-ack"})).collect();
        refs.push(json!({"key":format!("{prefix}/trace/retained-chunks.jsonl"),"bytes":retained_bytes.len(),"sha256":retained_sha,"artifact_reference":"durable-ack"}));
        let artifacts = Value::Array(refs);
        assert_eq!(
            validate_manifest_artifacts(&artifacts, prefix, &index, &dir, true)["complete"],
            true
        );
        for field in ["bytes", "sha256", "key"] {
            let mut invalid = index.clone();
            let mut wrong = ack.clone();
            wrong[field] = if field == "bytes" {
                json!(0)
            } else {
                json!("wrong")
            };
            invalid["sink_acknowledgements"][0] = json!(wrong.to_string());
            assert_eq!(
                validate_manifest_artifacts(&artifacts, prefix, &invalid, &dir, true)["complete"],
                false,
                "{field}"
            );
        }
        let mut duplicate = index.clone();
        duplicate["sink_acknowledgements"]
            .as_array_mut()
            .unwrap()
            .push(json!(ack.to_string()));
        assert_eq!(
            validate_manifest_artifacts(&artifacts, prefix, &duplicate, &dir, true)["complete"],
            false
        );
        let mut missing = index.clone();
        missing["sink_uploads"] = json!([]);
        assert_eq!(
            validate_manifest_artifacts(&artifacts, prefix, &missing, &dir, true)["complete"],
            false
        );
        let _ = std::fs::remove_dir_all(&dir);
    }

    #[test]
    fn failed_sink_can_have_complete_raw_archive_without_trace_completion() {
        let prefix = "campaigns/campaign-1/attempt-2";
        let dir =
            std::env::temp_dir().join(format!("retained-fallback-test-{}", std::process::id()));
        let _ = std::fs::remove_dir_all(&dir);
        std::fs::create_dir(&dir).unwrap();
        let filename = "chunk-00000000.gtrace";
        let chunk_sha = "b".repeat(64);
        let key = format!("{prefix}/trace/retained-chunks/00000000-{chunk_sha}.gtrace");
        let reference = json!({"key":key,"bucket":"bucket","bytes":184,"sha256":chunk_sha});
        let row = json!({"ordinal":0,"original_filename":filename,"expected_bytes":184,"expected_sha256":chunk_sha,
            "outcome":"RETAINED_UPLOAD","key":key,"bucket":"bucket","bytes":184,"sha256":chunk_sha,
            "artifact_reference":serde_json::to_string(&reference).unwrap(),"matches_index":true});
        let retained_bytes = format!("{}\n", row).into_bytes();
        std::fs::write(dir.join("retained-chunks.jsonl"), &retained_bytes).unwrap();
        let retained_sha = format!("{:x}", Sha256::digest(&retained_bytes));
        let artifacts = json!([
            {"key":format!("{prefix}/trace/trace-index.json"),"bytes":1,"sha256":"a".repeat(64),"artifact_reference":"durable"},
            {"key":format!("{prefix}/trace/chunks.jsonl"),"bytes":1,"sha256":"a".repeat(64),"artifact_reference":"durable"},
            {"key":format!("{prefix}/trace/uploads.jsonl"),"bytes":1,"sha256":"a".repeat(64),"artifact_reference":"durable"},
            {"key":format!("{prefix}/trace/collector-s3.jsonl"),"bytes":1,"sha256":"a".repeat(64),"artifact_reference":"durable"},
            {"key":format!("{prefix}/trace/retained-chunks.jsonl"),"bytes":retained_bytes.len(),"sha256":retained_sha,"artifact_reference":"durable"}
        ]);
        let index = json!({"chunks":[{"filename":filename,"ordinal":0,"bytes":184,"sha256":chunk_sha}],
            "sink_acknowledgements":[],"sink_uploads":[{"ordinal":0,"outcome":"SINK_FAILED","error":"injected"}]});
        let status = validate_manifest_artifacts(&artifacts, prefix, &index, &dir, false);
        assert_eq!(status["complete"], true);
        assert_eq!(status["retained_chunk_status"]["complete"], true);
        let _ = std::fs::remove_dir_all(&dir);
    }
}
