import pathlib,sys,io,hashlib,tempfile,unittest,json
from unittest.mock import Mock
ROOT=pathlib.Path(__file__).resolve().parents[3];sys.path.insert(0,str(ROOT/'python'))
import remote_archive
from retry_verifier import wrap,RecoveryGuardError,explicit_backend
from botocore.exceptions import ReadTimeoutError,SSLError
DATA=b'exact immutable object bytes';PREFIX='campaigns/run/readiness/cell/attempt'
def ref():return {'bucket':'bucket','key':PREFIX+'/helper.json','bytes':len(DATA),'sha256':hashlib.sha256(DATA).hexdigest(),'etag':'"etag"','version_id':None,'version_state':'UNVERSIONED'}
class Body:
 def __init__(self,error=None,data=DATA):self.error=error;self.stream=io.BytesIO(data);self.calls=0;self.closed=False
 def read(self,n):
  self.calls+=1
  if self.error and self.calls==2:raise self.error
  return self.stream.read(4 if self.error else n)
 def close(self):self.closed=True
class Backend:
 def __init__(self,errors=(),data=DATA):self.errors=list(errors);self.calls=[];self.bodies=[];self.data=data
 def head_object(self,**kw):return {'ContentLength':len(DATA),'ETag':'"etag"'}
 def get_object(self,**kw):
  self.calls.append(kw);error=self.errors.pop(0)if self.errors else None;body=Body(error,self.data);self.bodies.append(body);return {'ContentLength':len(DATA),'ETag':'"etag"','Body':body}
class Tests(unittest.TestCase):
 def verify(self,backend,path,events):return wrap(remote_archive.verify_remote_reference,backend,'bucket',PREFIX,events.append,sleep=lambda _:None)(None,ref(),path)
 def test_partial_body_timeout_then_fresh_full_identity_verification_and_cleanup(self):
  with tempfile.TemporaryDirectory()as tmp:
   backend=Backend([ReadTimeoutError(endpoint_url='endpoint')]);events=[];p=pathlib.Path(tmp)/'object';result=self.verify(backend,p,events)
   self.assertEqual(result['verification'],'DOWNLOADED_FULL_OBJECT_SHA256');self.assertEqual(p.read_bytes(),DATA);self.assertEqual(len(backend.calls),2);self.assertTrue(all(b.closed for b in backend.bodies));self.assertFalse(list(p.parent.glob('.rehydrate-*')));self.assertTrue(all(c['IfMatch']=='"etag"'for c in backend.calls));self.assertEqual(sum(e['event']=='FULL_VERIFY_RETRY'for e in events),1)
 def test_three_total_body_gets_exhausted_never_fourth(self):
  with tempfile.TemporaryDirectory()as tmp:
   b=Backend([ReadTimeoutError(endpoint_url='endpoint')for _ in range(4)]);p=pathlib.Path(tmp)/'object'
   with self.assertRaises(ReadTimeoutError):self.verify(b,p,[])
   self.assertEqual(len(b.calls),3);self.assertFalse(p.exists());self.assertFalse(list(p.parent.glob('.rehydrate-*')));self.assertTrue(all(x.closed for x in b.bodies))
 def test_same_named_exception_tls_and_checksum_never_retry(self):
  Fake=type('ReadTimeoutError',(Exception,),{})
  for err in(Fake('fake'),SSLError(endpoint_url='endpoint',error='tls')):
   with tempfile.TemporaryDirectory()as tmp:
    b=Backend([err]);p=pathlib.Path(tmp)/'object'
    with self.assertRaises(type(err)):self.verify(b,p,[])
    self.assertEqual(len(b.calls),1);self.assertFalse(list(p.parent.glob('.rehydrate-*')))
  with tempfile.TemporaryDirectory()as tmp:
   b=Backend(data=b'wrong');p=pathlib.Path(tmp)/'object'
   with self.assertRaisesRegex(ValueError,'FULL_BYTES'):self.verify(b,p,[])
   self.assertEqual(len(b.calls),1)
 def test_foreign_bucket_prefix_and_reserve_refused_before_client(self):
  for changed in({'bucket':'foreign'},{'key':'other/object'},{'key':PREFIX+'/reserve/chunk'}):
   b=Backend();r={**ref(),**changed}
   with self.assertRaises(RecoveryGuardError):wrap(remote_archive.verify_remote_reference,b,'bucket',PREFIX,lambda _:None)(None,r)
   self.assertFalse(b.calls)
 def test_backend_named_profile_timeout_and_no_sdk_retry_or_wrong_account(self):
  for acct in('123456789012','wrong'):
   boto=Mock();session=boto.Session.return_value;session.client.side_effect=lambda service,**kw:Mock(get_caller_identity=lambda:{'Account':acct})if service=='sts'else's3'
   cfg={'aws':{'profile':'named','region':'us-west-1','account':'123456789012'}}
   if acct=='wrong':
    with self.assertRaises(RecoveryGuardError):explicit_backend(cfg,boto)
    self.assertEqual(session.client.call_count,1)
   else:
    self.assertEqual(explicit_backend(cfg,boto),'s3');boto.Session.assert_called_once_with(profile_name='named',region_name='us-west-1');sdk=session.client.call_args.kwargs['config'];self.assertEqual(sdk.connect_timeout,10);self.assertEqual(sdk.read_timeout,30);self.assertEqual(sdk.retries,{'total_max_attempts':1})
if __name__=='__main__':unittest.main()
