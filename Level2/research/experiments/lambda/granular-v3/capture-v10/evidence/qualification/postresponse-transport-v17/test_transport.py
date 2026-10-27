import hashlib, importlib.util, io, json, pathlib, sys, tempfile, unittest
from unittest.mock import patch
HERE=pathlib.Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
import postresponse_scope as scope
from retry_verifier import ReadTimeoutError
ROOT=HERE.parents[2]
sys.path.insert(0,str(ROOT/'python'))
import remote_archive

def write(path,value,raw=False):
 path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes(value if raw else json.dumps(value).encode())
def sha(path):return hashlib.sha256(path.read_bytes()).hexdigest()
class Body:
 def __init__(self,raw,fail=False):self.raw=io.BytesIO(raw);self.fail=fail;self.closed=False
 def read(self,n):
  if self.fail:self.fail=False;raise ReadTimeoutError(endpoint_url='https://s3.test')
  return self.raw.read(n)
 def close(self):self.closed=True
class S3:
 def __init__(self,raw,failures=0):self.raw=raw;self.failures=failures;self.calls=[];self.bodies=[]
 def head_object(self,**kw):return {'ContentLength':len(self.raw),'ETag':'"fixed"','VersionId':'v1'}
 def get_object(self,**kw):
  self.calls.append(kw);b=Body(self.raw,len(self.calls)<=self.failures);self.bodies.append(b)
  return {'ContentLength':len(self.raw),'ETag':'"fixed"','VersionId':'v1','Body':b}
