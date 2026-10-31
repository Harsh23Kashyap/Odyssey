"""Actual-size logical fanout on one synthetic body; no actual closure reads."""
import hashlib,importlib.util,tempfile,unittest
from pathlib import Path
HERE=Path(__file__).resolve().parent
s=importlib.util.spec_from_file_location('larger_finite_byte_pass',HERE/'candidate/python/source_byte_pass.py');m=importlib.util.module_from_spec(s);s.loader.exec_module(m)
class Bounds(unittest.TestCase):
 def test_137863_all_logical_refs_retained_and_secondpass_fresh(self):
  with tempfile.TemporaryDirectory()as tmp:
   root=Path(tmp).resolve();data=b'synthetic bounded body';(root/'one').write_bytes(data);rows=[{'logical_id':'logical-'+str(i),'path':'one','bytes':len(data),'sha256':hashlib.sha256(data).hexdigest()}for i in range(137863)]
   for repeat in range(2):
    value=m.verify_fresh(root,rows,[]);self.assertEqual(len(value['logical_requirements']),137863);self.assertEqual(value['counters']['content_hashes'],1)
   (root/'one').write_bytes(b'X'+data[1:])
   with self.assertRaises(ValueError):m.verify_fresh(root,rows,[])
   (root/'one').write_bytes(data)
   changed=[dict(row)for row in rows];changed[-1]['sha256']='0'*64
   with self.assertRaises(ValueError):m.verify_fresh(root,changed,[])
 def test_200001_refused_before_any_body_open(self):
  with tempfile.TemporaryDirectory()as tmp:
   root=Path(tmp).resolve();row={'logical_id':'unused','path':'MISSING_BODY','bytes':1,'sha256':'0'*64}
   with self.assertRaisesRegex(ValueError,'PASS_INPUT_BOUND'):m.verify_fresh(root,[row]*200001,[])
if __name__=='__main__':unittest.main()
