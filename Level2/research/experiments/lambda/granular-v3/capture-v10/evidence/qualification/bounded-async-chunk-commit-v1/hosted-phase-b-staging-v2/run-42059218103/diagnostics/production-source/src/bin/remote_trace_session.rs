//! Helper-owned remote trace sessions. This prototype shares the existing
//! extension upload channel and SDK runtime; it does not establish a whole
//! helper-process memory bound.
use super::{collector_s3, worker_chunk_ipc, Shared};
use anyhow::{anyhow, bail, Context, Result};
use edinburgh_granular_v3::resources;
use granular_trace::{
    ChunkRecord, ChunkSink, RemoteProducerFinalization, RemoteWriter, RemoteWriterConfig,
    TraceSummary,
};
use serde::Serialize;
use serde_json::Value;
use sha2::{Digest, Sha256};
use std::{
    fs::{self, File, OpenOptions},
    io::{Read, Write},
    os::unix::fs::OpenOptionsExt,
    os::unix::fs::PermissionsExt,
    path::{Path, PathBuf},
    sync::{
        atomic::{AtomicBool, Ordering},
        mpsc, Arc,
    },
    thread,
    time::{Duration, Instant},
};
use telemetry_shared_ring::Ring;

const RING_SLOTS: usize = 4096;
const MAX_CHUNKS: usize = 2048;
const HELPER_ARENA_BYTES: usize = 10 * 1024 * 1024;
const CHUNK_BYTES: usize = 4 * 1024 * 1024;
const CONTROL_BYTES: usize = 12 * 1024 * 1024;
const SINK_BYTES: usize = 64 * 1024;
const FLUSH_INTERVAL_MS: u64 = 1_000;
const TRACE_CAP_FAULT_TOTAL_BYTES: u64 = CHUNK_BYTES as u64 + 1024;
const SPOOL_BYTES: u64 = 512 * 1024 * 1024;
const TOTAL_BYTES: u64 = 16 * 1024 * 1024 * 1024;
#[cfg(test)]
const MAX_PRODUCER_WAIT_MS: u64 = 100;
const ACTIVE_TIMEOUT_MS: u64 = 900_000;
const DRAIN_TIMEOUT_MS: u64 = 90_000;
const FINALIZATION_WAIT_MS: u64 = 90_000;
const MAX_INDEX_BYTES: u64 = 16 * 1024 * 1024;
const MAX_RECEIPT_BYTES: u64 = 512 * 1024;
const MAX_RETAINED_JOURNAL_BYTES: u64 = 16 * 1024 * 1024;
const MAX_RETAINED_LINE_BYTES: usize = 16 * 1024;

fn total_cap_for_fault(fault_case: Option<worker_chunk_ipc::TraceFault>) -> u64 {
    if fault_case == Some(worker_chunk_ipc::TraceFault::TraceCap) {
        TRACE_CAP_FAULT_TOTAL_BYTES
    } else {
        TOTAL_BYTES
    }
}

#[derive(Clone, Debug, PartialEq, Eq)]
struct Identity {
    attempt: String,
    request: String,
    pid: u32,
    start_ticks: u64,
    enabled: bool,
    prefix: String,
    fault_case: Option<worker_chunk_ipc::TraceFault>,
}

struct Session {
    identity: Identity,
    ring: Ring,
    state: String,
    complete: bool,
    error: Option<String>,
    durable_chunks: u32,
    durable_bytes: u64,
    finalization_tx: Option<mpsc::Sender<RemoteProducerFinalization>>,
    unsealed_at_runtime_done: bool,
    finalization_upload: Option<PendingArtifactUpload>,
    finalization_ref: Option<ArtifactRef>,
    writer_rx: mpsc::Receiver<std::io::Result<TraceSummary>>,
    writer_result_seen: bool,
    writer_thread: Option<thread::JoinHandle<()>>,
    sampler: Option<resources::TargetSampler>,
    archive_thread: Option<thread::JoinHandle<()>>,
    sampler_upload_thread: Option<thread::JoinHandle<()>>,
    receipt_thread: Option<thread::JoinHandle<()>>,
    runtime_done: bool,
    terminal_rx: mpsc::Receiver<Result<TraceArtifacts>>,
    terminal_tx: mpsc::Sender<Result<TraceArtifacts>>,
    terminal_started: bool,
    terminal_done: bool,
    trace_artifacts: Option<TraceArtifacts>,
    sampler_rx: mpsc::Receiver<Result<SamplerArtifacts>>,
    sampler_tx: mpsc::Sender<Result<SamplerArtifacts>>,
    sampler_started: bool,
    sampler_done: bool,
    sampler_artifacts: Option<SamplerArtifacts>,
    receipt_rx: mpsc::Receiver<Result<ReceiptOutcome>>,
    receipt_tx: mpsc::Sender<Result<ReceiptOutcome>>,
    receipt_started: bool,
    receipt_done: bool,
    writer_summary: Option<TraceSummary>,
    trace_dir: PathBuf,
    shared: Arc<Shared>,
}

impl Session {
    fn threads_joined(&self) -> bool {
        self.writer_result_seen
            && self.writer_thread.is_none()
            && self.archive_thread.is_none()
            && self.sampler_upload_thread.is_none()
            && self.receipt_thread.is_none()
    }
    fn retirement_ready(&self) -> bool {
        session_can_replace(self.receipt_done, self.threads_joined())
    }
}

fn session_can_replace(receipt_done: bool, all_joined: bool) -> bool {
    receipt_done && all_joined
}

#[derive(Clone, Debug, Serialize)]
struct ArtifactRef {
    key: String,
    bytes: u64,
    sha256: String,
    artifact_reference: String,
}

struct PendingArtifactUpload {
    command: Option<worker_chunk_ipc::ExtensionUploadCommand>,
    ack_rx: mpsc::Receiver<std::io::Result<String>>,
    key: String,
    bytes: u64,
    sha256: String,
    deadline: std::time::Instant,
}

impl PendingArtifactUpload {
    fn new(
        attempt: String,
        path: PathBuf,
        key: String,
        bytes: u64,
        sha256: String,
        deadline: std::time::Instant,
    ) -> Self {
        let (reply, ack_rx) = mpsc::sync_channel(1);
        Self {
            command: Some(worker_chunk_ipc::ExtensionUploadCommand {
                request: worker_chunk_ipc::WorkerUploadRequest::Artifact(
                    worker_chunk_ipc::WorkerArtifactUpload {
                        attempt_id: attempt,
                        path,
                        key: key.clone(),
                        bytes,
                        sha256: sha256.clone(),
                    },
                ),
                reply,
            }),
            ack_rx,
            key,
            bytes,
            sha256,
            deadline,
        }
    }

    fn start(attempt: String, path: PathBuf, key: String, bytes: u64, sha256: String) -> Self {
        Self::new(
            attempt,
            path,
            key,
            bytes,
            sha256,
            std::time::Instant::now() + Duration::from_secs(120),
        )
    }

    /// Make one nonblocking enqueue/ack step. A full queue returns its command
    /// to this object; once accepted, it is never enqueued again.
    fn poll(
        &mut self,
        sender: &mpsc::SyncSender<worker_chunk_ipc::ExtensionUploadCommand>,
    ) -> Option<Result<ArtifactRef>> {
        if let Some(command) = self.command.take() {
            if std::time::Instant::now() >= self.deadline {
                self.command = Some(command);
                return Some(Err(anyhow!("TRACE_FINALIZATION_UPLOAD_QUEUE_TIMEOUT")));
            }
            match sender.try_send(command) {
                Ok(()) => {}
                Err(mpsc::TrySendError::Full(command)) => {
                    self.command = Some(command);
                    return None;
                }
                Err(mpsc::TrySendError::Disconnected(_)) => {
                    return Some(Err(anyhow!("TRACE_FINALIZATION_UPLOAD_QUEUE_DISCONNECTED")));
                }
            }
        }

        // Deadline semantics are based on when this owner observes the ACK.
        // We cannot establish when a buffered ACK reached the channel.
        if std::time::Instant::now() >= self.deadline {
            return Some(Err(anyhow!("TRACE_FINALIZATION_UPLOAD_ACK_TIMEOUT")));
        }

        let acknowledgement = self.ack_rx.try_recv();
        if std::time::Instant::now() >= self.deadline {
            return Some(Err(anyhow!("TRACE_FINALIZATION_UPLOAD_ACK_TIMEOUT")));
        }
        match acknowledgement {
            Ok(Ok(artifact_reference)) => Some(Ok(ArtifactRef {
                key: self.key.clone(),
                bytes: self.bytes,
                sha256: self.sha256.clone(),
                artifact_reference,
            })),
            Ok(Err(error)) => Some(Err(anyhow::Error::from(error))),
            Err(mpsc::TryRecvError::Disconnected) => {
                Some(Err(anyhow!("TRACE_FINALIZATION_UPLOAD_ACK_DISCONNECTED")))
            }
            Err(mpsc::TryRecvError::Empty) => None,
        }
    }
}

#[derive(Clone, Debug, Serialize)]
struct TraceArtifacts {
    complete: bool,
    archive_complete: bool,
    chunks: u32,
    bytes: u64,
    retained_chunks_complete: bool,
    retained_chunk_count: u32,
    collector_s3_status: Value,
    artifacts: Vec<ArtifactRef>,
    errors: Vec<String>,
}

#[derive(Clone, Debug, Serialize)]
struct RetainedChunkRow {
    ordinal: u64,
    original_filename: String,
    expected_bytes: u64,
    expected_sha256: String,
    outcome: String,
    key: Option<String>,
    bucket: Option<String>,
    bytes: Option<u64>,
    sha256: Option<String>,
    artifact_reference: Option<String>,
    matches_index: bool,
}

#[derive(Clone, Debug, Serialize)]
struct SamplerArtifacts {
    complete: bool,
    summary: Value,
    artifact: Option<ArtifactRef>,
    errors: Vec<String>,
}

#[derive(Clone, Debug)]
struct ReceiptOutcome {
    complete: bool,
    final_workspace_cleanup: bool,
    error: Option<String>,
}

struct UploadSink {
    attempt: String,
    prefix: String,
    fault_case: Option<worker_chunk_ipc::TraceFault>,
    sender: mpsc::SyncSender<worker_chunk_ipc::ExtensionUploadCommand>,
}

impl ChunkSink for UploadSink {
    fn persist(&mut self, path: &Path, chunk: &ChunkRecord) -> std::io::Result<String> {
        if self.fault_case == Some(worker_chunk_ipc::TraceFault::CollectorSinkFailure) {
            return Err(std::io::Error::other(
                "FAULT_INJECTED_COLLECTOR_SINK_FAILURE",
            ));
        }
        let key = format!("{}/trace/{}", self.prefix, chunk.filename);
        let (reply, receive) = mpsc::sync_channel(1);
        let deadline = std::time::Instant::now() + Duration::from_secs(120);
        send_upload_until_available(
            &self.sender,
            worker_chunk_ipc::ExtensionUploadCommand {
                request: worker_chunk_ipc::WorkerUploadRequest::Chunk(
                    worker_chunk_ipc::WorkerChunkUpload {
                        attempt_id: self.attempt.clone(),
                        path: path.to_path_buf(),
                        key,
                        chunk: chunk.clone(),
                    },
                ),
                reply,
            },
            deadline,
            "TRACE_CHUNK_UPLOAD_QUEUE_TIMEOUT",
        )?;
        let remaining = deadline.saturating_duration_since(std::time::Instant::now());
        receive.recv_timeout(remaining).map_err(|_| {
            std::io::Error::new(std::io::ErrorKind::TimedOut, "TRACE_CHUNK_UPLOAD_TIMEOUT")
        })?
    }
}

