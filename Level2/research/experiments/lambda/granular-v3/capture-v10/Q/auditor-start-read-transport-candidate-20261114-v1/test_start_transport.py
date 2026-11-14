import importlib.util, sys, unittest, json
from pathlib import Path
from unittest.mock import patch
BASE=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(BASE/'python'));sys.path.insert(0,str(BASE/'tests'))
spec=importlib.util.spec_from_file_location('archive_auditor_session',Path(__file__).with_name('archive_auditor_session.py'))
client=importlib.util.module_from_spec(spec);sys.modules[spec.name]=client;spec.loader.exec_module(client)
import test_archive_auditor_session as helpers
from botocore.exceptions import ConnectionClosedError, ReadTimeoutError
class StartTests(unittest.TestCase):
 def fixture(self,items):
  obj=helpers.poll_fixture(items);obj.timeout=10
  obj.binding.update(session_runtime_source_sha256='runtime',source_sha256='source',code_sha256='code')
  obj.charges=[];obj.invokes=[];obj._record_budget=obj.charges.append;obj._invoke_once=obj.invokes.append
  obj._keys=lambda sid:'fixture/'+sid
  return obj
 def start(self,**changes):
  doc=dict(session_id='fixed-id',session_source_sha256='runtime',auditor_source_sha256='source',auditor_code_sha256='code',max_jobs=1,max_session_seconds=1)
  doc.update(changes);return helpers.poll_response(json.dumps(doc).encode())
 def run_start(self,obj):
  with patch.object(client.uuid,'uuid4',return_value='fixed-id'):obj._start_session()
  obj._thread.join(timeout=1)
 def test_transient_get_retries_without_reinvocation_or_recharge(self):
  obj=self.fixture([ConnectionClosedError(endpoint_url='https://fixture.invalid'),self.start()]);self.run_start(obj)
  self.assertEqual(obj.s3.calls,2);self.assertEqual(obj.charges,['fixed-id']);self.assertEqual(obj.invokes,['fixed-id'])
  self.assertEqual(obj._session_max_seconds,1)
 def test_tls_read_timeout_then_valid_start_preserves_single_charge(self):
  obj=self.fixture([ReadTimeoutError(endpoint_url='https://fixture.invalid'),self.start()]);self.run_start(obj)
  self.assertEqual(obj.s3.calls,2);self.assertEqual(obj.charges,['fixed-id']);self.assertEqual(obj.invokes,['fixed-id'])
 def test_exhaustion_fails_closed_with_single_invoke_and_charge(self):
  obj=self.fixture([ConnectionClosedError(endpoint_url='https://fixture.invalid') for _ in range(3)])
  with self.assertRaisesRegex(client.SessionAuditError,'SESSION_OBJECT_GET_FAILED'):self.run_start(obj)
  obj._thread.join(timeout=1);self.assertEqual(obj.s3.calls,3);self.assertEqual(obj.charges,['fixed-id']);self.assertEqual(obj.invokes,['fixed-id'])
 def test_invalid_binding_does_not_retry(self):
  obj=self.fixture([self.start(auditor_code_sha256='wrong')])
  with self.assertRaisesRegex(client.SessionAuditError,'SESSION_START_BINDING_MISMATCH'):self.run_start(obj)
  self.assertEqual(obj.s3.calls,1);self.assertEqual(obj.charges,['fixed-id'])
if __name__=='__main__':unittest.main()
