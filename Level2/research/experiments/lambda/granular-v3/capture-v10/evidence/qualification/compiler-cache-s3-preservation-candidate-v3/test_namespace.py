from pathlib import Path
import importlib.util,json,unittest
spec=importlib.util.spec_from_file_location('namespace_candidate',Path(__file__).with_name('cache_s3.py'));m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
class Namespace(unittest.TestCase):
 def test_exact_campaign_archive_namespace(self):
  root=Path(__file__).resolve().parents[3];config=json.loads((root/'config/campaign.json').read_bytes());archive=config['aws']['artifact_prefix'].rstrip('/')+'/'
  self.assertEqual(m.PREFIX,'campaigns/lambda-granular-v3-capture-r10/qualification/host-compiler-cache/sha256/');self.assertTrue(m.PREFIX.startswith(archive));self.assertEqual(m.BUCKET,config['aws']['bucket'])