fn writer_completion_after_error(summary_complete: bool, prior_error: Option<&str>) -> bool {
    summary_complete && prior_error.is_none()
}

fn reap_finished(handle: &mut Option<thread::JoinHandle<()>>) -> Result<bool> {
    let Some(current) = handle.as_ref() else { return Ok(false) };
    if !current.is_finished() { return Ok(false) }
    let current = handle.take().expect("finished handle remains present");
    current.join().map_err(|_| anyhow!("TRACE_SESSION_TASK_PANICKED"))?;
    Ok(true)
}

fn writer_result_poll_needed(result_seen: bool) -> bool { !result_seen }

fn poll_writer_result(session: &mut Session) {
    if !writer_result_poll_needed(session.writer_result_seen) { return; }
    match session.writer_rx.try_recv() {
        Ok(Ok(summary)) => {
            session.writer_result_seen = true;
            session.complete = writer_completion_after_error(summary.complete, session.error.as_deref());
            session.durable_chunks = summary.sink_acknowledgements.len() as u32;
            session.durable_bytes = summary.chunks.iter().filter(|chunk| {
                summary.sink_uploads.iter().any(|upload| upload.ordinal == chunk.ordinal
                    && upload.outcome == "ACKNOWLEDGED_AND_DELETED")
            }).map(|chunk| chunk.bytes).sum();
            session.writer_summary = Some(summary);
        }
        Ok(Err(error)) => {
            session.writer_result_seen = true;
            session.complete = false;
            session.state = "incomplete".into();
            session.terminal_done = true;
            session.error = Some(error.to_string());
            session.trace_artifacts = Some(TraceArtifacts {
                complete:false, archive_complete:false, chunks:session.durable_chunks,
                bytes:session.durable_bytes, retained_chunks_complete:false,
                retained_chunk_count:0,
                collector_s3_status:serde_json::json!({"availability":"ERROR","complete":false}),
                artifacts:Vec::new(), errors:vec!["REMOTE_WRITER_FAILED".into()],
            });
        }
        Err(mpsc::TryRecvError::Disconnected) => {
            session.writer_result_seen = true;
            session.complete = false;
            session.state = "incomplete".into();
            session.terminal_done = true;
            session.error.get_or_insert_with(|| "REMOTE_WRITER_RESULT_CHANNEL_CLOSED".into());
            session.trace_artifacts = Some(TraceArtifacts {
                complete:false, archive_complete:false, chunks:session.durable_chunks,
                bytes:session.durable_bytes, retained_chunks_complete:false,
                retained_chunk_count:0,
                collector_s3_status:serde_json::json!({"availability":"ERROR","complete":false}),
                artifacts:Vec::new(), errors:vec!["REMOTE_WRITER_FAILED".into()],
            });
        }
        Err(mpsc::TryRecvError::Empty) => {}
    }
}

fn reap_session_threads(session: &mut Session) {
    if session.writer_result_seen {
        if let Err(error) = reap_finished(&mut session.writer_thread) {
            session.complete = false;
            session.state = "incomplete".into();
            session.error = Some(format!("TRACE_SESSION_writer_JOIN_FAILED: {error}"));
        }
    }
    for (handle, name) in [
        (&mut session.archive_thread, "archive"),
        (&mut session.sampler_upload_thread, "sampler upload"),
    ] {
        if let Err(error) = reap_finished(handle) {
            session.complete = false;
            session.state = "incomplete".into();
            session.error = Some(format!("TRACE_SESSION_{name}_JOIN_FAILED: {error}"));
        }
    }
    if session.receipt_done {
        if let Err(error) = reap_finished(&mut session.receipt_thread) {
            session.complete = false;
            session.state = "incomplete".into();
            session.error = Some(format!("TRACE_SESSION_receipt_JOIN_FAILED: {error}"));
        }
    }
}

fn reap_startup_threads(handles: &mut Vec<thread::JoinHandle<()>>, shared: &Shared) {
    let mut index = 0;
    while index < handles.len() {
        if handles[index].is_finished() {
            let handle = handles.swap_remove(index);
            if handle.join().is_err() {
                shared.error("trace", "TRACE_SESSION_STARTUP_WRITER_PANICKED");
            }
        } else {
            index += 1;
        }
    }
}

fn begin_reap_ready(
    active: &mut Option<Session>,
    startup_threads: &mut Vec<thread::JoinHandle<()>>,
    deadline: Instant,
    stop: &AtomicBool,
    shared: &Shared,
) -> Result<()> {
    loop {
        reap_startup_threads(startup_threads, shared);
        if let Some(session) = active.as_mut() {
            if session.receipt_done {
                poll_writer_result(session);
                reap_session_threads(session);
            }
        }
        let session_pending = active.as_ref().is_some_and(|session| {
            session.receipt_done && !session.retirement_ready()
        });
        if startup_threads.is_empty() && !session_pending { return Ok(()) }
        if stop.load(Ordering::Acquire) || Instant::now() >= deadline {
            bail!("TRACE_SESSION_REAP_DEADLINE")
        }
        thread::sleep(Duration::from_millis(1).min(deadline.saturating_duration_since(Instant::now())));
    }
}

fn shutdown_should_exit(work_pending: bool, deadline_reached: bool) -> bool {
    !work_pending || deadline_reached
}

fn shutdown_pending_work(
    active: &Option<Session>,
    startup_threads: &[thread::JoinHandle<()>],
) -> bool {
    !startup_threads.is_empty()
        || active.as_ref().is_some_and(|session| !session.retirement_ready())
}

fn begin_bounded_shutdown(active: &mut Option<Session>) {
    if let Some(session) = active.as_mut() {
        session.runtime_done = true;
        if session.finalization_tx.is_some() {
            mark_missing_producer_control(&session.ring);
            session.finalization_tx.take();
            session.unsealed_at_runtime_done = true;
            session.complete = false;
            session.error = Some("REMOTE_PRODUCER_UNSEALED_AT_SHUTDOWN".into());
            if session.state == "ready" {
                session.state = "draining".into();
            }
        }
    }
}

fn record_shutdown_deadline(
    active: &mut Option<Session>,
    startup_threads: &[thread::JoinHandle<()>],
    shared: &Shared,
) {
    let startup = startup_threads.iter().filter(|handle| !handle.is_finished()).count();
    let (owned, lifecycle_pending) = active.as_mut().map_or((0, false), |session| {
        let owned = usize::from(session.writer_thread.is_some())
            + usize::from(session.archive_thread.is_some())
            + usize::from(session.sampler_upload_thread.is_some())
            + usize::from(session.receipt_thread.is_some());
        let lifecycle_pending = !session.retirement_ready();
        session.complete = false;
        session.state = "incomplete".into();
        session.error = Some("TRACE_SESSION_SHUTDOWN_DEADLINE_UNJOINED".into());
        (owned, lifecycle_pending)
    });
    shared.error(
        "trace",
        format!(
            "TRACE_SESSION_SHUTDOWN_DEADLINE_UNJOINED_THREADS startup={} session={} lifecycle_pending={}",
            startup, owned, lifecycle_pending
        ),
    );
}

