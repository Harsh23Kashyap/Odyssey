"""Synthetic file-backed tests for the isolated fault binding producer.

These fixtures test producer mechanics only. They do not represent campaign
evidence, executed faults, platform completeness, or qualification.
"""
from __future__ import annotations

import hashlib
import importlib.util
import json
from pathlib import Path
import shutil
import sys
import tempfile
import unittest
from unittest.mock import patch


HERE = Path(__file__).resolve().parent
PRODUCER_PATH = (HERE / "fault_capture_binding_producer_v3.py"
                 if (HERE / "fault_capture_binding_producer_v3.py").is_file()
                 else HERE.parent / "python/fault_capture_binding_producer_v3.py")
SPEC = importlib.util.spec_from_file_location("fault_binding_producer_v3", PRODUCER_PATH)
producer = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
SPEC.loader.exec_module(producer)


def dump(root: Path, rel: str, value) -> bytes:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    raw = (json.dumps(value, sort_keys=True, indent=2) + "\n").encode()
    path.write_bytes(raw)
    return raw


def sha(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


class FakeFaultModule:
    CAMPAIGN_ID = producer.CAMPAIGN_ID
    LEDGER_PATH = "evidence/raw/faults.jsonl"
    BINDING_PATH = "evidence/qualification/current-expected-failure-accounting-v1/fault-capture-binding-v1.json"
    MAX_ORDER_BYTES = 1024 * 1024
    MAX_LEDGER_BYTES = 4 * 1024 * 1024
    MAX_INDEX_BYTES = 32 * 1024 * 1024
    MAX_TIMING_BYTES_TOTAL = 16 * 1024 * 1024
    MAX_RECEIPTS_PER_ATTEMPT = 128
    MAX_BINDING_BYTES = 2 * 1024 * 1024
    ORDER_REF = ("evidence/orders/faults.json", "")

    @staticmethod
    def load_fault_capture_inputs(root: Path, binding_path: str):
        """Small file-backed evaluator double, deliberately not the real gate."""
        binding = json.loads((root / binding_path).read_bytes())
        assert binding["schema"] == "expected-fault-capture-binding-v1"
        assert binding["status"] == "CAPTURE_EVIDENCE_BOUND"
        for ref in binding["refs"].values():
            raw = (root / ref["path"]).read_bytes()
            assert len(raw) == ref["bytes"] and sha(raw) == ref["sha256"]
        assert len(binding["attempt_receipts"]) == 16
        for attempt in binding["attempt_receipts"]:
            assert len(attempt["controller_timing_files"]) >= 1
        return {"status": "SYNTHETIC_FILE_BACKED_VALID"}


class FakeCampaignAPI:
    def __init__(self, order):
        self.order = order

    @staticmethod
    def ledger_path(root, block):
        assert block == "faults"
        return root / "evidence/raw/faults.jsonl"

    def configuration(self, root):
        return {"cells": self.order}

    @staticmethod
    def cells(config, block):
        assert block == "faults"
        return config["cells"]

    @staticmethod
    def read_records(path):
        if not path.exists():
            return []
        return [json.loads(line) for line in path.read_text().splitlines() if line]

    def block_ledger_binding(self, root, config, block):
        raw = (root / "evidence/raw/faults.jsonl").read_bytes()
        order_raw = (root / "evidence/orders/faults.json").read_bytes()
        return {"block": block, "ledger_path": "evidence/raw/faults.jsonl",
                "ledger_sha256": sha(raw), "order_path": "evidence/orders/faults.json",
                "order_sha256": sha(order_raw), "terminal_full_block": True}

    def require_gate(self, root, name):
        try:
            gate = json.loads((root / f"evidence/gates/{name}.json").read_bytes())
        except FileNotFoundError:
            raise producer.FaultBindingError("SYNTHETIC_REQUIRED_GATE_MISSING") from None
        receipt_raw = (root / gate["receipt_path"]).read_bytes()
        assert sha(receipt_raw) == gate["receipt_sha256"]
        receipt = json.loads(receipt_raw)
        assert receipt["status"] == "SUCCEEDED" and receipt["exit_code"] == 0
        if name == "platform-faults":
            assert gate["ledger_binding"] == self.block_ledger_binding(root, {}, "faults")
        return gate


def find_cap_root():
    for candidate in HERE.parents:
        if (candidate / "python/controller.py").is_file() and (candidate / "config/campaign.json").is_file():
            return candidate
    raise AssertionError("CAP_ROOT_NOT_FOUND")


def make_case(root: Path, *, complete=True):
    order = [{"cell_id": f"fault-{i:02d}", "fault_case": f"case-{i:02d}"} for i in range(16)]
    order_raw = dump(root, "evidence/orders/faults.json", order)
    FakeFaultModule.ORDER_REF = ("evidence/orders/faults.json", sha(order_raw))
    records = []
    for i, cell in enumerate(order):
        aid = f"attempt-{i:02d}"
        base = f"evidence/attempts/faults/{cell['cell_id']}/{aid}/"
        req = {"campaign_id": producer.CAMPAIGN_ID, "block": "faults", "attempt_id": aid,
               "cell_id": cell["cell_id"], "fault_case": cell["fault_case"],
               "artifact_prefix": f"artifacts/{aid}"}
        req_raw = dump(root, base + "request.json", req)
        dump(root, base + "artifact-index.json", {"artifacts": []})
        dump(root, base + "controller-timings/timing.json", {"synthetic": True})
        records.extend([
            {"record_type": "DISPATCH", "schema_version": 3, "block": "faults",
             "cell_id": cell["cell_id"], "attempt_id": aid,
             "request_path": base + "request.json", "request_sha256": sha(req_raw),
             "controller_timing_directory": base + "controller-timings/"},
            {"record_type": "OUTCOME", "schema_version": 3, "block": "faults",
             "cell_id": cell["cell_id"], "attempt_id": aid,
             "artifact_index_path": base + "artifact-index.json"},
        ])
    ledger_rel = "evidence/raw/faults.jsonl"
    ledger_path = root / ledger_rel
    ledger_path.parent.mkdir(parents=True, exist_ok=True)
    ledger_path.write_text("".join(json.dumps(row, sort_keys=True) + "\n" for row in records))
    api = FakeCampaignAPI(order)
    current = api.block_ledger_binding(root, {}, "faults")
    capture_id = "synthetic-capture"
    index_rel = f"evidence/platform/faults/{capture_id}/index.json"
    index = {"schema_version": 3, "block": "faults", "capture_id": capture_id,
             "ledger_binding": current, "ledger_stable": True,
             "collection_complete": True, "current_cohort_platform_complete": True,
             "current_cohort_runtime_done_complete": True,
             "current_missing_runtime_done_attempts": [],
             "current_cohort_attempt_ids": [f"attempt-{i:02d}" for i in range(16)],
             "historical_reviewed_attempt_ids": [],
             "historical_missing_runtime_done_attempts": []}
    index_raw = dump(root, index_rel, index)
    gate_receipt_rel = "evidence/gates/platform-faults-receipt.json"
    gate_receipt = {"status": "SUCCEEDED", "exit_code": 0,
                    "result": {"platform_gate_eligible": True, "block": "faults",
                               "ledger_binding": current},
                    "outputs": [{"path": index_rel, "bytes": len(index_raw), "sha256": sha(index_raw)}]}
    rec_raw = dump(root, gate_receipt_rel, gate_receipt)
    gate = {"name": "platform-faults", "receipt_path": gate_receipt_rel,
            "receipt_sha256": sha(rec_raw), "ledger_binding": current}
    dump(root, "evidence/gates/platform-faults.json", gate)
    regular_receipt_rel = "evidence/gates/faults-receipt.json"
    regular_raw = dump(root, regular_receipt_rel, {"status": "SUCCEEDED", "exit_code": 0})
    dump(root, "evidence/gates/faults.json", {"name": "faults", "receipt_path": regular_receipt_rel,
                                               "receipt_sha256": sha(regular_raw)})
    if not complete:
        (root / "evidence/gates/faults.json").unlink()
    return api


class ProducerTests(unittest.TestCase):
    def test_missing_real_inputs_refuses_without_binding(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            api = make_case(root, complete=False)
            with self.assertRaises(producer.FaultBindingError):
                producer.materialize_fault_capture_binding(root, FakeFaultModule, api)
            self.assertFalse((root / FakeFaultModule.BINDING_PATH).exists())

    def test_synthetic_sixteen_cell_binding_and_identical_replay(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            api = make_case(root)
            first = producer.materialize_fault_capture_binding(root, FakeFaultModule, api)
            self.assertEqual(first["status"], "CAPTURE_EVIDENCE_BOUND")
            self.assertTrue(first["written"])
            binding_path = root / FakeFaultModule.BINDING_PATH
            before = binding_path.read_bytes()
            self.assertEqual(len(json.loads(before)["attempt_receipts"]), 16)
            second = producer.materialize_fault_capture_binding(root, FakeFaultModule, api)
            self.assertEqual(second["status"], "EXISTING_IDENTICAL_BINDING_REVALIDATED")
            self.assertFalse(second["written"])
            self.assertEqual(binding_path.read_bytes(), before)

    def test_tampered_existing_binding_is_refused_and_preserved(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            api = make_case(root)
            producer.materialize_fault_capture_binding(root, FakeFaultModule, api)
            binding_path = root / FakeFaultModule.BINDING_PATH
            original = binding_path.read_bytes()
            binding_path.write_bytes(original + b"tampered\n")
            tampered = binding_path.read_bytes()
            with self.assertRaises(producer.FaultBindingError):
                producer.materialize_fault_capture_binding(root, FakeFaultModule, api)
            self.assertEqual(binding_path.read_bytes(), tampered)

    def test_real_pinned_evaluator_accepts_synthetic_schema3_16_cell_capture(self):
        """Use actual pinned controller/evaluator with temporary synthetic evidence only."""
        cap = find_cap_root()
        staged = cap / "Q/t7-w-output-role-operator-map-integration-v8/staged/python"
        evaluator_spec = importlib.util.spec_from_file_location("real_expected_fault_accounting_test", staged / "expected_fault_accounting.py")
        evaluator = importlib.util.module_from_spec(evaluator_spec)
        assert evaluator_spec.loader is not None
        evaluator_spec.loader.exec_module(evaluator)
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "python").mkdir()
            shutil.copytree(cap / "python", root / "python", dirs_exist_ok=True)
            (root / "config").mkdir(parents=True, exist_ok=True)
            (root / "evidence/orders").mkdir(parents=True, exist_ok=True)
            shutil.copyfile(cap / "config/campaign.json", root / "config/campaign.json")
            shutil.copyfile(cap / "evidence/orders/faults.json", root / "evidence/orders/faults.json")
            sys.path.insert(0, str(root / "python"))
            try:
                controller_spec = importlib.util.spec_from_file_location("controller", root / "python/controller.py")
                controller = importlib.util.module_from_spec(controller_spec)
                assert controller_spec.loader is not None
                controller_cache_name = "_stress_accounting_controller_" + evaluator.CONTROLLER_REF[1][:16]
                v2_cache_name = "expected_failure_accounting_v2_pinned_" + evaluator.V2_ACCOUNTING_REF[1][:16]
                with patch.dict(sys.modules, {"controller": controller,
                                               controller_cache_name: None,
                                               v2_cache_name: None}):
                    controller_spec.loader.exec_module(controller)
                    order = json.loads((root / "evidence/orders/faults.json").read_bytes())
                    api = make_real_case(root, order)
                    result = producer.materialize_fault_capture_binding(root, evaluator, api)
                    self.assertEqual(result["status"], "CAPTURE_EVIDENCE_BOUND")
                    final = root / evaluator.BINDING_PATH
                    loaded = evaluator.load_fault_capture_inputs(root, evaluator.BINDING_PATH)
                    self.assertTrue(loaded["file_backed_fault_capture_verified"])
                    self.assertEqual(loaded["request_body_count"], 16)
                    binding = json.loads(final.read_bytes())
                    self.assertEqual(len(binding["attempt_receipts"]), 16)
                    self.assertTrue(all("request" in row for row in binding["attempt_receipts"]))
            finally:
                sys.path.remove(str(root / "python"))


    def test_real_index_rejects_mixed_current_and_historical_attempts(self):
        cap = find_cap_root()
        staged = cap / "Q/t7-w-output-role-operator-map-integration-v8/staged/python"
        evaluator_spec = importlib.util.spec_from_file_location(
            "real_expected_fault_accounting_mixed_test", staged / "expected_fault_accounting.py")
        evaluator = importlib.util.module_from_spec(evaluator_spec)
        assert evaluator_spec.loader is not None
        evaluator_spec.loader.exec_module(evaluator)
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "python").mkdir()
            shutil.copytree(cap / "python", root / "python", dirs_exist_ok=True)
            (root / "config").mkdir(parents=True, exist_ok=True)
            (root / "evidence/orders").mkdir(parents=True, exist_ok=True)
            shutil.copyfile(cap / "config/campaign.json", root / "config/campaign.json")
            shutil.copyfile(cap / "evidence/orders/faults.json", root / "evidence/orders/faults.json")
            sys.path.insert(0, str(root / "python"))
            try:
                controller_spec = importlib.util.spec_from_file_location("controller", root / "python/controller.py")
                controller = importlib.util.module_from_spec(controller_spec)
                assert controller_spec.loader is not None
                controller_cache_name = "_stress_accounting_controller_" + evaluator.CONTROLLER_REF[1][:16]
                v2_cache_name = "expected_failure_accounting_v2_pinned_" + evaluator.V2_ACCOUNTING_REF[1][:16]
                with patch.dict(sys.modules, {"controller": controller,
                                               controller_cache_name: None,
                                               v2_cache_name: None}):
                    controller_spec.loader.exec_module(controller)
                    order = json.loads((root / "evidence/orders/faults.json").read_bytes())
                    api = make_real_case(root, order)
                    index_rel = "evidence/platform/faults/synthetic-capture/index.json"
                    index = json.loads((root / index_rel).read_bytes())
                    removed = index["current_cohort_attempt_ids"].pop()
                    index["historical_reviewed_attempt_ids"] = [removed]
                    index["historical_missing_runtime_done_attempts"] = [removed]
                    index_raw = dump(root, index_rel, index)
                    receipt_rel = "evidence/gates/platform-faults-receipt.json"
                    receipt = json.loads((root / receipt_rel).read_bytes())
                    receipt["outputs"] = [{"path": index_rel, "bytes": len(index_raw), "sha256": sha(index_raw)}]
                    receipt_raw = dump(root, receipt_rel, receipt)
                    gate_rel = "evidence/gates/platform-faults.json"
                    gate = json.loads((root / gate_rel).read_bytes())
                    gate["receipt_sha256"] = sha(receipt_raw)
                    dump(root, gate_rel, gate)
                    with self.assertRaisesRegex(
                            producer.FaultBindingError,
                            "FAULT_PLATFORM_CURRENT_COHORT_ATTEMPT_SET_MISMATCH"):
                        producer.materialize_fault_capture_binding(root, evaluator, api)
                    self.assertFalse((root / evaluator.BINDING_PATH).exists())
            finally:
                sys.path.remove(str(root / "python"))


def make_real_case(root: Path, order):
    """Build synthetic files matching the production schema; never campaign evidence."""
    order_raw = (root / "evidence/orders/faults.json").read_bytes()
    FakeFaultModule.ORDER_REF = ("evidence/orders/faults.json", sha(order_raw))
    api = FakeCampaignAPI(order)
    records = []
    joins = []
    attempt_ids = []
    raw_events = []
    telemetry_rows = []
    for i, cell in enumerate(order):
        aid = f"synthetic-attempt-{i:02d}"
        attempt_ids.append(aid)
        request_id = f"synthetic-request-{i:02d}"
        event_id = f"synthetic-event-{i:02d}"
        base = f"evidence/attempts/faults/{cell['cell_id']}/{aid}/"
        request = {"campaign_id": producer.CAMPAIGN_ID, "block": "faults", "attempt_id": aid,
                   "cell_id": cell["cell_id"], "fault_case": cell["fault_case"],
                   "artifact_prefix": f"artifacts/{aid}"}
        req_raw = dump(root, base + "request.json", request)
        dump(root, base + "artifact-index.json", {"artifacts": []})
        dump(root, base + "controller-timings/timing.json", {"synthetic_fixture": True})
        case = cell["fault_case"]
        observation = {"benchmark_eligible": False, "request_id": request_id,
                       "query_success": False, "correctness_success": False}
        stage = ""
        if case == "checksum_mismatch":
            stage = "input_verify"; observation["failure"] = {"stage": stage, "message": "synthetic checksum mismatch"}
        elif case == "input_corruption":
            stage = "input_verify"; observation["failure"] = {"stage": stage, "message": "synthetic corrupt input"}
        elif case == "storage_guard":
            observation["failure"] = {"stage": stage, "message": "synthetic storage guard"}
        elif case == "trace_cap":
            observation.update(trace_complete=False, trace_index={"failure_reasons": ["SYNTHETIC_CAP"]})
        elif case == "collector_sink_failure":
            observation.update(trace_complete=False, trace_index={"failure_reasons": ["SYNTHETIC_SINK"]})
        elif case == "incorrect_reference":
            observation.update(query_success=True, correctness_success=False)
        elif case == "missing_object":
            stage = "s3_transfer"; observation["failure"] = {"stage": stage, "message": "synthetic missing object"}
        elif case == "reference_hash_mismatch":
            stage = "reference_load"; observation["failure"] = {"stage": stage, "message": "synthetic reference hash mismatch"}
        validation = {"case": case, "passed": True, "stage_observed": stage,
                      "classification": "INJECTED_CONTRACT_VALIDATION", "benchmark_sample": False}
        records.extend([
            {"record_type": "DISPATCH", "schema_version": 3, "block": "faults", "cell_id": cell["cell_id"],
             "attempt_id": aid, "request_path": base + "request.json", "request_sha256": sha(req_raw),
             "controller_timing_directory": base + "controller-timings/"},
            {"record_type": "OUTCOME", "schema_version": 3, "block": "faults", "cell_id": cell["cell_id"],
             "attempt_id": aid, "artifact_index_path": base + "artifact-index.json", "fault_case": case,
             "observation": observation, "fault_validation": validation, "benchmark_eligible": False},
        ])
        report_event = {"eventId": event_id, "type": "platform.report",
                        "record": {"requestId": request_id}}
        raw_events.append(report_event)
        joins.append({"attempt_id": aid, "cell_id": cell["cell_id"], "request_id": request_id,
                      "event_ids": [event_id], "status": "JOINED",
                      "platform": {"join_complete": True, "request_id": request_id}})
        telemetry_rel = f"evidence/platform/faults/synthetic-capture/telemetry-objects/{aid}.json"
        tele_raw = dump(root, telemetry_rel, {"events": [{"type": "platform.report",
                                                            "record": {"requestId": request_id}}]})
        telemetry_rows.append({"attempt_id": aid, "request_id": request_id, "path": telemetry_rel,
                               "bytes": len(tele_raw), "sha256": sha(tele_raw),
                               "event_types": ["platform.report"]})
    ledger_rel = "evidence/raw/faults.jsonl"
    ledger_path = root / ledger_rel
    ledger_path.parent.mkdir(parents=True, exist_ok=True)
    ledger_path.write_text("".join(json.dumps(row, sort_keys=True) + "\n" for row in records))
    current = api.block_ledger_binding(root, {}, "faults")
    index_rel = "evidence/platform/faults/synthetic-capture/index.json"
    raw_rel = "evidence/platform/faults/synthetic-capture/raw-pages/page-000.json"
    raw_page = dump(root, raw_rel, {"response": {"events": raw_events}})
    index = {"schema_version": 3, "block": "faults", "capture_id": "synthetic-capture",
             "ledger_binding": current, "ledger_stable": True, "collection_complete": True,
             "current_cohort_platform_complete": True, "current_cohort_runtime_done_complete": True,
             "current_missing_runtime_done_attempts": [],
             "current_cohort_attempt_ids": sorted(attempt_ids),
             "historical_reviewed_attempt_ids": [],
             "historical_missing_runtime_done_attempts": [], "joins": joins,
             "raw_pages": [{"path": raw_rel, "sha256": sha(raw_page)}],
             "global_objects": [], "telemetry_objects": telemetry_rows}
    index_raw = dump(root, index_rel, index)
    gate_receipt_rel = "evidence/gates/platform-faults-receipt.json"
    gate_receipt = {"status": "SUCCEEDED", "exit_code": 0,
                    "result": {"platform_gate_eligible": True, "block": "faults", "ledger_binding": current},
                    "outputs": [{"path": index_rel, "bytes": len(index_raw), "sha256": sha(index_raw)}]}
    rec_raw = dump(root, gate_receipt_rel, gate_receipt)
    dump(root, "evidence/gates/platform-faults.json", {"name": "platform-faults",
         "receipt_path": gate_receipt_rel, "receipt_sha256": sha(rec_raw), "ledger_binding": current})
    regular_receipt_rel = "evidence/gates/faults-receipt.json"
    regular_raw = dump(root, regular_receipt_rel, {"status": "SUCCEEDED", "exit_code": 0})
    dump(root, "evidence/gates/faults.json", {"name": "faults", "receipt_path": regular_receipt_rel,
                                               "receipt_sha256": sha(regular_raw)})
    return api


if __name__ == "__main__":
    unittest.main()
