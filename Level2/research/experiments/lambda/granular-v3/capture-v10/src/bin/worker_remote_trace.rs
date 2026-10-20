//! Worker-side bounded producer bridge to the extension-owned trace ring.
//! The extension remains the authority for helper readiness, durability and
//! terminal completeness. This module never treats IPC transport success as a
//! durable trace acknowledgement.
use crate::worker_chunk_ipc::{
    self, TraceBegin, TraceControlReply, TraceControlRequest, TracePolicy, TraceSeal, TraceStatus,
    TRACE_FINALIZATION_CAP,
};
use anyhow::{bail, Context, Result};
use granular_trace::{RemoteClockOrigin, RemoteProducer, RemoteProducerConfig, TraceContext};
use serde_json::{json, Value};
use sha2::{Digest, Sha256};
use std::{
    fs::{File, OpenOptions},
    io::{self, Read, Write},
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
        let work_dir = PathBuf::from(format!("/tmp/harsh-granular-v3-{attempt_id}"));
        let trace_dir = work_dir.join("trace");
        let reply = worker_chunk_ipc::trace_control(&TraceControlRequest::Begin(TraceBegin {
            attempt_id: attempt_id.to_owned(),
            aws_request_id: aws_request_id.to_owned(),
            artifact_prefix: artifact_prefix.to_owned(),
            enabled,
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
                )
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
                )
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
                )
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
                    )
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
                        )
                    }
                };
                if manifest["schema_version"].as_u64() != Some(1)
                    || manifest["attempt_id"].as_str() != Some(&self.attempt_id)
                    || manifest["aws_request_id"].as_str() != Some(&self.aws_request_id)
                    || manifest["artifact_prefix"].as_str() != Some(&self.artifact_prefix)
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
                let upload_status =
                    validate_manifest_artifacts(&artifact_refs, &self.artifact_prefix, &index);
                let manifest_complete = manifest["trace_complete"].as_bool() == Some(true);
                let collector_complete = collector_s3_status["complete"].as_bool() == Some(true);
                let archive_complete = upload_status["complete"].as_bool() == Some(true)
                    && collector_complete
                    && manifest_complete;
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

fn validate_manifest_artifacts(artifacts: &Value, prefix: &str, index: &Value) -> Value {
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
    let required = vec![
        format!("{prefix}/trace/trace-index.json"),
        format!("{prefix}/trace/finalization.json"),
        format!("{prefix}/trace/chunks.jsonl"),
        format!("{prefix}/trace/uploads.jsonl"),
        format!("{prefix}/trace/collector-s3.jsonl"),
    ];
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
    if acknowledged.len() != chunks.len() || uploads.map_or(true, |rows| rows.len() != chunks.len())
    {
        valid = false;
    }
    for chunk in chunks {
        match chunk["filename"].as_str() {
            Some(filename) if !filename.is_empty() && !filename.contains('/') => {
                let key = format!("{prefix}/trace/{filename}");
                let matches = acknowledged.get(&key).is_some_and(|reference| {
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
                            row["ordinal"].as_u64().is_some()
                                && row["ordinal"] == chunk["ordinal"]
                                && row["outcome"] == "ACKNOWLEDGED_AND_DELETED"
                                && row["error"].is_null()
                        })
                        .count()
                });
                if !matches || matching_uploads != 1 {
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
        "expected_artifact_count":5,
        "indexed_chunk_count":chunks.len(),
        "acknowledged_chunk_count":acknowledged.len(),
        "missing_keys":missing,
    })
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
        let controls = json!([
            "trace-index.json",
            "finalization.json",
            "chunks.jsonl",
            "uploads.jsonl",
            "collector-s3.jsonl"
        ]);
        let artifacts = Value::Array(controls.as_array().unwrap().iter().map(|name| json!({
            "key":format!("{prefix}/trace/{}",name.as_str().unwrap()),"bytes":1,"sha256":"a".repeat(64),"artifact_reference":"durable-ack"
        })).collect());
        let ack = json!({"key":format!("{prefix}/trace/chunk-00000000.gtrace"),"bucket":"bucket","bytes":184,"sha256":"b".repeat(64)});
        let index = json!({"chunks":[{"filename":"chunk-00000000.gtrace","ordinal":0,"bytes":184,"sha256":"b".repeat(64)}],
            "sink_acknowledgements":[ack.to_string()],"sink_uploads":[{"ordinal":0,"outcome":"ACKNOWLEDGED_AND_DELETED","error":null}]});
        assert_eq!(
            validate_manifest_artifacts(&artifacts, prefix, &index)["complete"],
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
                validate_manifest_artifacts(&artifacts, prefix, &invalid)["complete"],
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
            validate_manifest_artifacts(&artifacts, prefix, &duplicate)["complete"],
            false
        );
        let mut missing = index.clone();
        missing["sink_uploads"] = json!([]);
        assert_eq!(
            validate_manifest_artifacts(&artifacts, prefix, &missing)["complete"],
            false
        );
    }
}
