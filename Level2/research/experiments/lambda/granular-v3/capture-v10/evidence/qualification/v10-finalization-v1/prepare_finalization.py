"""Prepare reviewable V10 pins from settled evidence; never AWS/ACK/gates/dispatch."""
from pathlib import Path
import argparse,ast,difflib,hashlib,importlib.util,json,os,re,sys
HERE=Path(__file__).resolve().parent
DRIVER='evidence/qualification/partial-audit-continuation-v1/bounded-readiness-driver-v10/run_bounded_readiness.py'
DRIVER_SHA='d4d1d97eb048709e91fb4dbb73999bdb8ab080c2542f2b00d618dd86fdc30d0c'
TEST='evidence/qualification/partial-audit-continuation-v1/bounded-readiness-driver-v10/test_pending_final_recovery.py'
EMPTY='evidence/qualification/session-response-recovery-v1/zero-job-9e642acd-v1/proof.json'
EMPTY_SHA='0b0453ed23cf5ae1437de029aa076a9223144f12c337337c721ed378f433066b'
CONTROLLER_SHA='848ed0823887cc01799d8091b61b404d24ac5d997205b966bd12d3025a4af912'
class FinalizeError(RuntimeError):pass
def need(v,code):
 if not v:raise FinalizeError(code)
def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def jb(v):return (json.dumps(v,sort_keys=True,separators=(',',':'),allow_nan=False)+'\n').encode()
def load(path):
 spec=importlib.util.spec_from_file_location('pinned_pending_v10_finalization',path);m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m);return m
def relpath(root,value):
 p=Path(value);need(not p.is_absolute() and '..' not in p.parts and not any('reserve' in x.lower() or 'confirmation' in x.lower() for x in p.parts),'FINALIZE_PATH_SCOPE')
 cursor=root
 for part in p.parts:cursor=cursor/part;need(not cursor.is_symlink(),'FINALIZE_SYMLINK_REFUSED')
 return cursor

def replace_assignment(source,name,value):
 value={key:value[key] for key in sorted(value)} if isinstance(value,dict) else value
 tree=ast.parse(source);nodes=[n for n in tree.body if isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id==name for t in n.targets)];need(len(nodes)==1,'ASSIGNMENT_NOT_UNIQUE:'+name);node=nodes[0];lines=source.splitlines(keepends=True);return ''.join(lines[:node.lineno-1])+name+' = '+repr(value)+'\n'+''.join(lines[node.end_lineno:])

