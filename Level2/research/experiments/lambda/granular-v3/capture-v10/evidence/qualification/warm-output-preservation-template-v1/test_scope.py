from pathlib import Path
import hashlib
import importlib.util
import json
import sys
import tempfile
import unittest
from unittest.mock import patch

HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
verify_spec=importlib.util.spec_from_file_location("warm_verify",HERE/"verify.py")
verify=importlib.util.module_from_spec(verify_spec)
sys.modules[verify_spec.name]=verify
verify_spec.loader.exec_module(verify)
spec=importlib.util.spec_from_file_location("warm_scope",HERE/"scope.py")
scope=importlib.util.module_from_spec(spec)
sys.modules[spec.name]=scope
spec.loader.exec_module(scope)

class WarmOutputScopeTests(unittest.TestCase):
 def fixture(self,scenario="on-warm20"):
  temp=tempfile.TemporaryDirectory();root=Path(temp.name)
  run_id=scenario+"-run007"
  action_id="a"*32
  action=root/"evidence/actions"/action_id/"terminal.json";action.parent.mkdir(parents=True)
  launch_script=root/"evidence/qualification"/scope.NAMESPACE/(run_id+"-work")/"launch-reviewed.sh"
  launch_script.parent.mkdir(parents=True);launch_script.write_text("#!/bin/sh\nexit 0\n")
  action.write_text(json.dumps({"action_id":action_id,"operation":"engineering-command",
   "cwd":str(root.resolve()),"argv":["bash",f"evidence/qualification/{scope.NAMESPACE}/{run_id}-work/launch-reviewed.sh"],
   "status":"SUCCEEDED","exit_code":0}))
  source=root/scope.TREE_REL/(run_id+"-output")
  source.mkdir(parents=True)
  values={
   "container-exit-code.txt":b"0\n",
   "guest-exit-code.txt":b"0\n",
   "guest-exit-receipt.json":json.dumps({"status":"GUEST_RUN_SUCCEEDED","main_admission":False,
    "container_exit_code":0,"guest_exit_code":0}).encode(),
   "results-copy-status.json":json.dumps({"container_exit_code":0,"guest_exit_code":0,
    "copy_exit_code":0,"results_copy_status":"COPIED"}).encode(),
   "scenario/matrix-receipt.json":json.dumps({"scenario_id":scenario,"scenario_count":1,
    "scenarios":[{"id":scenario,"passed":True}]}).encode(),
   f"scenario/{scenario}/capture/report.json":json.dumps({
    "trace_mode":"off" if scenario.startswith("off-") else "on",
    "fresh_process":"fresh" in scenario,
    "fault_case":scenario[len("failure-"):] if scenario.startswith("failure-") else None,
    "complete":True}).encode(),
   f"scenario/{scenario}/runner-receipt.json":json.dumps({"scenario":{"id":scenario}}).encode()
  }
  files=[];receipts=[]
  category_by_path={"container-exit-code.txt":"container","guest-exit-code.txt":"guest_exit",
   "guest-exit-receipt.json":"guest","results-copy-status.json":"copy_status",
   "scenario/matrix-receipt.json":"matrix",
   f"scenario/{scenario}/capture/report.json":"scenario_report",
   f"scenario/{scenario}/runner-receipt.json":"runner"}
  for rel,data in values.items():
   path=source/rel;path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes(data);st=path.lstat()
   row={"path":rel,"bytes":len(data),"sha256":hashlib.sha256(data).hexdigest(),
    "mode":st.st_mode&0o777,"dev":st.st_dev,"inode":st.st_ino,"mtime_ns":st.st_mtime_ns}
   files.append(row);receipts.append({"category":category_by_path[rel],"path":rel,"sha256":row["sha256"]})
  st=source.lstat()
  manifest={"namespace":scope.NAMESPACE,"run_id":run_id,"scenario_id":scenario,
   "source_rel":source.relative_to(root).as_posix(),"host_action":"a"*32,
   "source_fixture_sha256":"b"*64,"source_fixture_status":"BUILT_NOT_ADMITTED",
   "host_action":action_id,"host_action_receipt_sha256":scope.sha_file(action),
   "source_dev":st.st_dev,"source_inode":st.st_ino,"source_mode":st.st_mode&0o777,
   "source_mtime_ns":st.st_mtime_ns,"files":files,"file_count":len(files),
   "source_bytes":sum(r["bytes"] for r in files),"terminal_receipts":receipts,
   "selected_scope":"none"}
  return temp,root,source,manifest


 def test_host_action_accepts_exact_absolute_launch_script(self):
  temp,root,source,manifest=self.fixture();self.addCleanup(temp.cleanup)
  action=root/"evidence/actions"/manifest["host_action"]/"terminal.json"
  value=json.loads(action.read_text())
  script=root/"evidence/qualification"/scope.NAMESPACE/(manifest["run_id"]+"-work")/"launch-reviewed.sh"
  value["argv"]=["bash",str(script.resolve(strict=True))]
  action.write_text(json.dumps(value))
  manifest["host_action_receipt_sha256"]=scope.sha_file(action)
  self.assertEqual(scope.validate_manifest_shape(manifest,root)[0],source.resolve())

 def test_absolute_launch_script_rejects_wrong_root_scenario_traversal_and_symlink(self):
  temp,root,source,manifest=self.fixture();self.addCleanup(temp.cleanup)
  action=root/"evidence/actions"/manifest["host_action"]/"terminal.json"
  value=json.loads(action.read_text())
  expected=root/"evidence/qualification"/scope.NAMESPACE/(manifest["run_id"]+"-work")/"launch-reviewed.sh"
  other_root=Path(temp.name)/"other"
  wrong_root=other_root/expected.relative_to(root);wrong_root.parent.mkdir(parents=True);wrong_root.write_text("x")
  wrong_scenario=root/"evidence/qualification"/scope.NAMESPACE/"off-fresh1-run007-work"/"launch-reviewed.sh"
  wrong_scenario.parent.mkdir(parents=True);wrong_scenario.write_text("x")
  symlink=root/"evidence/qualification"/scope.NAMESPACE/(manifest["run_id"]+"-work")/"launch-alias.sh"
  symlink.symlink_to(expected)
  candidates=(
   str(wrong_root),
   str(wrong_scenario),
   str(expected.parent/".."/expected.parent.name/expected.name),
   str(symlink),
  )
  for candidate in candidates:
   with self.subTest(candidate=candidate):
    value["argv"]=["bash",candidate];action.write_text(json.dumps(value))
    manifest["host_action_receipt_sha256"]=scope.sha_file(action)
    with self.assertRaisesRegex(ValueError,"HOST_ACTION_TERMINAL_MISMATCH"):
     scope.validate_manifest_shape(manifest,root)

 def test_eight_fixed_scenario_families_resolve_to_exact_outputs(self):
  for scenario in scope.SCENARIOS:
   with self.subTest(scenario=scenario):
    temp,root,source,manifest=self.fixture(scenario);self.addCleanup(temp.cleanup)
    self.assertEqual(scope.expected_output(root,manifest["run_id"]),source.resolve())
    self.assertEqual(scope.validate_manifest_shape(manifest,root)[0],source.resolve())
  for run_id in ("on-warm20-run000","on-warm20-run1000","on-warm20-run007/../../reserve",
                 "unlisted-run007","off-warm20-run007-evil"):
   with self.assertRaises(ValueError):scope.expected_output(Path.cwd(),run_id)

 def test_root_review_binds_terminal_receipts_and_each_file_identity(self):
  temp,root,source,manifest=self.fixture();self.addCleanup(temp.cleanup)
  review=scope.review_payload(manifest)
  resolved,files=scope.verify_reviewed_tree(root,manifest,review)
  self.assertEqual(resolved,source.resolve());self.assertEqual(len(files),7)
  with self.assertRaisesRegex(ValueError,"ROOT_REVIEW_BINDING"):
   scope.verify_reviewed_tree(root,manifest,dict(review,host_action="0"*32))
  bad=dict(manifest,scenario_id="off-warm20")
  with self.assertRaisesRegex(ValueError,"SCENARIO_ID_RUN_ID_MISMATCH"):
   scope.validate_manifest_shape(bad,root)

 def test_matrix_scenario_ids_must_match_exact_run_family(self):
  temp,root,source,manifest=self.fixture("failure-collector_sink_failure")
  self.addCleanup(temp.cleanup)
  report=source/"scenario/failure-collector_sink_failure/capture/report.json"
  changed=json.loads(report.read_text());changed["fault_case"]="trace_cap";report.write_text(json.dumps(changed))
  with self.assertRaisesRegex(ValueError,"SOURCE_MEMBER_CHANGED|MATRIX_REPORT_SCENARIO_MISMATCH"):
   scope.verify_reviewed_tree(root,manifest,scope.review_payload(manifest))

 def test_read_only_preflight_reports_verified_scope_without_side_effects(self):
  temp,root,source,manifest=self.fixture();self.addCleanup(temp.cleanup)
  review=scope.review_payload(manifest);mp=root/"manifest.json";rp=root/"review.json"
  mp.write_text(json.dumps(manifest));rp.write_text(json.dumps(review))
  result=verify.verify(mp,rp,root)
  self.assertEqual(result["status"],"ROOT_REVIEWED_WARM_OUTPUT_SOURCE_VERIFIED")
  self.assertFalse(result["archive_created"]);self.assertFalse(result["source_modified"])
  self.assertFalse(result["cloud_called"]);self.assertEqual(result["source_file_count"],7)

 def test_dynamic_reclaim_scope_is_exact_scenario_body_pattern(self):
  files=[{"path":"scenario/off-fresh2/capture/uploaded-objects/object.body"},
   {"path":"scenario/off-fresh2/capture/report.json"},
   {"path":"scenario/off-fresh2/capture/uploaded-objects/nested/object.body"}]
  self.assertEqual([r["path"] for r in scope.selected_members(files,
   "scenario/off-fresh2/capture/uploaded-objects/*.body","off-fresh2")],[files[0]["path"]])
  self.assertEqual(scope.selected_members(files,"none","off-fresh2"),[])
  with self.assertRaisesRegex(ValueError,"RECLAIM_SCOPE_NOT_ALLOWED"):
   scope.selected_members(files,"**/*.body","off-fresh2")
  extras=[{"path":f"scenario/off-fresh2/capture/{name}"} for name in
   ("telemetry-extension.bin","supplemental-pressure-probe.bin","evidence.json","partial-round-results.json")]
  selected=scope.selected_members(files+extras,"uploaded-bodies-and-verified-copies","off-fresh2")
  self.assertEqual(len(selected),5)
  self.assertTrue(all("nested/" not in r["path"] for r in selected))

 def test_verified_copy_scope_checks_pinned_binaries_and_derived_reports(self):
  temp,root,source,manifest=self.fixture();self.addCleanup(temp.cleanup)
  scenario="on-warm20";base=source/f"scenario/{scenario}/capture";base.mkdir(parents=True,exist_ok=True)
  rounds=[{"round":i,"events":i+10} for i in range(20)]
  rounds[-1].update({"mock_s3_payloads_retired_after_verification":True,
   "mock_s3_platform_payloads_retired_after_verification":True})
  report={"trace_mode":"on","fresh_process":False,"fault_case":None,"requested_rounds":20,"sequential_rounds":rounds}
  report_bytes=json.dumps(report,sort_keys=True).encode()
  (base/"report.json").write_bytes(report_bytes);(base/"evidence.json").write_bytes(report_bytes)
  partial=[dict(row) for row in rounds]
  partial[-1].pop("mock_s3_payloads_retired_after_verification")
  partial[-1].pop("mock_s3_platform_payloads_retired_after_verification")
  (base/"partial-round-results.json").write_text(json.dumps(partial))
  (base/"telemetry-extension.bin").write_bytes(b"helper")
  (base/"supplemental-pressure-probe.bin").write_bytes(b"probe")
  body=base/"uploaded-objects"/"fixture.body";body.parent.mkdir(parents=True);body.write_bytes(b"body")
  rows=[]
  for path in [x for x in base.iterdir() if x.is_file()]+[body]:
   st=path.stat()
   rows.append({"path":path.relative_to(source).as_posix(),"bytes":st.st_size,
    "sha256":hashlib.sha256(path.read_bytes()).hexdigest()})
  with patch.object(scope,"HELPER_SHA256",hashlib.sha256(b"helper").hexdigest()), \
       patch.object(scope,"PROBE_SHA256",hashlib.sha256(b"probe").hexdigest()):
   selected=scope.selected_members(rows,"uploaded-bodies-and-verified-copies",scenario)
   scope.verify_selected_content(source,rows,"uploaded-bodies-and-verified-copies",scenario)
   self.assertEqual(len(selected),5)
   partial[-1]["events"]=999;(base/"partial-round-results.json").write_text(json.dumps(partial))
   with self.assertRaisesRegex(ValueError,"PARTIAL_ROUND_RESULTS_NOT_REPORT_DERIVATIVE"):
    scope.verify_selected_content(source,rows,"uploaded-bodies-and-verified-copies",scenario)

 def test_fresh_one_verified_copy_accepts_one_round_and_rejects_wrong_length(self):
  temp,root,source,manifest=self.fixture("on-fresh1");self.addCleanup(temp.cleanup)
  base=source/"scenario/on-fresh1/capture";base.mkdir(parents=True,exist_ok=True)
  row={"round":1,"events":11}
  report={"requested_rounds":1,"sequential_rounds":[row]}
  raw=json.dumps(report,sort_keys=True).encode()
  (base/"report.json").write_bytes(raw);(base/"evidence.json").write_bytes(raw)
  (base/"partial-round-results.json").write_text(json.dumps([row]))
  (base/"telemetry-extension.bin").write_bytes(b"helper")
  (base/"supplemental-pressure-probe.bin").write_bytes(b"probe")
  body=base/"uploaded-objects"/"one.body";body.parent.mkdir(parents=True);body.write_bytes(b"body")
  files=[]
  for path in [x for x in base.iterdir() if x.is_file()]+[body]:
   st=path.stat();files.append({"path":path.relative_to(source).as_posix(),"bytes":st.st_size,
    "sha256":hashlib.sha256(path.read_bytes()).hexdigest()})
  with patch.object(scope,"HELPER_SHA256",hashlib.sha256(b"helper").hexdigest()), \
       patch.object(scope,"PROBE_SHA256",hashlib.sha256(b"probe").hexdigest()):
   scope.verify_selected_content(source,files,"uploaded-bodies-and-verified-copies","on-fresh1")
   (base/"partial-round-results.json").write_text(json.dumps([row,row]))
   with self.assertRaisesRegex(ValueError,"PARTIAL_ROUND_RESULTS_SHAPE"):
    scope.verify_selected_content(source,files,"uploaded-bodies-and-verified-copies","on-fresh1")

if __name__=="__main__":unittest.main()
