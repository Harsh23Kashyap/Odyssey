//! Bounded metadata-only worker-to-extension trace upload IPC.
//!
//! The chunk bytes stay in the shared /tmp attempt workspace. The request is
//! length-prefixed JSON, capped at 16 KiB, and the connection is synchronous:
//! the caller receives success only after the extension's S3 upload and durable
//! journal append have both completed.
use granular_trace::ChunkRecord;
use serde::{Deserialize, Serialize};
use std::{
    io::{self, Read, Write},
    os::unix::{
        fs::{FileTypeExt, PermissionsExt},
        net::{UnixListener, UnixStream},
    },
    path::PathBuf,
    sync::{
        atomic::{AtomicBool, Ordering},
        mpsc::{self, SyncSender},
        Arc,
    },
    thread,
    time::Duration,
};

pub const SOCKET_PATH: &str = "/tmp/granular-worker-chunk-upload.sock";
pub const FRAME_CAP: usize = 16 * 1024;
pub const CHUNK_CAP: u64 = 8 * 1024 * 1024;
pub const RPC_TIMEOUT_SECS: u64 = 120;
/// Trace finalization sidecars are local metadata, never arbitrary chunk data.
pub const TRACE_FINALIZATION_CAP: u64 = 16 * 1024 * 1024;
pub const TRACE_PROTOCOL_VERSION: u16 = 1;

#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct WorkerChunkUpload {
    pub attempt_id: String,
    pub path: PathBuf,
    pub key: String,
    pub chunk: ChunkRecord,
}

/// Metadata-only request for immutable non-chunk telemetry artifacts. The
/// worker keeps the bytes in its attempt workspace; the extension validates
/// and streams them to S3 before acknowledging the request.
#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct WorkerArtifactUpload {
    pub attempt_id: String,
    pub path: PathBuf,
    pub key: String,
    pub bytes: u64,
    pub sha256: String,
}

#[derive(Clone, Debug, Serialize, Deserialize)]
#[serde(tag = "kind", content = "request", rename_all = "snake_case")]
pub enum WorkerUploadRequest {
    Chunk(WorkerChunkUpload),
    Artifact(WorkerArtifactUpload),
}

/// Proposed protocol policy only; it is not admitted/frozen as a memory cap.
/// The ring owner reports actual mapping bytes after page rounding.
/// Fixed policy identity prevents callers selecting unbounded dimensions.
#[derive(Clone, Debug, Serialize, Deserialize, PartialEq, Eq)]
pub struct TracePolicy {
    pub protocol_version: u16,
    pub ring_slots: u32,
    pub payload_bytes: u16,
}

impl TracePolicy {
    pub const WORKER_V1: Self = Self {
        protocol_version: TRACE_PROTOCOL_VERSION,
        ring_slots: 4096,
        payload_bytes: 176,
    };
}

#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct TraceBegin {
    pub attempt_id: String,
    pub worker_pid: u32,
    pub worker_start_ticks: u64,
    pub policy: TracePolicy,
}

#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct TraceSeal {
    pub attempt_id: String,
    pub worker_pid: u32,
    pub worker_start_ticks: u64,
    /// Relative path under the attempt workspace, e.g. `trace/finalization.json`.
    pub finalization_path: PathBuf,
    pub bytes: u32,
    pub sha256: String,
}

#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct TraceStatus {
    pub attempt_id: String,
    pub worker_pid: u32,
    pub worker_start_ticks: u64,
}

#[derive(Clone, Debug, Serialize, Deserialize)]
#[serde(tag = "kind", content = "request", rename_all = "snake_case")]
pub enum TraceControlRequest {
    Begin(TraceBegin),
    Seal(TraceSeal),
    Status(TraceStatus),
}

/// A transport-level response only. `durable` and `complete` are reported by
/// the trace-control owner and are never inferred by this IPC server.
#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct TraceControlReply {
    pub ok: bool,
    pub state: String,
    pub durable_chunks: u32,
    pub durable_bytes: u64,
    pub complete: bool,
    pub error_code: Option<String>,
    pub message: Option<String>,
}

fn validate_trace_reply(reply: &TraceControlReply) -> io::Result<()> {
    if reply.state.len() > 64
        || reply
            .error_code
            .as_ref()
            .is_some_and(|value| value.len() > 64)
        || reply
            .message
            .as_ref()
            .is_some_and(|value| value.len() > 512)
    {
        return Err(io::Error::new(
            io::ErrorKind::InvalidData,
            "IPC_TRACE_REPLY_FIELD_TOO_LONG",
        ));
    }
    Ok(())
}

#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct WorkerChunkReply {
    pub ok: bool,
    pub reference: Option<String>,
    pub error_code: Option<String>,
    pub message: Option<String>,
}

pub struct ExtensionUploadCommand {
    pub request: WorkerUploadRequest,
    pub reply: SyncSender<io::Result<String>>,
}