def settled_snapshot(root,driver):
 need(sha(root/'python/controller.py')==CONTROLLER_SHA,'ACTIVE_CONTROLLER_CHANGED')
 sys.path.insert(0,str(root/'python'));import controller,campaign
 cfg=campaign.configuration(root);need(not(root/'evidence/control/stop-resumed.json').exists(),'ACTIVE_ACK_PRESENT')
 for related in {root,*((root/p).resolve() for p in cfg.get('related_campaign_roots',[]))}:need(not(related/'evidence/raw/reserve.jsonl').exists(),'RESERVE_LEDGER_PRESENT_STOP_BEFORE_BUDGET_READ')
 for block in cfg['blocks']:
  if block=='reserve':continue
  records=controller.read_records(controller.ledger_path(root,block));ds=[r['attempt_id'] for r in records if r.get('record_type')=='DISPATCH'];ts=[r['attempt_id'] for r in records if r.get('record_type') in ('OUTCOME','RESOLUTION')];need(len(set(ds))==len(ds) and len(set(ts))==len(ts) and set(ds)==set(ts),'PENDING_OR_DUPLICATE_WORKER:'+block)
 rows=controller.read_records(controller.ledger_path(root,'readiness'));order=json.loads((root/'evidence/orders/readiness.json').read_bytes());cohort=controller.deployment_generation_cohort(root,cfg,'readiness',order,rows,require_restart_review=True);ids=cohort['current_attempt_ids'];analysis=controller.read_records(root/controller.ARCHIVE_AUDITOR_SESSION_LEDGER)
 ad=[r['attempt_id'] for r in analysis if r.get('record_type')=='DISPATCH'];ao=[r.get('session_id') or r['attempt_id'] for r in analysis if r.get('record_type') in ('OUTCOME','RESOLUTION')];need(len(set(ad))==len(ad) and len(set(ao))==len(ao) and set(ad)==set(ao),'PENDING_OR_DUPLICATE_ANALYSIS')
 states={cell['cell_id']:controller.CellState(cfg['blocks']['readiness'],[r for r in rows if r['cell_id']==cell['cell_id']],ids,cell_id=cell['cell_id']) for cell in order};accepted=sum(r.get('record_type')=='OUTCOME' and r.get('attempt_id') in ids and r.get('qualification',{}).get('benchmark_eligible') is True for r in rows)
 need(accepted==38 and sum(state.complete for state in states.values())==38 and sum(state.can_dispatch() for state in states.values())==2,'NOT_EXACTLY_FINAL_TWO_DISPATCHABLE_CELLS')
 live=controller.shared_budget_summary(root,cfg);counts={'global_dispatches':live['total_dispatches'],'shared_readiness_dispatches':live['blocks']['readiness']['dispatches'],'local_readiness_dispatches':sum(r.get('record_type')=='DISPATCH' for r in rows),'local_readiness_outcomes':sum(r.get('record_type') in ('OUTCOME','RESOLUTION') for r in rows),'auditor_session_dispatches':len(ad),'auditor_session_outcomes':len(ao),'accepted_attempts':accepted}
 need(live['attempt_ceiling']==15584 and live['blocks']['readiness']['allocation']==181 and live['remaining_global']>=4 and live['blocks']['readiness']['remaining']>=2,'INSUFFICIENT_FINAL_BATCH_BUDGET')
 bound=['python/controller.py','config/campaign.json','evidence/source/freeze.json','evidence/build/manifest.json','evidence/raw/readiness.jsonl',controller.ARCHIVE_AUDITOR_SESSION_LEDGER,'evidence/qualification/in-region-archive-auditor/job-registry.jsonl','evidence/qualification/in-region-archive-auditor/job-budget.jsonl']
 return controller,rows,analysis,counts,{p:sha(root/p) for p in bound}

