"""Actual read-only reviewed V3 compiler cache plan. No SDK/upload/reclaim."""
from pathlib import Path
import importlib.util,json,hashlib,os
ROOT=Path(__file__).resolve().parents[3];HERE=Path(__file__).resolve().parent
TOOL=ROOT/'evidence/qualification/compiler-cache-s3-preservation-candidate-v3/cache_s3.py';SHA='f208a9fad9c9410d207e1a649ad895d3cddf31cbffedd933c5d073c4d03fca01'
assert hashlib.sha256(TOOL.read_bytes()).hexdigest()==SHA
spec=importlib.util.spec_from_file_location('reviewed_compiler_cache_v3',TOOL);m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
config=json.loads((ROOT/'config/campaign.json').read_bytes());assert m.PREFIX==config['aws']['artifact_prefix'].rstrip('/')+'/qualification/host-compiler-cache/sha256/'
tx=ROOT/'evidence/qualification/transparent-host-compression-transactions/combined-reviewed-v4-1'
provenance={
 'original_plan_ref':m.reference(ROOT,ROOT/'evidence/qualification/transparent-host-compression-combined-plan-v1/plan.json'),
 'compression_intent_ref':m.reference(ROOT,tx/'INTENT.json'),
 'compression_terminal_ref':m.reference(ROOT,tx/'TERMINAL.json'),
 'full_reconciliation_ref':m.reference(ROOT,ROOT/'evidence/qualification/transparent-host-compression-combined-reconciliation-v2/result.json'),
 'full_reconciliation_action_ref':m.reference(ROOT,ROOT/'evidence/actions/4065b8f7a3b74c7bb973a7c432eda587/terminal.json'),
 'done_refs':{p.name.split('.')[0]:m.reference(ROOT,p)for p in tx.glob('*.DONE.json')}}
review=json.loads((ROOT/'evidence/qualification/transparent-host-compression-combined-plan-v1/root-review.json').read_bytes())
print(json.dumps({'status':'STARTING_READ_ONLY_PLAN','tool_sha256':SHA,'source_prefix':m.PREFIX,'done_refs':len(provenance['done_refs'])}),flush=True)
plan=m.plan(ROOT,provenance,review['protected_refs'],'evidence/control/stop-resumed.json')
plan.update(tool_ref=m.reference(ROOT,TOOL),actual_plan_scope='ACTUAL_READ_ONLY_COMPILER_CACHE_S3_PRESERVATION_PLAN_NOT_UPLOAD_OR_RECLAIM_APPROVAL')
m.create(HERE/'plan.json',plan)
print(json.dumps({'status':'ACTUAL_READ_ONLY_PLAN_CREATED_NO_SDK','plan_ref':m.reference(ROOT,HERE/'plan.json'),'selected_files':len(plan['rows']),'logical_bytes':sum(r['bytes']for r in plan['rows']),'selected_allocated_bytes':sum(r['stat']['allocated_bytes']for r in plan['rows'])},sort_keys=True),flush=True)