pub struct TraceControlCommand {
    pub request: TraceControlRequest,
    pub reply: SyncSender<io::Result<TraceControlReply>>,
}

fn write_frame(stream: &mut UnixStream, bytes: &[u8]) -> io::Result<()> {
    if bytes.len() > FRAME_CAP {
        return Err(io::Error::new(
            io::ErrorKind::InvalidInput,
            "IPC_FRAME_TOO_LARGE",
        ));
    }
    stream.write_all(&(bytes.len() as u32).to_be_bytes())?;
    stream.write_all(bytes)
}

fn read_frame(stream: &mut UnixStream) -> io::Result<Vec<u8>> {
    let mut length = [0u8; 4];
    stream.read_exact(&mut length)?;
    let length = u32::from_be_bytes(length) as usize;
    if length == 0 || length > FRAME_CAP {
        return Err(io::Error::new(
            io::ErrorKind::InvalidData,
            "IPC_FRAME_LENGTH_INVALID",
        ));
    }
    let mut bytes = vec![0u8; length];
    stream.read_exact(&mut bytes)?;
    Ok(bytes)
}

fn read_exact_until_stopped(
    stream: &mut UnixStream,
    mut target: &mut [u8],
    stop: &AtomicBool,
    deadline: std::time::Instant,
) -> io::Result<()> {
    while !target.is_empty() {
        if stop.load(Ordering::Acquire) {
            return Err(io::Error::new(
                io::ErrorKind::Interrupted,
                "IPC_EXTENSION_STOPPING",
            ));
        }
        let remaining = deadline.saturating_duration_since(std::time::Instant::now());
        if remaining.is_zero() {
            return Err(io::Error::new(io::ErrorKind::TimedOut, "IPC_FRAME_TIMEOUT"));
        }
        // A per-read socket timeout alone lets a partial sender hold this
        // serial server indefinitely. Header and body share one deadline.
        stream.set_read_timeout(Some(remaining.min(Duration::from_millis(100))))?;
        match stream.read(target) {
            Ok(0) => {
                return Err(io::Error::new(
                    io::ErrorKind::UnexpectedEof,
                    "IPC_FRAME_EOF",
                ))
            }
            Ok(read) => target = &mut target[read..],
            Err(error)
                if matches!(
                    error.kind(),
                    io::ErrorKind::TimedOut | io::ErrorKind::WouldBlock
                ) =>
            {
                continue
            }
            Err(error) => return Err(error),
        }
    }
    Ok(())
}

fn read_frame_until_stopped(stream: &mut UnixStream, stop: &AtomicBool) -> io::Result<Vec<u8>> {
    read_frame_until_deadline(
        stream,
        stop,
        std::time::Instant::now() + Duration::from_secs(RPC_TIMEOUT_SECS),
    )
}

fn read_frame_until_deadline(
    stream: &mut UnixStream,
    stop: &AtomicBool,
    deadline: std::time::Instant,
) -> io::Result<Vec<u8>> {
    let mut length = [0u8; 4];
    read_exact_until_stopped(stream, &mut length, stop, deadline)?;
    let length = u32::from_be_bytes(length) as usize;
    if length == 0 || length > FRAME_CAP {
        return Err(io::Error::new(
            io::ErrorKind::InvalidData,
            "IPC_FRAME_LENGTH_INVALID",
        ));
    }
    let mut bytes = vec![0; length];
    read_exact_until_stopped(stream, &mut bytes, stop, deadline)?;
    Ok(bytes)
}

/// Worker-side synchronous call. A successful return is the extension's
/// remote S3 reference after extension journal fsync, not a local-spool ACK.
pub fn upload(request: &WorkerChunkUpload) -> io::Result<String> {
    upload_request(&WorkerUploadRequest::Chunk(request.clone()))
}

pub fn upload_artifact(request: &WorkerArtifactUpload) -> io::Result<String> {
    upload_request(&WorkerUploadRequest::Artifact(request.clone()))
}

fn upload_request(request: &WorkerUploadRequest) -> io::Result<String> {
    let mut stream = UnixStream::connect(SOCKET_PATH).map_err(|error| {
        io::Error::new(
            io::ErrorKind::NotConnected,
            format!("IPC_EXTENSION_UNAVAILABLE: {error}"),
        )
    })?;
    stream.set_read_timeout(Some(Duration::from_secs(RPC_TIMEOUT_SECS)))?;
    stream.set_write_timeout(Some(Duration::from_secs(RPC_TIMEOUT_SECS)))?;
    let frame = serde_json::to_vec(request).map_err(io::Error::other)?;
    write_frame(&mut stream, &frame)?;
    let bytes = read_frame(&mut stream)?;
    let reply: WorkerChunkReply = serde_json::from_slice(&bytes).map_err(io::Error::other)?;
    if reply.ok {
        return reply
            .reference
            .ok_or_else(|| io::Error::other("IPC_ACK_MISSING_REFERENCE"));
    }
    Err(io::Error::other(format!(
        "{}: {}",
        reply
            .error_code
            .as_deref()
            .unwrap_or("IPC_EXTENSION_FAILURE"),
        reply.message.as_deref().unwrap_or("no detail")
    )))
}

