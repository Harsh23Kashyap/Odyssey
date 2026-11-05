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

#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize, Deserialize)]
#[serde(rename_all = "snake_case")]
pub enum TraceFault {
    TraceCap,
    CollectorSinkFailure,
}

impl TraceFault {
    pub const fn as_str(self) -> &'static str {
        match self {
            Self::TraceCap => "trace_cap",
            Self::CollectorSinkFailure => "collector_sink_failure",
        }
    }
}

pub fn validate_trace_fault_prefix(prefix: &str, fault: Option<TraceFault>) -> io::Result<()> {
    if fault.is_some() {
        let mut parts = prefix.split('/');
        if parts.next() != Some("campaigns")
            || parts.next().is_none()
            || parts.next() != Some("faults")
        {
            return Err(io::Error::new(
                io::ErrorKind::InvalidInput,
                "IPC_TRACE_FAULT_PREFIX_INVALID",
            ));
        }
    }
    Ok(())
}

#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct TraceBegin {
    pub attempt_id: String,
    pub aws_request_id: String,
    pub artifact_prefix: String,
    pub enabled: bool,
    #[serde(default, skip_serializing_if = "Option::is_none")]
    pub fault_case: Option<TraceFault>,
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
    /// Same finite deadline used by the IPC server while awaiting this reply.
    pub deadline: std::time::Instant,
}

