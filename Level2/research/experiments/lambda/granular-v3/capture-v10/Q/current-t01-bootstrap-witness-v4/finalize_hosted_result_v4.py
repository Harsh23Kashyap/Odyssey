#!/usr/bin/env python3
"""Close a T01 result bundle over its nonsecret fetch receipts and CI identity."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path


RECEIPTS = ("input-fetch.json", "image-fetch.json", "overlay-fetch.json")
MAX_RECEIPT_BYTES = 64 * 1024
MAX_RESULT_JSON_BYTES = 1024 * 1024


def digest(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def exact_json(path: Path, maximum: int) -> tuple[bytes, dict]:
    if path.is_symlink() or not path.is_file():
        raise ValueError("REGULAR_JSON_REQUIRED:" + path.name)
    raw = path.read_bytes()
    if not raw or len(raw) > maximum:
        raise ValueError("JSON_SIZE:" + path.name)
    value = json.loads(raw)
    if not isinstance(value, dict):
        raise ValueError("JSON_OBJECT_REQUIRED:" + path.name)
    return raw, value


def close_bundle(result_dir: Path, input_dir: Path, review_path: Path,
                 review_sha256: str, env: dict[str, str]) -> dict:
    if result_dir.is_symlink() or not result_dir.is_dir():
        raise ValueError("RESULT_DIR_REQUIRED")
    if input_dir.is_symlink() or not input_dir.is_dir():
        raise ValueError("INPUT_DIR_REQUIRED")
    review_raw, review = exact_json(review_path, MAX_RESULT_JSON_BYTES)
    if digest(review_raw) != review_sha256:
        raise ValueError("ROOT_REVIEW_SHA256")
    if review.get("schema") != "current-t01-bootstrap-local-root-review-v1":
        raise ValueError("ROOT_REVIEW_SCHEMA")
    if review.get("status") != "ROOT_APPROVED_CURRENT_W_T01_LOCAL_BOOTSTRAP_WITNESS":
        raise ValueError("ROOT_REVIEW_STATUS")
    if (review.get("local_execution_authorized") is not True or
            review.get("ci_execution_authorized") is not True or
            review.get("lambda_invoked") is not False or
            review.get("campaign_admission") is not False):
        raise ValueError("ROOT_REVIEW_SCOPE")

    copied = []
    for name in RECEIPTS:
        source = input_dir / name
        raw, receipt = exact_json(source, MAX_RECEIPT_BYTES)
        if (receipt.get("status") != "FULL_OBJECT_SHA256_VERIFIED" or
                receipt.get("aws_credentials_used") is not False or
                receipt.get("request_url_recorded") is not False):
            raise ValueError("FETCH_RECEIPT_SCOPE:" + name)
        # Signed URLs and credential-like fields must never enter the result artifact.
        forbidden = {"url", "request_url", "presigned_url", "authorization", "credential", "secret"}
        if forbidden.intersection(k.lower() for k in receipt):
            raise ValueError("FETCH_RECEIPT_SENSITIVE_FIELD:" + name)
        target = result_dir / name
        if target.exists() or target.is_symlink():
            raise ValueError("RESULT_RECEIPT_ALREADY_EXISTS:" + name)
        copied.append({"name": name, "bytes": len(raw), "sha256": digest(raw),
                       "object": receipt.get("object"), "key": receipt.get("key"),
                       "object_bytes": receipt.get("bytes"),
                       "object_sha256": receipt.get("sha256"), "raw": raw})

    witness_raw, witness = exact_json(result_dir / "witness-v1.json", MAX_RESULT_JSON_BYTES)
    terminal_raw, terminal = exact_json(result_dir / "terminal.json", MAX_RESULT_JSON_BYTES)
    if (witness.get("scope") != "LOCAL_T01_SF1_FUNCTIONAL_ONLY" or
            witness.get("status") != "LOCAL_T01_SF1_BOOTSTRAP_FUNCTIONAL_PASSED_NOT_LAMBDA" or
            terminal.get("status") != "LOCAL_T01_SF1_FUNCTIONAL_PASSED_NOT_LAMBDA" or
            witness.get("runtime", {}).get("lambda_invoked") is not False or
            witness.get("claims", {}).get("campaign_admission") is not False):
        raise ValueError("WITNESS_SCOPE")
    witness_receipts = witness.get("s3", {}).get("host_presigned_get_receipts")
    if not isinstance(witness_receipts, list) or len(witness_receipts) != len(RECEIPTS):
        raise ValueError("WITNESS_FETCH_RECEIPT_BINDING")
    witness_by_name = {row.get("receipt_path"): row for row in witness_receipts
                       if isinstance(row, dict)}
    expected_object = {"input-fetch.json": "input", "image-fetch.json": "image",
                       "overlay-fetch.json": "python_overlay"}
    for row in copied:
        witness_row = witness_by_name.get(row["name"])
        if (row["object"] != expected_object[row["name"]] or
                not isinstance(witness_row, dict) or
                witness_row.get("receipt_bytes") != row["bytes"] or
                witness_row.get("receipt_sha256") != row["sha256"] or
                witness_row.get("object_sha256") != row["object_sha256"]):
            raise ValueError("WITNESS_FETCH_RECEIPT_MISMATCH:" + row["name"])
    hosted_env = {"repository": "T01_GITHUB_REPOSITORY", "ref": "T01_GITHUB_REF",
                  "sha": "T01_GITHUB_SHA", "run_id": "T01_GITHUB_RUN_ID",
                  "run_attempt": "T01_GITHUB_RUN_ATTEMPT", "workflow": "T01_GITHUB_WORKFLOW",
                  "event_name": "T01_GITHUB_EVENT_NAME"}
    required_env = tuple(hosted_env.values())
    if any(not env.get(k) for k in required_env):
        raise ValueError("HOSTED_RUN_IDENTITY_MISSING")
    if env["T01_GITHUB_EVENT_NAME"] != "workflow_dispatch":
        raise ValueError("HOSTED_EVENT_NOT_MANUAL")

    provenance = {
        "schema": "current-t01-hosted-result-provenance-v1",
        "status": "HOSTED_T01_RESULT_CLOSED_NOT_CAMPAIGN_ADMISSION",
        "scope": "LOCAL_T01_SF1_FUNCTIONAL_ONLY",
        "hosted_run": {field: env[key] for field, key in hosted_env.items()},
        "root_review": {"path": str(review_path), "bytes": len(review_raw),
                        "sha256": review_sha256},
        "result": {"witness": {"path": "witness-v1.json", "bytes": len(witness_raw),
                                "sha256": digest(witness_raw)},
                   "terminal": {"path": "terminal.json", "bytes": len(terminal_raw),
                                "sha256": digest(terminal_raw)}},
        "fetch_receipts": copied,
        "claims": {"lambda_invoked": False, "campaign_admission": False,
                   "performance_qualification": False, "memory_qualification": False},
    }
    provenance_path = result_dir / "hosted-run-provenance.json"
    if provenance_path.exists() or provenance_path.is_symlink():
        raise ValueError("PROVENANCE_ALREADY_EXISTS")
    written = []
    try:
        for row in copied:
            target = result_dir / row["name"]
            target.write_bytes(row.pop("raw"))
            written.append(target)
    except BaseException:
        for path in written:
            path.unlink(missing_ok=True)
        raise
    provenance_raw = (json.dumps(provenance, sort_keys=True, indent=2) + "\n").encode()
    provenance_path.write_bytes(provenance_raw)
    return {"status": provenance["status"], "provenance_sha256": digest(provenance_raw),
            "receipt_count": len(copied), "root_review_sha256": review_sha256}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--result-dir", type=Path, required=True)
    parser.add_argument("--input-dir", type=Path, required=True)
    parser.add_argument("--review", type=Path, required=True)
    parser.add_argument("--review-sha256", required=True)
    args = parser.parse_args()
    print(json.dumps(close_bundle(args.result_dir, args.input_dir, args.review,
                                  args.review_sha256, dict(os.environ)), sort_keys=True))


if __name__ == "__main__":
    main()