pub fn trace_control(request: &TraceControlRequest) -> io::Result<TraceControlReply> {
    let mut stream = UnixStream::connect(SOCKET_PATH).map_err(|error| {
        io::Error::new(
            io::ErrorKind::NotConnected,
            format!("IPC_EXTENSION_UNAVAILABLE: {error}"),
        )
    })?;
    stream.set_read_timeout(Some(Duration::from_secs(RPC_TIMEOUT_SECS)))?;
    stream.set_write_timeout(Some(Duration::from_secs(RPC_TIMEOUT_SECS)))?;
    let frame = serde_json::to_vec(request).map_err(io::Error::other)?;
    write_frame(&mut stream, &frame)?;
    let bytes = read_frame(&mut stream)?;
    let reply: TraceControlReply = match serde_json::from_slice(&bytes) {
        Ok(reply) => reply,
        Err(_) => {
            let upload_error: WorkerChunkReply =
                serde_json::from_slice(&bytes).map_err(io::Error::other)?;
            return Err(io::Error::other(format!(
                "{}: {}",
                upload_error
                    .error_code
                    .as_deref()
                    .unwrap_or("IPC_TRACE_CONTROL_FAILURE"),
                upload_error.message.as_deref().unwrap_or("no detail")
            )));
        }
    };
    validate_trace_reply(&reply)?;
    if reply.ok {
        Ok(reply)
    } else {
        Err(io::Error::other(format!(
            "{}: {}",
            reply
                .error_code
                .as_deref()
                .unwrap_or("IPC_TRACE_CONTROL_FAILURE"),
            reply.message.as_deref().unwrap_or("no detail")
        )))
    }
}

pub struct WorkerChunkServer {
    stop: Arc<AtomicBool>,
    thread: Option<thread::JoinHandle<()>>,
}

impl WorkerChunkServer {
    pub fn start(
        campaign: String,
        sender: SyncSender<ExtensionUploadCommand>,
        stop: Arc<AtomicBool>,
    ) -> io::Result<Self> {
        Self::start_inner(campaign, sender, None, stop)
    }

    pub fn start_with_trace_control(
        campaign: String,
        sender: SyncSender<ExtensionUploadCommand>,
        trace_sender: SyncSender<TraceControlCommand>,
        stop: Arc<AtomicBool>,
    ) -> io::Result<Self> {
        Self::start_inner(campaign, sender, Some(trace_sender), stop)
    }

