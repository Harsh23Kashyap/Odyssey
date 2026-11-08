from __future__ import annotations

import hashlib
import importlib.util
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

HERE = Path(__file__).resolve().parents[1]
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE / "python"))
spec = importlib.util.spec_from_file_location("qualification_facade_v2", HERE / "python/campaign.py")
facade = importlib.util.module_from_spec(spec)
spec.loader.exec_module(facade)


class FakeBackend:
    HISTORICAL_STRESS_GATE_SHA256 = facade.FROZEN_CAMPAIGN_SHA256  # replaced in test setup

    def __init__(self, root, historical_hash=None, reject_gate=None):
        self.root = Path(root)
        self.HISTORICAL_STRESS_GATE_SHA256 = historical_hash or "sentinel-hash"
        self.reject_gate = reject_gate
        self.checked = []

    def gate_path(self, root, name):
        return Path(root) / "evidence/gates" / (name + ".json")

    def require_gate(self, root, name):
        self.checked.append(name)
        if name == self.reject_gate:
            raise RuntimeError("STRICT_GATE_REJECTED:" + name)


class FakeAccounting:
    def __init__(self, accounting):
        self.accounting = accounting

    def evaluate(self, _root):
        return self.accounting


def accounting_fixture(**changes):
    result = {
        "status": "ACCOUNTED_WITH_PLATFORM_INCOMPLETE_NOT_ADMITTED",
        "accounting_complete": True,
        "scientific_accepted_attempt_ids": list(range(14)),
        "expected_failure_attempts": list(range(4)),
        "historical_excluded_attempt_ids": list(range(18)),
        "platform_gate_eligible": False,
        "gate_written": False,
        "scientific_failure_rows_included": False,
        "platform_completeness_preserved": {"current_missing_runtime_done_attempts": facade.EXPECTED_MISSING_IDS},
    }
    result.update(changes)
    return result


class CandidateTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.backend = facade.load_frozen_backend(ROOT)
        cls.gate_source = ROOT / "evidence/gates/platform-stress.json"
        cls.receipt_source = ROOT / cls.backend.HISTORICAL_STRESS_RECEIPT_PATH
        cls.gate_bytes = cls.gate_source.read_bytes()
        cls.receipt_bytes = cls.receipt_source.read_bytes()

    def fixture_root(self, historical=True):
        temp = tempfile.TemporaryDirectory()
        root = Path(temp.name)
        (root / "python").mkdir()
        shutil.copyfile(ROOT / "python/campaign.py", root / "python/campaign.py")
        gate = self.gate_bytes if historical else b'{"name":"current"}\n'
        gate_path = root / "evidence/gates/platform-stress.json"
        gate_path.parent.mkdir(parents=True)
        gate_path.write_bytes(gate)
        receipt = root / self.backend.HISTORICAL_STRESS_RECEIPT_PATH
        receipt.parent.mkdir(parents=True)
        receipt.write_bytes(self.receipt_bytes)
        return temp, root, gate_path

    def actual_projection(self, root, accounting):
        original_loader = self.backend._load_pinned_qualification_accounting_module
        original_require_gate = self.backend.require_gate
        self.backend._load_pinned_qualification_accounting_module = lambda *_args: (FakeAccounting(accounting), {})
        self.backend.require_gate = lambda _root, name: self.assertEqual(name, "stress")
        try:
            return facade.validate_historical_stress(root, module=self.backend)
        finally:
            self.backend._load_pinned_qualification_accounting_module = original_loader
            self.backend.require_gate = original_require_gate

    def test_live_read_only_projection_accepts_frozen_historical_evidence(self):
        proof = facade.validate_historical_stress(ROOT, module=self.backend)
        self.assertEqual(proof["status"], facade.EXPECTED_STRESS_MODE)
        self.assertIs(proof["platform_gate_eligible"], False)
        self.assertIs(proof["gate_written"], False)
        self.assertEqual(proof["accepted_count"], 14)
        self.assertEqual(proof["expected_failure_count"], 4)

    def test_standalone_historical_validator_requires_current_stress_gate_first(self):
        temp, root, gate = self.fixture_root()
        self.addCleanup(temp.cleanup)
        called = []
        def reject_gate(_root, name):
            called.append(name)
            raise RuntimeError("CURRENT_STRESS_GATE_REQUIRED")
        def must_not_load(*_args):
            self.fail("accounting ran before stress gate")
        with patch.object(self.backend, "require_gate", reject_gate):
            with patch.object(self.backend, "_load_pinned_qualification_accounting_module", must_not_load):
                with self.assertRaisesRegex(RuntimeError, "CURRENT_STRESS_GATE_REQUIRED"):
                    facade.validate_historical_stress(root, module=self.backend)
        self.assertEqual(called, ["stress"])

    def test_frontdoor_plan_retains_every_ordinary_step(self):
        backend = FakeBackend(ROOT)
        plan = facade.build_plan(ROOT, ["run", "--until", "qualification"], backend=backend)
        names = [(cmd[0], cmd[cmd.index("--block") + 1] if "--block" in cmd else None) for cmd in plan]
        self.assertEqual(names, [("readiness", None), ("platform", "readiness"),
            ("stress", None), ("platform", "stress"),
            ("calibration", None), ("platform", "calibration"), ("overhead", None),
            ("platform", "overhead"), ("faults", None), ("platform", "faults"),
            ("operator-mapping", None), ("qualification", None)])

    def test_historical_proof_rejection_stops_before_overhead(self):
        temp, root, gate = self.fixture_root()
        self.addCleanup(temp.cleanup)
        backend = FakeBackend(root, historical_hash=hashlib.sha256(self.gate_bytes).hexdigest())
        executed = []
        def reject():
            raise facade.Refusal("SYNTHETIC_PROOF_REJECTION")
        with self.assertRaisesRegex(facade.Refusal, "SYNTHETIC_PROOF_REJECTION"):
            facade.run_plan(root, ["run", "--until", "qualification"],
                executor=lambda command: executed.append(command) or 0,
                backend=backend, historical_validator=reject)
        self.assertEqual(executed, [["readiness"], ["platform", "--block", "readiness"], ["stress"]])
        self.assertFalse(any(cmd[0] == "overhead" for cmd in executed))

    def test_current_or_unknown_gate_uses_ordinary_platform_command(self):
        temp, root, gate = self.fixture_root(historical=False)
        self.addCleanup(temp.cleanup)
        backend = FakeBackend(root)
        executed = []
        facade.run_plan(root, ["run", "--until", "qualification"],
            executor=lambda command: executed.append(command) or 0, backend=backend,
            historical_validator=lambda: self.fail("historical validator must not run"))
        self.assertIn(["platform", "--block", "stress"], executed)
        self.assertIn("platform-stress", backend.checked)

        missing_temp, missing_root, missing_gate = self.fixture_root(historical=False)
        self.addCleanup(missing_temp.cleanup)
        missing_gate.unlink()
        missing_backend = FakeBackend(missing_root)
        missing_executed = []
        facade.run_plan(missing_root, ["run", "--until", "qualification"],
            executor=lambda command: missing_executed.append(command) or 0,
            backend=missing_backend,
            historical_validator=lambda: self.fail("missing gate must stay on ordinary route"))
        self.assertIn(["platform", "--block", "stress"], missing_executed)
        self.assertIn("platform-stress", missing_backend.checked)

    def test_other_platform_gate_remains_strict(self):
        temp, root, gate = self.fixture_root(historical=False)
        self.addCleanup(temp.cleanup)
        backend = FakeBackend(root, reject_gate="platform-calibration")
        executed = []
        with self.assertRaisesRegex(RuntimeError, "STRICT_GATE_REJECTED:platform-calibration"):
            facade.run_plan(root, ["run", "--until", "qualification"],
                executor=lambda command: executed.append(command) or 0, backend=backend)
        self.assertIn(["platform", "--block", "stress"], executed)
        self.assertNotIn(["overhead"], executed)

    def test_wrong_source_pin_rejected(self):
        temp, root, gate = self.fixture_root()
        self.addCleanup(temp.cleanup)
        (root / "python/campaign.py").write_bytes(b"# changed frozen source\n")
        with patch.object(self.backend, "require_gate", lambda _root, name: self.assertEqual(name, "stress")):
            with self.assertRaisesRegex(facade.Refusal, "FROZEN_CAMPAIGN_SOURCE_PIN_MISMATCH"):
                facade.validate_historical_stress(root, module=self.backend)

    def test_changed_ast_branch_rejected_even_when_test_pin_is_rebased(self):
        temp, root, gate = self.fixture_root()
        self.addCleanup(temp.cleanup)
        source = root / "python/campaign.py"
        changed = source.read_bytes().replace(b"gate_path_value = gate_path(root, 'platform-stress')",
                                             b"gate_path_value += gate_path(root, 'platform-stress')", 1)
        source.write_bytes(changed)
        with patch.object(facade, "FROZEN_CAMPAIGN_SHA256", hashlib.sha256(changed).hexdigest()):
            with patch.object(self.backend, "require_gate", lambda _root, name: self.assertEqual(name, "stress")):
                with self.assertRaisesRegex(facade.Refusal, "STRESS_PROOF_AST_SPAN_CHANGED"):
                    facade.validate_historical_stress(root, module=self.backend)

    def test_extra_failure_accounting_rejected(self):
        temp, root, gate = self.fixture_root()
        self.addCleanup(temp.cleanup)
        bad = accounting_fixture(expected_failure_attempts=list(range(5)))
        with self.assertRaisesRegex(facade.Refusal, "EXPECTED_STRESS_FAILURE_ACCOUNTING_NOT_EXACT"):
            self.actual_projection(root, bad)

    def test_changed_missing_ids_rejected(self):
        temp, root, gate = self.fixture_root()
        self.addCleanup(temp.cleanup)
        bad = accounting_fixture(platform_completeness_preserved={"current_missing_runtime_done_attempts": ["unknown"]})
        with self.assertRaisesRegex(facade.Refusal, "EXPECTED_STRESS_MISSING_RUNTIME_SET_CHANGED"):
            self.actual_projection(root, bad)

    def test_accounting_incomplete_rejected(self):
        temp, root, gate = self.fixture_root()
        self.addCleanup(temp.cleanup)
        bad = accounting_fixture(accounting_complete=False)
        with self.assertRaisesRegex(facade.Refusal, "EXPECTED_STRESS_FAILURE_ACCOUNTING_NOT_EXACT"):
            self.actual_projection(root, bad)

    def test_protected_modes_rejected_before_plan(self):
        with self.assertRaisesRegex(facade.Refusal, "PROTECTED_OR_UNSEAL_OPERATION_FORBIDDEN"):
            facade.build_plan(ROOT, ["run", "--until", "qualification", "--sealed-reserve"], backend=FakeBackend(ROOT))


if __name__ == "__main__":
    unittest.main(verbosity=2)
