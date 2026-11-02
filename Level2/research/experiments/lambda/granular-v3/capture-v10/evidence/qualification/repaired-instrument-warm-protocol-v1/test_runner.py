import io,json,tempfile,unittest,subprocess,sys,time
from pathlib import Path
from unittest.mock import patch
import run_matrix as m

class FakeProc:
 _pid=800000
 def __init__(self,cmd,**kw):
  FakeProc._pid+=1;self.pid=FakeProc._pid;self.returncode=None;self.stdout=io.BytesIO(b'o'*(m.LOG_CAP+50));self.stderr=io.BytesIO(b'e'*17)
  self.cmd=cmd;args=dict(zip(cmd,cmd[1:]));out=Path(cmd[cmd.index('--output')+1]);mode=cmd[cmd.index('--trace-mode')+1];rounds=int(cmd[cmd.index('--rounds')+1]);fresh='--fresh-process' in cmd
  fault=cmd[cmd.index('--fault-case')+1] if '--fault-case' in cmd else None
  value={'source_freeze_sha256':m.EXPECTED_FREEZE,'build_manifest_sha256':m.EXPECTED_BUILD,'helper_sha256':m.EXPECTED_HELPER,'launcher_sha256':m.EXPECTED_LAUNCHER,'trace_mode':mode,'requested_rounds':rounds,'fresh_process':fresh,'complete':fault is None}
  if fault:value.update(failure_case=fault,fault_triggered=True,failure_type='TRACE_CAP' if fault=='trace_cap' else 'COLLECTOR_SINK_FAILURE',helper_teardown_complete=True,worker_teardown_complete=True,partial_evidence_retained=True)
  (out/'result.json').write_text(json.dumps(value))
 def wait(self,timeout=None):self.returncode=0;return 0
 def poll(self):return self.returncode

