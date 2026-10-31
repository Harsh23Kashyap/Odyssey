import base64,hashlib,importlib.util,io,json,tempfile,types,unittest
from pathlib import Path
from unittest.mock import Mock
H=Path(__file__).resolve().parent
spec=importlib.util.spec_from_file_location('transport',H/'s3_code_transport.py');m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
class Error(Exception):
 def __init__(self,code):self.response={'Error':{'Code':code}}
class Tests(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.root=Path(self.tmp.name);self.package=self.root/'worker.zip';self.package.write_bytes(b'EXACT COMPILED WORKER');self.sha=hashlib.sha256(self.package.read_bytes()).hexdigest();self.calls=[]
  self.client=Mock();self.client.meta.config.retries={'total_max_attempts':1};self.client.get_function_configuration.side_effect=Error('ResourceNotFoundException');self.client.create_function.return_value={'FunctionName':'harsh-test','Version':'1','CodeSha256':base64.b64encode(bytes.fromhex(self.sha)).decode()}
  self.s3=Mock();self.s3.put_object.return_value={'VersionId':'version-one'}
  self.s3.get_object.side_effect=lambda **kw:{'Body':io.BytesIO(self.package.read_bytes()),'VersionId':'version-one','Metadata':{'sha256':self.sha}}
  self.expected={'FunctionName':'harsh-test'};self.tags={'campaign':'test','source_freeze':'abc'};self.path=self.root/'intent.json'
 def tearDown(self):self.tmp.cleanup()
 def write(self,path,value):
  with Path(path).open('x')as f:json.dump(value,f)
  self.calls.append(('durable',value['status']))
 def create(self):
  return m.create_once(self.client,self.s3,expected=self.expected,package=self.package,package_sha=self.sha,bucket='bucket',key='sha-key',tags=self.tags,intent_path=self.path,atomic_create_json=self.write,validate_function=lambda *a:None,preconditions=lambda:self.calls.append(('preconditions',True)))
 def test_s3_code_exact_publish_tags_and_durable_intent(self):
  def created(**kw):
   self.assertTrue(self.path.exists());self.assertEqual(self.calls[-1],('durable','CREATE_STARTED'));return {'Version':'1'}
  self.client.create_function.side_effect=created;self.create();args=self.client.create_function.call_args.kwargs
  self.assertEqual(args['Code'],{'S3Bucket':'bucket','S3Key':'sha-key','S3ObjectVersion':'version-one'});self.assertTrue(args['Publish']);self.assertEqual(args['Tags'],self.tags);self.assertEqual(self.client.create_function.call_count,1);self.assertEqual(sum(x[0]=='preconditions' for x in self.calls),2)
 def test_ambiguity_has_durable_terminal_and_no_retry(self):
  self.client.create_function.side_effect=TimeoutError()
  with self.assertRaisesRegex(RuntimeError,'UNRESOLVED'):self.create()
  self.assertEqual(self.client.create_function.call_count,1);self.assertFalse(json.loads(self.path.with_name('intent-result.json').read_text())['create_retry_allowed'])
  with self.assertRaisesRegex(ValueError,'INTENT_EXISTS'):self.create()
  self.assertEqual(self.client.create_function.call_count,1)
 def test_sdk_retries_rejected_before_cloudmutation(self):
  self.client.meta.config.retries={'total_max_attempts':2}
  with self.assertRaisesRegex(ValueError,'RETRIES'):self.create()
  self.s3.put_object.assert_not_called();self.client.create_function.assert_not_called()
 def test_existing_foreign_function_rejected(self):
  self.client.get_function_configuration.side_effect=None;self.client.get_function_configuration.return_value={'FunctionArn':'arn','CodeSha256':'x'};self.client.list_tags.return_value={'Tags':{'campaign':'foreign'}}
  with self.assertRaisesRegex(ValueError,'FOREIGN'):self.create()
  self.s3.put_object.assert_not_called();self.client.create_function.assert_not_called()
 def test_s3_corruption_prevents_create(self):
  self.s3.get_object.side_effect=lambda **kw:{'Body':io.BytesIO(b'corrupted'),'VersionId':'version-one','Metadata':{'sha256':self.sha}}
  with self.assertRaisesRegex(ValueError,'BYTES_MISMATCH'):self.create()
  self.assertFalse(self.path.exists());self.client.create_function.assert_not_called()
 def test_existing_object_is_full_get_verified(self):
  self.s3.put_object.side_effect=Error('PreconditionFailed');self.create();self.s3.get_object.assert_called_once();self.client.create_function.assert_called_once()
 def test_readonly_absence_does_not_authorize_retry(self):
  r=m.reconcile(self.client,self.expected,self.sha,self.tags,lambda *a:None);self.assertFalse(r['create_retry_allowed']);self.assertIn('NOT_PROOF',r['status']);self.client.create_function.assert_not_called()
 def test_unique_existing_version_adopts_without_create(self):
  self.client.get_function_configuration.side_effect=None;self.client.get_function_configuration.return_value={'FunctionArn':'arn','CodeSha256':'x'};self.client.list_tags.return_value={'Tags':self.tags};self.client.list_versions_by_function.return_value={'Versions':[{'Version':'$LATEST','CodeSha256':'x'},{'Version':'1','CodeSha256':'x'}]}
  r=self.create();self.assertEqual(r['version'],'1');self.s3.put_object.assert_not_called();self.client.create_function.assert_not_called();self.assertFalse(self.path.exists())
if __name__=='__main__':unittest.main()