pub fn run(
    commands: mpsc::Receiver<worker_chunk_ipc::TraceControlCommand>,
    runtime_done: mpsc::Receiver<String>,
    uploads: mpsc::SyncSender<worker_chunk_ipc::ExtensionUploadCommand>,
    stop: Arc<AtomicBool>,
    shared: Arc<Shared>,
) {
    let mut active: Option<Session> = None;
    let mut startup_threads = Vec::<thread::JoinHandle<()>>::new();
    let mut shutdown_deadline = None;
    loop {
        if shutdown_deadline.is_none() && stop.load(Ordering::Acquire) {
            begin_bounded_shutdown(&mut active);
            shutdown_deadline = Some(Instant::now() + shared.deadline_remaining());
        }
        reap_startup_threads(&mut startup_threads, &shared);
        while let Ok(request_id) = runtime_done.try_recv() {
            if let Some(session) = active.as_mut() {
                if session.identity.request == request_id {
                    session.runtime_done = true;
                    if session.finalization_tx.is_some() {
                        mark_missing_producer_control(&session.ring);
                        session.finalization_tx.take();
                        session.unsealed_at_runtime_done = true;
                        session.complete = false;
                        session.error = Some("REMOTE_PRODUCER_UNSEALED_AT_RUNTIME_DONE".into());
                        if session.state == "ready" {
                            session.state = "draining".into();
                        }
                    }
                }
            }
        }
        if let Some(session) = active.as_mut() {
            poll_writer_result(session);
            if let Some(mut pending) = session.finalization_upload.take() {
                match pending.poll(&uploads) {
                    None => session.finalization_upload = Some(pending),
                    Some(Ok(reference)) => session.finalization_ref = Some(reference),
                    Some(Err(error)) => {
                        let message = bounded_text(&error.to_string(), 1024);
                        session.error = Some(message.clone());
                        session.complete = false;
                        session.state = "incomplete".into();
                        session.terminal_done = true;
                        session.trace_artifacts = Some(TraceArtifacts {
                            complete: false,
                            archive_complete: false,
                            chunks: session.durable_chunks,
                            bytes: session.durable_bytes,
                            retained_chunks_complete: false,
                            retained_chunk_count: 0,
                            collector_s3_status: serde_json::json!({"availability":"ERROR","complete":false}),
                            artifacts: Vec::new(),
                            errors: vec!["TRACE_FINALIZATION_UPLOAD_FAILED".into(), message],
                        });
                    }
                }
            }
            if !session.terminal_started && !session.terminal_done {
                if let Some(summary) = session.writer_summary.take() {
                    if session.finalization_ref.is_some() || session.unsealed_at_runtime_done {
                        let finalization_ref = session.finalization_ref.clone();
                        start_trace_artifacts(session, summary, finalization_ref, uploads.clone());
                    } else {
                        session.writer_summary = Some(summary);
                    }
                }
            }
            if session.terminal_started && !session.terminal_done {
                if let Ok(result) = session.terminal_rx.try_recv() {
                    session.terminal_done = true;
                    match result {
                        Ok(artifacts) => {
                            session.complete &= artifacts.complete;
                            session.durable_chunks = artifacts.chunks;
                            session.durable_bytes = artifacts.bytes;
                            session.state = if session.complete {
                                "complete"
                            } else {
                                "incomplete"
                            }
                            .into();
                            session.trace_artifacts = Some(artifacts);
                        }
                        Err(error) => {
                            let message = error.to_string();
                            session.complete = false;
                            session.error = Some(message.clone());
                            session.state = "incomplete".into();
                            session.trace_artifacts = Some(TraceArtifacts {
                                complete: false,
                                archive_complete: false,
                                chunks: session.durable_chunks,
                                bytes: session.durable_bytes,
                                retained_chunks_complete: false,
                                retained_chunk_count: 0,
                                collector_s3_status: serde_json::json!({
                                    "availability":"ERROR",
                                    "complete":false
                                }),
                                artifacts: session.finalization_ref.iter().cloned().collect(),
                                errors: vec!["TRACE_ARTIFACT_ARCHIVE_FAILED".into(), message],
                            });
                        }
                    }
                }
            }
            if session.runtime_done && session.terminal_done && !session.sampler_started {
                if let Some(sampler) = session.sampler.take() {
                    start_sampler_upload(session, sampler, uploads.clone());
                }
            }
            if session.sampler_started && !session.sampler_done {
                if let Ok(result) = session.sampler_rx.try_recv() {
                    session.sampler_done = true;
                    match result {
                        Ok(artifacts) => session.sampler_artifacts = Some(artifacts),
                        Err(error) => {
                            let message = error.to_string();
                            session.error = Some(message.clone());
                            session.sampler_artifacts = Some(SamplerArtifacts {
                                complete: false,
                                summary: serde_json::json!({"availability":"ERROR"}),
                                artifact: None,
                                errors: vec![message],
                            });
                        }
                    }
                }
            }
            if session.runtime_done
                && session.terminal_done
                && session.sampler_done
                && !session.receipt_started
            {
                if let (Some(trace), Some(sampler)) = (
                    session.trace_artifacts.clone(),
                    session.sampler_artifacts.clone(),
                ) {
                    if !receipt_would_cleanup(&trace, &sampler)
                        || (session.writer_result_seen && session.writer_thread.is_none())
                    {
                        start_receipt(session, trace, sampler, uploads.clone());
                    }
                }
            }
            if session.receipt_started && !session.receipt_done {
                match session.receipt_rx.try_recv() {
                    Ok(result) => match result {
                        Ok(outcome) => {
                            if let Some(error) = outcome.error {
                                session.error = Some(error);
                            }
                            session.shared.update(|status| {
                                if status.helper_capture_archived_requests.len() == 32 {
                                    status.helper_capture_archived_requests.remove(0);
                                }
                                if !status
                                    .helper_capture_archived_requests
                                    .contains(&session.identity.request)
                                {
                                    status
                                        .helper_capture_archived_requests
                                        .push(session.identity.request.clone());
                                }
                                if !outcome.complete
                                    && !status
                                        .helper_capture_incomplete_requests
                                        .contains(&session.identity.request)
                                {
                                    if status.helper_capture_incomplete_requests.len() == 32 {
                                        status.helper_capture_incomplete_requests.remove(0);
                                    }
                                    status
                                        .helper_capture_incomplete_requests
                                        .push(session.identity.request.clone());
                                }
                                if outcome.complete
                                    && !status
                                        .helper_capture_complete_requests
                                        .contains(&session.identity.request)
                                {
                                    if status.helper_capture_complete_requests.len() == 32 {
                                        status.helper_capture_complete_requests.remove(0);
                                    }
                                    status
                                        .helper_capture_complete_requests
                                        .push(session.identity.request.clone());
                                }
                            });
                            let _ = outcome.final_workspace_cleanup;
                            session.receipt_done = true;
                        }
                        Err(error) => {
                            session.error = Some(error.to_string());
                            session.receipt_done = true;
                        }
                    },
                    Err(mpsc::TryRecvError::Empty) => {}
                    Err(mpsc::TryRecvError::Disconnected) => {
                        session.error = Some("TRACE_RECEIPT_CHANNEL_CLOSED".into());
                        session.receipt_done = true;
                    }
                }
            }
            reap_session_threads(session);
        }
        if shutdown_deadline.is_some() {
            while let Ok(command) = commands.try_recv() {
                let _ = command.reply.send(Err(std::io::Error::other(
                    "TRACE_SESSION_SHUTDOWN",
                )));
            }
            let pending = shutdown_pending_work(&active, &startup_threads);
            let deadline_reached = shutdown_deadline.is_some_and(|deadline| Instant::now() >= deadline);
            if shutdown_should_exit(pending, deadline_reached) {
                if pending {
                    record_shutdown_deadline(&mut active, &startup_threads, &shared);
                }
                break;
            }
            thread::sleep(Duration::from_millis(20).min(
                shutdown_deadline.unwrap().saturating_duration_since(Instant::now()),
            ));
        } else {
            match commands.recv_timeout(Duration::from_millis(20)) {
                Ok(command) => {
                    let deadline = command.deadline;
                    let is_begin = matches!(&command.request, worker_chunk_ipc::TraceControlRequest::Begin(_));
                    let prior_ready = if is_begin {
                        begin_reap_ready(&mut active, &mut startup_threads, deadline, &stop, &shared)
                    } else { Ok(()) };
                    let result = prior_ready.and_then(|()| handle(
                        &mut active,
                        command.request,
                        uploads.clone(),
                        shared.clone(),
                        &mut startup_threads,
                    )).map_err(std::io::Error::other);
                    let _ = command.reply.send(result);
                }
                Err(mpsc::RecvTimeoutError::Timeout) => {}
                Err(mpsc::RecvTimeoutError::Disconnected) => {
                    begin_bounded_shutdown(&mut active);
                    shutdown_deadline = Some(Instant::now() + shared.deadline_remaining());
                }
            }
        }
    }
}

fn handle(
    active: &mut Option<Session>,
    request: worker_chunk_ipc::TraceControlRequest,
    uploads: mpsc::SyncSender<worker_chunk_ipc::ExtensionUploadCommand>,
    shared: Arc<Shared>,
    startup_threads: &mut Vec<thread::JoinHandle<()>>,
) -> Result<worker_chunk_ipc::TraceControlReply> {
    use worker_chunk_ipc::TraceControlRequest as Request;
    match request {
        Request::Begin(begin) => {
            worker_chunk_ipc::validate_trace_fault_prefix(
                &begin.artifact_prefix,
                begin.fault_case,
            )?;
            let identity = Identity {
                attempt: begin.attempt_id.clone(),
                request: begin.aws_request_id.clone(),
                pid: begin.worker_pid,
                start_ticks: begin.worker_start_ticks,
                enabled: begin.enabled,
                prefix: begin.artifact_prefix.clone(),
                fault_case: begin.fault_case,
            };
            if let Some(session) = active.as_ref() {
                if session.identity == identity {
                    return Ok(reply(session));
                }
                if !session.retirement_ready() {
                    bail!("TRACE_SESSION_ALREADY_ACTIVE")
                }
            }
            if !startup_threads.is_empty() { bail!("TRACE_SESSION_ALREADY_ACTIVE") }
            *active = None;
            let actual = resources::discover_target_identity(begin.worker_pid)?;
            if actual.start_ticks != begin.worker_start_ticks {
                bail!("TRACE_WORKER_IDENTITY_MISMATCH")
            }
            let work = PathBuf::from(format!("/tmp/harsh-granular-v3-{}", begin.attempt_id));
            ensure_private_dir(&work)?;
            let trace = work.join("trace");
            ensure_private_dir(&trace)?;
            let ring_path = trace.join("ring.bin");
            let ring = unsafe { Ring::create(&ring_path, RING_SLOTS as u32) }
                .context("TRACE_RING_CREATE_FAILED")?;
            let (final_tx, final_rx) = mpsc::channel();
            let (writer_tx, writer_rx) = mpsc::channel();
            let (ready_tx, ready_rx) = mpsc::sync_channel(1);
            let writer_trace = trace.clone();
            let config = RemoteWriterConfig {
                invocation_id: begin.attempt_id.clone(),
                enabled: begin.enabled,
                helper_arena_bytes: HELPER_ARENA_BYTES,
                chunk_bytes: CHUNK_BYTES,
                control_reserve_bytes: CONTROL_BYTES,
                sink_reserve_bytes: SINK_BYTES,
                spool_cap_bytes: SPOOL_BYTES,
                total_cap_bytes: total_cap_for_fault(begin.fault_case),
                max_chunks: MAX_CHUNKS,
                flush_interval_ms: FLUSH_INTERVAL_MS,
                drain_timeout_ms: DRAIN_TIMEOUT_MS,
                active_timeout_ms: ACTIVE_TIMEOUT_MS,
                finalization_wait_ms: FINALIZATION_WAIT_MS,
                thread_cpu: true,
            };
            let writer = RemoteWriter::new(ring.clone(), config)?;
            let effective_chunks = writer.effective_chunk_capacity(true);
            if effective_chunks < MAX_CHUNKS {
                bail!(
                    "TRACE_CHUNK_INDEX_CAPACITY_TOO_SMALL: effective={effective_chunks} required={MAX_CHUNKS}"
                );
            }
            let target_path = trace.join("target-process.jsonl");
            let sampler = resources::TargetSampler::start_for_target(target_path, actual)?;
            let sink = UploadSink {
                attempt: begin.attempt_id.clone(),
                prefix: begin.artifact_prefix.clone(),
                fault_case: begin.fault_case,
                sender: uploads,
            };
            let writer_thread = thread::Builder::new()
                .name("remote-trace-writer".into())
                .stack_size(512 * 1024)
                .spawn(move || {
                    let ready_result = writer.run_with_ready(
                        final_rx,
                        &writer_trace,
                        Some(Box::new(sink)),
                        ready_tx,
                    );
                    let _ = writer_tx.send(ready_result);
                })?;
            match ready_rx.recv_timeout(Duration::from_secs(10)) {
                Ok(Ok(())) => {}
                Ok(Err(error)) => {
                    startup_threads.push(writer_thread);
                    bail!("TRACE_WRITER_NOT_READY: {error}")
                }
                Err(error) => match writer_rx.recv_timeout(Duration::from_millis(100)) {
                    Ok(Err(writer_error)) => {
                        startup_threads.push(writer_thread);
                        bail!("TRACE_WRITER_START_FAILED: {writer_error:#}")
                    }
                    Ok(Ok(_)) => {
                        startup_threads.push(writer_thread);
                        bail!("TRACE_WRITER_EXITED_BEFORE_READY")
                    }
                    Err(_) => {
                        startup_threads.push(writer_thread);
                        bail!("TRACE_WRITER_READY_TIMEOUT: {error}")
                    }
                },
            }
            let mut writer_thread = Some(writer_thread);
            let (terminal_tx, terminal_rx) = mpsc::channel();
            let (sampler_tx, sampler_rx) = mpsc::channel();
            let (receipt_tx, receipt_rx) = mpsc::channel();
            *active = Some(Session {
                identity,
                ring,
                state: "ready".into(),
                complete: false,
                error: None,
                durable_chunks: 0,
                durable_bytes: 0,
                finalization_tx: Some(final_tx),
                unsealed_at_runtime_done: false,
                finalization_upload: None,
                finalization_ref: None,
                writer_rx,
                writer_result_seen: false,
                writer_thread: writer_thread.take(),
                sampler: Some(sampler),
                archive_thread: None,
                sampler_upload_thread: None,
                receipt_thread: None,
                runtime_done: false,
                terminal_rx,
                terminal_tx,
                terminal_started: false,
                terminal_done: false,
                trace_artifacts: None,
                sampler_rx,
                sampler_tx,
                sampler_started: false,
                sampler_done: false,
                sampler_artifacts: None,
                receipt_rx,
                receipt_tx,
                receipt_started: false,
                receipt_done: false,
                trace_dir: trace,
                writer_summary: None,
                shared,
            });
            Ok(reply(active.as_ref().unwrap()))
        }
        Request::Seal(seal) => {
            let session = active.as_mut().context("TRACE_SESSION_NOT_STARTED")?;
            verify_identity(
                session,
                &seal.attempt_id,
                seal.worker_pid,
                seal.worker_start_ticks,
            )?;
            if session.state == "draining"
                || session.state == "complete"
                || session.state == "incomplete"
            {
                return Ok(reply(session));
            }
            let finalization = read_finalization(
                &session.trace_dir,
                &seal.finalization_path,
                seal.bytes,
                &seal.sha256,
            )?;
            validate_finalization(&session.identity, &finalization)?;
            let final_path = session.trace_dir.join("finalization.json");
            let key = format!("{}/trace/finalization.json", session.identity.prefix);
            session.finalization_upload = Some(PendingArtifactUpload::start(
                session.identity.attempt.clone(),
                final_path,
                key,
                u64::from(seal.bytes),
                seal.sha256.clone(),
            ));
            session
                .finalization_tx
                .take()
                .context("TRACE_FINALIZATION_ALREADY_SENT")?
                .send(finalization)
                .map_err(|_| anyhow!("TRACE_WRITER_CLOSED"))?;
            session.state = "draining".into();
            Ok(reply(session))
        }
        Request::Status(status) => {
            let session = active.as_ref().context("TRACE_SESSION_NOT_STARTED")?;
            verify_identity(
                session,
                &status.attempt_id,
                status.worker_pid,
                status.worker_start_ticks,
            )?;
            Ok(reply(session))
        }
    }
}

