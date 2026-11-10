"""Register previously executed local bundle operations without claiming a rerun."""
from pathlib import Path
import datetime,json,sys
Q=Path(__file__).resolve().parent
CAP=Q.parents[1]
sys.path.insert(0,str(CAP/'python'))
import actions
RUNTIME='/Users/harshkashyap/.cache/edinburgh-granular-v3/controller-runtime-v1/bin/python'
ARCHIVE='7a156095680f0375ec3ba69c7706b4b50b70fb799b1ba5bf8fd3e38e1f843bbd'
def body(directory):
 start=json.loads((Q/'bundle.started.json').read_bytes());built=json.loads((Q/'bundle.result.json').read_bytes());verified=json.loads((Q/'readback.result.json').read_bytes())
 if verified['status']!='LOCAL_SOURCE_BUNDLE_FULL_READBACK_VERIFIED' or verified['archive_sha256']!=ARCHIVE or built['archive_sha256']!=ARCHIVE:raise RuntimeError('EXISTING_PROOF_IDENTITY_MISMATCH')
 if actions.digest(Q/'source-evidence.tar.gz')!=ARCHIVE:raise RuntimeError('ARCHIVE_CHANGED_SINCE_READBACK')
 cwd=CAP.parents[4]
 # Actual earlier commands used repository-root-relative paths; retain that cwd.
 cwd=Path('/Users/harshkashyap/Projects/Research/University of Edinburgh')
 prefix='Level2/research/experiments/lambda/granular-v3/capture-v10/Q/v12-source-bundle-preparation-20261111-v1/'
 entry={'schema_version':1,'entry_id':'V3-SOURCE-BUNDLE-20261111-01','phase':'granular-v3','status':'EXISTING_VERIFIED_LOCAL_SOURCE_BUNDLE_PROVENANCE_REGISTERED','registered_utc':datetime.datetime.now(datetime.timezone.utc).isoformat(),'original_build_started_utc':datetime.datetime.fromtimestamp(start['started_unix'],datetime.timezone.utc).isoformat(),'original_readback_finished_utc':verified['finished_utc'],'purpose':'Preserve a portable exact source-byte package, separate from scientific measurements and full campaign archive closure','working_directory':str(cwd),'actual_previously_executed_commands':[['nice','-n','10',RUNTIME,prefix+'build_bundle.py'],['nice','-n','10',RUNTIME,prefix+'verify_bundle.py']],'actual_results':{'builder':built['status'],'readback':verified['status'],'archive_bytes':verified['archive_bytes'],'archive_sha256':ARCHIVE,'verified_members':verified['verified_members'],'verified_decoded_bytes':verified['verified_member_bytes']},'evidence_refs':{n:actions.artifact(Q/n,CAP) for n in ['build_bundle.py','bundle.started.json','bundle.manifest.json','bundle.result.json','verify_bundle.py','readback.STARTED.json','readback.result.json']},'limitations':['Registration checks existing proofs and archive identity; it does not rerun construction or full decode.','Remote upload/full GET and full campaign archive closure remain pending.','No model fitting, confirmation or offline scientific replay is established by a source bundle.'],'query_invoked':False,'cloud_calls':False,'source_or_gate_changed':False,'next_dependency':'Preserve raw local bundle; perform reviewed S3 preservation after the current capture batch settles.'}
 out=directory/'local-source-bundle-engineering-entry.json';actions.atomic_create_json(out,entry)
 return {'status':entry['status'],'engineering_entry':actions.artifact(out,CAP),'archive_sha256':ARCHIVE,'query_invoked':False,'cloud_calls':False,'artifact_paths':[out]}
receipt=actions.run_action(CAP,'register-existing-verified-source-bundle',[sys.executable,str(Path(__file__).resolve())],body,inputs=[Path(__file__).resolve(),*[Q/n for n in ['build_bundle.py','bundle.started.json','bundle.manifest.json','bundle.result.json','verify_bundle.py','readback.STARTED.json','readback.result.json','source-evidence.tar.gz']]],why='Record literal prior commands and existing verified source archive identities; this read-only registration does not rebuild, decode, invoke Lambda, or change campaign gates')
print(json.dumps({'action_id':receipt['action_id'],'status':receipt['status'],'result':receipt['result']}))
