import hashlib,importlib.util,json,unittest
from pathlib import Path
HERE=Path(__file__).resolve().parent;ROOT=HERE.parents[4]
s=importlib.util.spec_from_file_location("sparse_v1",HERE.parent/"current-native-pressure-hosted-launch-v1/test_sparse_review_closure.py");sp=importlib.util.module_from_spec(s);s.loader.exec_module(sp)
class ActualV2BindingTests(unittest.TestCase):
 def test_exact_actual_probe_archive_download_binding(self):
  binding=json.loads((HERE.parent/"current-native-pressure-qualification-v2/binding-plan-v1.json").read_text())
  self.assertEqual(binding["current_binaries"]["probe"],{"bytes":2664176,"sha256":"23692c3619d89c72dd0413a8aedf801c338bd60f0b62fd2e3a9f65a6b86984ee"})
  self.assertFalse(binding["rich_probe_derivation"]["build_proof_pending"])
  doc=json.loads((HERE/"download-inputs.json").read_text());self.assertEqual(doc["total_bytes"],sum(x["bytes"] for x in doc["objects"]))
  row=next(x for x in doc["objects"] if x["filename"]=="probe.zip")
  self.assertEqual((row["bytes"],row["sha256"]),(6144046,"64fd7c4d20f808983f03d3f9f50cd3062e4d8ea0c7a681d59dd972e1e97650aa"))
  self.assertEqual(row["secret"],"PHASE_B_RICH_PROBE_READ_URL");self.assertEqual(row["etag"],'"4b1a9706fc21cad8c8aa399c660896a7"')
 def test_every_draftreview_source_hash_and_sparse_coverage(self):
  review=json.loads((HERE/"root-review-draft.json").read_text());patterns=sp.sparse_patterns((HERE/"workflow-candidate.yml").read_text())
  for row in review["files"]:
   p=ROOT/row["path"];self.assertEqual(p.stat().st_size,row["bytes"]);self.assertEqual(hashlib.sha256(p.read_bytes()).hexdigest(),row["sha256"])
   self.assertTrue(sp.covered("Level2/research/experiments/lambda/granular-v3/capture-v10/"+row["path"],patterns),row["path"])
 def test_updated_wrapper_remains_explicitly_rich_source_bound(self):
  text=(HERE/"run_hosted_pressure.py").read_text();compile(text,"v2runner","exec")
  self.assertIn('PROBE_SHA="23692c3619d89c72dd0413a8aedf801c338bd60f0b62fd2e3a9f65a6b86984ee"',text)
  self.assertIn('rich_layout["probe"]["bytes"]==2664176',text);self.assertIn('extractor=load(HERE/"rich_probe_archive.py")',text)
if __name__=="__main__":unittest.main()
