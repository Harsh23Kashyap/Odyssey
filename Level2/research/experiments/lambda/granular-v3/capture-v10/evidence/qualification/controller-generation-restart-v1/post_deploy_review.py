#!/usr/bin/env python3
"""Record the post-deployment identity review after the rebind has enabled deploy.

Read-only locally: no AWS calls and no qualification claim. The generated
receipt binds the actual new-generation index after deployment, then remains
pending explicit engineering review.
"""
from __future__ import annotations

import hashlib
import json
import os
import sys
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
CANDIDATE = HERE / "candidate-rebind.json"
APPLIED = HERE / "applied.json"
OUTPUT = HERE / "post-deploy-review.json"


def require(ok: bool, code: str) -> None:
    if not ok:
        raise RuntimeError(code)


def sha(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def load(path: Path, code: str) -> Any:
    try:
        return json.loads(path.read_text())
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise RuntimeError(code) from exc


def main() -> None:
    sys.path.insert(0, str(ROOT / "python"))
    from campaign import configuration
    from deployment_generation import load_generation_index, resolve_generation

    require(not OUTPUT.exists() and not OUTPUT.is_symlink(), "POST_DEPLOY_REVIEW_ALREADY_EXISTS")
    candidate = load(CANDIDATE, "CANDIDATE_MISSING_OR_INVALID")
    embedded = dict(candidate)
    candidate_sha = embedded.get("candidate_sha256")
    embedded["candidate_sha256"] = None
    expected_candidate_sha = hashlib.sha256(json.dumps(
        embedded, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    require(candidate_sha == expected_candidate_sha, "CANDIDATE_SELF_HASH_MISMATCH")
    applied = load(APPLIED, "REBIND_APPLY_RECEIPT_MISSING")
    require(applied.get("candidate_sha256") == candidate_sha
            and applied.get("deployment_changed") is False
            and applied.get("new_generation_deployed") is False
            and applied.get("fresh_runtime_qualification") is False,
            "REBIND_APPLY_SCOPE_OR_CANDIDATE_MISMATCH")

    freeze_path = ROOT / "evidence/source/freeze.json"
    manifest_path = ROOT / "evidence/build/manifest.json"
    require(sha(freeze_path) == candidate["current_identity"]["source_freeze_sha256"]
            and sha(manifest_path) == candidate["current_identity"]["build_manifest_sha256"],
            "POST_DEPLOY_SOURCE_BUILD_CHANGED")
    config = configuration(ROOT)
    manifest = load(manifest_path, "CURRENT_BUILD_MANIFEST_INVALID")
    worker = ROOT / manifest["worker_package_path"]
    layer = ROOT / manifest["telemetry_layer_path"] if manifest.get("telemetry_layer_sha256") else None
    generation = resolve_generation(ROOT, config, worker, layer)
    expected = candidate["current_identity"]["expected_generation"]
    require(generation.source_freeze_sha256 == expected["source_freeze_sha256"]
            and generation.build_manifest_sha256 == expected["build_manifest_sha256"]
            and generation.function_prefix == expected["function_prefix"],
            "POST_DEPLOY_GENERATION_EXPECTATION_MISMATCH")
    index = load_generation_index(generation, config)
    index_path = generation.directory / "index.json"
    require(index_path.is_file() and not index_path.is_symlink(), "POST_DEPLOY_INDEX_MISSING")
    qualification = load(ROOT / "evidence/qualification/telemetry-allocation-x86.json",
                         "CURRENT_QUALIFICATION_INVALID")
    context = qualification.get("controller_context_rebind")
    require(isinstance(context, dict) and context.get("candidate_sha256") == candidate_sha
            and qualification.get("source_freeze_sha256") == generation.source_freeze_sha256
            and qualification.get("build_manifest_sha256") == generation.build_manifest_sha256,
            "QUALIFICATION_CONTEXT_NOT_REBOUND_TO_DEPLOYED_GENERATION")
    require(index.get("telemetry_extension_status") == "DEPLOYED",
            "NEW_GENERATION_EXTENSION_NOT_DEPLOYED")

    report = {
        "schema_version": 1,
        "status": "POST_DEPLOY_GENERATION_IDENTITY_VERIFIED_PENDING_ENGINEERING_REVIEW",
        "review_type": "ENGINEERING_REVIEW",
        "candidate_path": str(CANDIDATE.relative_to(ROOT)),
        "candidate_sha256": candidate_sha,
        "apply_receipt_path": str(APPLIED.relative_to(ROOT)),
        "apply_receipt_sha256": sha(APPLIED),
        "generation_index_path": str(index_path.relative_to(ROOT)),
        "generation_index_sha256": sha(index_path),
        "source_freeze_sha256": generation.source_freeze_sha256,
        "build_manifest_sha256": generation.build_manifest_sha256,
        "worker_package_sha256": generation.worker_package_sha256,
        "telemetry_layer_sha256": generation.telemetry_layer_sha256,
        "function_prefix": generation.function_prefix,
        "functions": [{"memory_mb": row["memory_mb"], "function_name": row["function_name"],
                       "version": row["version"]} for row in index["functions"]],
        "telemetry_layer": index.get("telemetry_layer"),
        "runtime_requalification_claimed": False,
        "main_campaign_admission_claimed": False,
    }
    with OUTPUT.open("x") as stream:
        stream.write(json.dumps(report, indent=2, sort_keys=True) + "\n")
        stream.flush()
        os.fsync(stream.fileno())
    print(json.dumps({"status": report["status"], "path": str(OUTPUT.relative_to(ROOT)),
                      "generation_index_sha256": report["generation_index_sha256"],
                      "runtime_requalification_claimed": False}, sort_keys=True))


if __name__ == "__main__":
    main()
