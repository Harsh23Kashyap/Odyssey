"""Read-only guard tests for the isolated Rust lifecycle candidate."""
import hashlib
from pathlib import Path
import unittest
ROOT=Path(__file__).resolve().parents[4]
C=ROOT/'evidence/qualification/remote-trace-session-lifecycle-candidate-v1'
R=(C/'source/remote_trace_session.rs').read_text()
I=(C/'source/worker_chunk_ipc.rs').read_text()
ORIG_R=ROOT/'src/bin/remote_trace_session.rs'
ORIG_I=ROOT/'src/worker_chunk_ipc.rs'
def sha(p): return hashlib.sha256(Path(p).read_bytes()).hexdigest()

class CandidateSourceTests(unittest.TestCase):
    def test_frozen_original_source_copies_match_root_review_pins(self):
        self.assertEqual(sha(ORIG_R),'a6ca232b7ae1d8f694f57fa7951fb0f777239059e8cf215f6673396d3effa32b')
        self.assertEqual(sha(ORIG_I),'9c05eb989c21b46b7c6a910235257d17d2106fc3b07c6e89b7cec3acf270824a')
        self.assertEqual(sha(C/'source-history/prior-review-current-bytes.json'),
                         '52371f02a809da65ff1b4c1da2656bb44db5a4f83e748ebe678a2b2be7207e85')
        self.assertEqual(sha(C/'source-history/prior-review-git-head.json'),
                         'c03c06d418a9f49fd1a3ad3d9b597eaf550e39ab58a8d5ec29f21a2423033c3d')

    def test_session_retirement_requires_all_joinhandles_and_receipt(self):
        self.assertIn('writer_thread: Option<thread::JoinHandle<()>>',R)
        self.assertIn('archive_thread: Option<thread::JoinHandle<()>>',R)
        self.assertIn('sampler_upload_thread: Option<thread::JoinHandle<()>>',R)
        self.assertIn('receipt_thread: Option<thread::JoinHandle<()>>',R)
        self.assertIn('session_can_replace(self.receipt_done, self.threads_joined())',R)
        self.assertIn('if !session.retirement_ready()',R)
        self.assertIn('receipt_done_with_writer_still_live_is_not_retirement_ready',R)
        self.assertIn('if !writer_result_poll_needed(session.writer_result_seen) { return; }',R)
        writer_poll=R[R.index('fn poll_writer_result'):R.index('fn reap_session_threads')]
        disconnected=writer_poll[writer_poll.index('Err(mpsc::TryRecvError::Disconnected)'):writer_poll.index('Err(mpsc::TryRecvError::Empty)')]
        self.assertIn('session.terminal_done = true;',disconnected)
        self.assertIn('TRACE_SESSION_REAP_DEADLINE',R)

    def test_reaping_is_finished_only_and_begin_wait_uses_original_rpc_deadline(self):
        self.assertIn('if !current.is_finished() { return Ok(false) }',R)
        self.assertIn('deadline: Instant,',R)
        self.assertIn('Instant::now() >= deadline',R)
        self.assertIn('thread::sleep(Duration::from_millis(1).min(deadline.saturating_duration_since(Instant::now())))',R)
        self.assertIn('let deadline = command.deadline;',R)
        self.assertIn('pub deadline: std::time::Instant,',I)
        self.assertIn('TraceControlCommand { request, reply, deadline }',I)
        self.assertIn('TRACE_SESSION_REAP_DEADLINE',R)

    def test_begin_startup_error_messages_and_waits_are_preserved_with_handle_ownership(self):
        self.assertIn('recv_timeout(Duration::from_secs(10))',R)
        self.assertIn('recv_timeout(Duration::from_millis(100))',R)
        for text in ['TRACE_WRITER_NOT_READY','TRACE_WRITER_START_FAILED','TRACE_WRITER_EXITED_BEFORE_READY','TRACE_WRITER_READY_TIMEOUT']:
            self.assertIn(text,R)
        self.assertGreaterEqual(R.count('startup_threads.push(writer_thread);'),4)
        self.assertIn('if !startup_threads.is_empty() { bail!("TRACE_SESSION_ALREADY_ACTIVE") }',R)

    def test_workspace_cleanup_requires_joined_writer_and_completed_artifacts(self):
        self.assertIn('writer_joined && archive_complete && trace_complete && resources_complete',R)
        self.assertIn('session.writer_result_seen && session.writer_thread.is_none()',R)
        self.assertIn('finalization_failure_cannot_cleanup_before_writer_join',R)
        self.assertIn('if !receipt_would_cleanup(&trace, &sampler)',R)

    def test_candidate_is_separate_and_does_not_modify_production_sources(self):
        self.assertNotEqual(sha(C/'source/remote_trace_session.rs'),sha(ORIG_R))
        self.assertNotEqual(sha(C/'source/worker_chunk_ipc.rs'),sha(ORIG_I))

if __name__=='__main__': unittest.main()
