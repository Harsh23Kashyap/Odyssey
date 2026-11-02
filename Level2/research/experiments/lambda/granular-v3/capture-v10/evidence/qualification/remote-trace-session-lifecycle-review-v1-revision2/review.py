#!/usr/bin/env python3
"""Record a source-only review of remote trace session OS thread lifecycle."""
import hashlib,json
from pathlib import Path
ROOT=Path(__file__).resolve().parents[3]
OUT=Path(__file__).resolve().parent/'review.json'
SOURCES={
 'src/bin/remote_trace_session.rs':[
  {'lines':'68-100','finding':'Session retains result receivers and booleans, but no JoinHandles for the spawned writer, artifact archive, sampler upload, or receipt tasks.'},
  {'lines':'305-322','finding':'runtimeDone marks session.runtime_done; for unsealed sessions it closes producer control but does not join writer.'},
  {'lines':'323-385','finding':'Writer result is polled; a finalization upload error sets terminal_done before writer_rx necessarily reports completion.'},
  {'lines':'388-435','finding':'Artifact task result is received and terminal_done is set, but the spawned thread handle is not retained.'},
  {'lines':'437-469','finding':'Sampler work follows terminal_done; receipt may start after sampler result without explicit writer OS-thread join.'},
  {'lines':'472-529','finding':'receipt_done is set on receipt result/error/channel close; a received message does not prove sender thread has fully returned.'},
  {'lines':'575-579','finding':'A different Begin may replace the active Session once receipt_done is true.'},
  {'lines':'626-646','finding':'Writer thread is spawned for Begin and its JoinHandle is dropped; readiness failure paths also need handle ownership.'},
  {'lines':'751-912','finding':'Artifact archiver sends its result after work; its JoinHandle is dropped.'},
  {'lines':'926-959','finding':'Sampler upload thread calls TargetSampler.finish then upload, sends result, and drops its JoinHandle.'},
  {'lines':'972-1040','finding':'Receipt worker writes/uploads the receipt then sends its outcome; its JoinHandle is dropped.'}],
 'crates/granular-trace/src/lib.rs':[
  {'lines':'3593-3637','finding':'RemoteWriter starts a drain thread and synchronously cancels/joins it before run_inner returns; this internal worker is already joined before outer writer result is sent.'}],
 'src/resources.rs':[
  {'lines':'581-712','finding':'TargetSampler owns a JoinHandle; finish stops and joins its sampling thread before returning its summary.'}],
 'src/bin/telemetry_extension.rs':[
  {'lines':'1785-1807','finding':'Extension shutdown polls receiver/uploader finish, joins them when finished, shuts down IPC server, then joins trace-session owner; per-session task handles are not available here.'}]}
source_pins={}
for rel in SOURCES:
 p=ROOT/rel; b=p.read_bytes(); source_pins[rel]={'sha256':hashlib.sha256(b).hexdigest(),'bytes':len(b)}
result={
 'schema_version':1,
 'classification':'SOURCE_ONLY_LIFECYCLE_REVIEW_NOT_RUNTIME_EVIDENCE',
 'status':'RECEIPT_SIGNAL_CAN_PRECEDE_OS_THREAD_RETURN',
 'source_pins':source_pins,
 'findings':[
  'Receiving a std::sync::mpsc result can happen after send has enqueued/woken the receiver but before the sender thread fully returns. Therefore receipt_done is an artifact/receipt outcome signal, not a JoinHandle join proof.',
  'In the normal success path, writer, archive, sampler-upload, and receipt workers send only after their substantive work. Joining immediately after receiving each worker message should wait only for the sender tail; do not join before receiving the message because the tasks can be waiting on bounded upload acknowledgements.',
  'There is an earlier terminal failure path: a finalization upload error sets terminal_done while the writer may still be running. After runtimeDone, sampler and receipt work can then complete. A subsequent Begin currently gates on receipt_done alone and may drop the old Session while its writer remains active.',
  'The writer itself joins its nested remote-drain worker before its result returns. TargetSampler.finish joins the sampler worker before sampler-upload sends its result.'
 ],
 'proposed_ordering_fix':{
  'session_ownership':'Retain JoinHandles for the session writer, artifact archive, sampler-upload, and receipt workers. Also retain the writer handle locally across Begin readiness handling so timeout/error exits do not silently detach it.',
  'reap':'After polling/receiving each result, check JoinHandle::is_finished and join only finished handles. These joins happen after the closure has completed uploads and sent its result; do not join a potentially active upload worker on the trace-session owner loop.',
  'retirement_gate':'Before replacing active Session on a different Begin, require receipt outcome settled and all existing per-session handles joined. Keep servicing the owner loop while any handle is not finished; preserve current instrumentation, memory caps, producer wait, and deadlines.',
  'early_failure':'Keep writer completion as a separate lifecycle fact from terminal artifact failure. A finalization-ack error may mark capture incomplete, but do not treat it as proof the writer thread exited; retain its handle until observed finished and joined.',
  'shutdown':'Keep extension shutdown deadline behavior bounded. Reap finished per-session handles before owner exit; if a task remains active at shutdown deadline, record it as unjoined/incomplete rather than blocking past the existing deadline.'
 },
 'deadlock_constraints':[
  'Do not join a task before its result channel is polled: archive, sampler-upload, and receipt tasks perform bounded upload calls and depend on uploader acknowledgements.',
  'The result sender performs no further upload or event-loop call after send; receiving its message releases the channel receiver before join, so joining at that point has no channel dependency.',
  'Writer is the exception to the simple received-message rule on finalization-upload failure because terminal_done can be raised before writer_rx is read; use is_finished polling and keep the Session alive until joined.',
  'Startup readiness timeout must preserve/reap the local writer JoinHandle without waiting unboundedly; a full failure-path design should retain visible incomplete evidence.'
 ],
 'scope_limits':['No production edits','No tests/build/runtime execution','No SDK/deploy','No memory-limit, event-wait, or instrumentation changes'],
 'source_locations':SOURCES,
 'review_script_sha256':hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
}
OUT.write_text(json.dumps(result,indent=2,sort_keys=True)+'\n')
print(json.dumps({'path':str(OUT.relative_to(ROOT)),'sha256':hashlib.sha256(OUT.read_bytes()).hexdigest(),'source_pins':source_pins,'status':result['status']},sort_keys=True))