def prepare(root,worker,worker_sha,output):
 root=Path(root).resolve();source=relpath(root,DRIVER);need(sha(source)==DRIVER_SHA,'PENDING_DRIVER_CHANGED');d=load(source)
 need(all(v is None for v in d.START.values()) and d.V10_CONTINUATION_REVIEW_SHA256=='PENDING_ROOT_REVIEW','DRIVER_NOT_PENDING')
 need(sha(root/'evidence/source/freeze.json')==d.SOURCE_FREEZE_SHA256 and sha(root/'evidence/build/manifest.json')==d.BUILD_MANIFEST_SHA256 and sha(root/'evidence/qualification/telemetry-allocation-x86.json')==d.QUALIFICATION_SHA256,'FINALIZE_SOURCE_BUILD_QUALIFICATION_CHANGED')
 controller,rows,analysis,counts,bound=settled_snapshot(root,d)
 worker_path=relpath(root,worker);empty_path=relpath(root,EMPTY);need(sha(worker_path)==worker_sha and sha(empty_path)==EMPTY_SHA,'MACHINE_PROOF_HASH_CHANGED')
 worker_doc=json.loads(worker_path.read_bytes());empty_doc=json.loads(empty_path.read_bytes());d.validate_worker_recovery_audit(root,controller,analysis,worker_doc)
 empty_terminal=next(r for r in analysis if r.get('record_type')=='OUTCOME' and (r.get('session_id') or r.get('attempt_id'))==d.EMPTY_SESSION_ID);empty_metadata=d._read_bound_json(root,empty_terminal['evidence_path'],empty_terminal['evidence_sha256']);d.validate_empty_session_audit(root,controller,empty_doc,empty_terminal,empty_metadata)
 recovered=next(r for r in rows if r.get('record_type')=='OUTCOME' and r.get('attempt_id')==d.RECOVERY_WORKER_ID)
 need(Path(output).parts[:3]==('evidence','qualification','v10-finalization-v1'),'FINALIZE_EVIDENCE_OUTPUT_SCOPE')
 directory=relpath(root,output);need(not directory.exists(),'FINALIZE_OUTPUT_EXISTS');directory.mkdir(parents=True)
 review={'schema_version':1,'status':'ROOT_REVIEWED_V10_READINESS_BASELINE','baseline':counts,'source_freeze_sha256':d.SOURCE_FREEZE_SHA256,'build_manifest_sha256':d.BUILD_MANIFEST_SHA256,'qualification_sha256':d.QUALIFICATION_SHA256,'recovered_worker_attempt_id':d.RECOVERY_WORKER_ID,'recovered_worker_outcome_sha256':hashlib.sha256(d.json_bytes(recovered)).hexdigest(),'empty_auditor_session_id':d.EMPTY_SESSION_ID,'empty_session_terminal_sha256':hashlib.sha256(d.json_bytes(empty_terminal)).hexdigest(),'fullget_proofs':[{'purpose':'worker_recovery','path':str(worker_path.relative_to(root)),'sha256':worker_sha},{'purpose':'empty_session_closure','path':EMPTY,'sha256':EMPTY_SHA}]}
 review_path=directory/'continuation-review.json';review_path.write_bytes(jb(review));review_sha=sha(review_path)
 candidate=source.read_text()
 for name,value in [('START',counts),('V10_CONTINUATION_REVIEW',str(review_path.relative_to(root))),('V10_CONTINUATION_REVIEW_SHA256',review_sha)]:candidate=replace_assignment(candidate,name,value)
 (directory/'pending-original.py').write_bytes(source.read_bytes());(directory/'candidate-driver.py').write_text(candidate);(directory/'driver.diff').write_text(''.join(difflib.unified_diff(source.read_text().splitlines(True),candidate.splitlines(True),fromfile=DRIVER+'@pending',tofile=DRIVER+'@final')))
 original_test=(root/TEST).read_text();needle='''  self.assertTrue(all(x is None for x in d.START.values()));self.assertEqual(d.REMAINING_CELLS,2);self.assertEqual(d.MAX_BATCHES,1)
  with self.assertRaisesRegex(d.DriverError,'FINAL_CONTEXT_PINS_PENDING'):d.SupervisedReadinessDriver(Path('/no-capture'),d.QUALIFICATION_SHA256)
  with self.assertRaisesRegex(d.DriverError,'BASELINE_COUNTERS_PENDING'):d.require_final_baseline_pins()
''';replacement='''  self.assertEqual(d.REMAINING_CELLS,2);self.assertEqual(d.MAX_BATCHES,1)
  with patch.object(d,'START',{key:None for key in d.START}),patch.object(d,'V10_CONTINUATION_REVIEW_SHA256','PENDING_ROOT_REVIEW'):
   with self.assertRaisesRegex(d.DriverError,'FINAL_CONTEXT_PINS_PENDING'):d.SupervisedReadinessDriver(Path('/no-capture'),d.QUALIFICATION_SHA256)
   with self.assertRaisesRegex(d.DriverError,'BASELINE_COUNTERS_PENDING'):d.require_final_baseline_pins()
''';need(original_test.count(needle)==1,'FINAL_PENDING_TEST_SEAM_CHANGED');candidate_test=original_test.replace(needle,replacement);(directory/'test-original.py').write_text(original_test);(directory/'candidate-test.py').write_text(candidate_test);(directory/'test.diff').write_text(''.join(difflib.unified_diff(original_test.splitlines(True),candidate_test.splitlines(True),fromfile=TEST+'@pending',tofile=TEST+'@final')))
 plan={'status':'V10_FINALIZATION_PREPARED_NOT_APPLIED','driver_path':DRIVER,'pending_driver_sha256':DRIVER_SHA,'candidate_driver_sha256':sha(directory/'candidate-driver.py'),'test_path':TEST,'pending_test_sha256':sha(root/TEST),'candidate_test_sha256':sha(directory/'candidate-test.py'),'review_path':str(review_path.relative_to(root)),'review_sha256':review_sha,'baseline':counts,'bound_files':bound,'worker_proof_path':str(worker_path.relative_to(root)),'worker_proof_sha256':worker_sha,'empty_proof_path':EMPTY,'empty_proof_sha256':EMPTY_SHA,'aws_calls':0,'worker_invocations':0,'applied':False};(directory/'plan.json').write_bytes(jb(plan));return plan