class TransportTests(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.root=pathlib.Path(self.tmp.name).resolve()
  self.cfg={'campaign_id':'c','aws':{'artifact_prefix':'campaigns/c','bucket':'b','profile':'named','region':'us-west-1','account':'123'}}
  write(self.root/'config/campaign.json',self.cfg);self.events=[];self.backend=S3(b'complete bytes',1)
  self.v=scope.PostResponseVerifier(self.root,'stress',1,remote_archive.verify_remote_reference,self.events.append,lambda c:self.backend)
 def dispatch(self,aid='a',saved=True,success=True):
  base=pathlib.Path('evidence/attempts/stress/cell')/aid;req={'block':'stress','attempt_id':aid,'cell_id':'cell','campaign_id':'c','artifact_prefix':'campaigns/c/stress/cell/'+aid,'artifact_bucket':'b'}
  write(self.root/base/'request.json',req)
  d={'record_type':'DISPATCH','block':'stress','attempt_id':aid,'cell_id':'cell','request_path':str(base/'request.json'),'request_sha256':sha(self.root/base/'request.json')}
  p=self.root/'evidence/raw/stress.jsonl';p.parent.mkdir(parents=True,exist_ok=True)
  with p.open('ab')as f:f.write(json.dumps(d).encode()+b'\n')
  if saved:
   write(self.root/base/'invoke-response.bin',{**req,'query_success':success});write(self.root/base/'invoke-metadata.json',{'StatusCode':200})
  return base
 def ref(self,aid='a'):
  return {'bucket':'b','key':'campaigns/c/stress/cell/'+aid+'/observation.json','bytes':len(self.backend.raw),'sha256':hashlib.sha256(self.backend.raw).hexdigest(),'etag':'"fixed"','version_id':'v1'}
 def test_actual_verifier_retry_saved_response_whole_body(self):
  self.dispatch();dest=self.root/'restored';
  with patch('retry_verifier.time.sleep'):
   # Default sleeper is bound at definition; inject immediate sleep without modifying original wrapper.
   with patch.object(scope,'wrap',side_effect=lambda *a:__import__('retry_verifier').wrap(*a,sleep=lambda _:None)):
    result=self.v(None,self.ref(),dest)
  self.assertEqual(dest.read_bytes(),self.backend.raw);self.assertEqual(len(self.backend.calls),2);self.assertTrue(all(b.closed for b in self.backend.bodies));self.assertFalse(list(self.root.glob('.rehydrate-*')));self.assertEqual(result['verification'],'DOWNLOADED_FULL_OBJECT_SHA256');self.assertTrue(all(x['IfMatch']=='"fixed"'and x['VersionId']=='v1'for x in self.backend.calls))
 def test_missing_saved_response_refuses_before_network(self):
  self.dispatch(saved=False)
  with self.assertRaisesRegex(RuntimeError,'FILE_MISSING'):self.v(None,self.ref())
  self.assertFalse(self.backend.calls)
 def test_changed_saved_response_between_retries_refuses(self):
  base=self.dispatch();original=self.v.original
  def change(*args):
   try:return original(*args)
   finally:write(self.root/base/'invoke-response.bin',{'attempt_id':'changed'})
  self.v.original=change
  with patch.object(scope,'wrap',side_effect=lambda *a:__import__('retry_verifier').wrap(*a,sleep=lambda _:None)):
   with self.assertRaisesRegex(RuntimeError,'RESPONSE_IDENTITY'):self.v(None,self.ref())
  self.assertEqual(len(self.backend.calls),1)
 def test_original_single_cache_and_protected_no_read(self):
  calls=[];self.v.original=lambda *a:calls.append(a)or{'one':True}
  cache={**self.ref(),'key':'campaigns/c/local-cache/objects/h'}
  self.assertEqual(self.v('original-client',cache),{'one':True});self.assertEqual(len(calls),1);self.assertIsNone(self.v.backend)
  for key in ('campaigns/c/sealed-reserve/local-cache/objects/h','campaigns/c/confirmation/a'):
   with self.assertRaisesRegex(RuntimeError,'PROTECTED'):self.v(None,{**cache,'key':key})
  self.assertEqual(len(calls),1)
 def test_limit_existing_dispatch_and_expected_failure(self):
  self.dispatch(success=False);self.backend.failures=0;self.v(None,self.ref());self.dispatch('b')
  with self.assertRaisesRegex(RuntimeError,'DISPATCH_LIMIT'):self.v(None,self.ref('b'))
  old=scope.PostResponseVerifier(self.root,'stress',1,remote_archive.verify_remote_reference,self.events.append,lambda c:self.backend)
  with self.assertRaisesRegex(RuntimeError,'NO_UNIQUE_DISPATCH'):old(None,self.ref())
 def test_checksum_never_retried(self):
  self.dispatch();self.backend.failures=0;r=self.ref();r['sha256']='0'*64
  with self.assertRaisesRegex(ValueError,'FULL_BYTES_MISMATCH'):self.v(None,r)
  self.assertEqual(len(self.backend.calls),1)
 def test_symlink_and_reference_scope(self):
  base=self.dispatch();(self.root/base/'invoke-response.bin').unlink();(self.root/base/'invoke-response.bin').symlink_to(self.root/'config/campaign.json')
  with self.assertRaisesRegex(RuntimeError,'SYMLINK'):self.v(None,self.ref())
  with self.assertRaisesRegex(RuntimeError,'BUCKET'):self.v(None,{**self.ref(),'bucket':'other'})
 def test_selection_finite_and_no_reserve(self):
  self.assertEqual(scope.selection(['--root',str(self.root),'overhead','--limit','8'],self.root),('overhead',8))
  for args in (['--root',str(self.root),'reserve','--limit','1'],['--root',str(self.root),'stress','--limit','9']):
   with self.assertRaises(RuntimeError):scope.selection(args,self.root)
 def test_restore_patch_after_failure(self):
  old=remote_archive.verify_remote_reference
  with self.assertRaisesRegex(ValueError,'boom'):
   with patch('campaign.configuration',return_value=self.cfg),scope.installed(self.root,['--root',str(self.root),'stress','--limit','1'],self.root/'events.jsonl'):
    self.assertIsNot(remote_archive.verify_remote_reference,old);raise ValueError('boom')
  self.assertIs(remote_archive.verify_remote_reference,old)
if __name__=='__main__':unittest.main()

class RunpyIntegrationTests(TransportTests):
 def test_real_runpy_action_receipts_and_original_verifier(self):
  import contextlib, shutil
  # A disposable root runs the unchanged action receipt implementation and a tiny
  # campaign fixture. Only network backend is mocked; runpy, receipt attribution,
  # full body hashing and temporary-file persistence are actual implementations.
  base=self.dispatch();ledger=self.root/'evidence/raw/stress.jsonl';dispatch_bytes=ledger.read_bytes();ledger.unlink()
  target=self.root/'python/campaign.py';ref=self.ref()
  code='''import json,pathlib,sys\nfrom actions import run_action\nimport remote_archive\nroot=pathlib.Path(sys.argv[2])\ndef execute(_):\n p=root/'evidence/raw/stress.jsonl';p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(DISPATCH)\n remote_archive.verify_remote_reference(None,REFERENCE,root/'verified-object')\n return {'completed':1}\nprint(json.dumps(run_action(root,'stress',[sys.executable,*sys.argv],execute,inputs=[pathlib.Path(__file__)])))\n'''.replace('DISPATCH',repr(dispatch_bytes)).replace('REFERENCE',repr(ref))
  target.parent.mkdir(parents=True,exist_ok=True);target.write_text(code)
  for name in ('transport_entrypoint.py','postresponse_scope.py','retry_verifier.py','session_s3_proxy.py','lambda_metadata.py'):
   dst=self.root/'evidence/qualification/postresponse-transport-v17'/name;dst.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(HERE/name,dst)
  path=self.root/'evidence/qualification/postresponse-transport-v17/transport_entrypoint.py'
  spec=importlib.util.spec_from_file_location('temporary_entrypoint',path);entry=importlib.util.module_from_spec(spec);spec.loader.exec_module(entry)
  init=scope.PostResponseVerifier.__init__
  def fake_init(obj,*a,**kw):return init(obj,*a,backend_factory=lambda c:self.backend,**kw)
  capture=io.StringIO();old=remote_archive.verify_remote_reference
  log=path.parent/'runs/test/dns-events.jsonl';log.parent.mkdir(parents=True)
  siblings={}
  for name in ('session_s3_proxy','lambda_metadata'):
   sp=importlib.util.spec_from_file_location(name,path.parent/(name+'.py'));sibling=importlib.util.module_from_spec(sp);sp.loader.exec_module(sibling);siblings[name]=sibling
  with patch.dict(sys.modules,siblings),patch('campaign.configuration',return_value=self.cfg),patch.object(scope.PostResponseVerifier,'__init__',fake_init),patch.object(scope,'wrap',side_effect=lambda *a:__import__('retry_verifier').wrap(*a,sleep=lambda _:None)),contextlib.redirect_stdout(capture),contextlib.chdir(self.root):
   terminal=entry._run_target(target,['--root',str(self.root),'stress','--limit','1'],log,self.root)
  self.assertIs(remote_archive.verify_remote_reference,old)
  self.assertEqual((self.root/'verified-object').read_bytes(),self.backend.raw)
  self.assertFalse(terminal['result']['worker_invoke_retries_added']);self.assertFalse(terminal['result']['hard_wall_deadline'])
  hs=importlib.util.spec_from_file_location('temporary_stress_helper',HERE/'stress_adapter.py');helper=importlib.util.module_from_spec(hs);hs.loader.exec_module(helper)
  raw=capture.getvalue().encode()+json.dumps(terminal).encode();ids={p.name for p in(self.root/'evidence/actions').iterdir()}
  selected,concurrent=helper.attribute_command_actions(self.root,raw,'python/campaign.py',['--root',str(self.root),'stress','--limit','1'],str(log.relative_to(self.root)),set(),ids)
  self.assertEqual(len(selected),2);self.assertEqual(concurrent,[])
