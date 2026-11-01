import unittest,tempfile,hashlib
from pathlib import Path
import mapper
class Tests(unittest.TestCase):
 def fixture(self):
  t=tempfile.TemporaryDirectory();self.addCleanup(t.cleanup);p=Path(t.name).resolve();a=p/'original';b=p/'sparse';a.write_bytes(bytes(range(64)));b.write_bytes(bytes(64));
  with b.open('r+b')as f:f.seek(8);f.write(bytes(range(8,16)));f.seek(40);f.write(bytes(range(40,48)))
  return a,b,{'path':'opaque-original','bytes':64,'sha256':hashlib.sha256(a.read_bytes()).hexdigest()}
 def test_sparse_map(self):
  a,b,r=self.fixture();v=mapper.stream_map(a,b,[(8,16,None),(40,48,None)],r);self.assertEqual(v['sha256'],hashlib.sha256(b.read_bytes()).hexdigest());self.assertEqual(sum(x['bytes']for x in v['ranges']+v['zero_gaps']),64)
 def test_unknown_nonzero(self):
  a,b,r=self.fixture();b.write_bytes(b'x'+b.read_bytes()[1:]);self.assertRaisesRegex(ValueError,'NONZERO_UNKNOWN',mapper.stream_map,a,b,[(8,16,None),(40,48,None)],r)
 def test_written_mismatch(self):
  a,b,r=self.fixture();self.assertRaisesRegex(ValueError,'WRITTEN_MISMATCH',mapper.stream_map,a,b,[(0,16,None),(40,48,None)],r)
 def test_hash(self):
  a,b,r=self.fixture();self.assertRaisesRegex(ValueError,'FINISHED_HASH',mapper.stream_map,a,b,[(8,16,'0'*64),(40,48,None)],r)
 def test_symlink(self):
  a,b,r=self.fixture();q=b.parent/'alias';q.symlink_to(b);self.assertRaisesRegex(ValueError,'SYMLINK',mapper.stream_map,a,q,[],r)
 def test_original_hash(self):
  a,b,r=self.fixture();r['sha256']='0'*64;self.assertRaisesRegex(ValueError,'ORIGINAL',mapper.stream_map,a,b,[],r)
if __name__=='__main__':unittest.main()
