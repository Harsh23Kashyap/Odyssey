#!/usr/bin/env python3
"""Run proposed controller policy tests against copied modules in a temp tree."""
from pathlib import Path
import json
import os
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[3]
HERE = Path(__file__).resolve().parent


def main():
    sys.path.insert(0, str(ROOT / "python"))
    from actions import run_action
    inputs = [Path(__file__).resolve(), HERE / "controller-throughput-amendment-v1.patch",
              HERE / "proposed/python/budget_policy.py", HERE / "proposed/python/archive.py",
              HERE / "proposed/tests/test_cell_cap_amendment.py",
              ROOT / "python/budget_policy.py", ROOT / "python/archive.py",
              ROOT / "python/readiness_cell_approval.json",
              ROOT / "evidence/receipts/approvals/readiness-cell-cap-amendment-2026-10-26.json",
              ROOT / "config/campaign.json", ROOT / "config/dataset-manifest.json"]

    def run(action_dir):
        with tempfile.TemporaryDirectory(prefix="r10-cell-cap-policy-tests-") as tmp:
            sandbox = Path(tmp)
            shutil.copytree(ROOT / "python", sandbox / "python",
                            ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
            shutil.copytree(ROOT / "config", sandbox / "config",
                            ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
            (sandbox / "tests").mkdir()
            shutil.copyfile(ROOT / "python/budget_policy.py", sandbox / "python/budget_policy.py")
            shutil.copyfile(ROOT / "python/archive.py", sandbox / "python/archive.py")
            shutil.copyfile(ROOT / "tests/test_cell_cap_amendment.py",
                            sandbox / "tests/test_cell_cap_amendment.py")
            patch_result = subprocess.run(["patch", "-p1", "-i",
                                           str(HERE / "controller-throughput-amendment-v1.patch")],
                                          cwd=sandbox, text=True, stdout=subprocess.PIPE,
                                          stderr=subprocess.STDOUT)
            if patch_result.returncode:
                raise RuntimeError("PROPOSED_PATCH_DOES_NOT_APPLY:" + patch_result.stdout)
            for relative in ("python/budget_policy.py", "python/archive.py", "tests/test_cell_cap_amendment.py"):
                if (sandbox / relative).read_bytes() != (HERE / "proposed" / relative).read_bytes():
                    raise RuntimeError("PATCH_OUTPUT_DIFFERS_FROM_REVIEWED_PROPOSED_TREE:" + relative)
            approvals = sandbox / "evidence/receipts/approvals"
            approvals.mkdir(parents=True)
            shutil.copyfile(ROOT / "evidence/receipts/approvals/readiness-cell-cap-amendment-2026-10-26.json",
                            approvals / "readiness-cell-cap-amendment-2026-10-26.json")
            env = dict(os.environ)
            env["PYTHONPATH"] = str(sandbox / "python")
            command = [sys.executable, "-m", "unittest", "discover", "-s", "tests",
                       "-p", "test_cell_cap_amendment.py", "-v"]
            result = subprocess.run(command, cwd=sandbox, env=env, text=True,
                                    stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
            log = action_dir / "proposed-tests.log"
            log.write_text(result.stdout)
            summary = {"command": command, "exit_code": result.returncode,
                       "patch_applies_cleanly_to_current_frozen_bytes": True,
                       "patch_output_matches_proposed_tree": True,
                       "tests_run_in_temporary_copy": True,
                       "frozen_python_changed": False,
                       "stdout_tail": result.stdout[-8000:],
                       "artifact_paths": [log]}
            if result.returncode:
                raise RuntimeError("PROPOSED_POLICY_TESTS_FAILED; see action log")
            return summary

    result = run_action(ROOT, "test-proposed-readiness-cell-cap-policy-v1", sys.argv, run,
                        inputs=inputs,
                        why="Exercise proposed policy, bounded consent, lifetime charge retention, tamper rejection and source-freeze inclusion in a temporary copy only; leave frozen source files untouched.")
    print(json.dumps({"action_id": result["action_id"], "status": result["status"],
                      "result": result.get("result")}, default=str))


if __name__ == "__main__":
    main()
