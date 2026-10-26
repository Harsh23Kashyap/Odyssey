"""Recheck the staged package and emit a create-only engineering review."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import time

import deploy_auditor


def main():
    here = Path(__file__).resolve().parent
    root = here.parents[3]
    output = here / "root-review-deployment-v2.json"
    if output.exists():
        raise ValueError("REVIEW_ALREADY_EXISTS")
    started = time.time_ns()
    spec = deploy_auditor.load_package()
    if spec["package_sha256"] != "d4565f00e98f95e80cab5c7cbe627030cdeaed3bf60ebbc579bfa2a0958c0639":
        raise ValueError("REVIEWED_PACKAGE_CHANGED")
    tests = []
    suite_paths = [
        "session-stage/test_session_handler.py",
        "session-stage/test_e760_local_parity.py",
        "deploy-stage-v1/test_deploy_recipe.py",
        "pilot-runner-v1/test_pilot_runner.py",
        "controller-stage/test_archive_auditor_session.py",
        "controller-stage/test_controller_auditor_dispatch_gate.py",
        "controller-stage/test_controller_auditor_generation_bridge.py",
    ]
    for relative in suite_paths:
        path = here.parent / relative
        before = hashlib.sha256(path.read_bytes()).hexdigest()
        tick = time.monotonic_ns()
        result = subprocess.run([sys.executable, str(path)], cwd=root,
                                capture_output=True, timeout=180, check=False)
        elapsed = time.monotonic_ns() - tick
        if result.returncode or hashlib.sha256(path.read_bytes()).hexdigest() != before:
            raise RuntimeError(f"REVIEW_TEST_FAILED_OR_CHANGED:{relative}")
        tests.append({"path": str(path.relative_to(root)), "source_sha256": before,
                      "exit_code": result.returncode, "elapsed_ns": elapsed,
                      "stdout": result.stdout.decode(), "stderr": result.stderr.decode()})
    # Recheck all package/workflow self-pins after the tests.
    if deploy_auditor.load_package()["build_receipt_sha256"] != spec["build_receipt_sha256"]:
        raise ValueError("PACKAGE_CHANGED_DURING_REVIEW")
    review = {"schema_version": 1, "status": "APPROVED",
              "action": "CREATE_ARCHIVE_AUDITOR", "reviewer": "root",
              "started_utc_ns": started, "completed_utc_ns": time.time_ns(),
              "function_name": spec["function_name"], "s3_object_key": spec["object_key"],
              "workflow_scripts": spec["receipt"]["workflow_scripts"],
              "tests": tests, "query_invocations_authorized": 0,
              "auditor_invocations_authorized": 0,
              "main_campaign_admitted": False, "reserve_access_authorized": False,
              "scope": "Create one versioned posthoc analysis function and its immutable package only. A separately reviewed and durably charged pilot must precede use for accepting evidence.",
              "qualification_limit": "Exact full-manifest offline parity verifies 61 saved objects / 162080535 bytes / 918939 events against the accepted e760 audit. Current readiness reaches 2568397 events; upper byte/event capacities are bounds, not demonstrated service throughput.",
              "resource_upper_bound_per_future_session": {"memory_mb": 3072,
                  "lambda_timeout_seconds": 900, "session_seconds": 840,
                  "ephemeral_storage_mb": 10240}}
    for key in ("package_sha256", "source_manifest_sha256", "dependency_lock_sha256",
                "deployment_config_sha256", "build_receipt_sha256"):
        review[key] = spec[key]
    raw = json.dumps(review, sort_keys=True, indent=2).encode() + b"\n"
    with output.open("xb") as stream:
        stream.write(raw)
    print(json.dumps({"path": str(output.relative_to(root)),
                      "sha256": hashlib.sha256(raw).hexdigest(),
                      "status": review["status"], "lambda_invocations": 0}))


if __name__ == "__main__":
    main()
