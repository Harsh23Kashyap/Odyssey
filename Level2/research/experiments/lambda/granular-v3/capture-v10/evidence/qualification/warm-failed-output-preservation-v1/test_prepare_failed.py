from pathlib import Path
import hashlib
import importlib.util
import json
import stat
import tempfile
import unittest
from unittest.mock import patch

HERE=Path(__file__).resolve().parent
SPEC=importlib.util.spec_from_file_location("prepare_failed",HERE/"prepare_failed.py")
mod=importlib.util.module_from_spec(SPEC)
import sys
sys.modules[SPEC.name]=mod
SPEC.loader.exec_module(mod)

def write_json(path,value):
    path.parent.mkdir(parents=True,exist_ok=True)
    path.write_text(json.dumps(value,sort_keys=True)+"\n")

def fixture(root):
    root=Path(root)
    run_id=mod.RUN_ID
    action_id="a"*32
    launch=root/"evidence/qualification/repaired-instrument-warm-protocol-v2"/(run_id+"-work")/"launch-reviewed.sh"
    launch.parent.mkdir(parents=True);launch.write_text("#!/bin/sh\nexit 0\n")
    launch.chmod(0o755)
    receipt=root/"evidence/actions"/action_id/"terminal.json"
    receipt.parent.mkdir(parents=True)
    receipt.write_text(json.dumps({"action_id":action_id,"operation":"engineering-command",
      "cwd":str(root.resolve()),"argv":["bash",str(launch.resolve())],
      "status":"SUCCEEDED","exit_code":0}))
    source=root/mod.SOURCE_REL
    base=source/f"scenario/{mod.SCENARIO}/capture"
    values={
      "container-exit-code.txt":b"1\n",
      "guest-exit-code.txt":b"1\n",
      "guest-exit-receipt.json":json.dumps({"status":"GUEST_RUN_FAILED","guest_exit_code":1,
        "container_exit_code":1,"main_admission":False}).encode(),
      "results-copy-status.json":json.dumps({"results_copy_status":"COPIED","copy_exit_code":0,
        "guest_exit_code":1,"container_exit_code":1}).encode(),
      "scenario/matrix-receipt.json":json.dumps({"scenario_id":mod.SCENARIO,"scenario_count":1,
        "passed_count":0,"status":"SCENARIO_FAILED_FAIL_CLOSED",
        "scenarios":[{"id":mod.SCENARIO,"passed":False}]}).encode(),
      f"scenario/{mod.SCENARIO}/runner-receipt.json":json.dumps({
        "scenario":{"id":mod.SCENARIO,"kind":"failure","fault_case":"trace_cap",
          "fresh_process":True,"rounds":1,"trace_mode":"on"},
        "passed":False,"exit_code":1,
        "result":{"complete":False,"error":mod.EXPECTED_FAILURE}}).encode(),
      f"scenario/{mod.SCENARIO}/capture/report.json":json.dumps({
        "trace_mode":"on","fresh_process":True,"fault_case":"trace_cap","failure_case":"trace_cap",
        "failure_type":"TRACE_CAP","fault_triggered":True,"complete":False,
        "error":mod.EXPECTED_FAILURE,"fixture_sha256":"f"*64,
        "partial_evidence_retained":True,"worker_teardown_complete":False,
        "helper_teardown_complete":True,"sequential_rounds":[{"round":1,"failure_type":"TRACE_CAP"}]
      },sort_keys=True).encode(),
      f"scenario/{mod.SCENARIO}/capture/evidence.json":json.dumps({
        "trace_mode":"on","fresh_process":True,"fault_case":"trace_cap","failure_case":"trace_cap",
        "failure_type":"TRACE_CAP","fault_triggered":True,"complete":False,
        "error":mod.EXPECTED_FAILURE,"fixture_sha256":"f"*64,
        "partial_evidence_retained":True,"worker_teardown_complete":False,
        "helper_teardown_complete":True,"sequential_rounds":[{"round":1,"failure_type":"TRACE_CAP"}]
      },sort_keys=True).encode(),
      f"scenario/{mod.SCENARIO}/capture/partial-round-results.json":json.dumps(
        [{"round":1,"failure_type":"TRACE_CAP"}],sort_keys=True).encode(),
      f"scenario/{mod.SCENARIO}/capture/uploaded-objects/object.body":b"body fixture",
      f"scenario/{mod.SCENARIO}/capture/telemetry-extension.bin":b"helper fixture",
      f"scenario/{mod.SCENARIO}/capture/supplemental-pressure-probe.bin":b"probe fixture",
    }
    for rel,data in values.items():
        p=source/rel;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(data)
    (source/"artifact-hashes.tsv").write_text("")
    refresh_hashes(source)
    return source,action_id

def refresh_hashes(source):
    lines=[]
    for p in sorted(q for q in source.rglob("*") if q.is_file()
      and q.name not in ("artifact-hashes.tsv","results-copy-status.json")):
        lines.append(hashlib.sha256(p.read_bytes()).hexdigest()+"  ./"+p.relative_to(source).as_posix())
    (source/"artifact-hashes.tsv").write_text("\n".join(lines)+"\n")

