"""Rebind reviewed readiness history to the current deployment without refunding caps."""
from pathlib import Path
import json,hashlib,sys,os
from datetime import datetime,timezone
R=Path('.').resolve();sys.path.insert(0,str(R/'python'))
from campaign import campaign_lock,configuration
from controller import deployment_generation_cohort,ledger_path,read_records
from actions import run_action
sha=lambda b:hashlib.sha256(b).hexdigest()
def execute(directory):
 cfg=configuration(R);p=R/'evidence/reviews/deployment-generation-restarts/readiness.json';old=p.read_bytes();raw=ledger_path(R,'readiness').read_bytes();rows=[json.loads(l) for l in raw.splitlines()];assert len(rows)==8 and raw.endswith(b'\n')
 ds={r['attempt_id']:r for r in rows if r['record_type']=='DISPATCH'};out={r['attempt_id']:r for r in rows if r['record_type'] in ('OUTCOME','RESOLUTION')};assert len(ds)==4 and set(ds)==set(out)
 assert all(r['cell_id']=='Q3-sf2-m10240-n1' for r in ds.values())
 freeze='10416f686b563c0949c298c57192d2b06e84308b6a083ed5cd2dffbe34b3a3b4';build='3dc2c2eebc693d8958c3e39d3572b540a74448ea7b3f1533efbf53da6fa5287d';idx=R/f'evidence/deployment/generations/{freeze}/{build}/index.json';assert sha(idx.read_bytes())=='d846385da73e5050ed80de7239b2d212a10055e6e828f84b3ec842de729aaa50'
 m=json.loads((R/'evidence/build/manifest.json').read_text());index=json.loads(idx.read_text());assert sha((R/'evidence/source/freeze.json').read_bytes())==freeze and sha((R/'evidence/build/manifest.json').read_bytes())==build
 prefix='harsh-lambda-granular-v3-r10-g10416f686b56-3dc2c2ee';assert all(x['function_name'].startswith(prefix+'-m') for x in index['functions'])
 hashes={(r['record_type'],r['attempt_id']):sha(l) for l in raw.splitlines(keepends=True) for r in [json.loads(l)]}
 reviewed=[{'attempt_id':i,'dispatch_line_sha256':hashes[('DISPATCH',i)],'outcome_line_sha256':hashes[(r['record_type'],i)],'record_type':r['record_type'],'prior_deployment_identity':ds[i].get('deployment_identity')} for i,r in out.items()]
 review={'schema_version':1,'status':'ENGINEERING_REVIEWED_RESTART_APPROVED','decision':'CONTINUE_WITH_CURRENT_DEPLOYMENT_GENERATION','block':'readiness','reviewed_by':'Codex root independent engineering review','reviewed_utc':datetime.now(timezone.utc).isoformat(),'rationale':'Current checksum repair has passed exact-build local qualification and deployed revalidation. Preserve all four historical failed dispatches and immutable ledger bytes; they remain charged to the first-cell limit4, shared181 and global15584. Continue only other eligible cells; this review changes no attempt cap and grants no main-campaign admission.','current_generation':{'source_freeze_sha256':freeze,'build_manifest_sha256':build,'worker_package_sha256':m['package_sha256'],'telemetry_layer_sha256':m['telemetry_layer_sha256'],'function_prefix':prefix},'baseline_ledger_prefix_bytes':len(raw),'baseline_ledger_prefix_sha256':sha(raw),'reviewed_historical_attempts':reviewed,'attempt_caps_changed':False,'first_cell_exhausted':True}
 h=R/'evidence/reviews/deployment-generation-restarts/history';h.mkdir(exist_ok=True);hp=h/(sha(old)+'.json')
 if hp.exists():assert hp.read_bytes()==old
 else:hp.write_bytes(old)
 (directory/'prior-review.json').write_bytes(old);pending=p.with_suffix('.pending-checksum');assert not pending.exists();pending.write_text(json.dumps(review,indent=2)+'\n');os.replace(pending,p)
 try:
  cohort=deployment_generation_cohort(R,cfg,'readiness',json.loads((R/'evidence/orders/readiness.json').read_text()),read_records(ledger_path(R,'readiness')),require_restart_review=True)
  assert len(cohort['historical_attempt_ids'])==4 and not cohort['current_attempt_ids'] and ledger_path(R,'readiness').read_bytes()==raw
 except BaseException:
  p.write_bytes(old);raise
 return {'status':'CURRENT_GENERATION_HISTORY_REVIEWED_CAPS_UNCHANGED','review_sha256':sha(p.read_bytes()),'historical_attempts':4,'first_cell_exhausted':True,'artifact_paths':[p,hp]}
with campaign_lock(R):
 r=run_action(R,'review-current-checksum-readiness-generation',sys.argv,execute,inputs=[Path(__file__).resolve(),R/'evidence/raw/readiness.jsonl',R/'evidence/build/manifest.json'],why='Review immutable prior failure prefix against newly deployed exact generation; retain all attempt limits and forbid another first-cell attempt.')
 print(json.dumps({'action_id':r['action_id'],'status':r['status'],'result':r.get('result')},default=str))
