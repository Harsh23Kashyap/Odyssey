import hashlib,os,subprocess,sys,unittest
from pathlib import Path

HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[2]
sys.path.insert(0,str(HERE))
import preserve_shard as writer
import shard_manifest as sm

class WriterV2BoundaryTests(unittest.TestCase):
 def test_fixed_namespace_prefix_and_cli_parts(self):
  self.assertEqual(writer.PACKAGE,"selected-shard-archive-v2")
  self.assertEqual(writer.PREFIX,"campaigns/lambda-granular-v3-capture-r10/qualification/selected-shard-archive-v2")
  self.assertEqual(writer.ROOT,ROOT)
  result=subprocess.run([sys.executable,str(HERE/"preserve_shard.py"),"--help"],
   capture_output=True,text=True,timeout=30,env={k:v for k,v in os.environ.items() if k!="PYTHONPATH"})
  self.assertEqual(result.returncode,0,result.stderr)
  self.assertIn("--control-part",result.stdout)
  self.assertIn("a",result.stdout)
  self.assertIn("b",result.stdout)
  self.assertNotIn("--control-manifest",result.stdout)

 def test_core_sha_matches_input_v1(self):
  old=ROOT/"evidence/qualification/selected-shard-archive-v1/archive_core_shard.py"
  self.assertEqual(writer.CORE_SHA256,hashlib.sha256(old.read_bytes()).hexdigest())

 def test_reviewer_path_must_stay_inside_v2_namespace(self):
  with self.assertRaisesRegex(ValueError,"ROOT_REVIEW_PATH_PIN"):
   writer.validate_reviewed_inputs(sm.GLOBAL_MANIFEST_REL,"evidence/qualification/selected-shard-archive-v1/review.json",0)

if __name__=="__main__":unittest.main()