    fn start_inner(
        campaign: String,
        sender: SyncSender<ExtensionUploadCommand>,
        trace_sender: Option<SyncSender<TraceControlCommand>>,
        stop: Arc<AtomicBool>,
    ) -> io::Result<Self> {
        let socket = PathBuf::from(SOCKET_PATH);
        match std::fs::symlink_metadata(&socket) {
            Ok(metadata) if metadata.file_type().is_socket() => std::fs::remove_file(&socket)?,
            Ok(_) => {
                return Err(io::Error::new(
                    io::ErrorKind::AlreadyExists,
                    "IPC_SOCKET_PATH_NOT_SOCKET",
                ))
            }
            Err(error) if error.kind() == io::ErrorKind::NotFound => {}
            Err(error) => return Err(error),
        }
        let listener = UnixListener::bind(&socket)?;
        std::fs::set_permissions(&socket, std::fs::Permissions::from_mode(0o600))?;
        listener.set_nonblocking(true)?;
        let server_stop = stop.clone();
        let thread = thread::Builder::new()
            .name("granular-worker-chunk-ipc".into())
            .spawn(move || {
                while !server_stop.load(Ordering::Acquire) {
                    match listener.accept() {
                        Ok((mut stream, _)) => {
                            let _ = stream.set_nonblocking(false);
                            let _ = stream.set_read_timeout(Some(Duration::from_millis(100)));
                            let _ = stream.set_write_timeout(Some(Duration::from_millis(100)));
                            let result = (|| -> io::Result<Vec<u8>> {
                                let bytes = read_frame_until_stopped(&mut stream, &server_stop)?;
                                let value: serde_json::Value =
                                    serde_json::from_slice(&bytes).map_err(io::Error::other)?;
                                let kind = value
                                    .get("kind")
                                    .and_then(|kind| kind.as_str())
                                    .ok_or_else(|| {
                                        io::Error::new(
                                            io::ErrorKind::InvalidData,
                                            "IPC_REQUEST_KIND_REQUIRED",
                                        )
                                    })?;
                                if server_stop.load(Ordering::Acquire) {
                                    return Err(io::Error::new(
                                        io::ErrorKind::Interrupted,
                                        "IPC_EXTENSION_STOPPING",
                                    ));
                                }
                                let deadline = std::time::Instant::now()
                                    + Duration::from_secs(RPC_TIMEOUT_SECS);
                                match kind {
                                    "chunk" | "artifact" => {
                                        let request: WorkerUploadRequest =
                                            serde_json::from_value(value)
                                                .map_err(io::Error::other)?;
                                        validate_request(&request, &campaign)?;
                                        let (reply, receiver) = mpsc::sync_channel(1);
                                        sender
                                            .try_send(ExtensionUploadCommand { request, reply })
                                            .map_err(|error| match error {
                                                mpsc::TrySendError::Full(_) => io::Error::new(
                                                    io::ErrorKind::WouldBlock,
                                                    "IPC_UPLOAD_QUEUE_FULL",
                                                ),
                                                mpsc::TrySendError::Disconnected(_) => {
                                                    io::Error::new(
                                                        io::ErrorKind::BrokenPipe,
                                                        "IPC_UPLOADER_UNAVAILABLE",
                                                    )
                                                }
                                            })?;
                                        let reference = wait_for_reply(
                                            receiver,
                                            &server_stop,
                                            deadline,
                                            "IPC_UPLOAD_ACK_TIMEOUT",
                                        )?;
                                        serde_json::to_vec(&WorkerChunkReply {
                                            ok: true,
                                            reference: Some(reference),
                                            error_code: None,
                                            message: None,
                                        })
                                        .map_err(io::Error::other)
                                    }
                                    "begin" | "seal" | "status" => {
                                        let request: TraceControlRequest =
                                            serde_json::from_value(value)
                                                .map_err(io::Error::other)?;
                                        validate_trace_request(&request, &campaign)?;
                                        let trace_sender =
                                            trace_sender.as_ref().ok_or_else(|| {
                                                io::Error::new(
                                                    io::ErrorKind::Unsupported,
                                                    "IPC_TRACE_CONTROL_UNAVAILABLE",
                                                )
                                            })?;
                                        let (reply, receiver) = mpsc::sync_channel(1);
                                        trace_sender
                                            .try_send(TraceControlCommand { request, reply })
                                            .map_err(|error| match error {
                                                mpsc::TrySendError::Full(_) => io::Error::new(
                                                    io::ErrorKind::WouldBlock,
                                                    "IPC_TRACE_CONTROL_QUEUE_FULL",
                                                ),
                                                mpsc::TrySendError::Disconnected(_) => {
                                                    io::Error::new(
                                                        io::ErrorKind::BrokenPipe,
                                                        "IPC_TRACE_CONTROL_UNAVAILABLE",
                                                    )
                                                }
                                            })?;
                                        let reply = wait_for_reply(
                                            receiver,
                                            &server_stop,
                                            deadline,
                                            "IPC_TRACE_CONTROL_ACK_TIMEOUT",
                                        )?;
                                        validate_trace_reply(&reply)?;
                                        serde_json::to_vec(&reply).map_err(io::Error::other)
                                    }
                                    _ => Err(io::Error::new(
                                        io::ErrorKind::InvalidData,
                                        "IPC_REQUEST_KIND_INVALID",
                                    ))?,
                                }
                            })();
                            let bytes = match result {
                                Ok(bytes) => bytes,
                                Err(error) => {
                                    let message = WorkerChunkReply {
                                        ok: false,
                                        reference: None,
                                        error_code: Some(
                                            error
                                                .to_string()
                                                .split(':')
                                                .next()
                                                .unwrap_or("IPC_FAILURE")
                                                .chars()
                                                .take(64)
                                                .collect(),
                                        ),
                                        message: Some(
                                            error.to_string().chars().take(512).collect(),
                                        ),
                                    };
                                    serde_json::to_vec(&message).unwrap_or_default()
                                }
                            };
                            let _ = write_frame(&mut stream, &bytes);
                        }
                        Err(error) if error.kind() == io::ErrorKind::WouldBlock => {
                            thread::sleep(Duration::from_millis(5))
                        }
                        Err(_) => thread::sleep(Duration::from_millis(25)),
                    }
                }
                let _ = std::fs::remove_file(SOCKET_PATH);
            })?;
        Ok(Self {
            stop,
            thread: Some(thread),
        })
    }

    pub fn shutdown(mut self) -> io::Result<()> {
        self.stop.store(true, Ordering::Release);
        if let Some(thread) = self.thread.take() {
            thread
                .join()
                .map_err(|_| io::Error::other("IPC_SERVER_PANICKED"))?;
        }
        Ok(())
    }
}

impl Drop for WorkerChunkServer {
    fn drop(&mut self) {
        self.stop.store(true, Ordering::Release);
        if let Some(thread) = self.thread.take() {
            let _ = thread.join();
        }
    }
}

