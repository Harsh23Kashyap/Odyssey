from __future__ import annotations

import hashlib
import importlib.util
import json
import io
import shutil
import sys
import tempfile
import unittest
import uuid
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

HERE = Path(__file__).resolve().parents[1]
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE / "python"))
spec = importlib.util.spec_from_file_location("runbook_facade_v3", HERE / "python/campaign.py")
facade = importlib.util.module_from_spec(spec)
spec.loader.exec_module(facade)
import orchestrator


class FakeBackend:
    __file__ = str(ROOT / "python/campaign.py")

    def __init__(self, reject_gate=None):
        self.reject_gate = reject_gate
        self.checked = []
        self.HISTORICAL_STRESS_GATE_SHA256 = facade.HISTORICAL_STRESS_GATE_SHA256

    def gate_path(self, root, name):
        return Path(root) / "evidence/gates" / (name + ".json")

    def require_gate(self, root, name):
        self.checked.append(name)
        if name == self.reject_gate:
            raise RuntimeError("STRICT_GATE_REJECTED:" + name)
        path = self.gate_path(root, name)
        if not path.is_file():
            raise RuntimeError("MISSING_GATE:" + name)


class V3Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.live_backend = facade.load_frozen_backend(ROOT)
        cls.sentinel = (ROOT / "evidence/gates/platform-stress.json").read_bytes()

    def fixture(self, historical=False, reject_gate=None):
        temporary = tempfile.TemporaryDirectory()
        root = Path(temporary.name)
        (root / "python").mkdir()
        shutil.copyfile(ROOT / "python/campaign.py", root / "python/campaign.py")
        (root / "config").mkdir()
        (root / "config/campaign.json").write_text('{"campaign_id":"synthetic"}\n')
        (root / "evidence/gates").mkdir(parents=True)
        names = ("readiness", "platform-readiness", "stress", "platform-stress",
                 "calibration", "platform-calibration", "overhead", "platform-overhead",
                 "faults", "platform-faults", "operator-mapping", "qualification",
                 "close", "reserve", "platform-reserve")
        for name in names:
            raw = self.sentinel if historical and name == "platform-stress" else json.dumps({"name": name}).encode() + b"\n"
            (root / "evidence/gates" / (name + ".json")).write_bytes(raw)
        return temporary, root, FakeBackend(reject_gate)

    def test_full_frontdoor_alias_plan_retains_all_stages(self):
        temporary, root, backend = self.fixture()
        self.addCleanup(temporary.cleanup)
        plan, _ = facade.build_plan(root, ["run", "--until", "qualification", "--root", str(root)], backend)
        pairs = [(cmd[0], cmd[cmd.index("--block") + 1] if "--block" in cmd else None) for cmd in plan]
        self.assertEqual(pairs, [("readiness", None), ("platform", "readiness"),
            ("stress", None), ("platform", "stress"), ("calibration", None),
            ("platform", "calibration"), ("overhead", None), ("platform", "overhead"),
            ("faults", None), ("platform", "faults"), ("operator-mapping", None),
            ("qualification", None)])

    def test_all_cumulative_alias_boundaries_delegate_to_frozen_frontdoor(self):
        temporary, root, backend = self.fixture()
        self.addCleanup(temporary.cleanup)
        expected_last = {
            "readiness": ("platform", "readiness"),
            "qualification": ("qualification", None),
            "discovery": ("platform", "discovery"),
            "confirmation": ("report", None),
            "reserve": ("platform", "reserve"),
        }
        for boundary, last in expected_last.items():
            raw = ["run", "--until", boundary, "--legacy-model-schema3", "--root", str(root)]
            if boundary == "reserve": raw.append("--sealed-reserve")
            with self.subTest(boundary=boundary):
                plan, _ = facade.build_plan(root, raw, backend)
                command = plan[-1]
                actual = (command[0], command[command.index("--block") + 1] if "--block" in command else None)
                self.assertEqual(actual, last)
                if boundary == "reserve": self.assertTrue(all("--sealed-reserve" in row for row in plan))

    def test_cli_plan_only_preserves_command_root_position(self):
        output = io.StringIO()
        with redirect_stdout(output):
            code = facade.main(["--root", str(ROOT), "run", "--until", "qualification"])
        self.assertEqual(code, 0)
        result = json.loads(output.getvalue())
        self.assertEqual(result["status"], "PLAN_ONLY_NO_CHILD_COMMANDS")
        self.assertEqual(result["commands"][0][0], "readiness")
        self.assertIn("--root", result["commands"][0])

    def test_exact_historical_exception_runs_only_in_cumulative_alias_and_receipts_resume(self):
        temporary, root, backend = self.fixture(historical=True)
        self.addCleanup(temporary.cleanup)
        raw = ["run", "--until", "qualification", "--root", str(root)]
        executed = []
        proof = {"status": "ACCOUNTED_WITH_PLATFORM_INCOMPLETE_NOT_ADMITTED", "platform_gate_eligible": False}
        result = facade.run_plan(root, raw, backend=backend,
            executor=lambda command: executed.append(command) or {"returncode": 0},
            historical_validator=lambda: proof)
        self.assertEqual(result["status"], "SUCCEEDED")
        self.assertTrue(any(o["status"] == "EXACT_HISTORICAL_STRESS_ACCOUNTING" for o in result["observations"]))
        self.assertFalse(any(cmd[0] == "platform" and cmd[2] == "stress" for cmd in executed))
        self.assertTrue(any(cmd[0] == "overhead" for cmd in executed))
        run_dir = root / result["receipt_directory"]
        self.assertTrue((run_dir / "started.json").is_file())
        self.assertTrue((run_dir / "terminal.json").is_file())
        self.assertTrue((run_dir / "events.jsonl").is_file())
        self.assertTrue((run_dir / "steps/000.started.json").is_file())
        self.assertTrue((run_dir / "steps/000.terminal.json").is_file())
        resumed_calls = []
        resumed = facade.run_plan(root, raw, backend=backend, resume_run_id=result["run_id"],
            executor=lambda command: resumed_calls.append(command) or {"returncode": 0},
            historical_validator=lambda: proof)
        self.assertEqual(resumed["status"], "SUCCEEDED")
        self.assertEqual(resumed_calls, [])

    def test_direct_platform_stress_never_uses_historical_exception(self):
        temporary, root, backend = self.fixture(historical=True)
        self.addCleanup(temporary.cleanup)
        commands = []
        result = facade.run_plan(root, ["platform", "--block", "stress", "--root", str(root)],
            backend=backend, executor=lambda command: commands.append(command) or {"returncode": 0})
        self.assertEqual(result["status"], "SUCCEEDED")
        self.assertEqual(len(commands), 1)
        self.assertEqual(commands[0][0], "platform")
        self.assertIn("platform-stress", backend.checked)

    def test_invalid_historical_proof_stops_before_calibration_or_overhead(self):
        temporary, root, backend = self.fixture(historical=True)
        self.addCleanup(temporary.cleanup)
        executed = []
        with self.assertRaisesRegex(orchestrator.OrchestrationRefusal, "HISTORICAL_STRESS_PROOF_FAILED_STOP"):
            facade.run_plan(root, ["run", "--until", "qualification", "--root", str(root)],
                backend=backend, executor=lambda command: executed.append(command) or {"returncode": 0},
                historical_validator=lambda: (_ for _ in ()).throw(ValueError("bad accounting")))
        self.assertTrue(any(cmd[0] == "stress" for cmd in executed))
        self.assertFalse(any(cmd[0] in ("calibration", "overhead") for cmd in executed))

    def test_current_and_missing_stress_gate_follow_normal_child_and_gate_check(self):
        for historical in (False, None):
            temporary, root, backend = self.fixture(historical=False)
            self.addCleanup(temporary.cleanup)
            gate = root / "evidence/gates/platform-stress.json"
            if historical is None: gate.unlink()
            executed = []
            # Direct platform invocation deliberately does not take the alias exception.
            with self.subTest(gate="missing" if historical is None else "current"):
                if historical is None:
                    with self.assertRaisesRegex(orchestrator.OrchestrationRefusal, "CHILD_EXIT_NONZERO"):
                        facade.run_plan(root, ["platform", "--block", "stress", "--root", str(root)],
                            backend=backend, executor=lambda command: executed.append(command) or {"returncode": 1})
                else:
                    facade.run_plan(root, ["platform", "--block", "stress", "--root", str(root)],
                        backend=backend, executor=lambda command: executed.append(command) or {"returncode": 0})
                    self.assertIn("platform-stress", backend.checked)
                self.assertEqual(len(executed), 1)

    def test_failed_non_special_gate_stops_chain(self):
        temporary, root, backend = self.fixture(reject_gate="platform-calibration")
        self.addCleanup(temporary.cleanup)
        executed = []
        with self.assertRaisesRegex(orchestrator.OrchestrationRefusal, "GATE_CHECK_FAILED"):
            facade.run_plan(root, ["run", "--until", "qualification", "--root", str(root)],
                backend=backend, executor=lambda command: executed.append(command) or {"returncode": 0})
        self.assertIn(["calibration", "--root", str(root)], executed)
        self.assertNotIn(["overhead", "--root", str(root)], executed)

    def test_unknown_started_child_is_never_retried(self):
        temporary, root, backend = self.fixture()
        self.addCleanup(temporary.cleanup)
        raw = ["status", "--root", str(root)]
        with self.assertRaisesRegex(RuntimeError, "simulated interruption"):
            facade.run_plan(root, raw, backend=backend,
                executor=lambda _cmd: (_ for _ in ()).throw(RuntimeError("simulated interruption")))
        run_dirs = list((root / "evidence/orchestrations/v3").iterdir())
        self.assertEqual(len(run_dirs), 1)
        run_id = run_dirs[0].name
        self.assertTrue((run_dirs[0] / "steps/000.started.json").is_file())
        self.assertFalse((run_dirs[0] / "steps/000.terminal.json").exists())
        with self.assertRaisesRegex(orchestrator.OrchestrationRefusal, "UNRESOLVED_PRIOR_RUN_REQUIRES_EXPLICIT_RESUME"):
            facade.run_plan(root, raw, backend=backend,
                executor=lambda cmd: self.fail("new run must not retry unknown child"))
        retried = []
        with self.assertRaisesRegex(orchestrator.OrchestrationRefusal, "UNKNOWN_CHILD_OUTCOME_NO_AUTORETRY"):
            facade.run_plan(root, raw, backend=backend, resume_run_id=run_id,
                executor=lambda cmd: retried.append(cmd) or {"returncode": 0})
        self.assertEqual(retried, [])

    def test_successful_read_only_action_can_resume_without_reexecution(self):
        temporary, root, backend = self.fixture()
        self.addCleanup(temporary.cleanup)
        raw = ["status", "--root", str(root)]
        calls = []
        first = facade.run_plan(root, raw, backend=backend,
            executor=lambda cmd: calls.append(cmd) or {"returncode": 0})
        calls.clear()
        second = facade.run_plan(root, raw, backend=backend, resume_run_id=first["run_id"],
            executor=lambda cmd: calls.append(cmd) or {"returncode": 0})
        self.assertEqual(second["status"], "SUCCEEDED")
        self.assertEqual(calls, [])

    def test_resume_refuses_changed_gate(self):
        temporary, root, backend = self.fixture()
        self.addCleanup(temporary.cleanup)
        raw = ["close", "--root", str(root)]
        first = facade.run_plan(root, raw, backend=backend, executor=lambda _cmd: {"returncode": 0})
        (root / "evidence/gates/close.json").write_text('{"name":"changed"}\n')
        with self.assertRaisesRegex(orchestrator.OrchestrationRefusal, "PRIOR_STEP_GATE_BINDING_CHANGED"):
            facade.run_plan(root, raw, backend=backend, resume_run_id=first["run_id"],
                            executor=lambda _cmd: self.fail("must not execute"))

    def test_reserve_alias_requires_sealed_scope_and_propagates_it(self):
        temporary, root, backend = self.fixture()
        self.addCleanup(temporary.cleanup)
        raw = ["run", "--until", "reserve", "--legacy-model-schema3", "--sealed-reserve", "--root", str(root)]
        plan, _ = facade.build_plan(root, raw, backend)
        reserve_steps = [c for c in plan if c[0] == "reserve" or c[0] == "platform" and "--block" in c and c[c.index("--block") + 1] == "reserve"]
        self.assertEqual(len(reserve_steps), 2)
        self.assertTrue(all("--sealed-reserve" in c for c in plan))
        with self.assertRaises(orchestrator.OrchestrationRefusal):
            facade.build_plan(root, ["run", "--until", "reserve", "--legacy-model-schema3", "--root", str(root)], backend)

    def test_unseal_and_reserve_export_are_rejected_but_safe_commands_delegate(self):
        temporary, root, backend = self.fixture()
        self.addCleanup(temporary.cleanup)
        for bad in (["export", "--block", "reserve", "--root", str(root)],
                    ["export", "--block", "reserve", "--unseal-receipt", "x"],
                    ["verify-archive", "--archive-scope", "full-local", "--unseal-receipt", "x"]):
            with self.subTest(command=bad), self.assertRaises(orchestrator.OrchestrationRefusal):
                facade.build_plan(root, bad, backend)
        for allowed in (["export", "--block", "readiness", "--root", str(root)],
                        ["close", "--root", str(root)],
                        ["verify-archive", "--archive-scope", "full-local", "--root", str(root)],
                        ["reconcile", "--block", "stress", "--attempt-id", "synthetic", "--proof", "evidence/qualification/proof.json", "--root", str(root)],
                        ["replay", "--offline", "--legacy-model-schema3", "--root", str(root)]):
            with self.subTest(command=allowed):
                plan, _ = facade.build_plan(root, allowed, backend)
                self.assertTrue(plan)

    def test_schema4_offline_replay_delegates_manifest_roles_to_frozen_frontdoor(self):
        temporary, root, backend = self.fixture()
        self.addCleanup(temporary.cleanup)
        raw = ["replay", "--offline", "--model-runbook", "evidence/qualification/runbook.json",
               "--model-runbook-sha256", "a" * 64, "--root", str(root)]
        transformed = [["model-replay4", "--manifest", "evidence/qualification/replay.json",
                        "--model-runbook", "evidence/qualification/runbook.json",
                        "--model-runbook-sha256", "a" * 64, "--root", str(root)]]
        import model_production_adapter.cli as adapter_cli
        with patch.object(adapter_cli, "frontdoor_plan", lambda args, _root, _resolver: transformed):
            plan, _ = facade.build_plan(root, raw, backend)
        self.assertEqual(plan, transformed)
        self.assertEqual(plan[0][0], "model-replay4")

    def test_direct_reserve_and_reserve_platform_require_explicit_sealed_flag(self):
        temporary, root, backend = self.fixture()
        self.addCleanup(temporary.cleanup)
        for raw in (["reserve", "--root", str(root)], ["platform", "--block", "reserve", "--root", str(root)]):
            with self.subTest(command=raw), self.assertRaises(orchestrator.OrchestrationRefusal):
                facade.build_plan(root, raw, backend)

    def test_action_receipt_is_bound_for_non_gated_command(self):
        temporary, root, backend = self.fixture()
        self.addCleanup(temporary.cleanup)
        action_id = uuid.uuid4().hex
        receipt = root / "evidence/actions" / action_id / "terminal.json"
        receipt.parent.mkdir(parents=True)
        receipt.write_text(json.dumps({"action_id": action_id, "status": "SUCCEEDED"}) + "\n")
        raw = ["export", "--block", "readiness", "--root", str(root)]
        result = facade.run_plan(root, raw, backend=backend,
            executor=lambda _cmd: {"returncode": 0, "action_id": action_id})
        terminal = root / result["receipt_directory"] / "steps/000.terminal.json"
        data = json.loads(terminal.read_text())
        self.assertEqual(data["child_action_receipt"]["action_id"], action_id)

    def test_live_historical_projection_stays_accounting_only_and_gate_ineligible(self):
        proof = facade.validate_historical_stress(ROOT, self.live_backend)
        self.assertEqual(proof["accepted_count"], 14)
        self.assertEqual(proof["expected_failure_count"], 4)
        self.assertIs(proof["platform_gate_eligible"], False)
        self.assertIs(proof["gate_written"], False)


if __name__ == "__main__":
    unittest.main(verbosity=2)
