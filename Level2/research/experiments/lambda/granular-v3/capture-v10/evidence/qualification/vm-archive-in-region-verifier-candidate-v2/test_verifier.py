"""Tiny fake-S3 tests. No real data, SDK, deployment or operational lock."""
import gzip,hashlib,importlib.util,io,json,os,sys,tarfile,tempfile,unittest,uuid,zipfile,zipimport,types
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
HERE=Path(__file__).resolve().parent
def module(name,path):
 s=importlib.util.spec_from_file_location(name,path);m=importlib.util.module_from_spec(s);s.loader.exec_module(m);return m
h=module('vm_verifier_test',HERE/'verifier.py');b=module('vm_builder_test',HERE/'builder.py')
class S3:
 def __init__(self,objects,bad=None):self.objects=objects;self.bad=bad;self.calls=[];self.bodies=[];self.puts=[];self.heads=0
 def get_object(self,**kw):
  self.calls.append(kw);data=self.objects[kw['Key']]
  if self.bad=='truncate'and kw['Key']==h.ARCHIVE_KEY:data=data[:-2]
  if self.bad=='corrupt'and kw['Key']==h.ARCHIVE_KEY:data=b'X'+data[1:]
  body=io.BytesIO(data);self.bodies.append(body);return {'Body':body,'ContentLength':len(self.objects[kw['Key']]),'ETag':'"bad"'if self.bad=='etag'else h.ETAG,'ResponseMetadata':{'HTTPStatusCode':200,'RequestId':'get','RetryAttempts':0}}
 def head_object(self,**kw):
  self.heads+=1;return {'ContentLength':h.ARCHIVE_BYTES,'ETag':'"changed"'if self.bad=='head'and self.heads>1 else h.ETAG,'Metadata':{'sha256':h.ARCHIVE_SHA},'ResponseMetadata':{'HTTPStatusCode':200,'RequestId':'head','RetryAttempts':0}}
 def put_object(self,**kw):
  self.puts.append(kw)
  if self.bad=='put':raise OSError('SENSITIVE_ERROR_NOT_EXPOSED')
  self.objects[kw['Key']]=kw['Body'];return {'ETag':'"proof"','ResponseMetadata':{'HTTPStatusCode':200,'RequestId':'put','RetryAttempts':0}}
