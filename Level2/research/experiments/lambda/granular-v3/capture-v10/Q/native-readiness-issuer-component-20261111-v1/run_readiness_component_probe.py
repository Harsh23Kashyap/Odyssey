"""Read-only exact readiness issuer component probe; outputs summary only."""
from pathlib import Path
import hashlib, importlib.util, json, sys
ROOT=Path(__file__).resolve().parents[2]
OVERLAY=ROOT/'Q/model-confirmation-closure-builder-review-20261111-v1/integration-v1/issuer-pin-overlay-v1'
AID='ca3e2071-96fa-4d68-9bf5-aaad24b52b2e'
SID='f0e89cfc-79c2-471a-90af-89be00548fb3'
CELL='Q9-sf10-m10240-n2'
sys.path.insert(0,str(ROOT/'python/model_production_adapter'))
sys.path.insert(0,str(ROOT/'python'))
spec=importlib.util.spec_from_file_location('q_overlay_native_issuer',OVERLAY/'native_issuer.py')
issuer=importlib.util.module_from_spec(spec);spec.loader.exec_module(issuer)
qualifier,auditor=issuer.native_modules(ROOT)
ledger_path=ROOT/'evidence/raw/readiness.jsonl'
ledger_raw=ledger_path.read_bytes()
selected=[]
for n,line in enumerate(ledger_raw.splitlines(keepends=True),1):
 if AID.encode() in line:
  row=json.loads(line)
  if row.get('attempt_id')==AID:selected.append((n,line,row))
dispatch=next(x[2] for x in selected if x[2]['record_type']=='DISPATCH')
outcome=next(x[2] for x in selected if x[2]['record_type']=='OUTCOME')
assert dispatch['block']==outcome['block']=='readiness' and dispatch['cell_id']==outcome['cell_id']==CELL
attempt_dir=ROOT/'evidence/attempts/readiness'/CELL/AID
request_path=attempt_dir/'request.json';request=json.loads(request_path.read_bytes())
obs=outcome['observation'];flags=outcome['qualification']
record={'schema_version':3,'campaign_id':request['campaign_id'],'block':'readiness','cell_id':CELL,'attempt_id':AID,'cohort':outcome['cohort'],'request_id':obs.get('request_id'),'features':obs.get('feature_snapshots',{}).get('preinvoke',{}),'feature_snapshots':obs.get('feature_snapshots',{}),'stages_ns':obs.get('stages_ns',{}),'nodes':obs.get('nodes',[]),'spec':obs.get('spec',{}),'outer_stage_names':obs.get('outer_stage_names'),'identities':obs.get('identities'),'application_timing_contract':request.get('application_timing_contract'),'application_completion':obs.get('application_completion'),'application_completion_provenance':obs.get('application_completion_provenance'),'application_timing_audit':obs.get('application_timing_audit'),'model_stages_ns':obs.get('model_stages_ns'),'model_outer_stage_names':obs.get('model_outer_stage_names'),'model_target_boundary':obs.get('model_target_boundary'),'correctness_success':obs.get('correctness_success'),'prediction_receipt_sha256':obs.get('prediction_receipt_sha256'),'dispatch_started_utc_ns':obs.get('dispatch_started_utc_ns'),'plan_comparison':obs.get('plan_comparison'),'plan_parity_status':obs.get('plan_parity_status'),'query_success':obs.get('query_success'),'platform':outcome['platform'],'source_ledger':'evidence/raw/readiness.jsonl','source_sha256':hashlib.sha256(ledger_raw).hexdigest(),**flags}
source_path=ROOT/'evidence/source/freeze.json';source_raw=source_path.read_bytes();source_ref={'path':'evidence/source/freeze.json','bytes':len(source_raw),'sha256':hashlib.sha256(source_raw).hexdigest()}
def ref(path):
 raw=path.read_bytes();return {'path':str(path.relative_to(ROOT)),'bytes':len(raw),'sha256':hashlib.sha256(raw).hexdigest()}
job_ref=ref(Path(__file__).resolve().parent/'job-job-00000000.json')
result_ref=ref(Path(__file__).resolve().parent/'result-job-00000000.json')
terminal_path=ROOT/'evidence/qualification/stop-resume-current-auditor-v9/readiness-sweep-v1/failed-session-metadata-v1/terminal-evidence.json'
terminal_ref=ref(terminal_path)
sidecar=issuer.issue(ROOT,ledger_relative='evidence/raw/readiness.jsonl',attempt_id=AID,block='readiness',record=record,source_freeze_ref=source_ref,job_ref=job_ref,result_ref=result_ref,terminal_ref=terminal_ref)
assert sidecar['native_issuer']['readiness_training_allowed'] is False
assert sidecar['native_issuer']['subject_block']=='readiness' and sidecar['native_issuer']['subject_attempt_id']==AID
assert sidecar['flags']['benchmark_eligible'] is True
from model_production_adapter import pipeline
class Store: source_sha='a'*64
manifest=pipeline.m.signed({'schema':'STAGED_MODEL_INPUT_CLOSURE_V1','evidence_mode':'NATIVE_CAPTURE','block':'readiness','campaign_id':request['campaign_id'],'catalog_sha256':'a'*64},'manifest_sha256')
try:
 pipeline.verify_authority(ROOT,manifest,Store(),{},allow_confirmation=True)
except ValueError as error:
 assert str(error)=='INPUT_MANIFEST_SCHEMA',str(error)
else:raise AssertionError('readiness unexpectedly admitted as model input')
print(json.dumps({'status':'REAL_READINESS_COMPONENT_ISSUER_PASS_PIPELINE_AUTHORITY_REJECTION_PASS','attempt_id':AID,'block':'readiness','cell_id':CELL,'dispatch_line':selected[0][0],'outcome_line':selected[1][0],'qualification_recomputed':sidecar['native_issuer']['original_qualification_recomputed'],'trace_status':sidecar['native_issuer']['job_trace_status'],'terminal_status':sidecar['native_issuer']['session_terminal_status'],'job_sha256':job_ref['sha256'],'job_bytes':job_ref['bytes'],'result_sha256':result_ref['sha256'],'result_bytes':result_ref['bytes'],'readiness_training_allowed':sidecar['native_issuer']['readiness_training_allowed'],'pipeline_rejection':'INPUT_MANIFEST_SCHEMA','aws_calls_in_probe':0,'worker_or_auditor_invocations':0},sort_keys=True))
