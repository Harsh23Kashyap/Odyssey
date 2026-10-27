from pathlib import Path
import json,sys,tempfile,types,unittest,uuid
from unittest.mock import patch
import test_sealed_capture as fixture
s=fixture.s
class Controls(unittest.TestCase):
 def setup_control(self,root,operation):
  p=fixture.SealedTests.fixture(self,root);cfg,v,c,api,meta,dns,runtime,mp=p;c.ARCHIVE_AUDITOR_JOB_LEDGER='evidence/jobs.jsonl';c.ARCHIVE_AUDITOR_JOB_REGISTRY='evidence/registry.jsonl';v.update(operation=operation,max_new_attempts=0,max_new_sessions=0)
  mapping={'configuration':'config/campaign.json','source_freeze':'evidence/source/freeze.json','build':'evidence/build/manifest.json','qualification':'evidence/qualification/telemetry-allocation-x86.json','auditor_binding':'python/archive_auditor_binding.json'}
  for rel in mapping.values():
   f=root/rel;f.parent.mkdir(parents=True,exist_ok=True);f.write_bytes(b'{}');v['pins'][rel]=s.sha(f)
  return p,{k:v['pins'][rel] for k,rel in mapping.items()}
 def baseline(self,root,p):
  cfg,v,c,*_=p;v['baseline'].update(reserve_ledger_sha256=s.state(root,cfg,c,lambda _:None, v['baseline'].get('pending',()))['ledger_sha256'],reserve_dispatches=sum(r['record_type']=='DISPATCH' for r in c.read_records(root/s.LEDGER)),auditor_dispatches=0,global_dispatches=c.shared_budget_summary(root,cfg)['total_dispatches'])
 def test_complete_platform_runs_ordinary_cli_sealed_without_dispatch(self):
  with tempfile.TemporaryDirectory() as d:
   root=Path(d).resolve();p,_=self.setup_control(root,'platform');cfg,v,c,api,meta,dns,runtime,mp=p
   # Real CellState must see all160 cells, two conditioning and ten retained.
   for cell in range(160):
    for n in range(12):
     aid=str(uuid.uuid4());row={'attempt_id':aid,'cell_id':f'cell-{cell}'};s.append(root/s.LEDGER,dict(row,record_type='DISPATCH'));s.append(root/s.LEDGER,dict(row,record_type='OUTCOME',cohort='conditioning' if n<2 else 'retained',qualification={'benchmark_eligible':True},observation={'process_uuid':'proc-'+str(cell)}))
   self.baseline(root,p);before=(root/s.LEDGER).read_bytes();api.dispatch=lambda args:{'platform_gate_eligible':True,'integrity_only':True}
   def main(argv):
    self.assertEqual(argv,['--root',str(root),'platform','--block','reserve']);print(fixture.SECRET);api.dispatch(types.SimpleNamespace(command='platform',block='reserve'))
   api.main=main;result=s.run(root,mp,v,api,c,meta,dns);self.assertEqual(result['status'],'PASS');self.assertEqual(result['complete_cell_count'],160);self.assertEqual(result['new_attempt_count'],0);self.assertEqual((root/s.LEDGER).read_bytes(),before)
 def test_actual_cellstate_known_resource_terminal_included_unknown_exhaustion_rejected(self):
  for resource in (True,False):
   with tempfile.TemporaryDirectory() as d:
    root=Path(d).resolve();p,_=self.setup_control(root,'platform');cfg,v,c,api,meta,dns,runtime,mp=p
    for cell in range(160):
     nrows=12 if cell<158 else 24
     for n in range(nrows):
      aid=str(uuid.uuid4());row={'attempt_id':aid,'cell_id':f'cell-{cell}'};s.append(root/s.LEDGER,dict(row,record_type='DISPATCH'))
      if cell<158:out=dict(row,record_type='OUTCOME',cohort='conditioning' if n<2 else 'retained',qualification={'benchmark_eligible':True},observation={'process_uuid':'proc-'+str(cell)})
      else:out=dict(row,record_type='OUTCOME',qualification={'benchmark_eligible':False,'failure_identity_complete':True,'platform_join_complete':True},observation={'failure':{'category':'OOM' if resource else 'CHECKSUM_FAILURE'}})
      s.append(root/s.LEDGER,out)
    self.baseline(root,p);calls=[];api.dispatch=lambda args:{'platform_gate_eligible':True,'integrity_only':True}
    def main(argv):calls.append(argv);api.dispatch(types.SimpleNamespace(command='platform',block='reserve'))
    api.main=main;result=s.run(root,mp,v,api,c,meta,dns);self.assertEqual(result['status'],'PASS' if resource else 'FAIL');self.assertEqual(len(calls),1 if resource else 0)
    if resource:self.assertEqual((result['complete_cell_count'],result['confirmed_infeasible_cell_count'],result['known_terminal_cell_count']),(158,2,160))
    v.update(operation='capture',max_new_attempts=1);api.main=lambda argv:self.fail('terminal/unknown capture must not call ordinary CLI');meta.installed_metadata_clients=lambda *a:self.fail('must not create SDK context');result=s.run(root,mp,v,api,c,meta,dns);self.assertEqual(result['status'],'PASS' if resource else 'FAIL');self.assertFalse((root/'evidence/control/stop-resumed.json').exists())
    if resource:self.assertTrue(result['capture_already_terminal']);self.assertEqual(result['new_attempt_count'],0)
 def test_worker_proof_reconciles_original_only_and_dispatch_guard_denies(self):
  for malicious in (False,True):
   with tempfile.TemporaryDirectory() as d:
    root=Path(d).resolve();p,ctx=self.setup_control(root,'reconcile-worker');cfg,v,c,api,meta,dns,runtime,mp=p;aid=str(uuid.uuid4());s.append(root/s.LEDGER,{'record_type':'DISPATCH','attempt_id':aid,'cell_id':'cell-0','request_sha256':'a'*64});v['baseline']['pending']=[aid];proof={'kind':'FINAL_WORKER_ARTIFACT','attempt_id':aid,'context':ctx,'request_sha256':'a'*64};f=root/'evidence/sealed-reserve/proof.json';f.write_bytes(s.raw_json(proof));v['proof']={'path':str(f.relative_to(root)),'sha256':s.sha(f)};self.baseline(root,p)
    api.dispatch=lambda args:{'settled':True}
    def main(argv):
     self.assertIn(aid,argv)
     if malicious:c.execute_attempt(root,cfg,'reserve')
     s.append(root/s.LEDGER,{'record_type':'OUTCOME','attempt_id':aid,'cell_id':'cell-0','qualification':{'benchmark_eligible':False}});api.dispatch(types.SimpleNamespace(command='reconcile',block='reserve'))
    api.main=main;result=s.run(root,mp,v,api,c,meta,dns);self.assertEqual(result['status'],'FAIL' if malicious else 'PASS',''.join(x.read_text() for x in (root/'evidence/sealed-reserve/capture-control').glob('*/stderr.bin')));rows=c.read_records(root/s.LEDGER);self.assertEqual(sum(x['record_type']=='DISPATCH' for x in rows),1);self.assertEqual(len(rows),1 if malicious else 2)
 def test_joint_pending_session_can_close_without_touching_related_worker(self):
  for related_matches in (True,False):
   with tempfile.TemporaryDirectory() as d:
    root=Path(d).resolve();p,ctx=self.setup_control(root,'reconcile-session');cfg,v,c,api,meta,dns,runtime,mp=p;aid=str(uuid.uuid4());sid=str(uuid.uuid4());s.append(root/s.LEDGER,{'record_type':'DISPATCH','attempt_id':aid,'cell_id':'cell-0','request_sha256':'a'*64});s.append(root/c.ARCHIVE_AUDITOR_SESSION_LEDGER,{'record_type':'DISPATCH','attempt_id':sid});v['baseline'].update(pending=[aid],related_pending_worker_id=aid)
    proof={'kind':'SEALED_SESSION_PROTOCOL_TERMINAL','session_id':sid,'context':ctx,'jobs':[{'attempt_id':aid if related_matches else str(uuid.uuid4())}]};f=root/'evidence/sealed-reserve/proof.json';f.write_bytes(s.raw_json(proof));v['proof']={'path':str(f.relative_to(root)),'sha256':s.sha(f)};self.baseline(root,p);v['baseline']['auditor_dispatches']=1;before=(root/s.LEDGER).read_bytes();calls=[];original_load=s.load
    def reconcile(*args,**kwargs):calls.append(True);s.append(root/c.ARCHIVE_AUDITOR_SESSION_LEDGER,{'record_type':'OUTCOME','attempt_id':sid})
    def loader(name,path):return types.SimpleNamespace(reconcile_session=reconcile) if name=='sealed_session_recovery_pinned' else original_load(name,path)
    rp=root/'evidence/qualification/sealed-reserve-capture-v3/sealed_recovery.py';rp.parent.mkdir(parents=True,exist_ok=True);rp.write_bytes(b'# synthetic orchestration seam');validator=types.SimpleNamespace(__file__=str(root/'python/archive_auditor_session.py'))
    # The full recovery protocol is independently exercised in test_recovery_protocol;
    # this seam isolates supervisor pending-ID ordering and unchanged worker bytes.
    with patch.object(s,'load',loader),patch.dict(sys.modules,{'archive_auditor_session':validator}):result=s.run(root,mp,v,api,c,meta,dns)
    self.assertEqual(result['status'],'PASS' if related_matches else 'FAIL',''.join(x.read_text() for x in (root/'evidence/sealed-reserve/capture-control').glob('*/stderr.bin')));self.assertEqual(calls,[True] if related_matches else []);self.assertEqual((root/s.LEDGER).read_bytes(),before)
if __name__=='__main__':unittest.main()
