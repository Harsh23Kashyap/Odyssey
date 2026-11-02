import hashlib, io, json, os, tarfile, tempfile, threading, unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
import restore as m

class Body:
 def __init__(self,b):self.b=b;self.p=0
 def read(self,n=-1):
  if n<0:n=len(self.b)-self.p
  x=self.b[self.p:self.p+n];self.p+=len(x);return x
 def close(self):pass
class FakeS3:
 def __init__(self,data,etag):
  self.data=data;self.etag=etag;self.calls=[];self.hn=0
  self.meta=SimpleNamespace(config=SimpleNamespace(retries={'total_max_attempts':1},max_pool_connections=16,read_timeout=30))
 def head_object(self,**kw):
  self.calls.append(('head',kw));self.hn+=1
  return {'ContentLength':len(self.data),'ETag':self.etag,'VersionId':None,'LastModified':'fixed','ResponseMetadata':{'HTTPStatusCode':200,'RequestId':f'h{self.hn}','RetryAttempts':0}}
 def get_object(self,**kw):
  self.calls.append(('get',kw)); a,b=map(int,kw['Range'][6:].split('-')); body=self.data[a:b+1]
  return {'Body':Body(body),'ContentLength':len(body),'ContentRange':f'bytes {a}-{b}/{len(self.data)}','ETag':self.etag,'VersionId':None,'ResponseMetadata':{'HTTPStatusCode':206,'RequestId':f'r{a}','RetryAttempts':0}}

def build_fixture(root,bad_index_size=False):
 targets={'one.bin':b'first object bytes','two.bin':b'second payload'}
 rows=[]
 for name,data in targets.items():rows.append({'path':name,'bytes':len(data),'mode':0o600,'sha256':hashlib.sha256(data).hexdigest(),'original_stat':{'mtime_ns':1}})
 index={'schema_version':1,'rows':rows,'backing_chain':{},'encoding':'LOSSLESS_ORIGINAL_BYTES_HEADERS_UNCHANGED'}
 ib=json.dumps(index,sort_keys=True,indent=2).encode()+b'\n'; ih=hashlib.sha256(ib).hexdigest()
 out=io.BytesIO()
 with tarfile.open(fileobj=out,mode='w:gz',format=tarfile.PAX_FORMAT) as tf:
  ti=tarfile.TarInfo('index.json');ti.mode=0o444;ti.size=len(ib)+(1 if bad_index_size else 0);tf.addfile(ti,io.BytesIO(ib+(b'X' if bad_index_size else b'')))
  for name,data in targets.items():
   ti=tarfile.TarInfo('objects/'+hashlib.sha256(data).hexdigest());ti.mode=0o444;ti.size=len(data);tf.addfile(ti,io.BytesIO(data))
 data=out.getvalue(); etag='"archive"'; archive={'bucket':'bucket','key':'archive.tar.gz','bytes':len(data),'etag':etag,'sha256':hashlib.sha256(data).hexdigest(),'version_id':None}
 preserved=root/'preserved.json';preserved.write_text(json.dumps({'archive':archive}))
 idxp=root/'index.json';idxp.write_bytes(ib)
 selected={'one.bin':(rows[0]['sha256'],rows[0]['bytes']),'two.bin':(rows[1]['sha256'],rows[1]['bytes'])}
 for r in rows:r['path']=next(k for k in targets if hashlib.sha256(targets[k]).hexdigest()==r['sha256'])
 index['rows']=rows; ib=json.dumps(index,sort_keys=True,indent=2).encode()+b'\n';idxp.write_bytes(ib);ih=hashlib.sha256(ib).hexdigest()
 # rebuild archive using canonical exact index
 out=io.BytesIO()
 with tarfile.open(fileobj=out,mode='w:gz',format=tarfile.PAX_FORMAT) as tf:
  ti=tarfile.TarInfo('index.json');ti.mode=0o444;ti.size=len(ib)+(1 if bad_index_size else 0);tf.addfile(ti,io.BytesIO(ib+(b'X' if bad_index_size else b'')))
  for name,data0 in targets.items():
   ti=tarfile.TarInfo('objects/'+hashlib.sha256(data0).hexdigest());ti.mode=0o444;ti.size=len(data0);tf.addfile(ti,io.BytesIO(data0))
 data=out.getvalue();archive.update(bytes=len(data),sha256=hashlib.sha256(data).hexdigest());preserved.write_text(json.dumps({'archive':archive}))
 return preserved,idxp,selected,ih,archive,data

class RestoreTests(unittest.TestCase):
 def test_real_tiny_archive_restore_with_distinct_head_request_ids(self):
  with tempfile.TemporaryDirectory() as d:
   root=Path(d);preserved,idxp,selected,ih,archive,data=build_fixture(root);s3=FakeS3(data,archive['etag'])
   fake_stat=SimpleNamespace(f_bavail=10**12,f_frsize=1)
   with patch.object(m,'guards'),patch.object(m.os,'statvfs',return_value=fake_stat):
    receipt=m._restore_locked(root,s3=s3,output_dir=root/'out',preserved_path=preserved,index_path=idxp,selected=selected,expected_index_sha256=ih)
   self.assertEqual(receipt['status'],'TWO_VM_ANCESTORS_RESTORED_AND_VERIFIED')
   self.assertNotEqual(receipt['before_head']['request_id'],receipt['after_head']['request_id'])
   self.assertEqual((root/'one.bin').read_bytes(),b'first object bytes')
   self.assertEqual((root/'two.bin').read_bytes(),b'second payload')
   self.assertTrue(all(c[1]['IfMatch']==archive['etag'] and 'ExpectedBucketOwner' in c[1] for c in s3.calls))

 def test_bad_index_declared_size_fails_before_publication(self):
  with tempfile.TemporaryDirectory() as d:
   root=Path(d);preserved,idxp,selected,ih,archive,data=build_fixture(root,True);s3=FakeS3(data,archive['etag'])
   fake_stat=SimpleNamespace(f_bavail=10**12,f_frsize=1)
   with patch.object(m,'guards'),patch.object(m.os,'statvfs',return_value=fake_stat):
    with self.assertRaisesRegex(RuntimeError,'ARCHIVE_INDEX_TYPE_MODE_SIZE_MISMATCH'):
     m._restore_locked(root,s3=s3,output_dir=root/'out',preserved_path=preserved,index_path=idxp,selected=selected,expected_index_sha256=ih)
   self.assertFalse((root/'one.bin').exists())

 def test_write_all_retries_short_writes_and_rejects_no_progress(self):
  class Short:
   def __init__(self):self.data=bytearray()
   def write(self,b):self.data.extend(b[:2]);return min(2,len(b))
  f=Short();self.assertEqual(m.write_all(f,b'abcdef'),6);self.assertEqual(f.data,b'abcdef')
  class Stuck:
   def write(self,b):return 0
  with self.assertRaisesRegex(OSError,'SHORT_WRITE_NO_PROGRESS'):m.write_all(Stuck(),b'x')

if __name__=='__main__':unittest.main(verbosity=2)
