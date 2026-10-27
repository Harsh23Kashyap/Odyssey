from pathlib import Path
import copy,hashlib,importlib.util,io,json,tempfile,unittest
from unittest.mock import patch
HERE=Path(__file__).resolve().parent;ROOT=HERE.parents[2];spec=importlib.util.spec_from_file_location('publisher_candidate',HERE/'publish_fixtures.py');p=importlib.util.module_from_spec(spec);spec.loader.exec_module(p)
class Conflict(Exception):
 response={'Error':{'Code':'PreconditionFailed'}}
class FakeS3:
 def __init__(self,version=None):self.objects={};self.version=version;self.puts=[];self.gets=[];self.bodies=[];self.mode=None
 def put_object(self,**kw):
  self.puts.append(kw);assert kw['IfNoneMatch']=='*';assert kw['ContentLength']==len(kw['Body']);key=kw['Key']
  if key in self.objects:raise Conflict()
  self.objects[key]=kw['Body'];return {'VersionId':self.version}
 def head_object(self,**kw):return {'ContentLength':len(self.objects[kw['Key']]),'VersionId':self.version,'ETag':'"'+hashlib.md5(self.objects[kw['Key']]).hexdigest()+'"'}
 def get_object(self,**kw):
  self.gets.append(kw);head=self.head_object(**kw);assert kw['IfMatch']==head['ETag'];assert kw.get('VersionId')==self.version;data=self.objects[kw['Key']];body=io.BytesIO(data[:-1] if self.mode=='truncated' else data);self.bodies.append(body);value=dict(head,Body=body,ResponseMetadata={'HTTPStatusCode':200,'HTTPHeaders':{}})
  if self.mode=='range':value['ContentRange']='bytes 0-1/2'
  if self.mode=='mutated':value['ETag']='"changed"'
  return value
