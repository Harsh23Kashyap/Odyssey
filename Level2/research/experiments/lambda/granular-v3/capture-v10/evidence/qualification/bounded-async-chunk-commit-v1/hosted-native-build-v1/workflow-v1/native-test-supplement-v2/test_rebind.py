import hashlib,importlib.util,json,unittest
from pathlib import Path
HERE=Path(__file__).resolve().parent
s=importlib.util.spec_from_file_location("supplement_rebind",HERE/"prepare_rebind.py");m=importlib.util.module_from_spec(s);s.loader.exec_module(m)
class Tests(unittest.TestCase):
 def test_final_archive_exact_original_sources_and_deterministic_repack(self):
  old,bodies=m.original();new=json.loads((HERE/"test-supplement-manifest.json").read_bytes())
  self.assertEqual(old["members"],new["members"]);self.assertEqual(new["candidate_manifest_sha256"],m.NEW_SOURCE_SHA)
  self.assertEqual(new["status"],"ROOT_APPROVED_HOSTED_NATIVE_TEST_SOURCE")
  archive=(HERE/"native-test-supplement.tar.gz").read_bytes()
  self.assertEqual(m.pack(new,bodies),archive);m.verify(archive,new,bodies)
  self.assertEqual(hashlib.sha256(archive).hexdigest(),"be68b6964bca9711ff8a988aad1220dd8c7acf3a57ac2dec55792d8f289701e8")
 def test_changed_source_rejected_before_pack(self):
  old,bodies=m.original();name=old["members"][0]["path"];bodies[name]=b"changed"
  with self.assertRaisesRegex(ValueError,"PACK_MEMBER_CHANGED"):m.pack(old,bodies)
if __name__=="__main__":unittest.main()
