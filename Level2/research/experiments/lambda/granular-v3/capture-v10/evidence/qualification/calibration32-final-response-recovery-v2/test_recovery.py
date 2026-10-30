import importlib.util,json,sys,types,unittest,uuid
from pathlib import Path
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
import invoke_guard as g
import recover
class GuardTests(unittest.TestCase):
 def setUp(self):
  self.sid=str(uuid.uuid4());self.binding=dict(function_arn='arn:aws:lambda:us-west-1:356764711652:function:auditor:1',version='1',code_sha256='c',source_sha256='s')
  self.records=[dict(record_type='DISPATCH',attempt_id=self.sid,charge='CONSUMED_NO_REFUND',function_arn=self.binding['function_arn'],published_function_version='1',package_sha256='c',source_manifest_sha256='s')]
  self.calls=[];self.client=types.SimpleNamespace(meta=types.SimpleNamespace(config=types.SimpleNamespace(retries={'total_max_attempts':1})),invoke=lambda **kw:self.calls.append(kw) or {'ok':True})
  self.guard=g.InvokeGuard(self.binding,set(),lambda:self.records,lambda:None,lambda v:None)
  self.kw=dict(FunctionName=self.binding['function_arn'],InvocationType='RequestResponse',Payload=json.dumps({'session_id':self.sid}).encode())
 def test_one_charged_and_no_retry(self):
  self.assertEqual(self.guard.invoke(self.client,**self.kw),{'ok':True})
  with self.assertRaises(ValueError):self.guard.invoke(self.client,**self.kw)
  self.assertEqual(len(self.calls),1)
 def test_worker_old_missing_charge_duplicate_sdk_reject(self):
  changes=[lambda:self.kw.update(FunctionName='worker:1'),lambda:self.kw.update(Payload=json.dumps({'session_id':g.OLD_SESSION}).encode()),lambda:self.records.clear(),lambda:self.records.append(dict(self.records[0])),lambda:self.client.meta.config.retries.update(total_max_attempts=2)]
  for change in changes:
   self.setUp();change()
   with self.assertRaises(ValueError):self.guard.invoke(self.client,**self.kw)
   self.assertEqual(self.calls,[])
 def test_error_consumes_invoke(self):
  def fail(**kw):raise ConnectionError('ambiguous')
  self.client.invoke=fail
  with self.assertRaises(ConnectionError):self.guard.invoke(self.client,**self.kw)
  with self.assertRaises(ValueError):self.guard.invoke(self.client,**self.kw)
 def test_default_pending_no_runtime(self):
  from unittest.mock import patch
  with patch.object(recover,'runtime',side_effect=AssertionError('import forbidden')),patch.object(sys,'argv',['recover.py']):recover.main()
 def test_missing_terminal_refuses_before_read(self):
  with self.assertRaises(ValueError):recover.ref(HERE,{'path':'../reserve/secret','sha256':'x'})
 def test_review_bound_source(self):
  with self.assertRaises(ValueError):recover.check_review({'status':'ROOT_REVIEWED_EXACT_FINAL_RESPONSE_RECOVERY'})
class DeltaTests(unittest.TestCase):
 def raw(self,rows):return b''.join(recover.canonical(x) for x in rows)
 def test_exact_calibration_delta(self):
  before=self.raw([{'record_type':'DISPATCH','attempt_id':recover.ATTEMPT}]);out={'record_type':'OUTCOME','attempt_id':recover.ATTEMPT,'cell_id':recover.CELL,'block':'calibration'}
  self.assertEqual(len(recover.validate_calibration_delta(before,before+self.raw([out]))),1)
  for bad in [dict(out,attempt_id='other'),dict(out,record_type='DISPATCH'),dict(out,record_type='RESOLUTION')]:
   with self.assertRaises(ValueError):recover.validate_calibration_delta(before,before+self.raw([bad]))
  with self.assertRaises(ValueError):recover.validate_calibration_delta(before,before+self.raw([out,out]))
  with self.assertRaises(ValueError):recover.validate_calibration_delta(before,b'changed')
 def test_analysis_exact_prefix_session_and_charge(self):
  b={'function_arn':'auditor:1','version':'1','code_sha256':'c','source_sha256':'s'};d={'record_type':'DISPATCH','attempt_id':'new','charge':'CONSUMED_NO_REFUND','function_arn':'auditor:1','published_function_version':'1','package_sha256':'c','source_manifest_sha256':'s'};o={'record_type':'OUTCOME','attempt_id':'new','session_id':'new'};before=self.raw([{'record_type':'DISPATCH','attempt_id':'old'}])
  self.assertEqual(recover.validate_analysis_delta(before,before+self.raw([d,o]),b,'new'),{'new'})
  for rows in [[d,d],[o],[dict(d,attempt_id='old')],[d,dict(o,record_type='RESOLUTION')],[d,dict(o,session_id='old')]]:
   with self.assertRaises(ValueError):recover.validate_analysis_delta(before,before+self.raw(rows),b,'new')
 def test_durable_outcome_close_failure_native_repeat_refused(self):
  # The real native recovery rejects terminal attempts before touching SDK or proof bytes.
  import tempfile
  from unittest.mock import patch
  root=recover.ROOT;sys.path.insert(0,str(root/'python'));import controller
  records=[{'record_type':'DISPATCH','attempt_id':recover.ATTEMPT},{'record_type':'OUTCOME','attempt_id':recover.ATTEMPT}]
  with tempfile.TemporaryDirectory() as t:
   p=Path(t)/'proof.json';p.write_text('{}')
   with patch.object(controller,'read_records',return_value=records),patch.object(controller,'session_clients',side_effect=AssertionError('SDK MUST NOT RUN')):
    with self.assertRaisesRegex(ValueError,'NOT_AN_UNRESOLVED_ATTEMPT'):controller.resolve_attempt(root,'calibration',recover.ATTEMPT,p,config={})
 def test_exact_original_validator_scope(self):
  with recover.runtime(recover.ROOT) as (_,helpers):
   adapted=recover.calibration_session_validator(helpers['measurement_adapter'])
   constants=adapted.__code__.co_consts
   self.assertIn('calibration',constants);self.assertIn('evidence/raw/calibration.jsonl',constants)
   self.assertNotIn('readiness',constants);self.assertNotIn('evidence/raw/readiness.jsonl',constants)
 def test_validator_seam_missing_or_duplicate_refuses(self):
  from unittest.mock import patch
  helper=types.SimpleNamespace(validate_nonreserve_session=lambda:None)
  for source in ['def validate_nonreserve_session(): pass', 'manifest.get("block") == "readiness"\nmanifest.get("block") == "readiness"\n"evidence/raw/readiness.jsonl"']:
   with patch.object(recover.inspect,'getsource',return_value=source):
    with self.assertRaisesRegex(ValueError,'CALIBRATION_VALIDATOR_SEAM_CHANGED'):recover.calibration_session_validator(helper)
 def test_review_sha_required_before_runtime(self):
  from unittest.mock import patch
  with patch.object(recover,'runtime',side_effect=AssertionError('runtime forbidden')):
   with self.assertRaisesRegex(ValueError,'IMMUTABLE_REVIEW_HASH_REQUIRED'):recover.execute(recover.ROOT,{})
if __name__=='__main__':unittest.main()
