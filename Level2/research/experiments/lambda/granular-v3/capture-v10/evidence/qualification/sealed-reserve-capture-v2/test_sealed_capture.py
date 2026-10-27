from pathlib import Path
import contextlib,hashlib,importlib.util,json,sys,tempfile,types,unittest,os
from unittest.mock import patch
HERE=Path(__file__).resolve().parent;CAPTURE=HERE.parents[2];sys.path.insert(0,str(CAPTURE/'python'))
import controller as actual
S=importlib.util.spec_from_file_location('sealed_candidate',HERE/'sealed_capture.py');s=importlib.util.module_from_spec(S);S.loader.exec_module(s)
SECRET='duration_ns=987654321 billedDurationMs=777.125'
class SealedTests(unittest.TestCase):
 def fixture(self,root):
  cfg={'campaign_id':'synthetic','blocks':{'reserve':dict(s.POLICY,seed=1)},'attempt_ceiling':15584,'aws':{'artifact_prefix':'fixture-prefix'}}
  order=[{'cell_id':f'cell-{i}','query':'Q1','scale_factor':1,'memory_mb':1769,'target_partitions':1} for i in range(160)];f=root/'evidence/orders/reserve.json';f.parent.mkdir(parents=True);f.write_bytes(s.raw_json(order))
  f=root/'python/models.py';f.parent.mkdir();f.write_bytes(b'# synthetic prediction runtime');model=root/'evidence/models/frozen.json';model.parent.mkdir();model.write_bytes(s.raw_json({'model_sha256':'synthetic-frozen'}));mp=root/'review.json';mp.write_bytes(b'{}')
  stop=root/'evidence/control/stop-request.json';stop.parent.mkdir(parents=True);stop.write_bytes(s.raw_json({'campaign_id':'synthetic','operation':'STOP_AFTER_CURRENT_ATTEMPT','reason':'test'}))
  (root/'python/controller.py').write_bytes(b'# synthetic controller');pins={'python/controller.py':s.sha(root/'python/controller.py')};gates={}
  for name in s.GATES:
   rel='evidence/gates/'+name+'.json';f=root/rel;f.parent.mkdir(exist_ok=True);receipt='evidence/actions/'+name+'/terminal.json';rp=root/receipt;rp.parent.mkdir(parents=True);rp.write_bytes(b'{}');gate={'receipt_path':receipt,'receipt_sha256':s.sha(rp)};f.write_bytes(s.raw_json(gate));pins[rel]=s.sha(f);pins[receipt]=s.sha(rp);gates[name]=gate
  v={'campaign_id':'synthetic','pins':pins,'baseline':{'reserve_ledger_sha256':hashlib.sha256(b'').hexdigest(),'reserve_dispatches':0,'auditor_dispatches':0,'global_dispatches':0},'max_new_attempts':3,'max_new_sessions':2,'stop_request_sha256':s.sha(stop),'nonreserve_ledgers':{},'model_sha256':'synthetic-frozen'}
  runtime=types.SimpleNamespace(__file__=str(root/'python/models.py'),validate_bundle=lambda model:None)
  ledger='evidence/analysis.jsonl'
  def read(path):return [json.loads(x) for x in Path(path).read_bytes().splitlines()] if Path(path).exists() else []
  def budget(*a):return {'total_dispatches':sum(r['record_type']=='DISPATCH' for rel in (s.LEDGER,ledger) for r in read(root/rel)),'remaining_global':15584}
  ctrl=types.SimpleNamespace(ARCHIVE_AUDITOR_SESSION_LEDGER=ledger,cell_terminal_states=actual.cell_terminal_states,read_records=read,shared_budget_summary=budget,ledger_path=actual.ledger_path,execute_attempt=lambda *a,**k:None,create_archive_auditor_client=lambda *a:None)
  api=types.SimpleNamespace(configuration=lambda _:cfg,require_gate=lambda _,n:gates[n],dispatch=lambda *args,**kwargs:{'block':'reserve','state':'PARTIAL'})
  metadata=types.SimpleNamespace(installed_metadata_clients=lambda *a:contextlib.nullcontext());dns=types.SimpleNamespace(DNSRetryAdapter=lambda **k:types.SimpleNamespace(getaddrinfo=__import__('socket').getaddrinfo))
  return cfg,v,ctrl,api,metadata,dns,runtime,mp
 def test_success_logs_only_sealed_and_public_count_hash_flags(self):
  with tempfile.TemporaryDirectory() as d:
   root=Path(d).resolve();cfg,v,c,api,meta,dns,runtime,mp=self.fixture(root)
   def main(argv):
    self.assertEqual(argv,['--root',str(root),'reserve','--limit','3']);print(SECRET);os.write(2,SECRET.encode())
    for i in range(3):
     c.execute_attempt(root,cfg,'reserve')
     s.append(root/s.LEDGER,{'record_type':'DISPATCH','attempt_id':str(i),'cell_id':'cell-0'})
     s.append(root/s.LEDGER,{'record_type':'OUTCOME','attempt_id':str(i),'cell_id':'cell-0','cohort':'conditioning' if i<2 else 'warm','qualification':{'benchmark_eligible':True},'observation':{'query_success':True,'duration_ns':987654321}})
    for kind in ('DISPATCH','OUTCOME'):s.append(root/c.ARCHIVE_AUDITOR_SESSION_LEDGER,{'record_type':kind,'attempt_id':'session'})
    api.dispatch(types.SimpleNamespace(command='reserve'))
   api.main=main
   with patch.dict(sys.modules,{'models':runtime}):result=s.run(root,mp,v,api,c,meta,dns)
   self.assertEqual(result['status'],'PASS');self.assertEqual(result['new_attempt_count'],3);self.assertTrue(result['owned_ack_retired']);self.assertFalse((root/'evidence/control/stop-resumed.json').exists())
   private=list((root/'evidence/sealed-reserve/capture-control').iterdir())[0];self.assertIn(SECRET,(private/'stdout.bin').read_text());self.assertIn(SECRET,(private/'stderr.bin').read_text())
   for folder in ('evidence/qualification/sealed-reserve-capture-v2/public','evidence/access-audit'):
    for f in (root/folder).rglob('*'):
     if f.is_file():self.assertNotIn(SECRET,f.read_text());self.assertNotIn('987654321',f.read_text());self.assertNotIn('elapsed_ns',f.read_text())
 def test_exception_sealed_no_blind_retry_and_owned_ack_retired(self):
  with tempfile.TemporaryDirectory() as d:
   root=Path(d).resolve();cfg,v,c,api,meta,dns,runtime,mp=self.fixture(root);calls=[]
   def fail(argv):calls.append(argv);raise RuntimeError(SECRET)
   api.main=fail
   with patch.dict(sys.modules,{'models':runtime}):result=s.run(root,mp,v,api,c,meta,dns)
   self.assertEqual(result['status'],'FAIL');self.assertEqual(len(calls),1);self.assertTrue(result['owned_ack_retired']);self.assertNotIn('987654321',json.dumps(result));self.assertFalse((root/'evidence/control/stop-resumed.json').exists());private=list((root/'evidence/sealed-reserve/capture-control').iterdir())[0];self.assertIn(SECRET,(private/'stderr.bin').read_text())
 def test_pending_worker_stops_without_call_or_ack(self):
  with tempfile.TemporaryDirectory() as d:
   root=Path(d).resolve();cfg,v,c,api,meta,dns,runtime,mp=self.fixture(root);s.append(root/s.LEDGER,{'record_type':'DISPATCH','attempt_id':'pending','cell_id':'cell-0'});api.main=lambda *a:self.fail('must not call')
   with patch.dict(sys.modules,{'models':runtime}):result=s.run(root,mp,v,api,c,meta,dns)
   self.assertEqual(result['status'],'FAIL');self.assertFalse((root/'evidence/control/stop-resumed.json').exists())
 def test_integrity_auditor_namespace_mode_and_public_proof_filter(self):
  calls=[];events=[];owner=types.SimpleNamespace(sealed_mode=True,audit_trace=lambda *a,**k:calls.append(k) or {'integrity_only':True,'byte_verification_complete':True,'trace_complete':True,'identity_coverage_complete':True,'object_count':2,'duration_ns':987654321})
  proxy=s.SealedAuditor(owner,{'aws':{'artifact_prefix':'prefix'}},events.append);request={'block':'reserve','cell_id':'cell','attempt_id':'attempt','artifact_prefix':'prefix/sealed-reserve/cell/attempt'}
  for mode in ('ANALYSIS','wrong'):
   with self.assertRaises(ValueError):proxy.audit_trace(request,{}, {},mode=mode)
  proxy.audit_trace(request,{}, {},mode='INTEGRITY_ONLY');self.assertEqual(len(calls),1);self.assertEqual(events[0]['object_count'],2);self.assertNotIn('987654321',json.dumps(events))
  with self.assertRaises(ValueError):proxy.audit_trace(dict(request,artifact_prefix='prefix/discovery/cell/attempt'),{}, {},mode='INTEGRITY_ONLY')
 def test_pending_admission_before_import_or_reserve_access(self):
  with tempfile.TemporaryDirectory() as d:
   root=Path(d).resolve();mp=root/'review.json';mp.write_bytes(s.raw_json({'schema_version':1,'status':'PENDING_ROOT_REVIEW'}))
   with self.assertRaisesRegex(ValueError,'PENDING_FINAL_CAPTURE'):s.admission(root,mp,s.sha(mp))
   self.assertFalse((root/'evidence').exists())
 def test_real_cellstate_keeps_two_conditioning_ten_retained_and_cap24(self):
  records=[]
  for i in range(12):
   records.extend([{'record_type':'DISPATCH','attempt_id':str(i),'cell_id':'cell'}, {'record_type':'OUTCOME','attempt_id':str(i),'cell_id':'cell','cohort':'conditioning' if i<2 else 'retained','qualification':{'benchmark_eligible':True},'observation':{'process_uuid':'same-process','lifecycle':'warm'}}])
  state=actual.CellState(s.POLICY,records,cell_id='cell');self.assertEqual(state.conditioned,2);self.assertEqual(state.retained,10);self.assertTrue(state.complete);self.assertFalse(state.can_dispatch())
  failed=[{'record_type':'DISPATCH','attempt_id':str(i),'cell_id':'cell'} for i in range(24)]
  failed += [{'record_type':'OUTCOME','attempt_id':str(i),'cell_id':'cell','cohort':'excluded','qualification':{'benchmark_eligible':False},'observation':{}} for i in range(24)]
  exhausted=actual.CellState(s.POLICY,failed,cell_id='cell');self.assertFalse(exhausted.complete);self.assertFalse(exhausted.can_dispatch())
 def test_keyboardinterrupt_retires_only_owned_ack_and_changed_ack_is_preserved(self):
  for changed in (False,True):
   with self.subTest(changed=changed),tempfile.TemporaryDirectory() as d:
    root=Path(d).resolve();cfg,v,c,api,meta,dns,runtime,mp=self.fixture(root)
    def stop(argv):
     if changed:(root/'evidence/control/stop-resumed.json').write_bytes(b'other-owner')
     raise KeyboardInterrupt(SECRET)
    api.main=stop
    with patch.dict(sys.modules,{'models':runtime}):result=s.run(root,mp,v,api,c,meta,dns)
    self.assertEqual(result['status'],'FAIL');ack=root/'evidence/control/stop-resumed.json'
    if changed:self.assertEqual(ack.read_bytes(),b'other-owner');self.assertFalse(result['owned_ack_retired'])
    else:self.assertFalse(ack.exists());self.assertTrue(result['owned_ack_retired'])
 def test_recorder_pause_result_is_fail_not_success_and_no_retry(self):
  with tempfile.TemporaryDirectory() as d:
   root=Path(d).resolve();cfg,v,c,api,meta,dns,runtime,mp=self.fixture(root);calls=[]
   api.dispatch=lambda *a:{'block':'reserve','state':'PAUSED_RECORDER_FAILURE','new_attempts':0}
   def main(argv):calls.append(argv);api.dispatch(types.SimpleNamespace(command='reserve'))
   api.main=main
   with patch.dict(sys.modules,{'models':runtime}):result=s.run(root,mp,v,api,c,meta,dns)
   self.assertEqual(result['status'],'FAIL');self.assertEqual(len(calls),1);self.assertTrue(result['owned_ack_retired'])
if __name__=='__main__':unittest.main()