fn start_trace_artifacts(
    session: &mut Session,
    summary: TraceSummary,
    finalization_ref: Option<ArtifactRef>,
    uploads: mpsc::SyncSender<worker_chunk_ipc::ExtensionUploadCommand>,
) {
    session.terminal_started = true;
    let trace = session.trace_dir.clone();
    let attempt = session.identity.attempt.clone();
    let request = session.identity.request.clone();
    let prefix = session.identity.prefix.clone();
    let fault_case = session.identity.fault_case;
    let tx = session.terminal_tx.clone();
    let spawn_failure_tx = tx.clone();
    let spawn_result = thread::Builder::new()
        .name("remote-trace-artifact-archive".into())
        .stack_size(512 * 1024)
        .spawn(move || {
            let result = (|| -> Result<TraceArtifacts> {
                let has_finalization = finalization_ref.is_some();
                let mut artifacts = Vec::new();
                if let Some(finalization_ref) = finalization_ref {
                    artifacts.push(finalization_ref);
                }
                let (index_bytes, index_hash) =
                    hash_file(&trace.join("trace-index.json"), MAX_INDEX_BYTES)?;
                let index_ref = upload_artifact(
                    &uploads,
                    &attempt,
                    trace.join("trace-index.json"),
                    format!("{prefix}/trace/trace-index.json"),
                    index_bytes,
                    index_hash.clone(),
                )?;
                artifacts.push(ArtifactRef {
                    key: format!("{prefix}/trace/trace-index.json"),
                    bytes: index_bytes,
                    sha256: index_hash,
                    artifact_reference: index_ref,
                });

                for filename in ["chunks.jsonl", "uploads.jsonl", "collector-s3.jsonl"] {
                    ensure_durable_journal(&trace.join(filename))?;
                }
                for filename in ["chunks.jsonl", "uploads.jsonl", "collector-s3.jsonl"] {
                    let path = trace.join(filename);
                    let (bytes, sha256) = hash_file(&path, 16 * 1024 * 1024)?;
                    let key = format!("{prefix}/trace/{filename}");
                    let reference = upload_artifact(
                        &uploads,
                        &attempt,
                        path,
                        key.clone(),
                        bytes,
                        sha256.clone(),
                    )?;
                    artifacts.push(ArtifactRef {
                        key,
                        bytes,
                        sha256,
                        artifact_reference: reference,
                    });
                }
                let retained_path = trace.join("retained-chunks.jsonl");
                let (retained_chunks_complete, retained_chunk_count) = write_retained_chunks(
                    &trace,
                    &retained_path,
                    &prefix,
                    &attempt,
                    &summary,
                    &uploads,
                )?;
                let (retained_bytes, retained_sha256) =
                    hash_file(&retained_path, MAX_RETAINED_JOURNAL_BYTES)?;
                let retained_key = format!("{prefix}/trace/retained-chunks.jsonl");
                let retained_reference = upload_artifact(
                    &uploads,
                    &attempt,
                    retained_path,
                    retained_key.clone(),
                    retained_bytes,
                    retained_sha256.clone(),
                )?;
                artifacts.push(ArtifactRef {
                    key: retained_key,
                    bytes: retained_bytes,
                    sha256: retained_sha256,
                    artifact_reference: retained_reference,
                });
                let collector_s3_status = collector_s3::journal_status(
                    &trace.join("collector-s3.jsonl"),
                    Some(summary.chunks.len()),
                )?;
                let collector_complete = collector_s3_status["complete"].as_bool().unwrap_or(false);
                let chunks = summary.sink_acknowledgements.len() as u32;
                let bytes = summary
                    .chunks
                    .iter()
                    .filter(|chunk| {
                        summary.sink_uploads.iter().any(|upload| {
                            upload.ordinal == chunk.ordinal
                                && upload.outcome == "ACKNOWLEDGED_AND_DELETED"
                        })
                    })
                    .map(|chunk| chunk.bytes)
                    .sum();
                let complete = summary.complete
                    && collector_complete
                    && chunks == summary.chunks.len() as u32
                    && has_finalization;
                let archive_complete = retained_chunks_complete
                    && has_required_trace_payload_archives(&artifacts, complete);
                let manifest = serde_json::json!({
                    "schema_version": 1,
                    "attempt_id": attempt.clone(),
                    "aws_request_id": request.clone(),
                    "artifact_prefix": prefix.clone(),
                    "fault_case": fault_case.map(worker_chunk_ipc::TraceFault::as_str),
                    "trace_complete": complete,
                    "archive_complete": archive_complete,
                    "retained_chunks_complete": retained_chunks_complete,
                    "retained_chunk_count": retained_chunk_count,
                    "producer_finalization_available": has_finalization,
                    "collector_s3_status": collector_s3_status,
                    "artifacts": artifacts,
                });
                let manifest_path = trace.join("helper-trace-artifacts.json");
                write_json_new(&manifest_path, &manifest)?;
                let (manifest_bytes, manifest_hash) = hash_file(&manifest_path, 4 * 1024 * 1024)?;
                let manifest_key = format!("{prefix}/trace/helper-trace-artifacts.json");
                let manifest_ref = upload_artifact(
                    &uploads,
                    &attempt,
                    manifest_path,
                    manifest_key.clone(),
                    manifest_bytes,
                    manifest_hash.clone(),
                )?;
                let manifest_uploaded = !manifest_ref.is_empty();
                artifacts.push(ArtifactRef {
                    key: manifest_key,
                    bytes: manifest_bytes,
                    sha256: manifest_hash,
                    artifact_reference: manifest_ref,
                });
                Ok(TraceArtifacts {
                    complete,
                    archive_complete: archive_complete && manifest_uploaded,
                    chunks,
                    bytes,
                    retained_chunks_complete,
                    retained_chunk_count,
                    collector_s3_status,
                    artifacts,
                    errors: {
                        let mut errors = summary.failure_reasons.clone();
                        if !collector_complete {
                            errors.push("COLLECTOR_S3_JOURNAL_INCOMPLETE".into());
                        }
                        if !has_finalization {
                            errors.push("REMOTE_FINALIZATION_UNAVAILABLE".into());
                        }
                        if !retained_chunks_complete {
                            errors.push("RETAINED_CHUNK_ARCHIVE_INCOMPLETE".into());
                        }
                        errors
                    },
                })
            })();
            let _ = tx.send(result);
        });
    match spawn_result {
        Ok(handle) => session.archive_thread = Some(handle),
        Err(error) => { let _ = spawn_failure_tx.send(Err(anyhow!(
            "TRACE_ARTIFACT_ARCHIVE_THREAD_SPAWN_FAILED: {error}"
        ))); }
    }
}

fn start_sampler_upload(
    session: &mut Session,
    sampler: resources::TargetSampler,
    uploads: mpsc::SyncSender<worker_chunk_ipc::ExtensionUploadCommand>,
) {
    session.sampler_started = true;
    let trace = session.trace_dir.clone();
    let attempt = session.identity.attempt.clone();
    let prefix = session.identity.prefix.clone();
    let tx = session.sampler_tx.clone();
    let spawn_failure_tx = tx.clone();
    let spawn_result = thread::Builder::new()
        .name("remote-trace-sampler-upload".into())
        .stack_size(512 * 1024)
        .spawn(move || {
            let result = (|| -> Result<SamplerArtifacts> {
                let summary = sampler
                    .finish()
                    .map_err(|error| anyhow!("TARGET_SAMPLER_FINISH_FAILED: {error}"))?;
                let complete = summary["complete"].as_bool().unwrap_or(false);
                let path = trace.join("target-process.jsonl");
                let (bytes, sha256) = hash_file(&path, 64 * 1024 * 1024)?;
                let key = format!("{prefix}/trace/target-process.jsonl");
                let reference =
                    upload_artifact(&uploads, &attempt, path, key.clone(), bytes, sha256.clone())?;
                Ok(SamplerArtifacts {
                    complete,
                    summary,
                    artifact: Some(ArtifactRef {
                        key,
                        bytes,
                        sha256,
                        artifact_reference: reference,
                    }),
                    errors: Vec::new(),
                })
            })();
            let _ = tx.send(result);
        });
    match spawn_result {
        Ok(handle) => session.sampler_upload_thread = Some(handle),
        Err(error) => { let _ = spawn_failure_tx.send(Err(anyhow!(
            "TRACE_SAMPLER_UPLOAD_THREAD_SPAWN_FAILED: {error}"
        ))); }
    }
}

fn receipt_cleanup_allowed(
    writer_joined: bool,
    archive_complete: bool,
    trace_complete: bool,
    resources_complete: bool,
) -> bool {
    writer_joined && archive_complete && trace_complete && resources_complete
}

