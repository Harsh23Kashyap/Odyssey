import hashlib,importlib.util,json,os,tempfile,unittest
from unittest.mock import patch
from pathlib import Path
HERE=Path(__file__).resolve().parent
spec=importlib.util.spec_from_file_location("pressure_retainer",HERE/"retain_pressure_artifacts.py")
m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)

class PressureRetentionCandidateTests(unittest.TestCase):
 @classmethod
 def setUpClass(cls):
  cls.pins=json.loads((HERE/"artifact-pins-v1.json").read_text())

 def test_first_failed_run_metadata_is_exactly_eight_pinned_artifacts(self):
  self.assertEqual(self.pins["run"]["id"],42097882970)
  self.assertEqual(self.pins["run"]["head_sha"],"27a447d6805ec32a5b1d512206fcb231720206a2")
  self.assertEqual(self.pins["run"]["conclusion"],"failure")
  self.assertEqual(self.pins["artifact_count"],8)
  self.assertEqual(self.pins["total_artifact_bytes"],457087787)
  rows=m.validate_artifacts({"artifacts":self.pins["artifacts"]},self.pins)
  self.assertEqual(len(rows),8)
  self.assertEqual(len({r["id"] for r in rows}),8)
  self.assertTrue(all(r["size_in_bytes"]<=m.MAX_ZIP for r in rows))

 def test_saved_raw_github_api_responses_match_pin_hashes(self):
  m.validate_pinned_api_snapshots(HERE/"artifact-pins-v1.json",self.pins)
  bad=json.loads(json.dumps(self.pins));bad["run_response"]["sha256"]="0"*64
  with self.assertRaisesRegex(m.Refusal,"PINNED_API_RESPONSE_SHA"):
   m.validate_pinned_api_snapshots(HERE/"artifact-pins-v1.json",bad)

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
  self.assertTrue(all(k.startswith("campaigns/lambda-granular-v3-capture-r10/qualification/current-native-pressure-results/run-42097882970/artifact-") for k in keys))

 def test_review_bound_prior_fullget_proof_skips_put_and_is_copied(self):
  a=self.pins["artifacts"][0];aid=int(a["id"]);digest=a["digest"].removeprefix("sha256:")
  key="campaigns/lambda-granular-v3-capture-r10/qualification/current-native-pressure-results/run-42097882970/artifact-"+str(aid)+".zip"
  with tempfile.TemporaryDirectory() as td:
   root=Path(td);proof=root/"proof.json";out=root/"out";out.mkdir()
   original=root/"original-proof.json"
   original_raw=json.dumps({"status":"FULL_REMOTE_RAW_ARTIFACT_VERIFIED","bytes":a["size_in_bytes"],"sha256":digest,"s3_key":key}).encode()
   original.write_bytes(original_raw)
   doc={"status":"PRESERVED_FULL_GET_VERIFIED","artifact_id":aid,"artifact_bytes":a["size_in_bytes"],
        "artifact_sha256":digest,"bucket":"harsh-lambda-full-v1-356764711652","s3_key":key,
        "full_get":{"bytes":a["size_in_bytes"],"sha256":digest},
        "original_proof_path":"original-proof.json","original_proof_sha256":hashlib.sha256(original_raw).hexdigest()}
   raw=json.dumps(doc,sort_keys=True).encode();proof.write_bytes(raw)
   row={"artifact_id":aid,"status":"PRESERVED_FULL_GET_VERIFIED","s3_key":key,
        "artifact_sha256":digest,"artifact_bytes":a["size_in_bytes"],"proof_path":"proof.json",
        "proof_sha256":hashlib.sha256(raw).hexdigest()}
   with patch("pathlib.Path.cwd",return_value=root):
    result=m.verify_pre_preserved({"pre_preserved_artifacts":[row]},self.pins,out)
   self.assertEqual(result[aid]["s3_key"],key)
   self.assertTrue((out/("artifact-"+str(aid))/"root-full-get-proof.json").is_file())
   self.assertTrue((out/("artifact-"+str(aid))/"s3-full-readback-proof.json").is_file())
   bad=dict(row);bad["artifact_sha256"]="0"*64
   with patch("pathlib.Path.cwd",return_value=root):
    with self.assertRaisesRegex(m.Refusal,"PREEXISTING_PROOF_PIN_BINDING"):
     m.verify_pre_preserved({"pre_preserved_artifacts":[bad]},self.pins,out)

 def test_secret_maps_require_exact_ids_and_reject_missing_extra(self):
  ids=[int(x["id"]) for x in self.pins["artifacts"]]
  env="CURRENT_PRESSURE_RAW_PUT_URLS_JSON"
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
  self.assertEqual(m.MAX_TOTAL,512*1024**2)
  self.assertEqual(m.MAX_SELECTED_PER_ARTIFACT,2*1024**2)

if __name__=="__main__":unittest.main()
