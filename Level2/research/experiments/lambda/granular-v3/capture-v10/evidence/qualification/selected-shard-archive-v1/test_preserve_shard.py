import os,subprocess,sys,unittest
from pathlib import Path

HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[2]
sys.path.insert(0,str(HERE))
import shard_manifest as sm

class ControlManifestBoundaryTests(unittest.TestCase):
 def test_draft_control_manifest_fails_closed_before_source_row_reads(self):
  path=ROOT/sm.CONTROL_MANIFEST_DIR/"manifest-v2.json"
  with self.assertRaisesRegex(sm.ShardError,"CONTROL_MANIFEST_SCHEMA_OR_STATUS"):
   sm.selected_control_shard(ROOT,path)

 def test_control_manifest_path_is_pinned_before_file_lookup(self):
  with self.assertRaisesRegex(sm.ShardError,"CONTROL_MANIFEST_PATH_PIN"):
   sm.selected_control_shard(ROOT,ROOT/"evidence/qualification/elsewhere/manifest.json")

class WriterCliTests(unittest.TestCase):
 def test_capture_root_resolves_to_this_capture_checkout(self):
  writer=HERE/"preserve_shard.py"
  import preserve_shard
  self.assertEqual(preserve_shard.ROOT,ROOT)
  self.assertEqual(preserve_shard.WRITER_SHA256,
   __import__("hashlib").sha256(writer.read_bytes()).hexdigest())

 def test_help_runs_with_pythonpath_unset_and_without_aws_calls(self):
  writer=HERE/"preserve_shard.py"
  env=dict(os.environ);env.pop("PYTHONPATH",None)
  result=subprocess.run([sys.executable,str(writer),"--help"],capture_output=True,
   text=True,timeout=30,env=env)
  self.assertEqual(result.returncode,0,result.stderr)
  self.assertIn("--execute-reviewed",result.stdout)
  self.assertIn("--control-manifest",result.stdout)

if __name__=="__main__":unittest.main()