fn receipt_would_cleanup(trace: &TraceArtifacts, sampler: &SamplerArtifacts) -> bool {
    let trace_complete = trace.complete;
    let resources_complete = sampler.complete && sampler.artifact.is_some();
    let archive_complete = trace.archive_complete
        && has_required_trace_archives(&trace.artifacts, trace_complete)
        && sampler.artifact.as_ref().is_some_and(|artifact| {
            artifact.key.ends_with("/trace/target-process.jsonl")
        });
    archive_complete && trace_complete && resources_complete
}

fn start_receipt(
    session: &mut Session,
    trace: TraceArtifacts,
    sampler: SamplerArtifacts,
    uploads: mpsc::SyncSender<worker_chunk_ipc::ExtensionUploadCommand>,
) {
    session.receipt_started = true;
    let identity = session.identity.clone();
    let writer_joined = session.writer_result_seen && session.writer_thread.is_none();
    let trace_dir = session.trace_dir.clone();
    let tx = session.receipt_tx.clone();
    let spawn_failure_tx = tx.clone();
    let spawn_result = thread::Builder::new()
        .name("remote-trace-receipt".into())
        .stack_size(512 * 1024)
        .spawn(move || {
            let result = (|| -> Result<ReceiptOutcome> {
                let mut artifacts = trace.artifacts.clone();
                if let Some(resource) = sampler.artifact.clone() { artifacts.push(resource); }
                let trace_complete = trace.complete;
                let resources_complete = sampler.complete && sampler.artifact.is_some();
                let archive_complete = trace.archive_complete
                    && has_required_trace_archives(&trace.artifacts, trace_complete)
                    && sampler.artifact.as_ref().is_some_and(|artifact| {
                        artifact.key.ends_with("/trace/target-process.jsonl")
                    });
                let mut cleanup = false;
                let mut errors = trace.errors.clone();
                errors.extend(sampler.errors.clone());
                if !trace_complete { errors.push("TRACE_CAPTURE_INCOMPLETE".into()); }
                if !resources_complete { errors.push("RESOURCE_CAPTURE_INCOMPLETE".into()); }
                if artifacts.len() > 64 { bail!("TRACE_RECEIPT_ARTIFACT_LIMIT_EXCEEDED") }
                if receipt_cleanup_allowed(writer_joined, archive_complete, trace_complete, resources_complete) {
                    let work = trace_dir.parent().context("trace directory has no attempt parent")?;
                    match fs::remove_dir_all(work) {
                        Ok(()) => cleanup = true,
                        Err(error) => { errors.push(format!("WORKSPACE_CLEANUP_FAILED: {error}")); }
                    }
                }
                let receipt_path = PathBuf::from("/tmp/granular-correlations").join(format!("{}.helper-capture.json", identity.request));
                let receipt = serde_json::json!({
                    "schema_version": 1,
                    "status": if trace_complete && resources_complete && archive_complete && cleanup { "COMPLETE" } else { "INCOMPLETE" },
                    "attempt_id": identity.attempt.clone(),
                    "aws_request_id": identity.request.clone(),
                    "worker_pid": identity.pid,
                    "worker_start_ticks": identity.start_ticks,
                    "artifact_prefix": identity.prefix.clone(),
                    "trace_complete": trace_complete,
                    "resources_complete": resources_complete,
                    "archive_complete": archive_complete,
                    "final_workspace_cleanup": cleanup,
                    "trace_index": artifacts.iter().find(|a| a.key.ends_with("/trace/trace-index.json")),
                    "producer_finalization": artifacts.iter().find(|a| a.key.ends_with("/trace/finalization.json")),
                    "target_process": sampler.artifact,
                    "sampler_summary": sampler.summary,
                    "collector_s3_status": trace.collector_s3_status,
                    "retained_chunks_complete": trace.retained_chunks_complete,
                    "retained_chunk_count": trace.retained_chunk_count,
                    "retained_chunks": artifacts.iter().find(|a| a.key.ends_with("/trace/retained-chunks.jsonl")),
                    "artifacts": artifacts,
                    "errors": errors,
                });
                write_correlations_json_new(&receipt_path, &receipt)?;
                let (receipt_bytes, receipt_hash) = hash_file(&receipt_path, MAX_RECEIPT_BYTES)?;
                let receipt_key = format!("{}/trace/helper-capture-receipt.json", identity.prefix);
                upload_artifact(&uploads, &identity.attempt, receipt_path, receipt_key, receipt_bytes, receipt_hash)?;
                Ok(ReceiptOutcome {
                    complete: archive_complete
                        && trace_complete
                        && resources_complete
                        && cleanup,
                    final_workspace_cleanup: cleanup,
                    error: None,
                })
            })();
            let _ = tx.send(result);
        });
    match spawn_result {
        Ok(handle) => session.receipt_thread = Some(handle),
        Err(error) => { let _ = spawn_failure_tx.send(Err(anyhow!("TRACE_RECEIPT_THREAD_SPAWN_FAILED: {error}"))); }
    }
}

fn upload_artifact(
    sender: &mpsc::SyncSender<worker_chunk_ipc::ExtensionUploadCommand>,
    attempt: &str,
    path: PathBuf,
    key: String,
    bytes: u64,
    sha256: String,
) -> Result<String> {
    let (reply, rx) = mpsc::sync_channel(1);
    let deadline = std::time::Instant::now() + Duration::from_secs(120);
    send_upload_until_available(
        sender,
        worker_chunk_ipc::ExtensionUploadCommand {
            request: worker_chunk_ipc::WorkerUploadRequest::Artifact(
                worker_chunk_ipc::WorkerArtifactUpload {
                    attempt_id: attempt.into(),
                    path,
                    key,
                    bytes,
                    sha256,
                },
            ),
            reply,
        },
        deadline,
        "TRACE_ARTIFACT_UPLOAD_QUEUE_TIMEOUT",
    )
    .map_err(anyhow::Error::from)?;
    let remaining = deadline.saturating_duration_since(std::time::Instant::now());
    Ok(rx
        .recv_timeout(remaining)
        .context("TRACE_ARTIFACT_UPLOAD_TIMEOUT")??)
}

fn send_upload_until_available(
    sender: &mpsc::SyncSender<worker_chunk_ipc::ExtensionUploadCommand>,
    mut command: worker_chunk_ipc::ExtensionUploadCommand,
    deadline: std::time::Instant,
    timeout_code: &'static str,
) -> std::io::Result<()> {
    loop {
        let remaining = deadline.saturating_duration_since(std::time::Instant::now());
        if remaining.is_zero() {
            return Err(std::io::Error::new(
                std::io::ErrorKind::TimedOut,
                timeout_code,
            ));
        }
        match sender.try_send(command) {
            Ok(()) => return Ok(()),
            Err(mpsc::TrySendError::Disconnected(_)) => {
                return Err(std::io::Error::new(
                    std::io::ErrorKind::BrokenPipe,
                    "TRACE_UPLOAD_CHANNEL_CLOSED",
                ));
            }
            Err(mpsc::TrySendError::Full(returned)) => command = returned,
        }
        thread::sleep(remaining.min(Duration::from_millis(1)));
    }
}

fn write_retained_chunks(
    trace_dir: &Path,
    journal_path: &Path,
    prefix: &str,
    attempt: &str,
    summary: &TraceSummary,
    uploads: &mpsc::SyncSender<worker_chunk_ipc::ExtensionUploadCommand>,
) -> Result<(bool, u32)> {
    let mut file = OpenOptions::new()
        .write(true)
        .create_new(true)
        .mode(0o600)
        .custom_flags(libc::O_NOFOLLOW | libc::O_CLOEXEC)
        .open(journal_path)?;
    let mut cap = CappedWriter {
        file: &mut file,
        written: 0,
        cap: MAX_RETAINED_JOURNAL_BYTES,
    };
    let mut complete = summary.chunks.len() <= MAX_CHUNKS;
    let mut count = 0u32;
    for chunk in summary.chunks.iter().take(MAX_CHUNKS) {
        count = count.saturating_add(1);
        if chunk.filename != format!("chunk-{:08}.gtrace", chunk.ordinal) {
            complete = false;
        }
        let path = trace_dir.join(&chunk.filename);
        let row = match hash_file(&path, CHUNK_BYTES as u64) {
            Ok((bytes, sha256)) => {
                let matches_index = bytes == chunk.bytes && sha256 == chunk.sha256;
                let key = format!(
                    "{prefix}/trace/retained-chunks/{:08}-{sha256}.gtrace",
                    chunk.ordinal
                );
                match upload_artifact(uploads, attempt, path, key.clone(), bytes, sha256.clone()) {
                    Ok(artifact_reference) => {
                        let bucket = serde_json::from_str::<Value>(&artifact_reference)
                            .ok()
                            .and_then(|value| value["bucket"].as_str().map(str::to_owned));
                        RetainedChunkRow {
                            ordinal: chunk.ordinal,
                            original_filename: chunk.filename.clone(),
                            expected_bytes: chunk.bytes,
                            expected_sha256: chunk.sha256.clone(),
                            outcome: "RETAINED_UPLOAD".into(),
                            key: Some(key),
                            bucket,
                            bytes: Some(bytes),
                            sha256: Some(sha256),
                            artifact_reference: Some(artifact_reference),
                            matches_index,
                        }
                    }
                    Err(error) => {
                        complete = false;
                        RetainedChunkRow {
                            ordinal: chunk.ordinal,
                            original_filename: chunk.filename.clone(),
                            expected_bytes: chunk.bytes,
                            expected_sha256: chunk.sha256.clone(),
                            outcome: format!(
                                "RETAINED_UPLOAD_FAILED: {}",
                                bounded_text(&error.to_string(), 512)
                            ),
                            key: Some(key),
                            bucket: None,
                            bytes: Some(bytes),
                            sha256: Some(sha256),
                            artifact_reference: None,
                            matches_index,
                        }
                    }
                }
            }
            Err(error) => {
                if let Some((key, bucket, bytes, sha256, artifact_reference)) =
                    original_acknowledgement(summary, prefix, chunk)
                {
                    RetainedChunkRow {
                        ordinal: chunk.ordinal,
                        original_filename: chunk.filename.clone(),
                        expected_bytes: chunk.bytes,
                        expected_sha256: chunk.sha256.clone(),
                        outcome: "ORIGINAL_ACKNOWLEDGED".into(),
                        key: Some(key),
                        bucket: Some(bucket),
                        bytes: Some(bytes),
                        sha256: Some(sha256.clone()),
                        artifact_reference: Some(artifact_reference),
                        matches_index: bytes == chunk.bytes && sha256 == chunk.sha256,
                    }
                } else {
                    complete = false;
                    RetainedChunkRow {
                        ordinal: chunk.ordinal,
                        original_filename: chunk.filename.clone(),
                        expected_bytes: chunk.bytes,
                        expected_sha256: chunk.sha256.clone(),
                        outcome: format!(
                            "RAW_CHUNK_UNAVAILABLE: {}",
                            bounded_text(&error.to_string(), 512)
                        ),
                        key: None,
                        bucket: None,
                        bytes: None,
                        sha256: None,
                        artifact_reference: None,
                        matches_index: false,
                    }
                }
            }
        };
        if !row.matches_index
            || !matches!(
                row.outcome.as_str(),
                "RETAINED_UPLOAD" | "ORIGINAL_ACKNOWLEDGED"
            )
        {
            complete = false;
        }
        let mut encoded = Vec::new();
        serde_json::to_writer(&mut encoded, &row)?;
        encoded.push(b'\n');
        if encoded.len() > MAX_RETAINED_LINE_BYTES {
            complete = false;
            bail!("RETAINED_CHUNK_ROW_EXCEEDS_LINE_LIMIT")
        }
        cap.write_all(&encoded)?;
    }
    if summary.chunks.len() > MAX_CHUNKS {
        complete = false;
    }
    file.sync_all()?;
    File::open(trace_dir)?.sync_all()?;
    Ok((complete, count))
}

