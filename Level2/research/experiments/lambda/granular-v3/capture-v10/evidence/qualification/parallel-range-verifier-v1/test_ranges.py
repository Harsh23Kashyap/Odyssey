import sys
sys.dont_write_bytecode=True
import io,tempfile,unittest
from pathlib import Path
import verify_ranges as v
class S3:
 def __init__(self,data,bad=None):self.data=data;self.bad=bad;self.calls=[];self.bodies=[]
 def head_object(self,**kw):return {'ResponseMetadata':{'HTTPStatusCode':200},'ContentLength':len(self.data),'ETag':'"fixed"','VersionId':'version1'}
 def get_object(self,**kw):
  self.calls.append(kw);start,end=map(int,kw['Range'][6:].split('-'));data=self.data[start:end+1]
  if self.bad=='bytes':data=b'x'*len(data)
  if self.bad=='short':data=data[:-1]
  body=io.BytesIO(data);self.bodies.append(body)
  return {'ResponseMetadata':{'HTTPStatusCode':206},'Body':body,'ContentRange':f'bytes {start}-{end}/{len(self.data)}' if self.bad!='range' else 'wrong','ContentLength':end-start+1,'ETag':'"fixed"','VersionId':'version1' if self.bad!='version' else 'changed'}
class Tests(unittest.TestCase):
 def test_full_ordered_coverage_ifmatch_version_and_retained_ranges(self):
  with tempfile.TemporaryDirectory() as td:
   s=S3(b'abcdefghijk');out=Path(td)/'result';r=v.verify(s,'bucket','key',11,v.sha(b'abcdefghijk') if hasattr(v,'sha') else __import__('hashlib').sha256(b'abcdefghijk').hexdigest(),out,'version1',chunk=3)
   self.assertEqual(r['status'],'RANGE_ASSEMBLED_FULL_OBJECT');self.assertFalse(r['single_full_get']);self.assertEqual(len(r['ranges']),4);self.assertTrue(all(c['IfMatch']=='"fixed"' and c['VersionId']=='version1' for c in s.calls));self.assertTrue(all(b.closed for b in s.bodies))
 def test_protected_and_symlink_paths_reject_before_read(self):
  with tempfile.TemporaryDirectory() as td:
   root=Path(td);(root/'evidence/qualification').mkdir(parents=True)
   for rel in ('evidence/qualification/reserve.bin','evidence/qualification/CONFIRMATION/x','evidence/qualification/../bad'):
    with self.assertRaises(ValueError):v.scoped_path(root,rel)
   (root/'evidence/qualification/link').symlink_to(root/'evidence/qualification',target_is_directory=True)
   with self.assertRaisesRegex(ValueError,'SYMLINK'):v.scoped_path(root,'evidence/qualification/link/file')
 def test_invalid_headers_body_and_whole_sha_fail_no_proof(self):
  for bad in ('range','version','short','bytes'):
   with self.subTest(bad=bad),tempfile.TemporaryDirectory() as td:
    s=S3(b'abcdefghijk',bad);out=Path(td)/'result'
    with self.assertRaises(ValueError):v.verify(s,'bucket','key',11,__import__('hashlib').sha256(s.data).hexdigest(),out,'version1',chunk=3)
    self.assertFalse((out/'proof.json').exists());self.assertTrue((out/'failure.json').exists());self.assertTrue(all(b.closed for b in s.bodies))
if __name__=='__main__':unittest.main()
