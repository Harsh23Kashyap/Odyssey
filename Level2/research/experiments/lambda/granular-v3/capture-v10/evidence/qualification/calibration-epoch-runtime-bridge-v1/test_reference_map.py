import hashlib,importlib.util,tempfile,unittest
from pathlib import Path
s=importlib.util.spec_from_file_location('reference_map',Path(__file__).with_name('reference_map.py'));m=importlib.util.module_from_spec(s);s.loader.exec_module(m)
class References(unittest.TestCase):
 def fixture(self,root):
  raw=b'original-native-receipt-input';sha=hashlib.sha256(raw).hexdigest();p=root/'evidence/source/objects'/sha;p.parent.mkdir(parents=True);p.write_bytes(raw)
  original={'path':'evidence/source/freeze.json','bytes':len(raw),'sha256':sha};snapshot=dict(original,path=str(p.relative_to(root)))
  return raw,p,original,snapshot
 def test_original_native_absolute_input_without_bytes(self):
  with tempfile.TemporaryDirectory() as d:
   root=Path(d).resolve();raw,p,a,b=self.fixture(root);mapper=m.OriginalReferenceMap(root,[{'original':a,'snapshot':b}])
   self.assertEqual(mapper.read_original({'path':str(root/a['path']),'sha256':a['sha256']}),raw)
   self.assertEqual(mapper.mapped_ref(a),b)
   (root/'evidence/source/freeze.json').write_bytes(b'new-current-freeze')
   self.assertEqual(mapper.read_original(a),raw)
 def test_tamper_and_duplicate_and_protected_reject(self):
  with tempfile.TemporaryDirectory() as d:
   root=Path(d).resolve();raw,p,a,b=self.fixture(root);row={'original':a,'snapshot':b}
   with self.assertRaisesRegex(ValueError,'DUPLICATE'):m.OriginalReferenceMap(root,[row,row])
   with self.assertRaisesRegex(ValueError,'SCOPE'):m.OriginalReferenceMap(root,[{'original':dict(a,path='evidence/sealed-reserve/secret'),'snapshot':b}])
   mapper=m.OriginalReferenceMap(root,[row]);p.write_bytes(b'changed')
   with self.assertRaisesRegex(ValueError,'BYTES_CHANGED'):mapper.read_original(a)
 def test_no_external_or_unmapped_reads(self):
  with tempfile.TemporaryDirectory() as d:
   root=Path(d).resolve();raw,p,a,b=self.fixture(root);mapper=m.OriginalReferenceMap(root,[{'original':a,'snapshot':b}])
   with self.assertRaisesRegex(ValueError,'OUTSIDE_ROOT'):mapper.read_original({'path':'/elsewhere','sha256':a['sha256']})
   with self.assertRaisesRegex(ValueError,'NOT_MAPPED'):mapper.read_original(dict(a,path='config/other.json'))
if __name__=='__main__':unittest.main()