fn original_acknowledgement(
    summary: &TraceSummary,
    prefix: &str,
    chunk: &ChunkRecord,
) -> Option<(String, String, u64, String, String)> {
    let upload = summary.sink_uploads.iter().find(|upload| {
        upload.ordinal == chunk.ordinal
            && upload.outcome == "ACKNOWLEDGED_AND_DELETED"
            && upload.error.is_none()
    })?;
    if summary
        .sink_uploads
        .iter()
        .filter(|row| row.ordinal == chunk.ordinal)
        .count()
        != 1
    {
        return None;
    }
    let key = format!("{prefix}/trace/{}", chunk.filename);
    let ack = summary
        .sink_acknowledgements
        .iter()
        .filter_map(|encoded| serde_json::from_str::<Value>(encoded).ok())
        .find(|ack| {
            ack["key"].as_str() == Some(key.as_str())
                && ack["bytes"].as_u64() == Some(chunk.bytes)
                && ack["sha256"].as_str() == Some(chunk.sha256.as_str())
        })?;
    if summary
        .sink_acknowledgements
        .iter()
        .filter_map(|encoded| serde_json::from_str::<Value>(encoded).ok())
        .filter(|ack| ack["key"].as_str() == Some(key.as_str()))
        .count()
        != 1
    {
        return None;
    }
    let _ = upload;
    Some((
        key,
        ack["bucket"].as_str()?.to_owned(),
        ack["bytes"].as_u64()?,
        ack["sha256"].as_str()?.to_owned(),
        serde_json::to_string(&ack).ok()?,
    ))
}

fn bounded_text(value: &str, cap: usize) -> String {
    value.chars().take(cap).collect()
}

fn write_json_new(path: &Path, value: &impl Serialize) -> Result<()> {
    let mut file = OpenOptions::new()
        .write(true)
        .create_new(true)
        .mode(0o600)
        .custom_flags(libc::O_NOFOLLOW | libc::O_CLOEXEC)
        .open(path)?;
    serde_json::to_writer(&mut file, value)?;
    file.write_all(b"\n")?;
    file.sync_all()?;
    File::open(path.parent().context("artifact has no parent")?)?.sync_all()?;
    Ok(())
}

fn ensure_durable_journal(path: &Path) -> Result<()> {
    let file = match OpenOptions::new()
        .write(true)
        .create_new(true)
        .mode(0o600)
        .custom_flags(libc::O_NOFOLLOW | libc::O_CLOEXEC)
        .open(path)
    {
        Ok(file) => file,
        Err(error) if error.kind() == std::io::ErrorKind::AlreadyExists => {
            let metadata = fs::symlink_metadata(path)?;
            if !metadata.file_type().is_file() {
                bail!("TRACE_JOURNAL_NOT_REGULAR_FILE")
            }
            OpenOptions::new()
                .read(true)
                .custom_flags(libc::O_NOFOLLOW | libc::O_CLOEXEC)
                .open(path)?
        }
        Err(error) => return Err(error.into()),
    };
    file.sync_all()?;
    File::open(path.parent().context("journal has no parent")?)?.sync_all()?;
    Ok(())
}

fn write_correlations_json_new(path: &Path, value: &impl Serialize) -> Result<()> {
    let parent = path.parent().context("correlation receipt has no parent")?;
    match fs::symlink_metadata(parent) {
        Ok(metadata) if metadata.file_type().is_dir() => {}
        Ok(_) => bail!("TRACE_RECEIPT_PARENT_NOT_DIRECTORY"),
        Err(error) if error.kind() == std::io::ErrorKind::NotFound => {
            fs::create_dir(parent)?;
            fs::set_permissions(parent, fs::Permissions::from_mode(0o700))?;
        }
        Err(error) => return Err(error.into()),
    }
    let mut file = OpenOptions::new()
        .write(true)
        .create_new(true)
        .mode(0o600)
        .custom_flags(libc::O_NOFOLLOW | libc::O_CLOEXEC)
        .open(path)?;
    {
        let mut capped = CappedWriter {
            file: &mut file,
            written: 0,
            cap: MAX_RECEIPT_BYTES,
        };
        serde_json::to_writer(&mut capped, value)?;
        capped.write_all(b"\n")?;
    }
    file.sync_all()?;
    File::open(parent)?.sync_all()?;
    Ok(())
}

struct CappedWriter<'a> {
    file: &'a mut File,
    written: u64,
    cap: u64,
}

impl Write for CappedWriter<'_> {
    fn write(&mut self, bytes: &[u8]) -> std::io::Result<usize> {
        let remaining = self.cap.saturating_sub(self.written);
        if bytes.len() as u64 > remaining {
            return Err(std::io::Error::new(
                std::io::ErrorKind::FileTooLarge,
                "TRACE_RECEIPT_SIZE_LIMIT_EXCEEDED",
            ));
        }
        let written = self.file.write(bytes)?;
        self.written += written as u64;
        Ok(written)
    }

    fn flush(&mut self) -> std::io::Result<()> {
        self.file.flush()
    }
}

fn hash_file(path: &Path, cap: u64) -> Result<(u64, String)> {
    let mut file = OpenOptions::new()
        .read(true)
        .custom_flags(libc::O_NOFOLLOW | libc::O_CLOEXEC)
        .open(path)?;
    if !file.metadata()?.is_file() || file.metadata()?.len() > cap {
        bail!("TRACE_ARTIFACT_INVALID")
    }
    let mut hash = Sha256::new();
    let mut total = 0u64;
    let mut buffer = [0u8; 64 * 1024];
    loop {
        let n = file.read(&mut buffer)?;
        if n == 0 {
            break;
        }
        total = total
            .checked_add(n as u64)
            .context("TRACE_ARTIFACT_SIZE_OVERFLOW")?;
        if total > cap {
            bail!("TRACE_ARTIFACT_TOO_LARGE")
        }
        hash.update(&buffer[..n]);
    }
    Ok((total, format!("{:x}", hash.finalize())))
}

fn read_finalization(
    trace: &Path,
    relative: &Path,
    expected_len: u32,
    expected_hash: &str,
) -> Result<RemoteProducerFinalization> {
    if relative.is_absolute()
        || relative.parent() != Some(Path::new("trace"))
        || relative.file_name().and_then(|v| v.to_str()) != Some("finalization.json")
    {
        bail!("TRACE_FINALIZATION_PATH_INVALID")
    }
    let path = trace.join("finalization.json");
    let metadata = fs::symlink_metadata(&path)?;
    if !metadata.file_type().is_file()
        || metadata.len() != u64::from(expected_len)
        || metadata.len() > 16 * 1024 * 1024
    {
        bail!("TRACE_FINALIZATION_SIZE_INVALID")
    }
    let file = OpenOptions::new()
        .read(true)
        .custom_flags(libc::O_NOFOLLOW | libc::O_CLOEXEC)
        .open(path)?;
    let mut bytes = Vec::with_capacity(expected_len as usize);
    file.take(u64::from(expected_len) + 1)
        .read_to_end(&mut bytes)?;
    if bytes.len() != expected_len as usize
        || format!("{:x}", Sha256::digest(&bytes)) != expected_hash
    {
        bail!("TRACE_FINALIZATION_HASH_MISMATCH")
    }
    Ok(serde_json::from_slice(&bytes).context("TRACE_FINALIZATION_JSON_INVALID")?)
}

fn validate_finalization(identity: &Identity, value: &RemoteProducerFinalization) -> Result<()> {
    if value.schema_version != 1
        || value.invocation_id != identity.attempt
        || value.enabled != identity.enabled
        || !value.admissions_closed
    {
        bail!("TRACE_FINALIZATION_IDENTITY_INVALID")
    }
    if value.clock_origin_unix_ns.len() > 32
        || !value
            .clock_origin_unix_ns
            .bytes()
            .all(|b| b.is_ascii_digit())
    {
        bail!("TRACE_FINALIZATION_CLOCK_INVALID")
    }
    if value.boundaries.len() > 1024 || value.boundaries.values().any(|name| name.len() > 1024) {
        bail!("TRACE_FINALIZATION_BOUNDARIES_INVALID")
    }
    if value.configured_producer_arena_bytes > 16 * 1024 * 1024
        || value.shared_ring_mapping_bytes > 16 * 1024 * 1024
    {
        bail!("TRACE_FINALIZATION_BOUNDS_INVALID")
    }
    Ok(())
}

fn ensure_private_dir(path: &Path) -> Result<()> {
    match fs::symlink_metadata(path) {
        Ok(meta) if meta.file_type().is_dir() => Ok(()),
        Ok(_) => bail!("TRACE_WORKSPACE_COMPONENT_NOT_DIRECTORY"),
        Err(error) if error.kind() == std::io::ErrorKind::NotFound => {
            fs::create_dir(path)?;
            fs::set_permissions(path, fs::Permissions::from_mode(0o700))?;
            Ok(())
        }
        Err(error) => Err(error.into()),
    }
}

fn verify_identity(session: &Session, attempt: &str, pid: u32, start_ticks: u64) -> Result<()> {
    if session.identity.attempt != attempt
        || session.identity.pid != pid
        || session.identity.start_ticks != start_ticks
    {
        bail!("TRACE_SESSION_IDENTITY_MISMATCH")
    }
    Ok(())
}

fn reply(session: &Session) -> worker_chunk_ipc::TraceControlReply {
    worker_chunk_ipc::TraceControlReply {
        ok: true,
        state: session.state.clone(),
        durable_chunks: session.durable_chunks,
        durable_bytes: session.durable_bytes,
        complete: session.complete,
        error_code: None,
        message: session.error.clone(),
    }
}

fn mark_missing_producer_control(ring: &Ring) {
    ring.mark_incomplete();
    ring.close_producers();
}

fn has_required_trace_archives(artifacts: &[ArtifactRef], trace_complete: bool) -> bool {
    has_required_trace_payload_archives(artifacts, trace_complete)
        && artifacts.iter().any(|artifact| {
            artifact.key.ends_with("/trace/helper-trace-artifacts.json")
                && artifact.sha256.len() == 64
                && !artifact.artifact_reference.is_empty()
        })
}