def apply(root,plan_path):
 root=Path(root).resolve();need(Path(plan_path).parts[:3]==('evidence','qualification','v10-finalization-v1'),'FINALIZE_PLAN_SCOPE');path=relpath(root,plan_path);plan=json.loads(path.read_bytes());directory=path.parent
 need(plan.get('status')=='V10_FINALIZATION_PREPARED_NOT_APPLIED' and plan.get('applied') is False and plan.get('driver_path')==DRIVER and plan.get('test_path')==TEST and plan.get('pending_driver_sha256')==DRIVER_SHA,'FINALIZE_PLAN_INVALID_OR_TARGET_SCOPE')
 need(not(root/'evidence/control/stop-resumed.json').exists(),'ACTIVE_ACK_PRESENT')
 for rel,h in plan['bound_files'].items():need(sha(relpath(root,rel))==h,'PREPARED_EVIDENCE_CHANGED:'+rel)
 for rel,h in [(plan['driver_path'],plan['pending_driver_sha256']),(plan['test_path'],plan['pending_test_sha256']),(plan['worker_proof_path'],plan['worker_proof_sha256']),(plan['empty_proof_path'],plan['empty_proof_sha256']),(plan['review_path'],plan['review_sha256'])]:need(sha(relpath(root,rel))==h,'PREPARED_TARGET_OR_PROOF_CHANGED')
 need(sha(directory/'candidate-driver.py')==plan['candidate_driver_sha256'] and sha(directory/'candidate-test.py')==plan['candidate_test_sha256'],'PREPARED_CANDIDATE_CHANGED')
 expected=(root/DRIVER).read_text()
 for name,value in [('START',plan['baseline']),('V10_CONTINUATION_REVIEW',plan['review_path']),('V10_CONTINUATION_REVIEW_SHA256',plan['review_sha256'])]:expected=replace_assignment(expected,name,value)
 need((directory/'candidate-driver.py').read_text()==expected,'CANDIDATE_CHANGES_MORE_THAN_FINAL_PINS')
 for rel,name in [(plan['driver_path'],'candidate-driver.py'),(plan['test_path'],'candidate-test.py')]:
  target=root/rel;temporary=target.with_name(target.name+'.finalize-temp');need(not temporary.exists(),'FINALIZE_TEMP_EXISTS');temporary.write_bytes((directory/name).read_bytes());os.replace(temporary,target)
 result={'status':'V10_FINAL_PINS_APPLIED_TESTS_AND_OPERATIONAL_PREFLIGHT_STILL_REQUIRED','driver_sha256':sha(root/plan['driver_path']),'test_sha256':sha(root/plan['test_path']),'review_sha256':plan['review_sha256'],'aws_calls':0,'worker_invocations':0};(directory/'apply-receipt.json').write_bytes(jb(result));return result

def main():
 p=argparse.ArgumentParser();sub=p.add_subparsers(dest='mode',required=True);a=sub.add_parser('prepare');a.add_argument('--root',type=Path,default=Path.cwd());a.add_argument('--worker-proof',required=True);a.add_argument('--worker-proof-sha',required=True);a.add_argument('--output',required=True);b=sub.add_parser('apply');b.add_argument('--root',type=Path,default=Path.cwd());b.add_argument('--plan',required=True);args=p.parse_args();print(json.dumps(prepare(args.root,args.worker_proof,args.worker_proof_sha,args.output) if args.mode=='prepare' else apply(args.root,args.plan),sort_keys=True))
if __name__=='__main__':main()
