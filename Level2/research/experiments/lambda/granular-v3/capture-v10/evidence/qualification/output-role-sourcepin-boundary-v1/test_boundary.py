from pathlib import Path
import importlib.util,sys,unittest,copy
B=Path(__file__).resolve().parent;sys.path.insert(0,str(B));spec=importlib.util.spec_from_file_location('sourcepin_subject',B/'worker_roles.py');m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
class Test(unittest.TestCase):
 def test_exact_catalog_hash_projection_accepts_full_manifest_metadata(self):
  c={'dataset_manifest_sha256':'a','workload_catalog_sha256':'b'};full={**c,'generator_path':'saved-generator','generator_sha256':'c','dataset_manifest_path':'saved-data','workload_catalog_path':'saved-workload'};before=copy.deepcopy(full)
  self.assertTrue(m._fixture_source_pins_match(c,full,'a','b'));self.assertEqual(full,before)
 def test_missing_wrong_extra_catalog_or_invalid_manifest_rejected(self):
  c={'dataset_manifest_sha256':'a','workload_catalog_sha256':'b'}
  for cat,man in [({},c),(c,{}),({**c,'extra':'x'},c),(c,{**c,'dataset_manifest_sha256':'wrong'}),(c,None),(None,c)]:
   with self.subTest(cat=cat,man=man):self.assertFalse(m._fixture_source_pins_match(cat,man,'a','b'))
if __name__=='__main__':unittest.main()