pub fn validate_metadata(request: &WorkerChunkUpload, campaign: &str) -> io::Result<()> {
    let invalid = |message: &str| io::Error::new(io::ErrorKind::InvalidInput, message);
    if request.attempt_id.is_empty()
        || request.attempt_id.len() > 160
        || !request
            .attempt_id
            .bytes()
            .all(|b| b.is_ascii_alphanumeric() || b"_-".contains(&b))
    {
        return Err(invalid("IPC_INVALID_ATTEMPT_ID"));
    }
    let expected_name = format!("chunk-{:08}.gtrace", request.chunk.ordinal);
    if request.chunk.filename != expected_name
        || request.chunk.bytes == 0
        || request.chunk.bytes > CHUNK_CAP
        || request.chunk.sha256.len() != 64
        || !request.chunk.sha256.bytes().all(|b| b.is_ascii_hexdigit())
    {
        return Err(invalid("IPC_INVALID_CHUNK_METADATA"));
    }
    let expected_dir = PathBuf::from(format!(
        "/tmp/harsh-granular-v3-{}/trace",
        request.attempt_id
    ));
    if request.path.parent() != Some(expected_dir.as_path())
        || request.path.file_name().and_then(|s| s.to_str()) != Some(expected_name.as_str())
    {
        return Err(invalid("IPC_PATH_OUTSIDE_ATTEMPT_TRACE_DIR"));
    }
    let prefix = format!("campaigns/{campaign}/");
    if campaign.is_empty()
        || request.key.len() > 1024
        || !request.key.starts_with(&prefix)
        || request.key.contains("..")
        || !request.key.bytes().all(|b| b.is_ascii_graphic())
    {
        return Err(invalid("IPC_INVALID_IMMUTABLE_KEY"));
    }
    Ok(())
}

pub fn validate_artifact_metadata(
    request: &WorkerArtifactUpload,
    campaign: &str,
) -> io::Result<()> {
    let invalid = |message: &str| io::Error::new(io::ErrorKind::InvalidInput, message);
    if request.attempt_id.is_empty()
        || request.attempt_id.len() > 160
        || !request
            .attempt_id
            .bytes()
            .all(|b| b.is_ascii_alphanumeric() || b"_-".contains(&b))
    {
        return Err(invalid("IPC_INVALID_ATTEMPT_ID"));
    }
    if request.bytes == 0
        || request.bytes > ARTIFACT_CAP
        || request.sha256.len() != 64
        || !request.sha256.bytes().all(|b| b.is_ascii_hexdigit())
    {
        return Err(invalid("IPC_INVALID_ARTIFACT_IDENTITY"));
    }
    let root = PathBuf::from(format!("/tmp/harsh-granular-v3-{}", request.attempt_id));
    let parent = request
        .path
        .parent()
        .ok_or_else(|| invalid("IPC_INVALID_ARTIFACT_PATH"))?;
    let correlations = PathBuf::from("/tmp/granular-correlations");
    if parent != root
        && !parent.starts_with(&root)
        && parent != correlations
        && !parent.starts_with(&correlations)
    {
        return Err(invalid("IPC_PATH_OUTSIDE_ATTEMPT_DIR"));
    }
    if request
        .path
        .components()
        .any(|part| matches!(part, std::path::Component::ParentDir))
        || request.path.file_name().and_then(|s| s.to_str()).is_none()
    {
        return Err(invalid("IPC_INVALID_ARTIFACT_PATH"));
    }
    validate_key(&request.key, campaign)
}

pub const ARTIFACT_CAP: u64 = 64 * 1024 * 1024;

fn validate_key(key: &str, campaign: &str) -> io::Result<()> {
    let prefix = format!("campaigns/{campaign}/");
    if campaign.is_empty()
        || key.len() > 1024
        || !key.starts_with(&prefix)
        || key.contains("..")
        || !key.bytes().all(|b| b.is_ascii_graphic())
    {
        return Err(io::Error::new(
            io::ErrorKind::InvalidInput,
            "IPC_INVALID_IMMUTABLE_KEY",
        ));
    }
    Ok(())
}

pub fn validate_request(request: &WorkerUploadRequest, campaign: &str) -> io::Result<()> {
    match request {
        WorkerUploadRequest::Chunk(value) => validate_metadata(value, campaign),
        WorkerUploadRequest::Artifact(value) => validate_artifact_metadata(value, campaign),
    }
}

fn wait_for_reply<T>(
    receiver: mpsc::Receiver<io::Result<T>>,
    stop: &AtomicBool,
    deadline: std::time::Instant,
    timeout_code: &'static str,
) -> io::Result<T> {
    loop {
        if stop.load(Ordering::Acquire) {
            return Err(io::Error::new(
                io::ErrorKind::Interrupted,
                "IPC_EXTENSION_STOPPING_ACK_UNCONFIRMED",
            ));
        }
        let remaining = deadline.saturating_duration_since(std::time::Instant::now());
        if remaining.is_zero() {
            return Err(io::Error::new(io::ErrorKind::TimedOut, timeout_code));
        }
        match receiver.recv_timeout(remaining.min(Duration::from_millis(100))) {
            Ok(result) => return result,
            Err(mpsc::RecvTimeoutError::Timeout) => continue,
            Err(mpsc::RecvTimeoutError::Disconnected) => {
                return Err(io::Error::new(
                    io::ErrorKind::BrokenPipe,
                    "IPC_CONTROL_OWNER_UNAVAILABLE",
                ));
            }
        }
    }
}

