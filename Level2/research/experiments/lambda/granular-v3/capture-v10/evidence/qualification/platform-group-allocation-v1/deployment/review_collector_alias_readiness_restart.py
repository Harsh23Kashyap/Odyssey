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
 cfg=configuration(R);p=R/'evidence/reviews/deployment-generation-restarts/readiness.json';old=p.read_bytes();raw=ledger_path(R,'readiness').read_bytes();rows=[json.loads(l) for l in raw.splitlines()];assert len(rows)==10 and raw.endswith(b'\n')
 ds={r['attempt_id']:r for r in rows if r['record_type']=='DISPATCH'};out={r['attempt_id']:r for r in rows if r['record_type'] in ('OUTCOME','RESOLUTION')};assert len(ds)==5 and set(ds)==set(out)
 assert sum(r['cell_id']=='Q3-sf2-m10240-n1' for r in ds.values())==4 and sum(r['cell_id']=='Q6-sf2-m10240-n1' for r in ds.values())==1
 freeze='c613a56d42e300419908371dbc0974990b50015c302cf0b2911344c7179292ef';build='7df2125675925d9bce4d7d22dae411a15c72ec0dd0e9bf8c41522d6d203aadc0';idx=R/f'evidence/deployment/generations/{freeze}/{build}/index.json';assert sha(idx.read_bytes())=='d4137e0be7e616ddad3d1477b86a7d2e795ed4bcbc33cfbcddf0ff47358515ff'
 m=json.loads((R/'evidence/build/manifest.json').read_text());index=json.loads(idx.read_text());assert sha((R/'evidence/source/freeze.json').read_bytes())==freeze and sha((R/'evidence/build/manifest.json').read_bytes())==build
 prefix='harsh-lambda-granular-v3-r10-gc613a56d42e3-7df21256';assert all(x['function_name'].startswith(prefix+'-m') for x in index['functions'])
 hashes={(r['record_type'],r['attempt_id']):sha(l) for l in raw.splitlines(keepends=True) for r in [json.loads(l)]}
 reviewed=[{'attempt_id':i,'dispatch_line_sha256':hashes[('DISPATCH',i)],'outcome_line_sha256':hashes[(r['record_type'],i)],'record_type':r['record_type'],'prior_deployment_identity':ds[i].get('deployment_identity')} for i,r in out.items()]
 review={'schema_version':1,'status':'ENGINEERING_REVIEWED_RESTART_APPROVED','decision':'CONTINUE_WITH_CURRENT_DEPLOYMENT_GENERATION','block':'readiness','reviewed_by':'Codex root independent engineering review','reviewed_utc':datetime.now(timezone.utc).isoformat(),'rationale':'Current controller alias repair has passed exact-build local qualification and deployed revalidation. Preserve four historical failed dispatches and the excluded Q6 audit-mismatch dispatch and immutable ledger bytes; The four Q3 dispatches remain charged to the first-cell limit4; the Q6 dispatch remains charged to its limit2. All five remain charged to shared181 and global15584. Continue only other eligible cells; this review changes no attempt cap and grants no main-campaign admission.','current_generation':{'source_freeze_sha256':freeze,'build_manifest_sha256':build,'worker_package_sha256':m['package_sha256'],'telemetry_layer_sha256':m['telemetry_layer_sha256'],'function_prefix':prefix},'baseline_ledger_prefix_bytes':len(raw),'baseline_ledger_prefix_sha256':sha(raw),'reviewed_historical_attempts':reviewed,'attempt_caps_changed':False,'first_cell_exhausted':True}
 h=R/'evidence/reviews/deployment-generation-restarts/history';h.mkdir(exist_ok=True);hp=h/(sha(old)+'.json')
 if hp.exists():assert hp.read_bytes()==old
 else:hp.write_bytes(old)
 (directory/'prior-review.json').write_bytes(old);pending=p.with_suffix('.pending-checksum');assert not pending.exists();pending.write_text(json.dumps(review,indent=2)+'\n');os.replace(pending,p)
 try:
  cohort=deployment_generation_cohort(R,cfg,'readiness',json.loads((R/'evidence/orders/readiness.json').read_text()),read_records(ledger_path(R,'readiness')),require_restart_review=True)
  assert len(cohort['historical_attempt_ids'])==5 and not cohort['current_attempt_ids'] and ledger_path(R,'readiness').read_bytes()==raw
 except BaseException:
  p.write_bytes(old);raise
 return {'status':'CURRENT_GENERATION_HISTORY_REVIEWED_CAPS_UNCHANGED','review_sha256':sha(p.read_bytes()),'historical_attempts':5,'first_cell_exhausted':True,'artifact_paths':[p,hp]}
with campaign_lock(R):
 r=run_action(R,'review-current-checksum-readiness-generation',sys.argv,execute,inputs=[Path(__file__).resolve(),R/'evidence/raw/readiness.jsonl',R/'evidence/build/manifest.json'],why='Review immutable prior failure prefix against newly deployed exact generation; retain all attempt limits and forbid another first-cell attempt.')
 print(json.dumps({'action_id':r['action_id'],'status':r['status'],'result':r.get('result')},default=str))
