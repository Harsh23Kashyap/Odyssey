import importlib.util,unittest
from pathlib import Path
HERE=Path(__file__).parent
spec=importlib.util.spec_from_file_location("transportv2",HERE/"s3_create_transport.py");t=importlib.util.module_from_spec(spec);spec.loader.exec_module(t)
class Test(unittest.TestCase):
 def test_exact_new_generation_unchanged_native_package(self):
  self.assertEqual(t.SOURCE,"8b657de7972352a2d2d25b40373e43a2dea1b68bba9b78d2c18e0875cfe76560")
  self.assertEqual(t.BUILD,"7f2ea73ce0a7a8d87f7c8cca5dd2294a2d6b703ed41a00f24210379c88f05eb5")
  self.assertEqual(t.PREFIX,"harsh-lambda-granular-v3-r10-g8b657de79723-7f2ea73c")
  self.assertEqual(t.PACKAGE,"abb21034d154c6129e7dd73bfd63cc4e29f4f91759c0ac7245ac3daa375d1aad")
 def test_new_s3_namespace_and_canonical_generation_route(self):
  text=(HERE/"s3_create_transport.py").read_text();self.assertIn('qualification/deployment-s3-transport-v2/',text);self.assertIn("purpose=None",text);self.assertIn("campaign.launch_preconditions(root)",text);self.assertNotIn("qualification/deployment-s3-transport-v1/",text)
 def test_recovery_uses_only_local_v2_creation_responses(self):
  text=(HERE/"recover_published_receipts.py").read_text();self.assertIn('HERE/"execution-v1"',text);self.assertIn('Qualifier=record["version"]',text);self.assertNotIn("list_versions_by_function",text)
