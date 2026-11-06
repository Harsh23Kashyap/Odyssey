"""Bind actual current-runtime readiness receipts without rerunning queries."""
import json,hashlib,sys
from pathlib import Path
root=Path(__file__).resolve().parents[3];sys.path.insert(0,str(root/'python'))
from actions import atomic_create_json,campaign_lock,digest
import campaign,controller
with campaign_lock(root):
 p=root/'evidence/raw/readiness.jsonl';raw=p.read_bytes();assert len(raw)==70455249 and hashlib.sha256(raw).hexdigest()=='b74cd3b18ccd2c681acdbb024cd5d77045e36f8cd1ccdb0d562496ef9de2d9e8'
 config=campaign.configuration(root);g,bridge=controller.resolve_operation_generation(root,config,controller.build_artifact_path(root,'worker_package_path','worker.zip'),controller.build_artifact_path(root,'telemetry_layer_path','telemetry-layer.zip'),purpose=None);assert bridge is None
 records=controller.read_records(p);order=json.loads((root/'evidence/orders/readiness.json').read_bytes());cohort=controller.deployment_generation_cohort(root,config,'readiness',order,records,require_restart_review=True,generation_override=g)
 ids=set(cohort['current_attempt_ids']);assert len(ids)==37
 ds={};out={};hashes={}
 for line in raw.splitlines(keepends=True):
  r=json.loads(line);a=r.get('attempt_id')
  if a in ids:
   if r['record_type']=='DISPATCH':ds[a]=r
   elif r['record_type']in ('OUTCOME','RESOLUTION'):out[a]=r
   hashes[a,r['record_type']]=hashlib.sha256(line).hexdigest()
 assert set(ds)==set(out)==ids
 rows=[]
 for a in sorted(ids):
  r=out[a];q=r['qualification'];assert q['benchmark_eligible'] and not q['qualification_errors'];assert all(q[k]is True for k in ['query_correct','trace_complete','archive_complete','collector_s3_capture_complete','platform_join_complete','identity_complete','cleanup_success'])
  rel=Path(r['artifact_index_path']);assert not rel.is_absolute()and '..'not in rel.parts
  idx=root/rel;assert idx.is_file()and not idx.is_symlink()
  rows.append({'attempt_id':a,'cell_id':r['cell_id'],'dispatch_line_sha256':hashes[a,'DISPATCH'],'terminal_line_sha256':hashes[a,r['record_type']],'terminal_record_type':r['record_type'],'qualification':q,'deployment_identity':ds[a]['deployment_identity'],'artifact_index_ref':{'path':str(rel),'bytes':idx.stat().st_size,'sha256':digest(idx)}})
 assert len({x['cell_id']for x in rows})==37 and p.read_bytes()==raw
 result={'schema':'current-runtime-37-readiness-baseline-v1','status':'CANONICAL_COHORT_AND_37_ELIGIBLE_RECEIPTS_BOUND_NOT_NEW_MEASUREMENTS','source_freeze_sha256':g.source_freeze_sha256,'build_manifest_sha256':g.build_manifest_sha256,'deployment_index_sha256':digest(g.directory/'index.json'),'ledger_prefix_bytes':len(raw),'ledger_prefix_sha256':hashlib.sha256(raw).hexdigest(),'rows':rows,'new_native_qualification_claimed':False,'trace_reaudit_performed':False,'query_invoked':False,'reserve_opened':False}
 dest=Path(__file__).parent/'current-runtime-37-baseline-v1.json';atomic_create_json(dest,result);print(json.dumps({'path':str(dest.relative_to(root)),'sha256':digest(dest),'eligible_cells':37,'canonical_cohort_validated':True}))