fn encode_frame(value: &impl Serialize) -> io::Result<Vec<u8>> {
    struct FrameWriter(Vec<u8>);
    impl Write for FrameWriter {
        fn write(&mut self, bytes: &[u8]) -> io::Result<usize> {
            if self
                .0
                .len()
                .checked_add(bytes.len())
                .is_none_or(|length| length > FRAME_CAP)
            {
                return Err(io::Error::new(
                    io::ErrorKind::InvalidInput,
                    "IPC_FRAME_TOO_LARGE",
                ));
            }
            self.0.extend_from_slice(bytes);
            Ok(bytes.len())
        }
        fn flush(&mut self) -> io::Result<()> {
            Ok(())
        }
    }
    let mut writer = FrameWriter(Vec::with_capacity(FRAME_CAP));
    serde_json::to_writer(&mut writer, value).map_err(io::Error::other)?;
    Ok(writer.0)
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
    // macOS can reject SO_RCVTIMEO after peer close even with a complete
    // unread reply queued. Nonblocking reads preserve that reply and let the
    // monotonic deadline govern every retry on both supported platforms.
    stream.set_nonblocking(true)?;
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
        match stream.read(target) {
            Ok(0) => {
                return Err(io::Error::new(
                    io::ErrorKind::UnexpectedEof,
                    "IPC_FRAME_EOF",
                ));
            }
            Ok(read) => target = &mut target[read..],
            Err(error)
                if matches!(
                    error.kind(),
                    io::ErrorKind::TimedOut | io::ErrorKind::WouldBlock
                ) =>
            {
                thread::sleep(remaining.min(Duration::from_micros(100)));
                continue;
            }
            Err(error) if error.kind() == io::ErrorKind::Interrupted => continue,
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
    let result = (|| {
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
    })();
    // The serial server's subsequent reply uses its configured write timeout.
    let restored = stream.set_nonblocking(false);
    match (result, restored) {
        (Err(error), _) | (_, Err(error)) => Err(error),
        (Ok(bytes), Ok(())) => Ok(bytes),
    }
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
    let (key, path) = match request {
        WorkerUploadRequest::Chunk(value) => (&value.key, &value.path),
        WorkerUploadRequest::Artifact(value) => (&value.key, &value.path),
    };
    if path.as_os_str().len() > 4096 {
        return Err(io::Error::new(
            io::ErrorKind::InvalidInput,
            "IPC_ARTIFACT_PATH_TOO_LONG",
        ));
    }
    validate_request(request, campaign_from_key(key)?)?;
    let frame = encode_frame(request)?;
    let mut stream = UnixStream::connect(SOCKET_PATH).map_err(|error| {
        io::Error::new(
            io::ErrorKind::NotConnected,
            format!("IPC_EXTENSION_UNAVAILABLE: {error}"),
        )
    })?;
    stream.set_read_timeout(Some(Duration::from_secs(RPC_TIMEOUT_SECS)))?;
    stream.set_write_timeout(Some(Duration::from_secs(RPC_TIMEOUT_SECS)))?;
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
    trace_control_with_timeout(request, Duration::from_secs(RPC_TIMEOUT_SECS))
}

/// One finite exchange budget, including the frame header and body. A status
/// caller can pass its remaining loop budget instead of resetting 120 seconds.
pub fn trace_control_with_timeout(
    request: &TraceControlRequest,
    timeout: Duration,
) -> io::Result<TraceControlReply> {
    if timeout.is_zero() || timeout > Duration::from_secs(RPC_TIMEOUT_SECS) {
        return Err(io::Error::new(
            io::ErrorKind::InvalidInput,
            "IPC_CONTROL_TIMEOUT_INVALID",
        ));
    }
    let deadline = std::time::Instant::now()
        .checked_add(timeout)
        .ok_or_else(|| {
            io::Error::new(io::ErrorKind::InvalidInput, "IPC_CONTROL_DEADLINE_OVERFLOW")
        })?;
    let campaign = match request {
        TraceControlRequest::Begin(value) => campaign_from_key(&value.artifact_prefix)?,
        _ => "client-validation",
    };
    validate_trace_request(request, campaign)?;
    let frame = encode_frame(request)?;
    #[cfg(target_os = "linux")]
    let mut stream = connect_control_until(deadline)?;
    #[cfg(not(target_os = "linux"))]
    let mut stream = UnixStream::connect(SOCKET_PATH).map_err(|error| {
        io::Error::new(
            io::ErrorKind::NotConnected,
            format!("IPC_EXTENSION_UNAVAILABLE: {error}"),
        )
    })?;
    if frame.len() > FRAME_CAP {
        return Err(io::Error::new(
            io::ErrorKind::InvalidInput,
            "IPC_FRAME_TOO_LARGE",
        ));
    }
    for mut remaining in [&(frame.len() as u32).to_be_bytes()[..], &frame[..]] {
        while !remaining.is_empty() {
            let budget = deadline.saturating_duration_since(std::time::Instant::now());
            if budget.is_zero() {
                return Err(io::Error::new(
                    io::ErrorKind::TimedOut,
                    "IPC_CONTROL_WRITE_TIMEOUT",
                ));
            }
            stream
                .set_write_timeout(Some(budget.min(Duration::from_millis(100))))
                .map_err(|error| {
                    io::Error::new(
                        error.kind(),
                        format!("IPC_WRITE_TIMEOUT_CONFIGURATION: {error}"),
                    )
                })?;
            match stream.write(remaining) {
                Ok(0) => {
                    return Err(io::Error::new(
                        io::ErrorKind::WriteZero,
                        "IPC_CONTROL_WRITE_ZERO",
                    ));
                }
                Ok(count) => remaining = &remaining[count..],
                Err(error)
                    if matches!(
                        error.kind(),
                        io::ErrorKind::Interrupted
                            | io::ErrorKind::WouldBlock
                            | io::ErrorKind::TimedOut
                    ) =>
                {
                    continue;
                }
                Err(error) => {
                    return Err(io::Error::new(
                        error.kind(),
                        format!("IPC_CONTROL_WRITE: {error}"),
                    ));
                }
            }
        }
    }
    let bytes = read_frame_until_deadline(&mut stream, &AtomicBool::new(false), deadline)?;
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

fn campaign_from_key(key: &str) -> io::Result<&str> {
    let invalid = || io::Error::new(io::ErrorKind::InvalidInput, "IPC_INVALID_IMMUTABLE_KEY");
    if key.len() > 1024 {
        return Err(invalid());
    }
    let campaign = key
        .strip_prefix("campaigns/")
        .and_then(|tail| tail.split_once('/'))
        .map(|(campaign, _)| campaign)
        .ok_or_else(invalid)?;
    if campaign.is_empty()
        || campaign.len() > 160
        || !campaign
            .bytes()
            .all(|b| b.is_ascii_alphanumeric() || b"_-".contains(&b))
    {
        return Err(invalid());
    }
    Ok(campaign)
}

#[cfg(target_os = "linux")]
fn connect_control_until(deadline: std::time::Instant) -> io::Result<UnixStream> {
    use std::os::fd::{FromRawFd, OwnedFd};
    let mut address: libc::sockaddr_un = unsafe { std::mem::zeroed() };
    address.sun_family = libc::AF_UNIX as libc::sa_family_t;
    let path = SOCKET_PATH.as_bytes();
    if path.len() >= address.sun_path.len() {
        return Err(io::Error::new(
            io::ErrorKind::InvalidInput,
            "IPC_SOCKET_PATH_TOO_LONG",
        ));
    }
    for (destination, source) in address.sun_path.iter_mut().zip(path) {
        *destination = *source as libc::c_char;
    }
    loop {
        let remaining = deadline.saturating_duration_since(std::time::Instant::now());
        if remaining.is_zero() {
            return Err(io::Error::new(
                io::ErrorKind::TimedOut,
                "IPC_CONTROL_CONNECT_TIMEOUT",
            ));
        }
        let fd = unsafe {
            libc::socket(
                libc::AF_UNIX,
                libc::SOCK_STREAM | libc::SOCK_CLOEXEC | libc::SOCK_NONBLOCK,
                0,
            )
        };
        if fd < 0 {
            return Err(io::Error::last_os_error());
        }
        // OwnedFd closes on every failed attempt. No blocking connect can
        // hold a worker behind a full helper accept queue.
        let fd = unsafe { OwnedFd::from_raw_fd(fd) };
        use std::os::fd::AsRawFd;
        let result = unsafe {
            libc::connect(
                fd.as_raw_fd(),
                (&address as *const libc::sockaddr_un).cast(),
                std::mem::size_of_val(&address) as libc::socklen_t,
            )
        };
        if result == 0 {
            let stream = UnixStream::from(fd);
            stream.set_nonblocking(false)?;
            return Ok(stream);
        }
        let error = io::Error::last_os_error();
        if !matches!(
            error.raw_os_error(),
            Some(libc::EAGAIN | libc::EINPROGRESS | libc::EINTR)
        ) {
            return Err(io::Error::new(
                io::ErrorKind::NotConnected,
                format!("IPC_EXTENSION_UNAVAILABLE: {error}"),
            ));
        }
        drop(fd);
        thread::sleep(remaining.min(Duration::from_millis(1)));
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
                ));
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
            .stack_size(512 * 1024)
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
                                        send_upload_until_available(
                                            &sender,
                                            ExtensionUploadCommand { request, reply },
                                            &server_stop,
                                            deadline,
                                        )?;
                                        let reference = wait_for_reply(
                                            receiver,
                                            &server_stop,
                                            deadline,
                                            "IPC_UPLOAD_ACK_TIMEOUT",
                                        )?;
                                        encode_frame(&WorkerChunkReply {
                                            ok: true,
                                            reference: Some(reference),
                                            error_code: None,
                                            message: None,
                                        })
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
                                            .try_send(TraceControlCommand { request, reply, deadline })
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
                                        encode_frame(&reply)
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
                                    encode_frame(&message).unwrap_or_default()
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
    if request.bytes > ARTIFACT_CAP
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

fn send_upload_until_available(
    sender: &SyncSender<ExtensionUploadCommand>,
    mut command: ExtensionUploadCommand,
    stop: &AtomicBool,
    deadline: std::time::Instant,
) -> io::Result<()> {
    loop {
        if stop.load(Ordering::Acquire) {
            return Err(io::Error::new(
                io::ErrorKind::Interrupted,
                "IPC_EXTENSION_STOPPING",
            ));
        }
        let remaining = deadline.saturating_duration_since(std::time::Instant::now());
        if remaining.is_zero() {
            return Err(io::Error::new(
                io::ErrorKind::TimedOut,
                "IPC_UPLOAD_QUEUE_TIMEOUT",
            ));
        }
        match sender.try_send(command) {
            Ok(()) => return Ok(()),
            Err(mpsc::TrySendError::Disconnected(_)) => {
                return Err(io::Error::new(
                    io::ErrorKind::BrokenPipe,
                    "IPC_UPLOADER_UNAVAILABLE",
                ));
            }
            Err(mpsc::TrySendError::Full(returned)) => command = returned,
        }
        thread::sleep(remaining.min(Duration::from_millis(1)));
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
            if value.aws_request_id.is_empty()
                || value.aws_request_id.len() > 128
                || !value
                    .aws_request_id
                    .bytes()
                    .all(|b| b.is_ascii_alphanumeric() || b"_-".contains(&b))
            {
                return Err(invalid("IPC_TRACE_REQUEST_ID_INVALID"));
            }
            if value.artifact_prefix.len() > 1024
                || !value
                    .artifact_prefix
                    .starts_with(&format!("campaigns/{campaign}/"))
                || value
                    .artifact_prefix
                    .split('/')
                    .any(|part| part.is_empty() || part == "." || part == "..")
                || !value
                    .artifact_prefix
                    .bytes()
                    .all(|b| b.is_ascii_alphanumeric() || b"_-/=.".contains(&b))
            {
                return Err(invalid("IPC_TRACE_ARTIFACT_PREFIX_INVALID"));
            }
            validate_trace_fault_prefix(&value.artifact_prefix, value.fault_case)?;
            (
                &value.attempt_id,
                value.worker_pid,
                value.worker_start_ticks,
            )
        }
        TraceControlRequest::Seal(value) => {
            if value.finalization_path.as_os_str().len() > 64
                || value.bytes == 0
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

    fn upload_command(ordinal: u64) -> ExtensionUploadCommand {
        let mut request = request();
        request.chunk.ordinal = ordinal;
        request.chunk.filename = format!("chunk-{ordinal:08}.gtrace");
        request.path = format!(
            "/tmp/harsh-granular-v3-attempt-1/trace/{}",
            request.chunk.filename
        )
        .into();
        request.key = format!("campaigns/campaign-1/trace/{}", request.chunk.filename);
        let (reply, _receiver) = mpsc::sync_channel(1);
        ExtensionUploadCommand {
            request: WorkerUploadRequest::Chunk(request),
            reply,
        }
    }

    #[test]
    fn deadline_reader_retains_reply_after_peer_disconnect() {
        let (mut reader, mut writer) = UnixStream::pair().unwrap();
        write_frame(&mut writer, b"complete-reply").unwrap();
        drop(writer);
        let frame = read_frame_until_deadline(
            &mut reader,
            &AtomicBool::new(false),
            std::time::Instant::now() + Duration::from_millis(100),
        )
        .unwrap();
        assert_eq!(frame, b"complete-reply");
    }

    #[test]
    fn frame_serialization_is_bounded_before_socket_connection() {
        let request = TraceControlRequest::Status(TraceStatus {
            attempt_id: "x".repeat(FRAME_CAP * 2),
            worker_pid: 1,
            worker_start_ticks: 1,
        });
        assert!(encode_frame(&request)
            .unwrap_err()
            .to_string()
            .contains("IPC_FRAME_TOO_LARGE"));
        assert_eq!(
            trace_control_with_timeout(&request, Duration::from_millis(10))
                .unwrap_err()
                .to_string(),
            "IPC_TRACE_IDENTITY_INVALID"
        );
        let frame = encode_frame(&TraceControlRequest::Status(TraceStatus {
            attempt_id: "attempt-1".into(),
            worker_pid: 1,
            worker_start_ticks: 1,
        }))
        .unwrap();
        assert!(frame.len() <= FRAME_CAP);
        assert_eq!(frame.capacity(), FRAME_CAP);
    }

    #[test]
    fn trace_control_rejects_invalid_budget_before_connecting() {
        let request = TraceControlRequest::Status(TraceStatus {
            attempt_id: "attempt-1".into(),
            worker_pid: 1,
            worker_start_ticks: 1,
        });
        for budget in [Duration::ZERO, Duration::from_secs(RPC_TIMEOUT_SECS + 1)] {
            assert_eq!(
                trace_control_with_timeout(&request, budget)
                    .unwrap_err()
                    .to_string(),
                "IPC_CONTROL_TIMEOUT_INVALID"
            );
        }
    }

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
    fn upload_enqueue_waits_for_full_queue_and_sends_command_once() {
        let (sender, receiver) = mpsc::sync_channel(1);
        assert!(sender.try_send(upload_command(0)).is_ok());
        let command = upload_command(1);
        let stop = Arc::new(AtomicBool::new(false));
        let sender_for_retry = sender.clone();
        let stop_for_retry = stop.clone();
        let retry = thread::spawn(move || {
            send_upload_until_available(
                &sender_for_retry,
                command,
                &stop_for_retry,
                std::time::Instant::now() + Duration::from_secs(2),
            )
        });
        thread::sleep(Duration::from_millis(20));
        assert!(!retry.is_finished(), "full queue should wait for its slot");

        let first = receiver.recv_timeout(Duration::from_secs(1)).unwrap();
        let WorkerUploadRequest::Chunk(first) = first.request else {
            panic!("expected the original queued chunk")
        };
        assert_eq!(first.chunk.ordinal, 0);

        let second = receiver.recv_timeout(Duration::from_secs(1)).unwrap();
        let WorkerUploadRequest::Chunk(second) = second.request else {
            panic!("expected the retried chunk")
        };
        assert_eq!(second.chunk.ordinal, 1);
        retry.join().unwrap().unwrap();
        assert!(matches!(
            receiver.try_recv(),
            Err(mpsc::TryRecvError::Empty)
        ));
    }

    #[test]
    fn upload_enqueue_stops_when_extension_is_stopping() {
        let (sender, receiver) = mpsc::sync_channel(1);
        assert!(sender.try_send(upload_command(0)).is_ok());
        let error = send_upload_until_available(
            &sender,
            upload_command(1),
            &AtomicBool::new(true),
            std::time::Instant::now() + Duration::from_secs(1),
        )
        .unwrap_err();
        assert_eq!(error.kind(), io::ErrorKind::Interrupted);
        assert_eq!(error.to_string(), "IPC_EXTENSION_STOPPING");
        let queued = receiver.try_recv().unwrap();
        assert!(matches!(
            queued.request,
            WorkerUploadRequest::Chunk(WorkerChunkUpload {
                chunk: ChunkRecord { ordinal: 0, .. },
                ..
            })
        ));
        assert!(matches!(
            receiver.try_recv(),
            Err(mpsc::TryRecvError::Empty)
        ));
    }

    #[test]
    fn upload_enqueue_observes_expired_deadline() {
        let (sender, receiver) = mpsc::sync_channel(1);
        assert!(sender.try_send(upload_command(0)).is_ok());
        let error = send_upload_until_available(
            &sender,
            upload_command(1),
            &AtomicBool::new(false),
            std::time::Instant::now(),
        )
        .unwrap_err();
        assert_eq!(error.kind(), io::ErrorKind::TimedOut);
        assert_eq!(error.to_string(), "IPC_UPLOAD_QUEUE_TIMEOUT");
        let queued = receiver.try_recv().unwrap();
        assert!(matches!(
            queued.request,
            WorkerUploadRequest::Chunk(WorkerChunkUpload {
                chunk: ChunkRecord { ordinal: 0, .. },
                ..
            })
        ));
        assert!(matches!(
            receiver.try_recv(),
            Err(mpsc::TryRecvError::Empty)
        ));
    }

    #[test]
    fn upload_enqueue_reports_disconnected_uploader() {
        let (sender, receiver) = mpsc::sync_channel(1);
        drop(receiver);
        let error = send_upload_until_available(
            &sender,
            upload_command(1),
            &AtomicBool::new(false),
            std::time::Instant::now() + Duration::from_secs(1),
        )
        .unwrap_err();
        assert_eq!(error.kind(), io::ErrorKind::BrokenPipe);
        assert_eq!(error.to_string(), "IPC_UPLOADER_UNAVAILABLE");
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
    fn empty_artifact_keeps_real_content_identity() {
        let mut value = WorkerArtifactUpload {
            attempt_id: "attempt-1".into(),
            path: "/tmp/harsh-granular-v3-attempt-1/trace/uploads.jsonl".into(),
            key: "campaigns/campaign-1/trace/uploads.jsonl".into(),
            bytes: 0,
            sha256: "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855".into(),
        };
        assert!(validate_artifact_metadata(&value, "campaign-1").is_ok());
        value.sha256 = "invalid".into();
        assert!(validate_artifact_metadata(&value, "campaign-1").is_err());
        let mut chunk = request();
        chunk.chunk.bytes = 0;
        assert!(validate_metadata(&chunk, "campaign-1").is_err());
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
            aws_request_id: "request-1".into(),
            artifact_prefix: "campaigns/campaign-1/attempt-1".into(),
            enabled: true,
            fault_case: None,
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
            aws_request_id: "request-1".into(),
            artifact_prefix: "campaigns/campaign-1/attempt-1".into(),
            enabled: true,
            fault_case: None,
            worker_pid: 42,
            worker_start_ticks: 1234,
            policy: TracePolicy::WORKER_V1,
        };
        assert!(
            validate_trace_request(&TraceControlRequest::Begin(begin.clone()), "campaign-1")
                .is_ok()
        );
        let encoded = serde_json::to_value(TraceControlRequest::Begin(begin.clone())).unwrap();
        assert!(encoded.get("fault_case").is_none());
        let mut legacy = encoded;
        legacy.as_object_mut().unwrap().remove("fault_case");
        let legacy: TraceControlRequest = serde_json::from_value(legacy).unwrap();
        assert!(matches!(
            legacy,
            TraceControlRequest::Begin(TraceBegin {
                fault_case: None,
                ..
            })
        ));
        begin.artifact_prefix = "campaigns/campaign-1/faults/FAULT-TRACE/attempt-1".into();
        begin.fault_case = Some(TraceFault::TraceCap);
        assert!(
            validate_trace_request(&TraceControlRequest::Begin(begin.clone()), "campaign-1")
                .is_ok()
        );
        begin.artifact_prefix = "campaigns/campaign-1/attempt-1".into();
        assert_eq!(
            validate_trace_request(&TraceControlRequest::Begin(begin.clone()), "campaign-1")
                .unwrap_err()
                .to_string(),
            "IPC_TRACE_FAULT_PREFIX_INVALID"
        );
        begin.fault_case = None;
        begin.enabled = false;
        assert!(
            validate_trace_request(&TraceControlRequest::Begin(begin.clone()), "campaign-1")
                .is_ok()
        );
        let mut invalid = begin.clone();
        invalid.aws_request_id.clear();
        assert_eq!(
            validate_trace_request(&TraceControlRequest::Begin(invalid), "campaign-1")
                .unwrap_err()
                .to_string(),
            "IPC_TRACE_REQUEST_ID_INVALID"
        );
        for prefix in [
            "campaigns/other/attempt-1",
            "campaigns/campaign-1/../attempt-1",
            "campaigns/campaign-1//attempt-1",
        ] {
            let mut invalid = begin.clone();
            invalid.artifact_prefix = prefix.into();
            assert_eq!(
                validate_trace_request(&TraceControlRequest::Begin(invalid), "campaign-1")
                    .unwrap_err()
                    .to_string(),
                "IPC_TRACE_ARTIFACT_PREFIX_INVALID"
            );
        }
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