pub fn validate_trace_request(request: &TraceControlRequest, campaign: &str) -> io::Result<()> {
    let invalid = |message: &'static str| io::Error::new(io::ErrorKind::InvalidInput, message);
    let (attempt_id, pid, start_ticks) = match request {
        TraceControlRequest::Begin(value) => {
            if value.policy != TracePolicy::WORKER_V1 {
                return Err(invalid("IPC_TRACE_POLICY_INVALID"));
            }
            (
                &value.attempt_id,
                value.worker_pid,
                value.worker_start_ticks,
            )
        }
        TraceControlRequest::Seal(value) => {
            if value.bytes == 0
                || u64::from(value.bytes) > TRACE_FINALIZATION_CAP
                || value.sha256.len() != 64
                || !value.sha256.bytes().all(|b| b.is_ascii_hexdigit())
                || value.finalization_path.is_absolute()
                || value
                    .finalization_path
                    .components()
                    .any(|part| !matches!(part, std::path::Component::Normal(_)))
                || value.finalization_path.parent() != Some(std::path::Path::new("trace"))
                || value.finalization_path.file_name().and_then(|s| s.to_str())
                    != Some("finalization.json")
            {
                return Err(invalid("IPC_TRACE_FINALIZATION_INVALID"));
            }
            (
                &value.attempt_id,
                value.worker_pid,
                value.worker_start_ticks,
            )
        }
        TraceControlRequest::Status(value) => (
            &value.attempt_id,
            value.worker_pid,
            value.worker_start_ticks,
        ),
    };
    if attempt_id.is_empty()
        || attempt_id.len() > 160
        || !attempt_id
            .bytes()
            .all(|b| b.is_ascii_alphanumeric() || b"_-".contains(&b))
        || pid == 0
        || start_ticks == 0
    {
        return Err(invalid("IPC_TRACE_IDENTITY_INVALID"));
    }
    if campaign.is_empty()
        || campaign.len() > 160
        || !campaign
            .bytes()
            .all(|b| b.is_ascii_alphanumeric() || b"_-".contains(&b))
    {
        return Err(invalid("IPC_CAMPAIGN_INVALID"));
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn incomplete_frame_has_a_total_deadline() {
        let (mut reader, mut writer) = UnixStream::pair().unwrap();
        writer.write_all(&[0]).unwrap();
        let started = std::time::Instant::now();
        let error = read_frame_until_deadline(
            &mut reader,
            &AtomicBool::new(false),
            started + Duration::from_millis(30),
        )
        .unwrap_err();
        assert_eq!(error.kind(), io::ErrorKind::TimedOut);
        assert_eq!(error.to_string(), "IPC_FRAME_TIMEOUT");
        // Generous scheduler tolerance; this tests finite recovery rather
        // than promising a real-time operating-system deadline.
        assert!(started.elapsed() < Duration::from_secs(2));
    }

    #[test]
    fn frame_deadline_is_not_reset_after_header() {
        let (mut reader, mut writer) = UnixStream::pair().unwrap();
        writer.write_all(&4u32.to_be_bytes()).unwrap();
        let deadline = std::time::Instant::now() + Duration::from_millis(30);
        let mut header = [0; 4];
        read_exact_until_stopped(&mut reader, &mut header, &AtomicBool::new(false), deadline)
            .unwrap();
        thread::sleep(Duration::from_millis(40));
        writer.write_all(b"body").unwrap();
        let error =
            read_exact_until_stopped(&mut reader, &mut [0; 4], &AtomicBool::new(false), deadline)
                .unwrap_err();
        assert_eq!(error.to_string(), "IPC_FRAME_TIMEOUT");
    }
    struct SocketTestGuard(PathBuf);
    impl Drop for SocketTestGuard {
        fn drop(&mut self) {
            let _ = std::fs::remove_file(&self.0);
        }
    }
    fn socket_test_guard() -> SocketTestGuard {
        let path = PathBuf::from("/tmp/granular-worker-chunk-ipc-test.lock");
        let started = std::time::Instant::now();
        loop {
            match std::fs::OpenOptions::new()
                .write(true)
                .create_new(true)
                .open(&path)
            {
                Ok(_) => return SocketTestGuard(path),
                Err(error)
                    if error.kind() == io::ErrorKind::AlreadyExists
                        && started.elapsed() < Duration::from_secs(10) =>
                {
                    thread::sleep(Duration::from_millis(10))
                }
                Err(error) => panic!("could not serialize IPC socket tests: {error}"),
            }
        }
    }

    fn request() -> WorkerChunkUpload {
        WorkerChunkUpload {
            attempt_id: "attempt-1".into(),
            path: "/tmp/harsh-granular-v3-attempt-1/trace/chunk-00000000.gtrace".into(),
            key: "campaigns/campaign-1/trace/chunk-00000000.gtrace".into(),
            chunk: ChunkRecord {
                ordinal: 0,
                filename: "chunk-00000000.gtrace".into(),
                bytes: 42,
                sha256: "a".repeat(64),
                events: 1,
                first_sequence: 1,
                last_sequence: 1,
            },
        }
    }

    #[test]
    fn accepts_exact_attempt_trace_path_and_campaign_key() {
        assert!(validate_metadata(&request(), "campaign-1").is_ok());
    }

    #[test]
    fn rejects_path_escape_and_symlink_style_substitution() {
        let mut value = request();
        value.path = "/tmp/other/chunk-00000000.gtrace".into();
        assert_eq!(
            validate_metadata(&value, "campaign-1")
                .unwrap_err()
                .to_string(),
            "IPC_PATH_OUTSIDE_ATTEMPT_TRACE_DIR"
        );
        value = request();
        value.path = "/tmp/harsh-granular-v3-attempt-1/trace/../trace/chunk-00000000.gtrace".into();
        assert!(validate_metadata(&value, "campaign-1").is_err());
    }

    #[test]
    fn rejects_wrong_campaign_key_and_bad_chunk_identity() {
        let mut value = request();
        value.key = "campaigns/other/trace/chunk-00000000.gtrace".into();
        assert!(validate_metadata(&value, "campaign-1").is_err());
        value = request();
        value.chunk.bytes = CHUNK_CAP + 1;
        assert!(validate_metadata(&value, "campaign-1").is_err());
        value = request();
        value.chunk.filename = "different.gtrace".into();
        assert!(validate_metadata(&value, "campaign-1").is_err());
    }

    #[test]
    fn local_socket_round_trip_waits_for_remote_durable_ack_channel() {
        let _guard = socket_test_guard();
        let stop = Arc::new(AtomicBool::new(false));
        let (sender, receiver) = mpsc::sync_channel(1);
        let server = WorkerChunkServer::start("campaign-1".into(), sender, stop).unwrap();
        let worker = thread::spawn(move || {
            let command = receiver.recv_timeout(Duration::from_secs(2)).unwrap();
            let WorkerUploadRequest::Chunk(chunk) = command.request else {
                panic!("expected chunk upload")
            };
            assert_eq!(chunk.attempt_id, "attempt-1");
            command
                .reply
                .send(Ok("s3://bucket/object#sha256=abc".into()))
                .unwrap();
        });
        let reference = upload(&request()).unwrap();
        assert_eq!(reference, "s3://bucket/object#sha256=abc");
        worker.join().unwrap();
        server.shutdown().unwrap();
    }

    #[test]
    fn artifact_request_is_metadata_only_and_restricted_to_attempt_workspace() {
        let value = WorkerArtifactUpload {
            attempt_id: "attempt-1".into(),
            path: "/tmp/harsh-granular-v3-attempt-1/observation.json".into(),
            key: "campaigns/campaign-1/observation.json".into(),
            bytes: 1024,
            sha256: "b".repeat(64),
        };
        assert!(validate_artifact_metadata(&value, "campaign-1").is_ok());
        let mut invalid = value.clone();
        invalid.path = "/tmp/elsewhere/observation.json".into();
        assert!(validate_artifact_metadata(&invalid, "campaign-1").is_err());
        invalid = value;
        invalid.key = "campaigns/campaign-1/../other".into();
        assert!(validate_artifact_metadata(&invalid, "campaign-1").is_err());
    }

    #[test]
    fn artifact_round_trip_waits_for_remote_persist_ack() {
        let _guard = socket_test_guard();
        let stop = Arc::new(AtomicBool::new(false));
        let (sender, receiver) = mpsc::sync_channel(1);
        let server = WorkerChunkServer::start("campaign-1".into(), sender, stop).unwrap();
        let worker = thread::spawn(move || {
            let command = receiver.recv_timeout(Duration::from_secs(2)).unwrap();
            let WorkerUploadRequest::Artifact(request) = command.request else {
                panic!("expected artifact upload")
            };
            assert_eq!(request.bytes, 1024);
            command
                .reply
                .send(Ok("{\"outcome\":\"ACKNOWLEDGED\"}".into()))
                .unwrap();
        });
        let request = WorkerArtifactUpload {
            attempt_id: "attempt-1".into(),
            path: "/tmp/harsh-granular-v3-attempt-1/observation.json".into(),
            key: "campaigns/campaign-1/observation.json".into(),
            bytes: 1024,
            sha256: "b".repeat(64),
        };
        assert!(upload_artifact(&request).unwrap().contains("ACKNOWLEDGED"));
        worker.join().unwrap();
        server.shutdown().unwrap();
    }

    #[test]
    fn trace_control_is_separately_routed_and_does_not_use_upload_ack() {
        let _guard = socket_test_guard();
        let stop = Arc::new(AtomicBool::new(false));
        let (upload_sender, _upload_receiver) = mpsc::sync_channel(1);
        let (trace_sender, trace_receiver) = mpsc::sync_channel(1);
        let server = WorkerChunkServer::start_with_trace_control(
            "campaign-1".into(),
            upload_sender,
            trace_sender,
            stop,
        )
        .unwrap();
        let worker = thread::spawn(move || {
            let command = trace_receiver.recv_timeout(Duration::from_secs(2)).unwrap();
            assert!(matches!(command.request, TraceControlRequest::Begin(_)));
            command
                .reply
                .send(Ok(TraceControlReply {
                    ok: true,
                    state: "ready".into(),
                    durable_chunks: 0,
                    durable_bytes: 0,
                    complete: false,
                    error_code: None,
                    message: None,
                }))
                .unwrap();
        });
        let reply = trace_control(&TraceControlRequest::Begin(TraceBegin {
            attempt_id: "attempt-1".into(),
            worker_pid: 42,
            worker_start_ticks: 1234,
            policy: TracePolicy::WORKER_V1,
        }))
        .unwrap();
        assert_eq!(reply.state, "ready");
        assert!(!reply.complete, "transport must not infer completion");
        worker.join().unwrap();
        server.shutdown().unwrap();
    }

    #[test]
    fn trace_control_rejects_untrusted_policy_identity_and_bad_pid() {
        let mut begin = TraceBegin {
            attempt_id: "attempt-1".into(),
            worker_pid: 42,
            worker_start_ticks: 1234,
            policy: TracePolicy::WORKER_V1,
        };
        assert!(
            validate_trace_request(&TraceControlRequest::Begin(begin.clone()), "campaign-1")
                .is_ok()
        );
        begin.policy.ring_slots += 1;
        assert_eq!(
            validate_trace_request(&TraceControlRequest::Begin(begin), "campaign-1")
                .unwrap_err()
                .to_string(),
            "IPC_TRACE_POLICY_INVALID"
        );
        let invalid_pid = TraceControlRequest::Status(TraceStatus {
            attempt_id: "attempt-1".into(),
            worker_pid: 0,
            worker_start_ticks: 1234,
        });
        assert_eq!(
            validate_trace_request(&invalid_pid, "campaign-1")
                .unwrap_err()
                .to_string(),
            "IPC_TRACE_IDENTITY_INVALID"
        );
    }

    #[test]
    fn trace_seal_sidecar_is_capped_and_confined_to_trace_directory() {
        let seal = TraceSeal {
            attempt_id: "attempt-1".into(),
            worker_pid: 42,
            worker_start_ticks: 1234,
            finalization_path: "trace/finalization.json".into(),
            bytes: 128,
            sha256: "a".repeat(64),
        };
        assert!(
            validate_trace_request(&TraceControlRequest::Seal(seal.clone()), "campaign-1").is_ok()
        );
        let mut invalid = seal.clone();
        invalid.bytes = TRACE_FINALIZATION_CAP as u32 + 1;
        assert_eq!(
            validate_trace_request(&TraceControlRequest::Seal(invalid), "campaign-1")
                .unwrap_err()
                .to_string(),
            "IPC_TRACE_FINALIZATION_INVALID"
        );
        let mut invalid = seal;
        invalid.finalization_path = "../finalization.json".into();
        assert_eq!(
            validate_trace_request(&TraceControlRequest::Seal(invalid), "campaign-1")
                .unwrap_err()
                .to_string(),
            "IPC_TRACE_FINALIZATION_INVALID"
        );
    }

    #[test]
    fn trace_reply_text_fields_are_bounded_before_serialization() {
        let valid = TraceControlReply {
            ok: true,
            state: "ready".into(),
            durable_chunks: 0,
            durable_bytes: 0,
            complete: false,
            error_code: None,
            message: None,
        };
        assert!(validate_trace_reply(&valid).is_ok());
        let mut invalid = valid;
        invalid.message = Some("x".repeat(513));
        assert_eq!(
            validate_trace_reply(&invalid).unwrap_err().to_string(),
            "IPC_TRACE_REPLY_FIELD_TOO_LONG"
        );
    }

    #[test]
    fn shutdown_interrupts_partial_request_without_waiting_for_rpc_timeout() {
        let _guard = socket_test_guard();
        let stop = Arc::new(AtomicBool::new(false));
        let (sender, _receiver) = mpsc::sync_channel(1);
        let server = WorkerChunkServer::start("campaign-1".into(), sender, stop.clone()).unwrap();
        let mut client = UnixStream::connect(SOCKET_PATH).unwrap();
        client.write_all(&16u32.to_be_bytes()).unwrap();
        client.write_all(b"{").unwrap();
        thread::sleep(Duration::from_millis(20));
        stop.store(true, Ordering::Release);
        let started = std::time::Instant::now();
        server.shutdown().unwrap();
        assert!(started.elapsed() < Duration::from_secs(1));
    }
}
