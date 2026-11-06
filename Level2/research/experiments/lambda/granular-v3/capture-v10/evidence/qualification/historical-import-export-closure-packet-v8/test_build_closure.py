import importlib.util,pathlib,unittest
P=pathlib.Path(__file__).with_name("build_closure.py")
s=importlib.util.spec_from_file_location("histclosure",P); m=importlib.util.module_from_spec(s); s.loader.exec_module(m)
class ClosureTests(unittest.TestCase):
 def test_v7_chain_is_complete_and_pinned(self):
  d,man,a,p=m.validate_v7()
  self.assertEqual(d["archive"]["sha256"],p["full_get"]["sha256"])
  self.assertEqual(man["member_count"],71)
  self.assertEqual(a["status"],"ALL_MEMBERS_VERIFIED")
  self.assertEqual(a["member_count"],72)
 def test_archive_is_not_recursively_included(self):
  d,man,a,p=m.validate_v7()
  self.assertNotIn(d["archive"]["path"],[x["path"] for x in man["files"]])
 def test_fixed_small_source_set(self):
  self.assertLessEqual(sum(r["bytes"] for r in m.make_rows()),m.MAX_RAW)
  self.assertEqual(len(m.FILES),len(set(m.FILES)))
  self.assertFalse(any(x.endswith("historical-import-control-packet-v7.tar.gz") for x in m.FILES))
 def test_wrong_remote_identity_refuses(self):
  original=m.PINS["s3-full-readback-packet-descriptor-v7.json"]
  try:
   m.PINS["s3-full-readback-packet-descriptor-v7.json"]="0"*64
   with self.assertRaisesRegex(ValueError,"PIN_MISMATCH"): m.validate_v7()
  finally:m.PINS["s3-full-readback-packet-descriptor-v7.json"]=original
if __name__=="__main__":unittest.main()
