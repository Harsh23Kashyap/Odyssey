#!/usr/bin/env python3
"""Settle the already-dispatched e760 response with staged controller code.

Default mode is offline preflight only. --apply runs the staged post-response
settlement path (S3 reads and existing ledger/evidence writes); it has no Lambda
invoke or dispatch path. The staged code is isolated by sys.path precedence and
the deployed generation and current frozen source files are hash-pinned below.
"""
from __future__ import annotations

import argparse
import hashlib
import importlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
ATTEMPT = "e760a375-3e48-40f7-9dc1-39721a7613e4"
BLOCK = "readiness"
CELL = "Q6-sf5-m10240-n2"
STAGE = ROOT / "evidence/qualification/controller-throughput-revision-v1/archive/stage/python"
STAGED_CONTROLLER = STAGE / "controller.py"
STAGED_OPERATIONS = STAGE / "operations.py"
PROOF = ROOT / "evidence/qualification/controller-throughput-revision-v1/recovery/e760-final-invoke-response-proof.json"
PROOF_SHA256 = "80dcdbb5ec61b00b9637d060fb7b6379d91065f03cf93ab705bb109a1fd16abf"
ATTEMPT_DIR = ROOT / "evidence/attempts/readiness" / CELL / ATTEMPT
PINS = {
    "evidence/raw/readiness.jsonl": None,
    "config/campaign.json": "68d26e8c6a005fe9054bf40c4bb4b0dccb923c082979c867f2401735563e43da",
    "evidence/source/freeze.json": "f3ed100778e539375e2363cea72c846b230b4018f3effacc1e2ac0edb7f02705",
    "evidence/build/manifest.json": None,
    "evidence/qualification/controller-throughput-revision-v1/archive/stage/python/controller.py": "6b348c015052676c4919921ca21329f3659915c22aef6877816e4d275b90d875",
    "evidence/qualification/controller-throughput-revision-v1/archive/stage/python/operations.py": "c163a9c82294f011e5458ac0eb34e1f876a32d3988a0358a3f18afffdded713d",
}
EXPECTED = {
    "request.json": "255843f5cf7784325a11e426f27488854c5e2ec5bd93e4b30a6c060918daf55a",
    "invoke-response.bin": "522376f1ccd639e134c98dde10c260633c9efe46790e9ebca0f0c4383692e011",
    "invoke-metadata.json": "b396ecfc26f6faf9060dbf3bbba355667607ff139fd3b2fe34ba18478a148528",
    "controller-error.json": "b786d6dc344694b8187a505504ba9a2589e605f9da1149813ba1531d30f6c1c3",
    "application-timing-join.json": "d9cabbb8711d11751ae9b1c22748eefc8f4d756b16482627832dea75a815823a",
}


def sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def verify_inputs() -> dict:
    if sha(PROOF) != PROOF_SHA256:
        raise RuntimeError("RECOVERY_PROOF_HASH_MISMATCH")
    proof = json.loads(PROOF.read_text())
    if proof.get("attempt_id") != ATTEMPT or proof.get("kind") != "FINAL_INVOKE_RESPONSE":
        raise RuntimeError("RECOVERY_PROOF_SCOPE_MISMATCH")
    if proof.get("response_sha256") != EXPECTED["invoke-response.bin"] or proof.get("metadata_sha256") != EXPECTED["invoke-metadata.json"]:
        raise RuntimeError("RECOVERY_PROOF_RESPONSE_HASH_MISMATCH")
    for name, expected in EXPECTED.items():
        path = ATTEMPT_DIR / name
        if not path.is_file() or sha(path) != expected:
            raise RuntimeError("ATTEMPT_INPUT_HASH_MISMATCH:" + name)
    for rel, expected in PINS.items():
        path = ROOT / rel
        if not path.is_file():
            raise RuntimeError("PINNED_INPUT_MISSING:" + rel)
        actual = sha(path)
        if expected is not None and actual != expected:
            raise RuntimeError("PINNED_INPUT_HASH_MISMATCH:" + rel)
    response = json.loads((ATTEMPT_DIR / "invoke-response.bin").read_bytes())
    metadata = json.loads((ATTEMPT_DIR / "invoke-metadata.json").read_text())
    if (response.get("attempt_id"), response.get("block"), response.get("cell_id"), response.get("campaign_id")) != (
        ATTEMPT, BLOCK, CELL, "lambda-granular-v3-capture-r10"
    ):
        raise RuntimeError("FINAL_RESPONSE_IDENTITY_MISMATCH")
    if response.get("final_workspace_cleanup") is not False:
        raise RuntimeError("FINAL_CLEANUP_EVIDENCE_CHANGED")
    if metadata.get("ExecutedVersion") != "1" or metadata.get("StatusCode") != 200:
        raise RuntimeError("INVOKE_METADATA_IDENTITY_MISMATCH")
    ledger = [json.loads(line) for line in (ROOT / "evidence/raw/readiness.jsonl").read_text().splitlines() if line.strip()]
    rows = [row for row in ledger if row.get("attempt_id") == ATTEMPT]
    if len(rows) != 1 or rows[0].get("record_type") != "DISPATCH":
        raise RuntimeError("ATTEMPT_NOT_UNRESOLVED_SINGLE_DISPATCH")
    if rows[0].get("request_sha256") != EXPECTED["request.json"]:
        raise RuntimeError("DISPATCH_REQUEST_HASH_MISMATCH")
    deployment = rows[0].get("deployment_identity", {})
    if deployment != {
        "function_name": "harsh-lambda-granular-v3-r10-gf3ed100778e5-eaa172c7-m10240",
        "version": "1",
        "package_sha256": "8c5f42192fa57cb3315b9f027ca2a239bd6ae3eaf01c09c0f9ad3b2a2f6a20ea",
    }:
        raise RuntimeError("ORIGINAL_F3_DEPLOYMENT_IDENTITY_MISMATCH")
    freeze_path = ROOT / "evidence/source/freeze.json"
    freeze = json.loads(freeze_path.read_text())
    freeze_sha = sha(freeze_path)
    if freeze_sha != "f3ed100778e539375e2363cea72c846b230b4018f3effacc1e2ac0edb7f02705":
        raise RuntimeError("CURRENT_SOURCE_FREEZE_IDENTITY_MISMATCH")
    manifest = json.loads((ROOT / "evidence/build/manifest.json").read_text())
    if manifest.get("source_freeze_sha256") != freeze_sha:
        raise RuntimeError("CURRENT_BUILD_SOURCE_FREEZE_MISMATCH")
    return {"dispatch": rows[0], "response": response, "metadata": metadata,
            "pins": {rel: sha(ROOT / rel) for rel in PINS}}