fn has_required_trace_payload_archives(artifacts: &[ArtifactRef], trace_complete: bool) -> bool {
    let required = [
        "/trace/trace-index.json",
        "/trace/chunks.jsonl",
        "/trace/uploads.jsonl",
        "/trace/collector-s3.jsonl",
        "/trace/retained-chunks.jsonl",
    ];
    required.iter().all(|suffix| {
        artifacts.iter().any(|artifact| {
            artifact.key.ends_with(suffix)
                && artifact.sha256.len() == 64
                && !artifact.artifact_reference.is_empty()
        })
    }) && (!trace_complete
        || artifacts.iter().any(|artifact| {
            artifact.key.ends_with("/trace/finalization.json")
                && artifact.sha256.len() == 64
                && !artifact.artifact_reference.is_empty()
        }))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn receipt_signal_before_thread_return_does_not_allow_replacement() {
        let (sent_tx, sent_rx) = mpsc::channel();
        let (release_tx, release_rx) = mpsc::channel();
        let mut handle = Some(thread::spawn(move || {
            sent_tx.send(()).unwrap();
            release_rx.recv().unwrap();
        }));
        sent_rx.recv_timeout(Duration::from_secs(1)).unwrap();
        assert!(!handle.as_ref().unwrap().is_finished());
        assert!(!session_can_replace(true, handle.is_none()));
        release_tx.send(()).unwrap();
        let deadline = Instant::now() + Duration::from_secs(1);
        while !handle.as_ref().unwrap().is_finished() && Instant::now() < deadline {
            thread::yield_now();
        }
        assert!(reap_finished(&mut handle).unwrap());
        assert!(handle.is_none());
        assert!(session_can_replace(true, handle.is_none()));
    }

    #[test]
    fn receipt_done_with_writer_still_live_is_not_retirement_ready() {
        let (release_tx, release_rx) = mpsc::channel();
        let mut writer = Some(thread::spawn(move || { release_rx.recv().unwrap(); }));
        let receipt_done = true;
        assert!(!writer.as_ref().unwrap().is_finished());
        assert!(!session_can_replace(receipt_done, writer.is_none()));
        release_tx.send(()).unwrap();
        let deadline = Instant::now() + Duration::from_secs(1);
        while !writer.as_ref().unwrap().is_finished() && Instant::now() < deadline {
            thread::yield_now();
        }
        assert!(reap_finished(&mut writer).unwrap());
        assert!(session_can_replace(receipt_done, writer.is_none()));
    }

    #[test]
    fn writer_result_poll_is_idempotent_after_success() {
        let writer_result_seen = true;
        assert!(writer_result_seen);
        // A completed success must not be overwritten by a second channel poll.
        assert!(!writer_result_poll_needed(writer_result_seen));
    }

    #[test]
    fn shutdown_drain_waits_for_delayed_owned_thread_within_deadline() {
        let (release_tx, release_rx) = mpsc::channel();
        let handle = thread::spawn(move || release_rx.recv().unwrap());
        assert!(!handle.is_finished());
        assert!(!shutdown_should_exit(true, false));
        release_tx.send(()).unwrap();
        let deadline = Instant::now() + Duration::from_secs(1);
        while !handle.is_finished() && Instant::now() < deadline {
            thread::yield_now();
        }
        assert!(handle.is_finished());
        assert!(shutdown_should_exit(false, false));
        handle.join().unwrap();
    }

    #[test]
    fn shutdown_drain_stops_at_existing_deadline_when_thread_remains() {
        let deadline = Instant::now() + Duration::from_millis(50);
        assert!(!shutdown_should_exit(true, Instant::now() >= deadline));
        while Instant::now() < deadline {
            thread::yield_now();
        }
        assert!(shutdown_should_exit(true, Instant::now() >= deadline));
    }

    #[test]
    fn active_session_with_receipt_in_progress_remains_unreplaceable() {
        assert!(!session_can_replace(false, true));
        assert!(session_can_replace(true, true));
    }

    #[test]
    fn finalization_failure_cannot_cleanup_before_writer_join() {
        assert!(!receipt_cleanup_allowed(false, true, true, true));
        assert!(!receipt_cleanup_allowed(false, false, false, true));
        assert!(receipt_cleanup_allowed(true, true, true, true));
    }

    #[test]
    fn successful_writer_cannot_clear_an_earlier_finalization_failure() {
        assert!(writer_completion_after_error(true, None));
        assert!(!writer_completion_after_error(false, None));
        assert!(!writer_completion_after_error(
            true,
            Some("TRACE_FINALIZATION_UPLOAD_ACK_TIMEOUT")
        ));
        assert!(!writer_completion_after_error(
            false,
            Some("TRACE_FINALIZATION_UPLOAD_QUEUE_DISCONNECTED")
        ));
    }

    fn test_upload_command(ordinal: u64) -> worker_chunk_ipc::ExtensionUploadCommand {
        let (reply, _receiver) = mpsc::sync_channel(1);
        worker_chunk_ipc::ExtensionUploadCommand {
            request: worker_chunk_ipc::WorkerUploadRequest::Artifact(
                worker_chunk_ipc::WorkerArtifactUpload {
                    attempt_id: format!("attempt-{ordinal}"),
                    path: PathBuf::from(format!("/tmp/artifact-{ordinal}")),
                    key: format!("campaigns/campaign-1/artifact-{ordinal}"),
                    bytes: 1,
                    sha256: "a".repeat(64),
                },
            ),
            reply,
        }
    }

    #[test]
    fn bounded_upload_enqueue_waits_and_enqueues_once() {
        let (sender, receiver) = mpsc::sync_channel(1);
        assert!(sender.try_send(test_upload_command(0)).is_ok());
        let retry_sender = sender.clone();
        let retry = thread::spawn(move || {
            send_upload_until_available(
                &retry_sender,
                test_upload_command(1),
                std::time::Instant::now() + Duration::from_secs(2),
                "TEST_QUEUE_TIMEOUT",
            )
        });
        thread::sleep(Duration::from_millis(20));
        assert!(!retry.is_finished());
        let first = receiver.recv_timeout(Duration::from_secs(1)).unwrap();
        let worker_chunk_ipc::WorkerUploadRequest::Artifact(first) = first.request else {
            panic!("expected first artifact command")
        };
        assert_eq!(first.attempt_id, "attempt-0");
        let second = receiver.recv_timeout(Duration::from_secs(1)).unwrap();
        let worker_chunk_ipc::WorkerUploadRequest::Artifact(second) = second.request else {
            panic!("expected retried artifact command")
        };
        assert_eq!(second.attempt_id, "attempt-1");
        retry.join().unwrap().unwrap();
        assert!(matches!(
            receiver.try_recv(),
            Err(mpsc::TryRecvError::Empty)
        ));
    }

    #[test]
    fn bounded_upload_enqueue_times_out_without_losing_queued_command() {
        let (sender, receiver) = mpsc::sync_channel(1);
        assert!(sender.try_send(test_upload_command(0)).is_ok());
        let error = send_upload_until_available(
            &sender,
            test_upload_command(1),
            std::time::Instant::now(),
            "TEST_QUEUE_TIMEOUT",
        )
        .unwrap_err();
        assert_eq!(error.kind(), std::io::ErrorKind::TimedOut);
        assert_eq!(error.to_string(), "TEST_QUEUE_TIMEOUT");
        let queued = receiver.try_recv().unwrap();
        let worker_chunk_ipc::WorkerUploadRequest::Artifact(queued) = queued.request else {
            panic!("expected original queued command")
        };
        assert_eq!(queued.attempt_id, "attempt-0");
        assert!(matches!(
            receiver.try_recv(),
            Err(mpsc::TryRecvError::Empty)
        ));
    }

    #[test]
    fn bounded_upload_enqueue_reports_disconnected_channel() {
        let (sender, receiver) = mpsc::sync_channel(1);
        drop(receiver);
        let error = send_upload_until_available(
            &sender,
            test_upload_command(1),
            std::time::Instant::now() + Duration::from_secs(1),
            "TEST_QUEUE_TIMEOUT",
        )
        .unwrap_err();
        assert_eq!(error.kind(), std::io::ErrorKind::BrokenPipe);
        assert_eq!(error.to_string(), "TRACE_UPLOAD_CHANNEL_CLOSED");
    }

    fn pending_finalization(deadline: std::time::Instant) -> PendingArtifactUpload {
        PendingArtifactUpload::new(
            "attempt-finalization".into(),
            PathBuf::from("/tmp/finalization.json"),
            "campaigns/campaign-1/trace/finalization.json".into(),
            42,
            "b".repeat(64),
            deadline,
        )
    }

    #[test]
    fn finalization_actor_retains_command_when_queue_is_full_then_enqueues_once() {
        let (sender, receiver) = mpsc::sync_channel(1);
        assert!(sender.try_send(test_upload_command(0)).is_ok());
        let mut pending = pending_finalization(std::time::Instant::now() + Duration::from_secs(2));

        assert!(pending.poll(&sender).is_none());
        assert!(pending.command.is_some());
        let first = receiver.try_recv().unwrap();
        let worker_chunk_ipc::WorkerUploadRequest::Artifact(first) = first.request else {
            panic!("expected queued artifact")
        };
        assert_eq!(first.attempt_id, "attempt-0");

        assert!(pending.poll(&sender).is_none());
        assert!(pending.command.is_none());
        let command = receiver.try_recv().unwrap();
        let worker_chunk_ipc::WorkerUploadRequest::Artifact(artifact) = command.request else {
            panic!("expected finalization artifact")
        };
        assert_eq!(artifact.attempt_id, "attempt-finalization");
        assert_eq!(artifact.key, "campaigns/campaign-1/trace/finalization.json");
        assert!(matches!(
            receiver.try_recv(),
            Err(mpsc::TryRecvError::Empty)
        ));

        command.reply.send(Ok("durable-ack".into())).unwrap();
        let reference = pending.poll(&sender).unwrap().unwrap();
        assert_eq!(
            reference.key,
            "campaigns/campaign-1/trace/finalization.json"
        );
        assert_eq!(reference.bytes, 42);
        assert_eq!(reference.sha256, "b".repeat(64));
        assert_eq!(reference.artifact_reference, "durable-ack");
        assert!(matches!(
            receiver.try_recv(),
            Err(mpsc::TryRecvError::Empty)
        ));
    }

    #[test]
    fn finalization_actor_queue_timeout_does_not_enqueue() {
        let (sender, receiver) = mpsc::sync_channel(1);
        assert!(sender.try_send(test_upload_command(0)).is_ok());
        let mut pending = pending_finalization(std::time::Instant::now());
        let error = pending.poll(&sender).unwrap().unwrap_err();
        assert!(error
            .to_string()
            .contains("TRACE_FINALIZATION_UPLOAD_QUEUE_TIMEOUT"));
        assert!(pending.command.is_some());
        let queued = receiver.try_recv().unwrap();
        let worker_chunk_ipc::WorkerUploadRequest::Artifact(queued) = queued.request else {
            panic!("expected original queued artifact")
        };
        assert_eq!(queued.attempt_id, "attempt-0");
        assert!(matches!(
            receiver.try_recv(),
            Err(mpsc::TryRecvError::Empty)
        ));
    }

    #[test]
    fn finalization_actor_reports_disconnected_upload_queue() {
        let (sender, receiver) = mpsc::sync_channel(1);
        drop(receiver);
        let mut pending = pending_finalization(std::time::Instant::now() + Duration::from_secs(1));
        let error = pending.poll(&sender).unwrap().unwrap_err();
        assert!(error
            .to_string()
            .contains("TRACE_FINALIZATION_UPLOAD_QUEUE_DISCONNECTED"));
    }

    #[test]
    fn finalization_actor_reports_disconnected_ack_channel() {
        let (sender, receiver) = mpsc::sync_channel(1);
        let mut pending = pending_finalization(std::time::Instant::now() + Duration::from_secs(1));
        assert!(pending.poll(&sender).is_none());
        let command = receiver.try_recv().unwrap();
        drop(command);
        let error = pending.poll(&sender).unwrap().unwrap_err();
        assert!(error
            .to_string()
            .contains("TRACE_FINALIZATION_UPLOAD_ACK_DISCONNECTED"));
    }

    #[test]
    fn finalization_actor_propagates_ack_error() {
        let (sender, receiver) = mpsc::sync_channel(1);
        let mut pending = pending_finalization(std::time::Instant::now() + Duration::from_secs(1));
        assert!(pending.poll(&sender).is_none());
        let command = receiver.try_recv().unwrap();
        command
            .reply
            .send(Err(std::io::Error::other("upload rejected")))
            .unwrap();
        let error = pending.poll(&sender).unwrap().unwrap_err();
        assert!(error.to_string().contains("upload rejected"));
        assert!(matches!(
            receiver.try_recv(),
            Err(mpsc::TryRecvError::Empty)
        ));
    }

    #[test]
    fn finalization_actor_ack_timeout_does_not_reenqueue() {
        let (sender, receiver) = mpsc::sync_channel(1);
        let mut pending = pending_finalization(std::time::Instant::now() + Duration::from_secs(1));
        assert!(pending.poll(&sender).is_none());
        let command = receiver.try_recv().unwrap();
        pending.deadline = std::time::Instant::now();
        let error = pending.poll(&sender).unwrap().unwrap_err();
        assert!(error
            .to_string()
            .contains("TRACE_FINALIZATION_UPLOAD_ACK_TIMEOUT"));
        assert!(matches!(
            receiver.try_recv(),
            Err(mpsc::TryRecvError::Empty)
        ));
        drop(command);
    }

    #[test]
    fn finalization_actor_buffered_success_ack_observed_after_deadline_times_out() {
        let (sender, receiver) = mpsc::sync_channel(1);
        let mut pending = pending_finalization(std::time::Instant::now() + Duration::from_secs(1));
        assert!(pending.poll(&sender).is_none());
        let command = receiver.try_recv().unwrap();
        command.reply.send(Ok("durable-ack".into())).unwrap();
        pending.deadline = std::time::Instant::now();

        let error = pending.poll(&sender).unwrap().unwrap_err();
        assert!(error
            .to_string()
            .contains("TRACE_FINALIZATION_UPLOAD_ACK_TIMEOUT"));
        assert!(matches!(
            receiver.try_recv(),
            Err(mpsc::TryRecvError::Empty)
        ));
    }

    #[test]
    fn finalization_actor_buffered_error_ack_observed_after_deadline_times_out() {
        let (sender, receiver) = mpsc::sync_channel(1);
        let mut pending = pending_finalization(std::time::Instant::now() + Duration::from_secs(1));
        assert!(pending.poll(&sender).is_none());
        let command = receiver.try_recv().unwrap();
        command
            .reply
            .send(Err(std::io::Error::other("late upload failure")))
            .unwrap();
        pending.deadline = std::time::Instant::now();

        let error = pending.poll(&sender).unwrap().unwrap_err();
        assert!(error
            .to_string()
            .contains("TRACE_FINALIZATION_UPLOAD_ACK_TIMEOUT"));
        assert!(matches!(
            receiver.try_recv(),
            Err(mpsc::TryRecvError::Empty)
        ));
    }

    #[test]
    fn finalization_actor_repeated_polls_after_full_queue_and_ack_timeout_never_reenqueue() {
        let (sender, receiver) = mpsc::sync_channel(1);
        assert!(sender.try_send(test_upload_command(0)).is_ok());
        let mut pending = pending_finalization(std::time::Instant::now() + Duration::from_secs(1));

        assert!(pending.poll(&sender).is_none());
        assert!(pending.command.is_some());
        let blocker = receiver.try_recv().unwrap();
        let worker_chunk_ipc::WorkerUploadRequest::Artifact(blocker) = blocker.request else {
            panic!("expected queue blocker")
        };
        assert_eq!(blocker.attempt_id, "attempt-0");

        assert!(pending.poll(&sender).is_none());
        assert!(pending.command.is_none());
        let accepted = receiver.try_recv().unwrap();
        let worker_chunk_ipc::WorkerUploadRequest::Artifact(accepted) = accepted.request else {
            panic!("expected accepted finalization upload")
        };
        assert_eq!(accepted.attempt_id, "attempt-finalization");

        pending.deadline = std::time::Instant::now();
        for _ in 0..3 {
            let error = pending.poll(&sender).unwrap().unwrap_err();
            assert!(error
                .to_string()
                .contains("TRACE_FINALIZATION_UPLOAD_ACK_TIMEOUT"));
            assert!(matches!(
                receiver.try_recv(),
                Err(mpsc::TryRecvError::Empty)
            ));
        }
        drop(accepted);
    }

    #[test]
    fn production_trace_capacity_and_deadlines_are_explicit() {
        assert_eq!(RING_SLOTS, 4096);
        assert_eq!(HELPER_ARENA_BYTES, 10 * 1024 * 1024);
        assert_eq!(CHUNK_BYTES, 4 * 1024 * 1024);
        assert_eq!(CONTROL_BYTES, 12 * 1024 * 1024);
        assert_eq!(MAX_CHUNKS, 2048);
        assert_eq!(FLUSH_INTERVAL_MS, 1_000);
        assert_eq!(total_cap_for_fault(None), TOTAL_BYTES);
        assert_eq!(
            total_cap_for_fault(Some(worker_chunk_ipc::TraceFault::TraceCap)),
            TRACE_CAP_FAULT_TOTAL_BYTES
        );
        assert_eq!(
            total_cap_for_fault(Some(worker_chunk_ipc::TraceFault::CollectorSinkFailure)),
            TOTAL_BYTES
        );
        assert_eq!(SPOOL_BYTES, 512 * 1024 * 1024);
        assert_eq!(TOTAL_BYTES, 16 * 1024 * 1024 * 1024);
        assert_eq!(MAX_PRODUCER_WAIT_MS, 100);
        assert_eq!(DRAIN_TIMEOUT_MS, 90_000);
        assert_eq!(ACTIVE_TIMEOUT_MS, 900_000);
        assert_eq!(FINALIZATION_WAIT_MS, 90_000);

        let ring_path = std::env::temp_dir().join(format!(
            "granular-production-capacity-{}-{}",
            std::process::id(),
            std::time::SystemTime::now()
                .duration_since(std::time::UNIX_EPOCH)
                .unwrap()
                .as_nanos()
        ));
        let ring = unsafe { Ring::create(&ring_path, RING_SLOTS as u32) }.unwrap();
        let writer = RemoteWriter::new(
            ring.clone(),
            RemoteWriterConfig {
                invocation_id: "capacity-test".into(),
                enabled: true,
                helper_arena_bytes: HELPER_ARENA_BYTES,
                chunk_bytes: CHUNK_BYTES,
                control_reserve_bytes: CONTROL_BYTES,
                sink_reserve_bytes: SINK_BYTES,
                spool_cap_bytes: SPOOL_BYTES,
                total_cap_bytes: TOTAL_BYTES,
                max_chunks: MAX_CHUNKS,
                flush_interval_ms: FLUSH_INTERVAL_MS,
                drain_timeout_ms: DRAIN_TIMEOUT_MS,
                active_timeout_ms: ACTIVE_TIMEOUT_MS,
                finalization_wait_ms: FINALIZATION_WAIT_MS,
                thread_cpu: true,
            },
        )
        .unwrap();
        assert_eq!(writer.effective_chunk_capacity(true), MAX_CHUNKS);
        drop(writer);
        drop(ring);
        std::fs::remove_file(ring_path).unwrap();
    }

    #[test]
    fn collector_sink_fault_returns_real_upload_error_without_dispatch() {
        let (sender, receiver) = mpsc::sync_channel(1);
        let mut sink = UploadSink {
            attempt: "fault-attempt".into(),
            prefix: "campaigns/campaign-1/faults/FAULT-UPLOAD/attempt-1".into(),
            fault_case: Some(worker_chunk_ipc::TraceFault::CollectorSinkFailure),
            sender,
        };
        let chunk = ChunkRecord {
            ordinal: 0,
            filename: "chunk-00000000.gtrace".into(),
            bytes: 184,
            sha256: "a".repeat(64),
            events: 1,
            first_sequence: 0,
            last_sequence: 0,
        };
        let error = sink
            .persist(Path::new("/tmp/fault-chunk.gtrace"), &chunk)
            .unwrap_err();
        assert_eq!(error.to_string(), "FAULT_INJECTED_COLLECTOR_SINK_FAILURE");
        assert!(matches!(
            receiver.try_recv(),
            Err(mpsc::TryRecvError::Empty)
        ));
    }

    #[test]
    fn unsealed_runtime_completion_closes_ring_as_incomplete() {
        let path = std::env::temp_dir().join(format!(
            "granular-unsealed-close-{}-{}",
            std::process::id(),
            std::time::SystemTime::now()
                .duration_since(std::time::UNIX_EPOCH)
                .unwrap()
                .as_nanos()
        ));
        let ring = unsafe { Ring::create(&path, RING_SLOTS as u32) }.unwrap();
        mark_missing_producer_control(&ring);
        let snapshot = ring.snapshot();
        assert!(snapshot.producer_closed);
        assert!(snapshot.incomplete);
        drop(ring);
        fs::remove_file(path).unwrap();
    }

    #[test]
    fn archive_gate_requires_acknowledged_raw_control_journals() {
        let files = [
            "finalization.json",
            "trace-index.json",
            "chunks.jsonl",
            "uploads.jsonl",
            "collector-s3.jsonl",
            "retained-chunks.jsonl",
            "helper-trace-artifacts.json",
        ];
        let refs = files
            .iter()
            .map(|file| ArtifactRef {
                key: format!("campaigns/capture/trace/{file}"),
                bytes: 1,
                sha256: "a".repeat(64),
                artifact_reference: "s3://bucket/object".into(),
            })
            .collect::<Vec<_>>();
        assert!(has_required_trace_archives(&refs, true));
        assert!(!has_required_trace_archives(&refs[..5], true));
        let partial = refs
            .iter()
            .filter(|artifact| !artifact.key.ends_with("/trace/finalization.json"))
            .cloned()
            .collect::<Vec<_>>();
        assert!(has_required_trace_archives(&partial, false));
        assert!(!has_required_trace_archives(&partial, true));
    }
}