class Verifier(unittest.TestCase):
 def fixture(self,variant=None):
  bodies=[b'one',b'two',b'three'];rows=[{'path':'original/'+str(i),'bytes':len(x),'mode':0o600,'sha256':h.sha(x),'original_stat':{}}for i,x in enumerate(bodies)];index={'schema_version':1,'backing_chain':{},'encoding':'unaltered','rows':rows};raw=h.encoded(index);out=io.BytesIO()
  with tarfile.open(fileobj=out,mode='w')as t:
   ti=tarfile.TarInfo('index.json');ti.size=len(raw);ti.mode=0o444;t.addfile(ti,io.BytesIO(raw))
   for i,(row,data)in enumerate(zip(rows,bodies)):
    if variant=='missing'and i==2:continue
    ti=tarfile.TarInfo('objects/'+row['sha256']);ti.size=len(data);ti.mode=0o444
    if variant=='link'and i==1:ti.type=tarfile.SYMTYPE;ti.linkname='/outside';ti.size=0
    t.addfile(ti,io.BytesIO(data))
    if variant=='duplicate'and i==0:t.addfile(ti,io.BytesIO(data))
   if variant=='extra':ti=tarfile.TarInfo('unexpected');ti.size=1;t.addfile(ti,io.BytesIO(b'x'))
  archive=gzip.compress(out.getvalue(),mtime=0)
  if variant=='gziptruncated':archive=archive[:-5]
  return raw,archive,sum(map(len,bodies))
 def run_handler(self,root,bad=None,variant=None,restore=None):
  raw,archive,total=self.fixture(variant);job=str(uuid.uuid4());package='a'*64;cfg={'schema_version':1,'archive':{'bucket':h.BUCKET,'key':h.ARCHIVE_KEY,'bytes':len(archive),'sha256':h.sha(archive),'etag':h.ETAG,'version_id':None},'index':{'bucket':h.BUCKET,'key':h.INDEX_KEY,'bytes':len(raw),'sha256':h.sha(raw)},'proof_prefix':h.BASE+'/jobs/'+job};objects={h.INDEX_KEY:raw,h.ARCHIVE_KEY:archive}
  if restore is not None:
   restore(archive,cfg,objects)
  configraw=h.encoded(cfg).decode();env={'VM_ARCHIVE_VERIFIER_CONFIG':configraw,'VM_ARCHIVE_VERIFIER_CONFIG_SHA256':h.sha(configraw.encode()),'VM_VERIFIER_PACKAGE_SHA256':package,'AWS_REGION':h.REGION,'AWS_EXECUTION_ENV':'AWS_Lambda_python3.13'};context=SimpleNamespace(function_version='1',invoked_function_arn=f'arn:aws:lambda:{h.REGION}:{h.ACCOUNT}:function:harsh-lambda-granular-v3-r10-preserve-{package[:12]}:1',memory_limit_in_mb='1024',aws_request_id='request');s3=S3(objects,bad);sentinel=root/'untouched';sentinel.write_bytes(b'user');owned=root/'owned';owned.mkdir()
  with patch.dict(os.environ,env),patch.object(h,'ARCHIVE_BYTES',len(archive)),patch.object(h,'ARCHIVE_SHA',h.sha(archive)),patch.object(h,'INDEX_BYTES',len(raw)),patch.object(h,'INDEX_SHA',h.sha(raw)),patch.object(h,'DECODED_BYTES',total),patch.object(h,'make_client',return_value=(s3,{'boto3':'fixture','botocore':'fixture'})),patch.object(h.tempfile,'mkdtemp',return_value=str(owned)):
   result=h.lambda_handler({'schema_version':1,'job_id':job,'config_sha256':h.sha(configraw.encode())},context)
  self.assertEqual(sentinel.read_bytes(),b'user');self.assertFalse(owned.exists());self.assertTrue(all(x.closed for x in s3.bodies));return result,s3,cfg
 def test_success_fullget_decode_conditional_proof_and_cleanup(self):
  with tempfile.TemporaryDirectory()as t:
   result,s3,cfg=self.run_handler(Path(t));self.assertEqual(result['status'],h.SUCCESS);self.assertEqual(result['decode']['decoded_original_count'],3);self.assertTrue(result['decode']['gzip_fully_drained_eof']);self.assertTrue(all(x['IfNoneMatch']=='*'for x in s3.puts));self.assertEqual(len(s3.calls),2);self.assertEqual(s3.calls[-1]['IfMatch'],h.ETAG);self.assertFalse(result['unlink_authorized']);proof=json.loads(s3.objects[result['proof_ref']['key']]);self.assertTrue(proof['full_get']['single_full_get']);self.assertEqual(proof['query_invocations'],0)
 def test_malformed_extra_duplicate_missing_link_and_gzip_fail(self):
  for variant in ['extra','duplicate','missing','link','gziptruncated']:
   with self.subTest(variant=variant),tempfile.TemporaryDirectory()as t:
    result,s3,_=self.run_handler(Path(t),variant=variant);self.assertNotEqual(result['status'],h.SUCCESS);self.assertTrue(s3.puts[-1]['Key'].endswith('/failure.json'))
 def test_network_etag_fullsha_and_head_fail(self):
  for bad in ['truncate','corrupt','etag','head']:
   with self.subTest(bad=bad),tempfile.TemporaryDirectory()as t:result,_,_=self.run_handler(Path(t),bad=bad);self.assertNotEqual(result['status'],h.SUCCESS)
 def test_proofwrite_failure_no_success_sanitized(self):
  with tempfile.TemporaryDirectory()as t:
   result,_,_=self.run_handler(Path(t),bad='put');self.assertNotEqual(result['status'],h.SUCCESS);self.assertEqual(result['failure_publication'],'FAILED_OR_AMBIGUOUS_NO_RETRY');self.assertNotIn('SENSITIVE',json.dumps(result))
 def test_finite_virtual_prefix_and_sparse_no_file_copy(self):
  def restore(archive,cfg,objects):
   data=archive[:7]+bytes(3)+archive[10:13];plan={'schema_version':1,'plan_id':'opaque','logical_bytes':13,'sha256':h.sha(data),'ranges':[{'source_offset':0,'destination_offset':0,'bytes':7,'sha256':h.sha(archive[:7])},{'source_offset':10,'destination_offset':10,'bytes':3,'sha256':h.sha(archive[10:13])}],'zero_gaps':[{'offset':7,'bytes':3}]};raw=h.encoded({'schema_version':1,'archive_sha256':h.sha(archive),'archive_bytes':len(archive),'plans':[plan]});key=h.BASE+'/restore.json';cfg['restore_manifest_ref']={'bucket':h.BUCKET,'key':key,'bytes':len(raw),'sha256':h.sha(raw)};objects[key]=raw
  with tempfile.TemporaryDirectory()as t:result,_,_=self.run_handler(Path(t),restore=restore);self.assertEqual(result['status'],h.SUCCESS);self.assertEqual(result['virtual_restoration']['count'],1);self.assertFalse(result['virtual_restoration']['plans'][0]['recreated_file_written'])
 def test_virtual_gap_or_bad_hash_refuses(self):
  with tempfile.TemporaryDirectory()as t:
   f=Path(t)/'archive';f.write_bytes(b'abc');plan={'schema_version':1,'plan_id':'x','logical_bytes':2,'sha256':h.sha(b'ab'),'ranges':[{'source_offset':0,'destination_offset':1,'bytes':1,'sha256':h.sha(b'a')}],'zero_gaps':[]};raw=h.encoded({'schema_version':1,'archive_sha256':h.ARCHIVE_SHA,'archive_bytes':h.ARCHIVE_BYTES,'plans':[plan]})
   with self.assertRaisesRegex(ValueError,'RESTORE_EXACT_COVERAGE'):h.virtual_restore(f,raw)
 def test_deterministic_zip_actual_import_no_sdk(self):
  with tempfile.TemporaryDirectory()as t:
   p=Path(t)/'candidate.zip';receipt=b.build_bundle(p);self.assertEqual(p.read_bytes(),b.bundle_bytes());self.assertEqual(receipt['handler'],'handler.lambda_handler')
   with zipfile.ZipFile(p)as z:self.assertEqual(z.namelist(),['handler.py']);self.assertEqual(z.read('handler.py'),(HERE/'verifier.py').read_bytes())
   loader=zipimport.zipimporter(str(p));spec=loader.find_spec('handler');imported=importlib.util.module_from_spec(spec);spec.loader.exec_module(imported);self.assertEqual(imported.SUCCESS,h.SUCCESS)
 def test_version_when_observed_is_passed_and_response_must_match(self):
  with tempfile.TemporaryDirectory()as t:
   root=Path(t);raw,archive,total=self.fixture();s3=S3({h.ARCHIVE_KEY:archive});real_get=s3.get_object
   def getter(**kwargs):self.assertEqual(kwargs['VersionId'],'observed-v1');v=real_get(**kwargs);v['VersionId']='observed-v1';return v
   with patch.object(h,'ARCHIVE_BYTES',len(archive)),patch.object(h,'ARCHIVE_SHA',h.sha(archive)),patch.object(s3,'get_object',side_effect=getter):
    proof=h.archive_get(s3,root/'own',{},'observed-v1');self.assertEqual(proof['version_id'],'observed-v1')
 def test_bad_event_config_has_no_sdk_or_workload_read(self):
  with patch.dict(os.environ,{},clear=True),patch.object(h,'make_client')as client:
   result=h.lambda_handler({},SimpleNamespace());self.assertNotEqual(result['status'],h.SUCCESS);client.assert_not_called()
if __name__=='__main__':unittest.main()
