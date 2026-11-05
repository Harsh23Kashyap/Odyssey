import hashlib,importlib.util,json,os,tempfile,unittest
from unittest.mock import patch
from pathlib import Path
HERE=Path(__file__).resolve().parent
spec=importlib.util.spec_from_file_location("pressure_retainer",HERE/"retain_pressure_artifacts_v4.py")
m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)

class PressureRetentionCandidateTests(unittest.TestCase):
 @classmethod
 def setUpClass(cls):
  cls.pins=json.loads((HERE/"artifact-pins-v4.json").read_text())

 def test_every_candidate_json_file_parses(self):
  files=sorted(HERE.glob("*.json"))
  self.assertIn(HERE/"retention-candidate-v4.json",files)
  self.assertIn(HERE/"root-review-draft-v4.json",files)
  for path in files:
   with self.subTest(path=path.name):
    json.loads(path.read_text())

 def test_workflow_targets_current_granular_v3_project_and_branch(self):
  workflow=(HERE/"workflow-candidate-v4.yml").read_text()
  project="Level2/research/experiments/lambda/granular-v3/capture-v10"
  branch="refs/heads/codex/lambda-granular-v3-r10"
  sparse="/Level2/research/experiments/lambda/granular-v3/capture-v10/evidence/qualification/bounded-async-chunk-commit-v1/post-phase-b-admission-audit-v1/current-native-pressure-qualification-v1/raw-retention-v4/"
  self.assertIn("working-directory: "+project,workflow)
  self.assertIn(branch,workflow)
  self.assertIn(sparse,workflow)
  self.assertNotIn("granular-v4",workflow)

 def test_terminal_run_metadata_is_exactly_eight_pinned_artifacts(self):
  self.assertEqual(self.pins["run"]["id"],42106583159)
  self.assertEqual(self.pins["run"]["head_sha"],"2c52f1ac9a2db0c36b1686417314e2be15be3bdd")
  self.assertEqual(self.pins["run"]["conclusion"],"success")
  self.assertEqual(self.pins["artifact_count"],8)
  self.assertEqual(self.pins["total_artifact_bytes"],872074994)
  rows=m.validate_artifacts({"artifacts":self.pins["artifacts"]},self.pins)
  self.assertEqual(len(rows),8)
  self.assertEqual(len({r["id"] for r in rows}),8)
  self.assertTrue(all(r["size_in_bytes"]<=m.MAX_ZIP for r in rows))

 def test_saved_raw_github_api_responses_match_pin_hashes(self):
  m.validate_pinned_api_snapshots(HERE/"artifact-pins-v4.json",self.pins)
  bad=json.loads(json.dumps(self.pins));bad["run_response"]["sha256"]="0"*64
  with self.assertRaisesRegex(m.Refusal,"PINNED_API_RESPONSE_SHA"):
   m.validate_pinned_api_snapshots(HERE/"artifact-pins-v4.json",bad)

 def test_each_artifact_is_bound_to_run_digest_and_size(self):
  a=dict(self.pins["artifacts"][0])
  m.RUN_ID=self.pins["run"]["id"]
  m.validate_one_artifact(a,a)
  bad=dict(a);bad["size_in_bytes"]+=1
  with self.assertRaisesRegex(m.Refusal,"GITHUB_ARTIFACT_IDENTITY"):m.validate_one_artifact(bad,a)
  bad=dict(a);bad["expired"]=True
  with self.assertRaisesRegex(m.Refusal,"GITHUB_ARTIFACT_EXPIRED_OR_RUN"):m.validate_one_artifact(bad,a)

 def test_keys_are_unique_campaign_scoped_and_run_specific(self):
  keys=[m.expected_key(a["id"]) for a in self.pins["artifacts"]]
  self.assertEqual(len(keys),len(set(keys)))
  self.assertTrue(all(k.startswith("campaigns/lambda-granular-v3-capture-r10/qualification/current-native-pressure-results/run-42106583159/artifact-") for k in keys))

 def test_secret_maps_require_exact_ids_and_reject_missing_extra(self):
  ids=[int(x["id"]) for x in self.pins["artifacts"]]
  env="CURRENT_PRESSURE_RAW_V4_PUT_URLS_JSON"
  values={str(i):"https://secret.invalid/"+str(i) for i in ids}
  os.environ[env]=json.dumps(values)
  try:
   self.assertEqual(set(m.read_secret_map(env,ids)),set(values))
   os.environ[env]=json.dumps({str(ids[0]):"https://secret.invalid/one"})
   with self.assertRaisesRegex(m.Refusal,"URL_MAP_SECRET_KEYS"):m.read_secret_map(env,ids)
  finally:os.environ.pop(env,None)

 def test_transfer_helper_paths_and_hashes_are_pinned(self):
  for p,digest in ((m.DOWNLOADER,m.DOWNLOADER_SHA),(m.TRANSPORT,m.TRANSPORT_SHA),(m.ZIP_INSPECTOR,m.ZIP_INSPECTOR_SHA)):
   self.assertTrue(p.is_file())
   self.assertEqual(hashlib.sha256(p.read_bytes()).hexdigest(),digest)
  self.assertEqual(m.MAX_TOTAL,872074994)
  self.assertEqual(m.MAX_ZIP,512*1024**2)
  self.assertEqual(m.MAX_SELECTED_PER_ARTIFACT,2*1024**2)

if __name__=="__main__":unittest.main()