def load_staged_modules(retry_counter):
    # These staged modules shadow only controller/operations. Other project
    # modules resolve from the frozen active python directory and are not edited.
    sys.path.insert(0, str(STAGE))
    sys.path.insert(1, str(ROOT / "python"))
    controller = importlib.import_module("controller")
    operations = importlib.import_module("operations")
    if Path(controller.__file__).resolve() != STAGED_CONTROLLER.resolve():
        raise RuntimeError("STAGED_CONTROLLER_NOT_ACTIVE")
    if Path(operations.__file__).resolve() != STAGED_OPERATIONS.resolve():
        raise RuntimeError("STAGED_OPERATIONS_NOT_ACTIVE")

    # Keep the same AWS profile, region, account check and path-style S3
    # endpoint. Use a longer bounded S3 stream timeout and perform up to three
    # fresh full verifications only for transport read/connection failures.
    # Return no Lambda client so this reconciliation process has no invoke path.
    def recovery_session_clients(config):
        import boto3
        from botocore.config import Config
        aws = config["aws"]
        session = boto3.Session(profile_name=aws["profile"], region_name=aws["region"])
        identity = session.client("sts").get_caller_identity()
        if identity.get("Account") != aws["account"]:
            raise ValueError("AWS_ACCOUNT_MISMATCH")
        s3 = session.client("s3", config=Config(connect_timeout=10, read_timeout=180,
            retries={"total_max_attempts": 1}, s3={"addressing_style": "path"}))
        return session, None, s3, identity

    controller.session_clients = recovery_session_clients
    remote_archive = importlib.import_module("remote_archive")
    original_verify = remote_archive.verify_remote_reference
    retryable = {"ReadTimeoutError", "ConnectionClosedError"}

    def fresh_full_get_retry(s3, reference, destination=None):
        retries = 0
        while True:
            try:
                return original_verify(s3, reference, destination)
            except Exception as error:
                if type(error).__name__ not in retryable or retries >= 3:
                    raise
                retries += 1
                retry_counter["fresh_full_get_retries"] += 1

    remote_archive.verify_remote_reference = fresh_full_get_retry
    return controller


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--apply", action="store_true", help="run post-response S3 reconciliation; never invokes Lambda")
    args = parser.parse_args()
    verified = verify_inputs()
    if not args.apply:
        print(json.dumps({"status": "READY_OFFLINE_PREFLIGHT_ONLY", "attempt_id": ATTEMPT,
                          "no_aws": True, "no_reinvoke": True, "pinned_inputs": verified["pins"]}, indent=2))
        return 0

    retry_counter = {"fresh_full_get_retries": 0}
    controller = load_staged_modules(retry_counter)
    from actions import campaign_lock, run_action
    from campaign import configuration
    from operations import digest

    source_paths = [ROOT / rel for rel in PINS]
    source_paths += [STAGED_CONTROLLER, STAGED_OPERATIONS, PROOF]
    source_paths += [ATTEMPT_DIR / name for name in EXPECTED]
    operation_inputs = tuple(p for p in source_paths if p.is_file())

    def reconcile(_action_dir):
        # Revalidate while holding the shared campaign lock immediately before
        # settlement. resolve_attempt appends only the terminal OUTCOME; it
        # cannot call Lambda or create a new DISPATCH.
        current = verify_inputs()
        if current["dispatch"] != verified["dispatch"]:
            raise RuntimeError("DISPATCH_CHANGED_SINCE_PREFLIGHT")
        config = configuration(ROOT)
        result = controller.resolve_attempt(ROOT, BLOCK, ATTEMPT, PROOF, config=config)
        return {"result": result, "staged_controller_sha256": digest(STAGED_CONTROLLER),
                "staged_operations_sha256": digest(STAGED_OPERATIONS),
                "s3_recovery_override": {"connect_timeout_seconds": 10,
                    "read_timeout_seconds": 180, "sdk_total_max_attempts": 1,
                    "fresh_full_get_retries_on": ["ReadTimeoutError", "ConnectionClosedError"],
                    "fresh_full_get_retry_limit": 3,
                    "fresh_full_get_retries_used": retry_counter["fresh_full_get_retries"]},
                "deployed_generation": verified["dispatch"].get("deployment_identity"),
                "response_final_workspace_cleanup": verified["response"].get("final_workspace_cleanup"),
                "no_reinvoke": True}

    with campaign_lock(ROOT):
        receipt = run_action(ROOT, "reconcile-e760-final-response-no-reinvoke", sys.argv,
            reconcile, inputs=operation_inputs,
            why="Settle the already-dispatched f3 attempt from its pinned HTTP 200 final invoke response; no new invocation or dispatch.")
    print(json.dumps(receipt, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