def tree_hashes(source):
    return {p.relative_to(source).as_posix():hashlib.sha256(p.read_bytes()).hexdigest()
      for p in source.rglob("*") if p.is_file()}

class FailedTraceCapInventoryTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.root=Path(self.temp.name).resolve()
        self.source,self.action=fixture(self.root)
        self.output_home=self.root/"separate-review-route"
        self.helper_sha=hashlib.sha256(b"helper fixture").hexdigest()
        self.probe_sha=hashlib.sha256(b"probe fixture").hexdigest()
        self.fixture_sha="f"*64

    def tearDown(self):self.temp.cleanup()

    def patch_pins(self):
        return (patch.object(mod,"EXPECTED_ACTION",self.action),
          patch.object(mod,"EXPECTED_FIXTURE_SHA",self.fixture_sha),
          patch.object(mod,"HELPER_SHA",self.helper_sha),
          patch.object(mod,"PROBE_SHA",self.probe_sha))

    def prepare(self):
        with self.patch_pins()[0],self.patch_pins()[1],self.patch_pins()[2],self.patch_pins()[3]:
            return mod.prepare_failure(self.root,self.output_home,self.action,self.fixture_sha)

    def test_prepares_explicit_failed_inventory_without_changing_source_or_self_approving(self):
        before=tree_hashes(self.source)
        out,manifest=self.prepare()
        self.assertEqual(tree_hashes(self.source),before)
        self.assertEqual(manifest["terminal"]["classification"],"FAILED_FAIL_CLOSED_DIAGNOSTIC")
        self.assertEqual(manifest["terminal"]["container_exit_code"],1)
        self.assertEqual(manifest["terminal"]["guest_exit_code"],1)
        self.assertFalse(manifest["terminal"]["runner_passed"])
        self.assertFalse(manifest["terminal"]["report_complete"])
        self.assertFalse(manifest["terminal"]["worker_teardown_complete"])
        self.assertEqual(manifest["selected_count"],5)
        self.assertFalse(manifest["archive_created"]);self.assertFalse(manifest["cloud_called"])
        self.assertFalse((out/"root-review.json").exists())
        self.assertTrue((out/"manifest.json").is_file())

    def test_external_review_verification_accepts_only_exact_failed_source(self):
        out,manifest=self.prepare()
        review=mod.review_payload(manifest)
        review_path=out/"root-review.json";review_path.write_text(json.dumps(review,sort_keys=True)+"\n")
        with self.patch_pins()[0],self.patch_pins()[1],self.patch_pins()[2],self.patch_pins()[3]:
            result=mod.verify_reviewed_inventory(out/"manifest.json",review_path,self.root)
        self.assertEqual(result["terminal_classification"],"FAILED_FAIL_CLOSED_DIAGNOSTIC")
        self.assertFalse(result["archive_created"]);self.assertFalse(result["cloud_called"])

    def test_rejects_success_or_misreported_failed_terminal(self):
        for field,value in (("complete",True),("worker_teardown_complete",True),
                            ("failure_type","NONE"),("error",None)):
            with self.subTest(field=field):
                source=self.source
                report_path=source/f"scenario/{mod.SCENARIO}/capture/report.json"
                evidence_path=source/f"scenario/{mod.SCENARIO}/capture/evidence.json"
                report=json.loads(report_path.read_text());report[field]=value
                write_json(report_path,report);write_json(evidence_path,report);refresh_hashes(source)
                with self.patch_pins()[0],self.patch_pins()[1],self.patch_pins()[2],self.patch_pins()[3]:
                    with self.assertRaises(mod.PreparationError):
                        mod.prepare_failure(self.root,self.output_home,self.action,self.fixture_sha)
                report[field]={"complete":False,"worker_teardown_complete":False,
                  "failure_type":"TRACE_CAP","error":mod.EXPECTED_FAILURE}[field]
                write_json(report_path,report);write_json(evidence_path,report);refresh_hashes(source)

    def test_rejects_changed_artifact_hash_and_partial_round_derivative(self):
        member=self.source/f"scenario/{mod.SCENARIO}/capture/uploaded-objects/object.body"
        member.write_bytes(b"modified body")
        with self.patch_pins()[0],self.patch_pins()[1],self.patch_pins()[2],self.patch_pins()[3]:
            with self.assertRaisesRegex(mod.PreparationError,"LEGACY_SOURCE_HASH_MISMATCH"):
                mod.prepare_failure(self.root,self.output_home,self.action,self.fixture_sha)
        member.write_bytes(b"body fixture");refresh_hashes(self.source)
        partial=self.source/f"scenario/{mod.SCENARIO}/capture/partial-round-results.json"
        partial.write_text(json.dumps([{"round":2}]))
        refresh_hashes(self.source)
        with self.patch_pins()[0],self.patch_pins()[1],self.patch_pins()[2],self.patch_pins()[3]:
            with self.assertRaisesRegex(mod.PreparationError,"FAILED_PARTIAL_ROUNDS_NOT_EXACT_REPORT_DERIVATIVE"):
                mod.prepare_failure(self.root,self.output_home,self.action,self.fixture_sha)

if __name__=="__main__":unittest.main()
