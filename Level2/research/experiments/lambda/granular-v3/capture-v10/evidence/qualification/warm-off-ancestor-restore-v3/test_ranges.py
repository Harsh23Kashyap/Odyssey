import hashlib,importlib.util,io,json,tempfile,threading,unittest
from pathlib import Path
from unittest.mock import patch
H=Path(__file__).resolve().parent;s=importlib.util.spec_from_file_location('test_fresh_ranges',H/'ranges.py');m=importlib.util.module_from_spec(s);s.loader.exec_module(m)
class Client:
 def __init__(self,data,bad=None):self.data=data;self.bad=bad;self.calls=[];self.bodies=[];self.heads=0;self.lock=threading.Lock()
 def head_object(self,**kw):
  self.heads+=1;return {'ContentLength':len(self.data),'ETag':'"changed"'if self.bad=='posthead'and self.heads>1 else'"fixed"','Metadata':{'sha256':hashlib.sha256(self.data).hexdigest()},'ChecksumType':'FULL_OBJECT','ChecksumCRC32':'opaque','ResponseMetadata':{'HTTPStatusCode':200,'RequestId':'head','RetryAttempts':0}}
 def get_object(self,**kw):
  with self.lock:self.calls.append(kw)
  start,end=map(int,kw['Range'][6:].split('-'));data=self.data[start:end+1]
  if self.bad=='short':data=data[:-1]
  if self.bad=='extra':data+=b'X'
  if self.bad=='sha'and start==0:data=b'X'+data[1:]
  body=io.BytesIO(data);self.bodies.append(body);return {'Body':body,'ContentLength':end-start+1 if self.bad!='length'else 1,'ContentRange':f'bytes {start}-{end}/{len(self.data)}'if self.bad!='range'else'wrong','ETag':'"wrong"'if self.bad=='etag'else'"fixed"','VersionId':'new'if self.bad=='version'else None,'ResponseMetadata':{'HTTPStatusCode':200 if self.bad=='status'else 206,'RequestId':'range','RetryAttempts':1 if self.bad=='retry'else 0}}
class Ranges(unittest.TestCase):
 def run_case(self,root,bad=None,free=None):
  data=b'0123456789abcdefghijklmnopqrstuvwxyz';client=Client(data,bad);expected={'path':'unused-archive','bytes':len(data),'sha256':hashlib.sha256(data).hexdigest()};head=m.head_identity(client.head_object(),expected);client.heads=0
  with patch.object(m,'RANGE',8),patch.object(m,'READ',3):proof=m.verify(client,{'Bucket':'fake','Key':'immutable'},expected,root/'new',free or(lambda:64*1024**3),[len(data),7],head)
  return client,proof,data
 def test_full_fresh_no_parts_old_partial_preserved(self):
  with tempfile.TemporaryDirectory()as t:
   root=Path(t);old=root/'old.partial';old.write_bytes(b'untouched');client,proof,data=self.run_case(root);self.assertEqual((root/'new/fresh-object.tar.gz').read_bytes(),data);self.assertEqual(old.read_bytes(),b'untouched');self.assertEqual(proof['status'],'RANGED_ASSEMBLY_FULL_OBJECT_SHA_VERIFIED_NOT_SINGLE_GET');self.assertFalse(proof['single_full_get']);self.assertFalse(proof['prior_spool_reused']);self.assertEqual(len(client.calls),5);self.assertTrue(all(x['IfMatch']=='"fixed"'for x in client.calls));self.assertTrue(all(x.closed for x in client.bodies));self.assertEqual([x.name for x in (root/'new').glob('*.bin')],[]);self.assertEqual(sum(x['bytes']for x in proof['ranges']),len(data))
 def test_header_failures_no_success_no_retry_bodies_closed(self):
  for bad in ['length','range','etag','version','status','retry']:
   with self.subTest(bad=bad),tempfile.TemporaryDirectory()as t:
    root=Path(t)
    with self.assertRaises(ValueError):self.run_case(root,bad)
    self.assertTrue((root/'new/failure.json').exists());self.assertFalse((root/'new/range-proof.json').exists());starts=[p for p in (root/'new').glob('*-started.json') if '-attempt-' not in p.name];self.assertLessEqual(len(starts),5)
 def test_short_extra_sha_and_posthead_fail(self):
  for bad in ['short','extra','sha','posthead']:
   with self.subTest(bad=bad),tempfile.TemporaryDirectory()as t:
    root=Path(t)
    with self.assertRaises(Exception):self.run_case(root,bad)
    self.assertFalse((root/'new/range-proof.json').exists());self.assertTrue((root/'new/failure.json').is_file())
 def test_insufficient_free_and_spool_cap_before_sdk(self):
  with tempfile.TemporaryDirectory()as t:
   root=Path(t)
   with self.assertRaisesRegex(ValueError,'PHYSICAL_RESERVE'):self.run_case(root,free=lambda:m.META)
   self.assertFalse((root/'new').exists())
   c=Client(b'a');expected={'bytes':1,'sha256':hashlib.sha256(b'a').hexdigest()}
   with self.assertRaisesRegex(ValueError,'THREE_SPOOL_CAP'):m.verify(c,{},expected,root/'new',lambda:10**12,[m.FILE_CAP,m.FILE_CAP],{})
   self.assertFalse(c.calls)
 def test_exact_coverage_counter_guard(self):
  # Fixed range construction includes final short range and cannot reuse prefix.
  with tempfile.TemporaryDirectory()as t:
   c,p,data=self.run_case(Path(t));self.assertEqual([(x['start'],x['end'])for x in p['ranges']],[(0,7),(8,15),(16,23),(24,31),(32,35)])
if __name__=='__main__':unittest.main()