class Publish(unittest.TestCase):
 @classmethod
 def setUpClass(cls):cls.manifest=json.loads((ROOT/p.MANIFEST).read_bytes())
 def root(self,d):
  root=Path(d).resolve();manifest=copy.deepcopy(self.manifest)
  for entry in manifest['fixtures']:
   source=ROOT/Path(p.MANIFEST).parent/entry['artifact_path'];dest=root/Path(p.MANIFEST).parent/entry['artifact_path'];dest.parent.mkdir(parents=True,exist_ok=True);dest.write_bytes(source.read_bytes())
  cfg={'aws':{'bucket':'fixture-bucket','artifact_prefix':'campaigns/synthetic'}};f=root/'config/campaign.json';f.parent.mkdir();f.write_bytes(p.raw(cfg));return root,manifest,cfg
 def test_actual_r3_source_and_full_provenance_preflight(self):self.assertEqual(p.prepare(ROOT),self.manifest)
 def test_exact_three_publications_all_version_modes_and_no_overwrite(self):
  for version,state,mode in ((None,'UNVERSIONED','UNVERSIONED_CONTENT_ADDRESSED'),('null','NULL_VERSION','UNVERSIONED_CONTENT_ADDRESSED'),('immutable-v1','VERSIONED','VERSION_PINNED')):
   with self.subTest(version=version),tempfile.TemporaryDirectory() as d:
    root,m,cfg=self.root(d);s3=FakeS3(version)
    with patch.object(p,'prepare',return_value=m):
     catalog=p.publish(root,'receipts/first',m,cfg,s3);again=p.publish(root,'receipts/second',m,cfg,s3)
    self.assertEqual(len(catalog['fixtures']),3);self.assertEqual(len(s3.puts),6);self.assertEqual(len(s3.objects),3);self.assertTrue(all(b.closed for b in s3.bodies))
    for row in catalog['fixtures']:
     self.assertEqual(row['storage_identity_mode'],mode);self.assertEqual(row['version_state'],state);self.assertEqual(row['version_id'],version);self.assertEqual(row['key'],'campaigns/synthetic/output-fixtures/sha256/'+row['artifact_sha256']);receipt=json.loads((root/row['archive_receipt_path']).read_bytes());self.assertEqual(receipt['sha256'],row['artifact_sha256']);self.assertEqual(receipt['etag'],row['etag'])
    for row in again['fixtures']:self.assertEqual(json.loads((root/row['archive_receipt_path']).read_bytes())['conditional_put_outcome'],'PREEXISTING_CONDITIONAL_CONFLICT')
 def test_partial_or_foreign_get_never_emits_catalog_and_closes_body(self):
  for mode in ('truncated','range','mutated'):
   with self.subTest(mode=mode),tempfile.TemporaryDirectory() as d:
    root,m,cfg=self.root(d);s3=FakeS3();s3.mode=mode
    with patch.object(p,'prepare',return_value=m),self.assertRaises(ValueError):p.publish(root,'receipts/failed',m,cfg,s3)
    self.assertFalse((root/'receipts/failed/catalog.json').exists());self.assertTrue(all(x.closed for x in s3.bodies));self.assertEqual(len(s3.puts),1)
 def test_conflicting_existing_bytes_and_local_mutation_fail_closed(self):
  with tempfile.TemporaryDirectory() as d:
   root,m,cfg=self.root(d);s3=FakeS3();first=m['fixtures'][0];s3.objects['campaigns/synthetic/output-fixtures/sha256/'+first['artifact_sha256']]=b'foreign'
   with patch.object(p,'prepare',return_value=m),self.assertRaises(ValueError):p.publish(root,'receipts/conflict',m,cfg,s3)
   self.assertEqual(next(iter(s3.objects.values())),b'foreign');self.assertFalse((root/'receipts/conflict/catalog.json').exists())
  with tempfile.TemporaryDirectory() as d:
   root,m,cfg=self.root(d);(root/Path(p.MANIFEST).parent/m['fixtures'][0]['artifact_path']).write_bytes(b'bad');s3=FakeS3()
   with patch.object(p,'prepare',return_value=m),self.assertRaises(ValueError):p.publish(root,'receipts/local',m,cfg,s3)
   self.assertEqual(s3.puts,[])
 def test_symlink_output_denied_before_put(self):
  with tempfile.TemporaryDirectory() as d:
   root,m,cfg=self.root(d);(root/'real').mkdir();(root/'alias').symlink_to(root/'real',target_is_directory=True);s3=FakeS3()
   with self.assertRaises(ValueError):p.publish(root,'alias/new',m,cfg,s3)
   self.assertEqual(s3.puts,[])
 def test_sdk_write_client_has_one_attempt_and_explicit_account(self):
  import boto3,types
  clients=[]
  class Session:
   def __init__(self,**kwargs):self.kwargs=kwargs;self.assertions=kwargs
   def client(self,name,**kwargs):
    clients.append((name,kwargs['config']))
    return types.SimpleNamespace(get_caller_identity=lambda:{'Account':'123'}) if name=='sts' else types.SimpleNamespace(name='s3')
  with patch.object(boto3,'Session',Session):p.explicit_s3({'aws':{'profile':'named','region':'region','account':'123'}})
  self.assertEqual([(name,cfg.retries['total_max_attempts']) for name,cfg in clients],[('sts',3),('s3',1)])
 def test_lost_ack_transport_only_reconciles_one_put_and_absence_fails(self):
  from botocore.exceptions import ReadTimeoutError
  for committed in (True,False):
   with self.subTest(committed=committed),tempfile.TemporaryDirectory() as d:
    root,m,cfg=self.root(d)
    class Lost(FakeS3):
     def put_object(self,**kw):
      if committed:super().put_object(**kw)
      else:self.puts.append(kw)
      raise ReadTimeoutError(endpoint_url='https://synthetic.invalid')
    s3=Lost()
    with patch.object(p,'prepare',return_value=m):
     if committed:
      catalog=p.publish(root,'receipt/lost',m,cfg,s3);self.assertEqual(len(s3.puts),3)
      for row in catalog['fixtures']:self.assertEqual(json.loads((root/row['archive_receipt_path']).read_bytes())['conditional_put_outcome'],'PUT_ACK_UNKNOWN_RECONCILED_BY_FULL_GET')
     else:
      with self.assertRaises(KeyError):p.publish(root,'receipt/lost',m,cfg,s3)
      self.assertEqual(len(s3.puts),1);self.assertFalse((root/'receipt/lost/catalog.json').exists())
 def test_definite_permission_tls_logic_errors_stop_without_get_or_catalog(self):
  from botocore.exceptions import ClientError,SSLError
  errors=[ClientError({'Error':{'Code':'AccessDenied'},'ResponseMetadata':{'HTTPStatusCode':403}},'PutObject'),SSLError(endpoint_url='https://synthetic.invalid',error=ValueError('certificate')),ValueError('logic')]
  for error in errors:
   with self.subTest(error=type(error).__name__),tempfile.TemporaryDirectory() as d:
    root,m,cfg=self.root(d)
    class Failed(FakeS3):
     def put_object(self,**kw):self.puts.append(kw);raise error
    s3=Failed()
    with patch.object(p,'prepare',return_value=m),self.assertRaisesRegex(p.PublicationError,'PUT_DEFINITE_FAILURE') as caught:p.publish(root,'receipt/failed',m,cfg,s3)
    self.assertEqual(caught.exception.evidence['error_class'],type(error).__name__)
    if isinstance(error,ClientError):self.assertEqual(caught.exception.evidence,{'error_class':'ClientError','error_code':'AccessDenied','http_status':403})
    self.assertEqual(len(s3.puts),1);self.assertEqual(s3.gets,[]);self.assertFalse((root/'receipt/failed/catalog.json').exists())
 def test_publisher_source_mutation_during_get_prevents_catalog(self):
  with tempfile.TemporaryDirectory() as d:
   root,m,cfg=self.root(d);source=root/'publisher-copy.py';source.write_bytes(Path(p.__file__).read_bytes())
   class Mutating(FakeS3):
    def get_object(self,**kw):
     response=super().get_object(**kw);source.write_bytes(source.read_bytes()+b'\n# changed');return response
   s3=Mutating()
   with patch.object(p,'prepare',return_value=m),patch.object(p,'__file__',str(source)),self.assertRaisesRegex(ValueError,'SOURCE_CHANGED_DURING_PUBLICATION'):p.publish(root,'receipt/changed',m,cfg,s3)
   self.assertFalse((root/'receipt/changed/catalog.json').exists());self.assertEqual(len(s3.puts),3)
if __name__=='__main__':unittest.main()
