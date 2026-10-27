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
  self.v=scope.PostResponseVerifier(self.root,'discovery',1,remote_archive.verify_remote_reference,self.events.append,lambda c:self.backend)
 def dispatch(self,aid='a',saved=True,success=True):
  base=pathlib.Path('evidence/attempts/discovery/cell')/aid;req={'block':'discovery','attempt_id':aid,'cell_id':'cell','campaign_id':'c','artifact_prefix':'campaigns/c/discovery/cell/'+aid,'artifact_bucket':'b'}
  write(self.root/base/'request.json',req)
  d={'record_type':'DISPATCH','block':'discovery','attempt_id':aid,'cell_id':'cell','request_path':str(base/'request.json'),'request_sha256':sha(self.root/base/'request.json')}
  p=self.root/'evidence/raw/discovery.jsonl';p.parent.mkdir(parents=True,exist_ok=True)
  with p.open('ab')as f:f.write(json.dumps(d).encode()+b'\n')
  if saved:
   write(self.root/base/'invoke-response.bin',{**req,'query_success':success});write(self.root/base/'invoke-metadata.json',{'StatusCode':200})
  return base
 def ref(self,aid='a'):
  return {'bucket':'b','key':'campaigns/c/discovery/cell/'+aid+'/observation.json','bytes':len(self.backend.raw),'sha256':hashlib.sha256(self.backend.raw).hexdigest(),'etag':'"fixed"','version_id':'v1'}
 def test_actual_verifier_retry_saved_response_whole_body(self):
  self.dispatch();dest=self.root/'restored';
  with patch('retry_verifier.time.sleep'):
   # Default sleeper is bound at definition; inject immediate sleep without modifying original wrapper.
   with patch.object(scope,'wrap',side_effect=lambda *a,**kw:__import__('retry_verifier').wrap(*a,sleep=lambda _:None,**kw)):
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
  with patch.object(scope,'wrap',side_effect=lambda *a,**kw:__import__('retry_verifier').wrap(*a,sleep=lambda _:None,**kw)):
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
  old=scope.PostResponseVerifier(self.root,'discovery',1,remote_archive.verify_remote_reference,self.events.append,lambda c:self.backend)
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
  self.assertEqual(scope.selection(['--root',str(self.root),'auxiliary','--limit','8'],self.root),('auxiliary',8))
  for args in (['--root',str(self.root),'reserve','--limit','1'],['--root',str(self.root),'discovery','--limit','9']):
   with self.assertRaises(RuntimeError):scope.selection(args,self.root)
 def test_confirmation_exact_saved_dispatch_scope_and_reserve_denial(self):
  self.dispatch();old=self.root/'evidence/raw/discovery.jsonl';raw=old.read_text().replace('discovery','confirmation');new=self.root/'evidence/raw/confirmation.jsonl';new.write_text(raw);old.unlink()
  src=self.root/'evidence/attempts/discovery';dst=self.root/'evidence/attempts/confirmation';src.rename(dst)
  request=dst/'cell/a/request.json';doc=json.loads(request.read_bytes());doc={k:(v.replace('discovery','confirmation')if isinstance(v,str)else v)for k,v in doc.items()};write(request,doc)
  response=request.with_name('invoke-response.bin');write(response,{**doc,'query_success':True});rows=[json.loads(x)for x in new.read_bytes().splitlines()];rows[0]['request_sha256']=sha(request);new.write_text(json.dumps(rows[0])+'\n')
  self.backend.failures=0;v=scope.PostResponseVerifier(self.root,'confirmation','a',remote_archive.verify_remote_reference,self.events.append,lambda _:self.backend);ref={**self.ref(),'key':self.ref()['key'].replace('discovery','confirmation')}
  self.assertEqual(v(None,ref)['verification'],'DOWNLOADED_FULL_OBJECT_SHA256')
  with self.assertRaisesRegex(RuntimeError,'PROTECTED'):v(None,{**ref,'key':ref['key'].replace('confirmation','sealed-reserve')})
 def test_restore_patch_after_failure(self):
  old=remote_archive.verify_remote_reference
  with self.assertRaisesRegex(ValueError,'boom'):
   with patch('phase_contract.freeze_identity',return_value=None),patch('phase_contract.no_reserve_budget',return_value=lambda *_:{}),patch('campaign.configuration',return_value=self.cfg),scope.installed(self.root,['--root',str(self.root),'discovery','--limit','1'],self.root/'events.jsonl'):
    self.assertIsNot(remote_archive.verify_remote_reference,old);raise ValueError('boom')
  self.assertIs(remote_archive.verify_remote_reference,old)
if __name__=='__main__':unittest.main()

