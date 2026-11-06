import importlib.util,pathlib,unittest
P=pathlib.Path(__file__).with_name("build_packet.py")
s=importlib.util.spec_from_file_location("histpacket",P); m=importlib.util.module_from_spec(s); s.loader.exec_module(m)
class PacketTests(unittest.TestCase):
 def test_exact_export_set_and_count(self):
  rows=m.source_rows(); self.assertEqual(len(rows),48); self.assertEqual(sum(x["bytes"] for x in rows),240899640)
 def test_manifest_hash_drift_fails_closed(self):
  old=m.EXPORT_SHA
  try:
   m.EXPORT_SHA="0"*64
   with self.assertRaisesRegex(ValueError,"EXPORT_MANIFEST_PIN"): m.source_rows()
  finally: m.EXPORT_SHA=old
 def test_path_traversal_and_separators_refused(self):
  for x in ("../x","/tmp/x","a//b","a\\\\b"):
   with self.subTest(x=x),self.assertRaises(ValueError): m.safe_path(x)
 def test_fixed_bounds_and_members_unique(self):
  self.assertEqual(m.MAX_RAW,256*1024*1024); self.assertEqual(m.MAX_GZIP,64*1024*1024); self.assertEqual(len(m.EXTRAS),len(set(m.EXTRAS)))
if __name__=="__main__": unittest.main()