class RunnerTests(unittest.TestCase):
 def test_commands_cover_mode_and_distinct_fresh_process_controls(self):
  s=m.scenarios();self.assertEqual(len(s),8)
  for mode in ('on','off'):
   x=[v for v in s if v['trace_mode']==mode and v['kind']!='failure']
   self.assertEqual([(v['rounds'],v['fresh_process']) for v in x],[(20,False),(1,True),(1,True)])
   self.assertNotEqual(x[1]['id'],x[2]['id'])
  self.assertEqual([v['fault_case'] for v in s if v['kind']=='failure'],['trace_cap','collector_sink_failure'])
  self.assertGreater(m.scenario_timeout(s[0]),260);self.assertLessEqual(m.scenario_timeout(s[0]),1800)
  self.assertTrue(all(m.scenario_timeout(v)<1800 for v in s))
 def test_fake_end_to_end_matrix_keeps_trace_modes_distinct_and_bounded_logs(self):
  with tempfile.TemporaryDirectory() as d:
   receipts=[]
   for sc in m.scenarios():
    job=Path(d)/sc['id'];result=m.execute(base_command=['fixture-runner'],output_root=job,scenario_id=sc['id'],popen=FakeProc)
    self.assertEqual(result['status'],'SCENARIO_COMPLETE')
    receipts.append(job/sc['id']/'runner-receipt.json')
   audit=m.audit_scenario_receipts(receipts)
   self.assertEqual(audit['status'],'MATRIX_AUDIT_COMPLETE');self.assertEqual(audit['observed_count'],8)
   first=json.loads(receipts[0].read_text())
   self.assertEqual(first['stdout']['bytes_seen'],m.LOG_CAP+50);self.assertEqual(first['stdout']['saved_bytes'],m.LOG_CAP);self.assertTrue(first['stdout']['truncated'])
   self.assertIn('--trace-mode',first['command']);self.assertIn('on',first['command'])
   for mode in ('on','off'):
    rr=json.loads((Path(d)/f'{mode}-warm20'/f'{mode}-warm20/runner-receipt.json').read_text())
    self.assertEqual(rr['result']['trace_mode'],mode)
 def test_failure_case_requires_typed_trigger_and_teardown(self):
  class BadFault(FakeProc):
   def __init__(self,cmd,**kw):
    super().__init__(cmd,**kw)
    if '--fault-case' in cmd:
     p=Path(cmd[cmd.index('--output')+1])/'result.json';x=json.loads(p.read_text());x['fault_triggered']=False;p.write_text(json.dumps(x))
  with tempfile.TemporaryDirectory() as d:
   result=m.execute(base_command=['fixture-runner'],output_root=Path(d)/'out',scenario_id='failure-trace_cap',popen=BadFault)
   self.assertEqual(result['status'],'SCENARIO_FAILED_FAIL_CLOSED')
   receipt=json.loads((Path(d)/'out/failure-trace_cap/runner-receipt.json').read_text())
   self.assertFalse(receipt['passed']);self.assertEqual(receipt['result']['failure_case'],'trace_cap')

 def test_failure_case_requires_exact_fault_type_and_combined_audit_rechecks_identity(self):
  class WrongType(FakeProc):
   def __init__(self,cmd,**kw):
    super().__init__(cmd,**kw)
    if '--fault-case' in cmd:
     p=Path(cmd[cmd.index('--output')+1])/'result.json';x=json.loads(p.read_text());x['failure_type']='COLLECTOR_SINK_FAILURE';p.write_text(json.dumps(x))
  with tempfile.TemporaryDirectory() as d:
   job=Path(d)/'out';result=m.execute(base_command=['fixture-runner'],output_root=job,scenario_id='failure-trace_cap',popen=WrongType)
   self.assertEqual(result['status'],'SCENARIO_FAILED_FAIL_CLOSED')
   rr=job/'failure-trace_cap/runner-receipt.json';audit=m.audit_scenario_receipts([rr])
   self.assertEqual(audit['status'],'MATRIX_AUDIT_INCOMPLETE_FAIL_CLOSED')

 def test_combined_audit_rechecks_every_reported_identity(self):
  with tempfile.TemporaryDirectory() as d:
   receipts=[]
   for sc in m.scenarios():
    job=Path(d)/sc['id'];m.execute(base_command=['fixture-runner'],output_root=job,scenario_id=sc['id'],popen=FakeProc)
    receipts.append(job/sc['id']/'runner-receipt.json')
   p=next(p for p in receipts if 'off-fresh1' in str(p));x=json.loads(p.read_text());x['result']['launcher_sha256']='0'*64;p.write_text(json.dumps(x))
   audit=m.audit_scenario_receipts(receipts)
   self.assertEqual(audit['status'],'MATRIX_AUDIT_INCOMPLETE_FAIL_CLOSED')
   self.assertTrue(any('receipt validation failed: off-fresh1' in e for e in audit['errors']))

 def test_timeout_terminates_owned_process_group_and_children(self):
  code='import signal,subprocess,sys,time; signal.signal(signal.SIGTERM, signal.SIG_IGN); subprocess.Popen([sys.executable,"-c","import signal,time;signal.signal(signal.SIGTERM,signal.SIG_IGN);time.sleep(60)"]); time.sleep(60)'
  proc=subprocess.Popen([sys.executable,'-c',code],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,start_new_session=True)
  time.sleep(.1);receipt=m.terminate_group(proc,grace=.15)
  self.assertTrue(receipt['group_stopped'],receipt)

 def test_result_and_audit_receipt_reads_are_size_capped(self):
  with tempfile.TemporaryDirectory() as d:
   p=Path(d)/'result.json';p.write_text(' '*129)
   with patch.object(m,'MAX_RESULT_BYTES',128):
    self.assertEqual(m._read_result(p),{'invalid_result_size':129})
   with patch.object(m,'MAX_RECEIPT_BYTES',16):
    result=m.audit_scenario_receipts([p])
    self.assertEqual(result['status'],'MATRIX_AUDIT_INCOMPLETE_FAIL_CLOSED')

if __name__=='__main__':unittest.main(verbosity=2)
