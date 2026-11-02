#!/usr/bin/env python3
"""Refresh candidate source diff and substitution pins without building it."""
from pathlib import Path
import difflib,hashlib,json
ROOT=Path(__file__).resolve().parents[3]
C=Path(__file__).resolve().parent
pairs=[('src/bin/remote_trace_session.rs','source/remote_trace_session.rs'),('src/worker_chunk_ipc.rs','source/worker_chunk_ipc.rs')]
chunks=[]
for base,copy in pairs:
    chunks.extend(difflib.unified_diff((ROOT/base).read_text().splitlines(True),(C/copy).read_text().splitlines(True),fromfile='a/'+base,tofile='b/'+base))
(C/'candidate.diff').write_text(''.join(chunks))
pins={base:{'path':base,'sha256':hashlib.sha256((ROOT/base).read_bytes()).hexdigest(),'candidate_copy':copy,'candidate_sha256':hashlib.sha256((C/copy).read_bytes()).hexdigest()} for base,copy in pairs}
prior_current=C/'source-history/prior-review-current-bytes.json';prior_head=C/'source-history/prior-review-git-head.json'
closure={
 'schema_version':1,'candidate_id':'remote-trace-session-lifecycle-candidate-v1',
 'classification':'ISOLATED_SOURCE_CANDIDATE_NOT_BUILT_NOT_DEPLOYED',
 'base_source_refs':pins,
 'historical_reviews':{
  'current_review_at_candidate_creation':{'path':str(prior_current.relative_to(C)),'sha256':hashlib.sha256(prior_current.read_bytes()).hexdigest()},
  'git_head_review_before_current_review':{'path':str(prior_head.relative_to(C)),'sha256':hashlib.sha256(prior_head.read_bytes()).hexdigest()}},
 'candidate_diff':{'path':'candidate.diff','sha256':hashlib.sha256((C/'candidate.diff').read_bytes()).hexdigest()},
 'substitution_map':[
  {'build_source_path':'src/bin/remote_trace_session.rs','candidate_source_path':'evidence/qualification/remote-trace-session-lifecycle-candidate-v1/source/remote_trace_session.rs','replace_bytes_only_after_independent_review':True},
  {'build_source_path':'src/worker_chunk_ipc.rs','candidate_source_path':'evidence/qualification/remote-trace-session-lifecycle-candidate-v1/source/worker_chunk_ipc.rs','purpose':'propagate existing worker RPC deadline to session owner for bounded reaping','replace_bytes_only_after_independent_review':True}],
 'preserved_constants_and_timeouts':{'writer_ready_seconds':10,'writer_failure_receive_milliseconds':100,'trace_rpc_deadline_from_existing_worker_chunk_ipc':True,'telemetry_memory_caps_modified':False,'instrumentation_removed':False},
 'qualification_state':'SOURCE_REVIEW_CANDIDATE_ONLY_NO_BUILD_NO_VM_NO_DEPLOY'}
(C/'source-closure.json').write_text(json.dumps(closure,indent=2,sort_keys=True)+'\n')
manifest={**closure,'candidate_source_sha256':hashlib.sha256((C/'source/remote_trace_session.rs').read_bytes()).hexdigest(),'ipc_source_sha256':hashlib.sha256((C/'source/worker_chunk_ipc.rs').read_bytes()).hexdigest(),'test_source_sha256':hashlib.sha256((C/'tests/test_candidate_source.py').read_bytes()).hexdigest(),'freeze_script_sha256':hashlib.sha256(Path(__file__).read_bytes()).hexdigest()}
(C/'candidate-manifest.json').write_text(json.dumps(manifest,indent=2,sort_keys=True)+'\n')
print(json.dumps({'candidate_sha256':manifest['candidate_source_sha256'],'ipc_sha256':manifest['ipc_source_sha256'],'test_sha256':manifest['test_source_sha256'],'diff_sha256':closure['candidate_diff']['sha256'],'closure_sha256':hashlib.sha256((C/'source-closure.json').read_bytes()).hexdigest(),'manifest_sha256':hashlib.sha256((C/'candidate-manifest.json').read_bytes()).hexdigest()},sort_keys=True))
