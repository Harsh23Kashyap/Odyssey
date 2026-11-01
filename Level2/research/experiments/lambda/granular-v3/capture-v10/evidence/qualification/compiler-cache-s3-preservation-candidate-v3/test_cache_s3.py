import importlib.util,io,json,tempfile,unittest,sys,subprocess,os
from pathlib import Path
from unittest.mock import patch
spec=importlib.util.spec_from_file_location('candidate',Path(__file__).with_name('cache_s3.py'));m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
class FakeS3:
 def __init__(self):self.objects={};self.calls=[];self.corrupt=False;self.putfail=None
 def put_object(self,**kw):
  self.calls.append(('put',kw['Key']));assert kw['ExpectedBucketOwner']==m.ACCOUNT and kw['IfNoneMatch']=='*';body=kw['Body'];blocks=[]
  while b:=body.read(8*1024**2):assert len(b)<=m.BUFFER;blocks.append(b)
  payload=b''.join(blocks);assert len(payload)==kw['ContentLength'];assert m.base64.b64encode(bytes.fromhex(m.sha(payload))).decode()==kw['ChecksumSHA256']
  if self.putfail:raise self.putfail
  self.objects[kw['Key']]=payload;return {'ResponseMetadata':{'HTTPStatusCode':200,'RequestId':'fake-put'}}
 def get_object(self,**kw):
  self.calls.append(('get',kw['Key']));assert kw['ExpectedBucketOwner']==m.ACCOUNT
  return {'Body':io.BytesIO(b'corrupt'if self.corrupt else self.objects[kw['Key']]),'ContentLength':len(b'corrupt'if self.corrupt else self.objects[kw['Key']]),'ResponseMetadata':{'RequestId':'fake-get','HTTPStatusCode':200}}
