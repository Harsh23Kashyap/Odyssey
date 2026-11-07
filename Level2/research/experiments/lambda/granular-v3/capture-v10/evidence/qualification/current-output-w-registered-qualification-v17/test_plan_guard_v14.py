from __future__ import annotations
import hashlib
import json
import sys
import tempfile
import types
import unittest
from pathlib import Path

import qualification_driver_v1 as driver

HERE = Path(__file__).resolve().parent
CAP = HERE.parents[2]
HANDOFF_PLAN_SHA = "8a8c0f61586faf5bba1f1e675daf279ca1bcfe584e5f293740ad702700483f06"
BUILD_RUNNER_SHA = "51ce1d404543016a225ad2f63ab167ec96982ae0e4c3ad3a53386e139ce3d7d3"


class StopAfterPlanGuard(Exception):
    pass


class FakeParser:
    def __init__(self, args):
        self.args = args

    def add_argument(self, *args, **kwargs):
        pass

    def parse_args(self):
        return self.args


def runner_namespace(source, plan_path):
    args = types.SimpleNamespace(
        plan=plan_path,
        source_root=Path("/unused/source"),
        compat_harness=Path("/unused/compat.py"),
        worker=Path("/unused/worker"),
        launcher=Path("/unused/launcher"),
        extension=Path("/unused/extension"),
        output=Path("/unused/output"),
        timeout_seconds=120,
    )
    namespace = {
        "__name__": "fixture_runner_v14_test",
    }
    exec(compile(source, "fixture_runner-v7.py", "exec"), namespace)
    namespace["argparse"] = types.SimpleNamespace(ArgumentParser=lambda: FakeParser(args))

    def sha(path):
        if Path(path) == plan_path:
            return hashlib.sha256(plan_path.read_bytes()).hexdigest()
        raise StopAfterPlanGuard()

    namespace["sha"] = sha
    return namespace


class PlanGuardV14Tests(unittest.TestCase):
    def patched_runner(self):
        contract = json.loads((HERE / "qualification-inputs-v1.json").read_bytes())
        base_ref = contract["fixture_runner_base_ref"]
        base_path = driver.pin(CAP, base_ref)
        self.assertEqual(base_ref["sha256"], "649c21222722d5c36294ed972dcbab445c259a38b09a714482a11c9bb62a3a7f")
        base = base_path.read_text()
        base_plan_sha = driver.BASE_RUNNER_PLAN_SHA
        self.assertEqual(driver.digest(base_path), base_ref["sha256"])
        self.assertIn("EXPECTED_PLAN_SHA256 = " + repr(base_plan_sha), base)

        # The pinned build derivation maps the original runner plan digest to the
        # exact 1769 MiB handoff digest observed in the failed hosted artifact.
        derivation = {
            "runner_sha256": BUILD_RUNNER_SHA,
            "plan_sha256": HANDOFF_PLAN_SHA,
            "original_runner_ref": base_ref,
            "mapping": {base_plan_sha: HANDOFF_PLAN_SHA},
        }
        simulated_handoff = base.replace(
            "EXPECTED_PLAN_SHA256 = " + repr(base_plan_sha),
            "EXPECTED_PLAN_SHA256 = " + repr(HANDOFF_PLAN_SHA),
            1,
        )
        self.assertEqual(simulated_handoff.count("EXPECTED_PLAN_SHA256 = " + repr(HANDOFF_PLAN_SHA)), 1)

        tls_source = (HERE / "tls_fixture_v1.py").read_text()
        tls_namespace = {"__name__": "v14_tls_helper"}
        exec(compile(tls_source, "tls_fixture_v1.py", "exec"), tls_namespace)
        tls_patched = tls_namespace["patch_fixture_runner"](simulated_handoff)
        barrier_patched = driver.patch_fixture_runner_next_barrier(tls_patched)

        plan_path = HERE / "fixture-plan-high-memory-v1.json"
        plan_sha = hashlib.sha256(plan_path.read_bytes()).hexdigest()
        self.assertEqual(plan_sha, "2f91a1effed6485312a30adf0b2c5bbd10edd6dce21255f6716944d3366bdbaa")
        patched = driver.patch_fixture_runner_plan_sha(CAP, contract, barrier_patched, derivation, plan_sha)
        self.assertIn("EXPECTED_PLAN_SHA256 = " + repr(plan_sha), patched)
        self.assertIn("if sha(args.plan)!=EXPECTED_PLAN_SHA256:", patched)
        self.assertIn("raise ValueError('PLAN_SHA256')", patched)
        return patched

    def test_runner_main_accepts_exact_staged_plan_digest(self):
        source = self.patched_runner()
        with tempfile.TemporaryDirectory() as temp:
            plan_path = Path(temp) / "fixture-plan.json"
            plan_path.write_bytes((HERE / "fixture-plan-high-memory-v1.json").read_bytes())
            namespace = runner_namespace(source, plan_path)
            with self.assertRaises(StopAfterPlanGuard):
                namespace["main"]()

    def test_runner_main_rejects_modified_plan_before_later_checks(self):
        source = self.patched_runner()
        with tempfile.TemporaryDirectory() as temp:
            plan_path = Path(temp) / "fixture-plan.json"
            plan_path.write_bytes(b'{"modified":true}\n')
            namespace = runner_namespace(source, plan_path)
            with self.assertRaisesRegex(ValueError, "PLAN_SHA256"):
                namespace["main"]()


if __name__ == "__main__":
    unittest.main()