class Fixture(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.root=Path(self.tmp.name).resolve();self.p=self.root/'target/debug/deps/generated.rlib';self.p.parent.mkdir(parents=True);self.p.write_bytes(b'generatedfixture\n'*65536);self.p.chmod(0o640)
  old=m.metadata(self.p)|{'path':str(self.p.relative_to(self.root)),'sha256':m.digest(self.p)};stage=self.root/'compressed';subprocess.run(['/usr/bin/ditto','--hfsCompression','--noclone',str(self.p),str(stage)],check=True);os.replace(stage,self.p);st=m.metadata(self.p)
  self.done={'before':old,'sha256':old['sha256'],'path':old['path'],'after':{'inode':st['inode'],'ctime_ns':st['ctime_ns'],'flags':32}};dp=self.root/'done.json';dp.write_bytes(m.encode(self.done));done_ref=m.reference(self.root,dp)
  self.row={'path':old['path'],'bytes':st['bytes'],'sha256':old['sha256'],'stat':st,'done_ref':done_ref,'remote':{'bucket':m.BUCKET,'key':m.PREFIX+old['sha256'],'bytes':st['bytes'],'sha256':old['sha256']}}
  protect=self.root/'STOP-fixture';protect.write_bytes(b'originalstop');self.refs=[m.reference(self.root,protect)];self.original={'rows':[old]}
  self.doc={'schema':'FINITE_COMPILER_CACHE_S3_PLAN_V1','aws':{'profile':m.PROFILE,'account':m.ACCOUNT,'region':m.REGION,'bucket':m.BUCKET,'prefix':m.PREFIX},'rows':[self.row],'protected_refs':self.refs,'ack_relative':'ACK','provenance':{},'source_freeze_sha256':'f'*64}
  self.fake=FakeS3();project=Path(__file__).resolve().parents[3];sys.path.insert(0,str(project/'python'))
 def seams(self):
  from contextlib import ExitStack
  s=ExitStack();s.enter_context(patch.object(m,'quiet'));s.enter_context(patch.object(m,'origin',return_value=self.original));s.enter_context(patch.object(m,'source_authority',return_value='f'*64));s.enter_context(patch.object(m,'excluded_metadata',return_value=(set(),set())));s.enter_context(patch.object(m,'clients',return_value=(self.fake,{'account':m.ACCOUNT,'arn':'fake-fixture'})));return s
 def preserve(self):
  from actions import run_action
  planfile=self.root/'plan.json';planfile.write_bytes(m.encode(self.doc));self.plan_ref=m.reference(self.root,planfile)
  def callback(directory):
   result=m.preserve(self.root,self.doc,m.TX+'/preserve');return dict(result,artifact_paths=[self.root/m.TX/'preserve/TERMINAL.json'])
  with self.seams():
   action=run_action(self.root,'engineering-command',m.preservation_argv(self.root,self.plan_ref,m.TX+'/preserve','python3'),callback,inputs=[Path(m.__file__).resolve(),planfile])
  self.action_ref=m.reference(self.root,self.root/'evidence/actions'/action['action_id']/'terminal.json');return action['result']
 def review(self,ref):return {'status':'ROOT_APPROVED_EXACT_PRESERVED_COMPILER_CACHE_RECLAIM','plan_sha256':m.sha(m.encode(self.doc)),'preservation_terminal_ref':ref,'tool_sha256':m.digest(Path(m.__file__)),'preservation_action_terminal_ref':getattr(self,'action_ref',{}),'plan_ref':getattr(self,'plan_ref',{})}
 def test_full_preserve_then_later_reclaim_real_temp_lock_fake_sdk(self):
  original=self.p.read_bytes();proof=self.preserve();self.assertEqual(proof['files'],1);self.assertEqual(self.p.read_bytes(),original)
  ref=m.reference(self.root,self.root/m.TX/'preserve/TERMINAL.json')
  with self.seams():m.reclaim(self.root,self.doc,ref,self.review(ref),m.TX+'/reclaim')
  self.assertFalse(self.p.exists());self.assertEqual(next(iter(self.fake.objects.values())),original)
 def test_corrupt_remote_no_success_or_unlink(self):
  self.fake.corrupt=True
  with self.assertRaisesRegex(ValueError,'GET_HEADERS_MISMATCH|REMOTE_BODY_MISMATCH'):self.preserve()
  self.assertTrue(self.p.exists());self.assertFalse((self.root/m.TX/'preserve/TERMINAL.json').exists())
 def test_missing_proof_refuses_reclaim(self):
  self.preserve();q=self.root/m.TX/'preserve/TERMINAL.json';proof=json.loads(q.read_bytes());proof['proofs']=[];q.write_bytes(m.encode(proof));ref=m.reference(self.root,q)
  # Native receipt remains bound to original body; tampered proof fails before deletion.
  with self.assertRaisesRegex(ValueError,'PRESERVATION_NATIVE_OUTPUT_REQUIRED'):m.reclaim(self.root,self.doc,ref,self.review(ref),m.TX+'/reclaim')
  self.assertTrue(self.p.exists())
 def test_wrong_owner_refuses_before_put(self):
  with self.seams(),patch.object(m,'clients',return_value=(self.fake,{'account':'000'})):
   with self.assertRaisesRegex(ValueError,'WRONG_AWS_OWNER'):m.preserve(self.root,self.doc,m.TX+'/preserve')
  self.assertFalse(self.fake.calls)
 def test_changed_source_refuses_before_network(self):
  self.p.write_bytes(b'changed')
  with self.assertRaises(ValueError):self.preserve()
  self.assertFalse(self.fake.calls)
 def test_active_or_protected_refuses(self):
  with self.seams(),patch.object(m,'quiet',side_effect=ValueError('ACTIVE_FILE')):
   with self.assertRaisesRegex(ValueError,'ACTIVE_FILE'):m.preserve(self.root,self.doc,m.TX+'/active')
  with self.seams(),patch.object(m,'excluded_metadata',return_value=({self.p},set())):
   with self.assertRaisesRegex(ValueError,'PROTECTED_CACHE_SELECTION'):m.preserve(self.root,self.doc,m.TX+'/protected')
 def test_scope_excludes_executable_dylib_release_workspace(self):
  for p in ('target/debug/worker','target/debug/libx.dylib','target/release/x.rlib','../foreign/target/debug/x.o','other/target/debug/x.o'):self.assertFalse(m.scope(p))
 def test_transport_failure_never_get_or_retry(self):
  self.fake.putfail=TimeoutError('fixture ambiguous')
  with self.assertRaisesRegex(ValueError,'PUT_FAILED_OR_AMBIGUOUS'):self.preserve()
  self.assertEqual(len(self.fake.calls),1);self.assertTrue(self.p.exists())
 def test_412_requires_full_existing_body(self):
  class Already(Exception):response={'ResponseMetadata':{'HTTPStatusCode':412,'RequestId':'fake-412'}}
  self.fake.objects[self.row['remote']['key']]=self.p.read_bytes();self.fake.putfail=Already();result=self.preserve();self.assertEqual(result['proofs'][0]['status'],'FULL_GET_SHA256_VERIFIED')
 def test_origin_cannot_be_caller_green(self):
  with self.assertRaisesRegex(ValueError,'EXACT_ORIGINAL_V4_PLAN'):m.origin(self.root,{'original_plan_ref':{'sha256':'0'*64}})
if __name__=='__main__':unittest.main()
