#!/usr/bin/env python3
"""Prepare a local readiness rebind for the collector artifact alias fix.

This is offline evidence assembly only. It does not build, launch a VM, call
cloud APIs, alter the canonical qualification, or modify a ledger.
"""
from __future__ import annotations

import argparse
import copy
import hashlib
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
BASE = Path(__file__).resolve().parent
PRIOR = BASE / "prior"
OLD_FREEZE = "10416f686b563c0949c298c57192d2b06e84308b6a083ed5cd2dffbe34b3a3b4"
OLD_MANIFEST = "3dc2c2eebc693d8958c3e39d3572b540a74448ea7b3f1533efbf53da6fa5287d"
OLD_CANONICAL = "e8cbae4dda938618de7bfb86268ed86bee01a7a57aacebf410aa182cc0fa24c0"
OLD_BUILD_GATE = "1afb9d517a461cb3fb95143fbd9e9945af28cc46149d75563e8713323babaec4"
NEW_FREEZE = "c613a56d42e300419908371dbc0974990b50015c302cf0b2911344c7179292ef"
NEW_MANIFEST = "7df2125675925d9bce4d7d22dae411a15c72ec0dd0e9bf8c41522d6d203aadc0"
NEW_FREEZE_ACTION = "e63ab27974794d09927f6fe700fd120e"
VERIFY_ACTION = "a9f9235828cc459d80f25c8d9d13c227"
BUILD_ACTION = "4ccbc48cb836467394278e118445ab43"
SOURCE_DELTA = ROOT / "evidence/qualification/collector-artifact-alias-v1/root-source-delta-v1.json"
SOURCE_DELTA_SHA = "769fb8b2e91dee11a59496689b9095609fbd01be7b0f8cf7579bcecc6f6471f6"
OFFLINE_AUDIT = ROOT / "evidence/attempts/readiness/Q6-sf2-m10240-n1/284fd32e-193b-4f8a-a508-42f71e85308d/collector-s3-postfix-offline-audit.json"
OFFLINE_AUDIT_SHA = "8969e3962e96fc3b0447577e31764874a55aac9875585721fb0893ace8de1e5e"
OFFLINE_ACTION = ROOT / "evidence/actions/efb1c68d93284c70a180d9a48785f986"
CANONICAL = ROOT / "evidence/qualification/telemetry-allocation-x86.json"
OUTPUT = BASE / "local-readiness-candidate-v1.json"


def sha(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def ref(path: Path, expected: str | None = None) -> dict:
    path = path if path.is_absolute() else ROOT / path
    if path.is_symlink() or not path.is_file():
        raise RuntimeError(f"MISSING_OR_NONREGULAR_EVIDENCE:{path}")
    actual = sha(path)
    if expected is not None and actual != expected:
        raise RuntimeError(f"EVIDENCE_HASH_MISMATCH:{path}:{actual}")
    return {"path": str(path.relative_to(ROOT)) if path.is_relative_to(ROOT) else str(path),
            "bytes": path.stat().st_size, "sha256": actual}


def read_ref(path: Path, expected: str | None = None) -> tuple[dict, dict]:
    item = ref(path, expected)
    return json.loads(path.read_text()), item


def project_path(value: str) -> Path:
    path = Path(value)
    if path.is_absolute() or ".." in path.parts:
        raise RuntimeError(f"INVALID_BUILD_ARTIFACT_PATH:{value}")
    return ROOT / path


def source_map(freeze: dict) -> dict[str, dict]:
    rows = freeze.get("artifacts")
    if not isinstance(rows, list) or not rows:
        raise RuntimeError("SOURCE_FREEZE_ARTIFACTS_EMPTY")
    result = {}
    for row in rows:
        path = row.get("path")
        if not isinstance(path, str) or path in result or Path(path).is_absolute() or ".." in Path(path).parts:
            raise RuntimeError("SOURCE_FREEZE_PATH_INVALID_OR_DUPLICATED")
        result[path] = row
    return result


def normalize_command(command: list, manifest: dict) -> list:
    result = list(command)
    if result.count("--lambda-dir") != 1:
        raise RuntimeError("BUILD_COMMAND_LAMBDA_DIR_FLAG_INVALID")
    index = result.index("--lambda-dir")
    if index + 1 >= len(result) or result[index + 1] != manifest.get("lambda_dir"):
        raise RuntimeError("BUILD_COMMAND_OUTPUT_PATH_NOT_MANIFEST_BOUND")
    result[index + 1] = "<manifest-bound-output>"
    return result


def gate_receipt(name: str, expected_action_id: str) -> tuple[dict, dict, dict]:
    from campaign import gate_is_current
    if not gate_is_current(ROOT, name):
        raise RuntimeError(f"CURRENT_GATE_MISSING_OR_STALE:{name}")
    gate_path = ROOT / "evidence/gates" / f"{name}.json"
    gate, gate_ref = read_ref(gate_path)
    if gate.get("name") != name:
        raise RuntimeError(f"GATE_NAME_MISMATCH:{name}")
    action_path = ROOT / gate["receipt_path"]
    action, action_ref = read_ref(action_path, gate.get("receipt_sha256"))
    if (action.get("status") != "SUCCEEDED" or action.get("exit_code") != 0
            or action.get("action_id") != expected_action_id):
        raise RuntimeError(f"GATE_ACTION_NOT_SUCCESSFUL_OR_EXPECTED:{name}")
    return gate_ref, action_ref, action


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--freeze-sha256", required=True)
    parser.add_argument("--manifest-sha256", required=True)
    parser.add_argument("--canonical-sha256", required=True)
    parser.add_argument("--freeze-action-sha256", required=True)
    parser.add_argument("--verify-action-sha256", required=True)
    parser.add_argument("--build-action-sha256", required=True)
    parser.add_argument("--source-delta-sha256", required=True)
    parser.add_argument("--offline-audit-action-sha256", required=True)
    args = parser.parse_args()
    sys.path.insert(0, str(ROOT / "python"))

    expected = (NEW_FREEZE, NEW_MANIFEST, OLD_CANONICAL)
    if (args.freeze_sha256, args.manifest_sha256, args.canonical_sha256) != expected:
        raise RuntimeError("EXACT_REVIEWED_SOURCE_BUILD_AND_CANONICAL_IDENTITIES_REQUIRED")
    if sha(CANONICAL) != OLD_CANONICAL or CANONICAL.is_symlink():
        raise RuntimeError("CANONICAL_PRECONDITION_CHANGED")
    if OUTPUT.exists():
        raise RuntimeError("CANDIDATE_ALREADY_EXISTS_PRESERVE_AND_VERSION")

    old_freeze, old_freeze_ref = read_ref(PRIOR / f"{OLD_FREEZE}.json", OLD_FREEZE)
    old_manifest, old_manifest_ref = read_ref(PRIOR / f"{OLD_MANIFEST}.json", OLD_MANIFEST)
    old_canonical, old_canonical_ref = read_ref(PRIOR / f"{OLD_CANONICAL}.json", OLD_CANONICAL)
    old_gate, old_gate_ref = read_ref(PRIOR / f"{OLD_BUILD_GATE}.json", OLD_BUILD_GATE)
    if (old_canonical.get("source_freeze_sha256") != OLD_FREEZE
            or old_canonical.get("build_manifest_sha256") != OLD_MANIFEST
            or old_canonical.get("outcome") != "PASS"
            or old_canonical.get("qualification_stage") != "LOCAL_PINNED_X86_READINESS"
            or old_canonical.get("main_campaign_admitted") is not False
            or old_gate.get("name") != "build"):
        raise RuntimeError("PRESERVED_PRIOR_ACCEPTED_CONTEXT_INVALID")

    freeze, freeze_ref = read_ref(ROOT / "evidence/source/freeze.json", NEW_FREEZE)
    manifest, manifest_ref = read_ref(ROOT / "evidence/build/manifest.json", NEW_MANIFEST)
    old_rows, new_rows = source_map(old_freeze), source_map(freeze)
    changed = {p for p in old_rows.keys() & new_rows.keys() if old_rows[p] != new_rows[p]}
    if (set(old_rows) != set(new_rows)
            or changed != {"python/qualification.py", "tests/test_collector_journal.py"}):
        raise RuntimeError(f"UNEXPECTED_FROZEN_SOURCE_DELTA:{sorted(changed)}")
    for path, row in new_rows.items():
        if row.get("bytes") is None or row.get("sha256") is None:
            raise RuntimeError(f"CURRENT_FREEZE_ROW_INCOMPLETE:{path}")
        actual = ref(ROOT / path, row["sha256"])
        if actual["bytes"] != row["bytes"]:
            raise RuntimeError(f"CURRENT_FROZEN_SOURCE_SIZE_MISMATCH:{path}")

    delta, delta_ref = read_ref(SOURCE_DELTA, args.source_delta_sha256)
    if (args.source_delta_sha256 != SOURCE_DELTA_SHA
            or delta.get("status") != "ROOT_REVIEWED_CONTROLLER_ONLY_DELTA"
            or delta.get("old_freeze_sha256") != OLD_FREEZE
            or delta.get("new_freeze_sha256") != NEW_FREEZE
            or delta.get("frozen_paths_compared") != len(old_rows)
            or delta.get("changed_paths") != sorted(changed)
            or delta.get("worker_input_changes") is not False
            or delta.get("attempt_limits_changed") is not False
            or delta.get("raw_ledger_rewritten") is not False):
        raise RuntimeError("ROOT_SOURCE_DELTA_REVIEW_INVALID")

    if (freeze.get("status") != "FROZEN" or manifest.get("architecture") != "x86_64"
            or manifest.get("source_freeze_sha256") != NEW_FREEZE
            or manifest.get("build_mode") != "REUSED_IDENTICAL_FROZEN_WORKER_BINARIES"
            or manifest.get("reuse_reason") != "EXPLICIT_IDENTICAL_WORKER_OPT_IN"
            or manifest.get("reuse_identical_worker_requested") is not True
            or manifest.get("previous_build_manifest_sha256") != OLD_MANIFEST
            or not manifest.get("reuse_check")
            or manifest.get("extension_deployment_status") != "PENDING_DEPLOYMENT"
            or manifest.get("launcher_rlimit_as_bytes") != 40 * 1024**2):
        raise RuntimeError("STRICT_IDENTICAL_WORKER_REUSE_OR_LOCAL_BUILD_STATE_INVALID")

    freeze_gate_ref, freeze_action_ref, freeze_action = gate_receipt("freeze-source", NEW_FREEZE_ACTION)
    verify_gate_ref, verify_action_ref, verify_action = gate_receipt("verify-local", VERIFY_ACTION)
    build_gate_ref, build_action_ref, build_action = gate_receipt("build", BUILD_ACTION)
    if (verify_action.get("operation") != "verify-local"
            or build_action.get("operation") != "build"
            or build_action.get("result", {}).get("status") != "BUILT_NOT_DEPLOYED"
            or freeze_action.get("operation") != "freeze-source"):
        raise RuntimeError("FREEZE_VERIFY_OR_BUILD_ACTION_BINDING_INVALID")

    verify_dir = ROOT / "evidence/actions" / VERIFY_ACTION
    source_identity, source_identity_ref = read_ref(verify_dir / "verified-source-identity.json")
    verified_rows = {x.get("path"): x for x in source_identity.get("artifacts", [])}
    if set(verified_rows) != set(new_rows):
        raise RuntimeError("VERIFY_LOCAL_SOURCE_INVENTORY_MISMATCH")
    for path, row in new_rows.items():
        if (verified_rows[path].get("sha256") != row.get("sha256")
                or verified_rows[path].get("bytes") != row.get("bytes")):
            raise RuntimeError(f"VERIFY_LOCAL_SOURCE_IDENTITY_MISMATCH:{path}")
    for test_name in ("python-tests-exit.json", "rust-tests-exit.json"):
        test, _ = read_ref(verify_dir / test_name)
        if test.get("exit_code") != 0:
            raise RuntimeError(f"FULL_VERIFY_TEST_FAILED:{test_name}")
    verify_test_refs = [ref(verify_dir / name) for name in (
        "python-tests-exit.json", "rust-tests-exit.json", "python-tests.stderr.log",
        "rust-tests.stderr.log", "recorder-tests-exit.json", "telemetry-fixed-heap-tests-exit.json",
        "telemetry-shared-ring-tests-exit.json") if (verify_dir / name).is_file()]

    artifact_fields = {
        "worker": ("worker_package_path", "package_sha256"),
        "layer": ("telemetry_layer_path", "telemetry_layer_sha256"),
    }
    binary_hash_fields = ("bootstrap_sha256", "extension_sha256", "launcher_sha256")
    artifact_refs = []
    for name, (path_key, hash_key) in artifact_fields.items():
        old_path, new_path = project_path(old_manifest[path_key]), project_path(manifest[path_key])
        old_ref = ref(old_path, old_manifest[hash_key]); new_ref = ref(new_path, manifest[hash_key])
        if (old_ref["sha256"] != new_ref["sha256"] or old_ref["bytes"] != new_ref["bytes"]
                or old_manifest[hash_key] != manifest[hash_key]):
            raise RuntimeError(f"STRICT_REUSE_ARTIFACT_CHANGED:{name}")
        artifact_refs.extend((old_ref, new_ref))
    for key in binary_hash_fields:
        if old_manifest.get(key) != manifest.get(key):
            raise RuntimeError(f"STRICT_REUSE_BINARY_HASH_CHANGED:{key}")
    old_lambda, new_lambda = project_path(old_manifest["lambda_dir"]), project_path(manifest["lambda_dir"])
    for name, relative in (("bootstrap", Path("bootstrap/bootstrap")),
                           ("extension", Path("telemetry-extension/bootstrap"))):
        old_ref = ref(old_lambda / relative, old_manifest[f"{name if name == 'bootstrap' else 'extension'}_sha256"])
        new_ref = ref(new_lambda / relative, manifest[f"{name if name == 'bootstrap' else 'extension'}_sha256"])
        if old_ref["bytes"] != new_ref["bytes"] or old_ref["sha256"] != new_ref["sha256"]:
            raise RuntimeError(f"STRICT_REUSE_BINARY_BYTES_CHANGED:{name}")
        artifact_refs.extend((old_ref, new_ref))
    old_launcher = old_lambda.parent / "telemetry-limit-launcher"
    new_launcher = new_lambda.parent / "telemetry-limit-launcher"
    old_ref = ref(old_launcher, old_manifest["launcher_sha256"])
    new_ref = ref(new_launcher, manifest["launcher_sha256"])
    if old_ref["bytes"] != new_ref["bytes"]:
        raise RuntimeError("STRICT_REUSE_LAUNCHER_BYTES_CHANGED")
    artifact_refs.extend((old_ref, new_ref))
    if (old_manifest.get("build_toolchain") != manifest.get("build_toolchain")
            or normalize_command(old_manifest.get("command", []), old_manifest)
               != normalize_command(manifest.get("command", []), manifest)
            or normalize_command(old_manifest.get("extension_command", []), old_manifest)
               != normalize_command(manifest.get("extension_command", []), manifest)
            or old_manifest.get("bootstrap_build_profile") != manifest.get("bootstrap_build_profile")
            or old_manifest.get("extension_build_profile") != manifest.get("extension_build_profile")
            or old_manifest.get("extension_profile_override") != manifest.get("extension_profile_override")
            or old_manifest.get("remote_trace_memory_identity") != manifest.get("remote_trace_memory_identity")):
        raise RuntimeError("STRICT_REUSE_BUILD_RECIPE_OR_LIMITS_CHANGED")

    offline, offline_ref = read_ref(OFFLINE_AUDIT, args.offline_audit_action_sha256 and None)
    if args.offline_audit_action_sha256 != "e53af0ee3ea7e35a04b816da5f3ac64d0878fe2563c2430573fbbe67d674892b":
        raise RuntimeError("OFFLINE_REAUDIT_ACTION_HASH_MISMATCH")
    offline_action, offline_action_ref = read_ref(OFFLINE_ACTION / "terminal.json", args.offline_audit_action_sha256)
    if (OFFLINE_AUDIT_SHA != offline_ref["sha256"]
            or offline_action.get("status") != "SUCCEEDED" or offline_action.get("exit_code") != 0
            or offline_action.get("operation") != "engineering-command"
            or offline.get("status") != "OFFLINE_REAUDIT_ORIGINAL_OBSERVATION"
            or offline.get("raw_ledger_changed") is not False or offline.get("lambda_invoked") is not False
            or offline.get("audit", {}).get("complete") is not True
            or offline.get("audit", {}).get("records") != 16
            or offline.get("audit", {}).get("put_attempts") != 16
            or offline.get("audit", {}).get("head_attempts") != 0
            or offline.get("audit", {}).get("bytes") != 24540):
        raise RuntimeError("OFFLINE_COLLECTOR_JOURNAL_REAUDIT_NOT_PASSING")
    attempt = ROOT / "evidence/attempts/readiness/Q6-sf2-m10240-n1/284fd32e-193b-4f8a-a508-42f71e85308d"
    request, request_ref = read_ref(attempt / "request.json")
    artifact_index, index_ref = read_ref(attempt / "artifact-index.json")
    original_audit, original_audit_ref = read_ref(attempt / "collector-s3-audit.json")
    observation_entry = next((x for x in artifact_index.get("artifacts", [])
        if x.get("source", {}).get("key", "").endswith("/observation.json")), None)
    journal_entry = next((x for x in artifact_index.get("artifacts", [])
        if x.get("source", {}).get("key", "").endswith("/trace/collector-s3.jsonl")), None)
    if not observation_entry or not journal_entry:
        raise RuntimeError("OFFLINE_REAUDIT_ARCHIVED_OBSERVATION_OR_JOURNAL_MISSING")
    observation_ref = ref(project_path(observation_entry["path"]), observation_entry["sha256"])
    journal_ref = ref(project_path(journal_entry["path"]), journal_entry["sha256"])
    if (observation_ref["bytes"] != observation_entry["bytes"]
            or journal_ref["bytes"] != journal_entry["bytes"]
            or journal_ref["sha256"] != offline["audit"]["artifact"]["sha256"]
            or original_audit.get("complete") is not False
            or "COLLECTOR_JOURNAL_ARTIFACT_MISSING" not in original_audit.get("errors", [])):
        raise RuntimeError("OFFLINE_REAUDIT_ORIGINAL_EVIDENCE_BINDING_INVALID")
    raw_ledger_path = ROOT / "evidence/raw/readiness.jsonl"
    ledger_lines = raw_ledger_path.read_text().splitlines()
    if not ledger_lines:
        raise RuntimeError("READINESS_LEDGER_EMPTY")
    last_record = json.loads(ledger_lines[-1])
    if (last_record.get("attempt_id") != request.get("attempt_id")
            or last_record.get("cell_id") != request.get("cell_id")):
        raise RuntimeError("OFFLINE_REAUDIT_ATTEMPT_NOT_CURRENT_LEDGER_TAIL")

    prior_refs = {
        "evidence/source/freeze.json": (old_freeze_ref, OLD_FREEZE),
        "evidence/build/manifest.json": (old_manifest_ref, OLD_MANIFEST),
        "evidence/gates/build.json": (old_gate_ref, OLD_BUILD_GATE),
    }
    evidence = []
    for row in old_canonical.get("evidence", []):
        path = row.get("path")
        if path in prior_refs:
            snapshot_ref, expected_hash = prior_refs[path]
            if row.get("sha256") != expected_hash or row.get("bytes") != snapshot_ref["bytes"]:
                raise RuntimeError(f"PRIOR_MUTABLE_EVIDENCE_REFERENCE_MISMATCH:{path}")
            evidence.append(snapshot_ref)
        else:
            current = ref(Path(path), row.get("sha256"))
            if current["bytes"] != row.get("bytes"):
                raise RuntimeError(f"PRIOR_EVIDENCE_SIZE_MISMATCH:{path}")
            evidence.append(current)
    evidence.extend([old_canonical_ref, freeze_ref, manifest_ref, delta_ref,
        freeze_gate_ref, freeze_action_ref, verify_gate_ref, verify_action_ref,
        build_gate_ref, build_action_ref, source_identity_ref, *verify_test_refs,
        offline_ref, offline_action_ref, request_ref, index_ref, original_audit_ref,
        observation_ref, journal_ref, *artifact_refs, ref(Path(__file__))])
    dedup, seen = [], set()
    for row in evidence:
        key = row["path"], row["sha256"]
        if key not in seen:
            dedup.append(row); seen.add(key)

    candidate = copy.deepcopy(old_canonical)
    if "local_readiness_source_delta" in candidate:
        candidate["historical_local_readiness_source_delta"] = candidate.pop("local_readiness_source_delta")
    candidate["source_freeze_sha256"] = NEW_FREEZE
    candidate["build_manifest_sha256"] = NEW_MANIFEST
    candidate["worker_package_sha256"] = manifest["package_sha256"]
    candidate["telemetry_layer_sha256"] = manifest["telemetry_layer_sha256"]
    candidate["canonical_receipt_precondition_sha256"] = OLD_CANONICAL
    candidate["main_campaign_admitted"] = False
    candidate["local_readiness_source_delta"] = {
        "baseline_source_freeze_sha256": OLD_FREEZE,
        "current_source_freeze_sha256": NEW_FREEZE,
        "changed_frozen_paths": sorted(changed),
        "worker_input_changes": False,
        "attempt_limits_changed": False,
        "raw_ledger_rewritten": False,
        "root_review": delta_ref,
        "scope": "Controller-side collector journal audit field-name compatibility only; worker inputs, attempt limits, memory caps, and runtime binaries unchanged.",
    }
    candidate["collector_artifact_alias_reaudit"] = {
        "status": "OFFLINE_REAUDIT_ORIGINAL_OBSERVATION",
        "audit": offline_ref, "action": offline_action_ref,
        "original_failed_audit": original_audit_ref,
        "request": request_ref, "artifact_index": index_ref,
        "observation": observation_ref, "collector_journal": journal_ref,
        "raw_ledger_changed": False, "lambda_invoked": False,
        "records": 16, "put_attempts": 16, "head_attempts": 0, "bytes": 24540,
    }
    index = candidate.get("qualification_evidence_index", {})
    index["collector_journal_offline_reaudit"] = offline_ref
    candidate["qualification_evidence_index"] = index
    candidate["decision"] = (
        "Rebound the existing finite LOCAL_PINNED_X86_READINESS evidence to the controller-only source freeze and strict identical-worker reuse build. The change accepts the bootstrap collector journal artifact_ref while retaining legacy artifact compatibility and rejecting conflicting aliases. The preserved Q6 attempt was re-audited offline from its original observation and mirrored journal; the raw ledger was not changed and no Lambda was invoked. Runtime evidence remains bound to the same worker, layer, bootstrap, helper, and launcher bytes. This receipt does not establish deployment, physical RSS, AWS qualification, or main-campaign admission."
    )
    candidate["controller_only_rebind"] = {
        "from_source_freeze_sha256": OLD_FREEZE, "from_build_manifest_sha256": OLD_MANIFEST,
        "to_source_freeze_sha256": NEW_FREEZE, "to_build_manifest_sha256": NEW_MANIFEST,
        "strict_identical_worker_reuse": True, "runtime_reruns_performed": False,
        "deployment_status": "NOT_DEPLOYED", "main_campaign_admitted": False,
    }
    candidate["evidence"] = dedup
    candidate["review_script_sha256"] = sha(Path(__file__))
    candidate["created_utc"] = datetime.now(timezone.utc).isoformat()
    payload = (json.dumps(candidate, indent=2, sort_keys=True) + "\n").encode()
    fd = os.open(OUTPUT, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "wb") as stream:
        stream.write(payload); stream.flush(); os.fsync(stream.fileno())
    print(json.dumps({"candidate_path": str(OUTPUT.relative_to(ROOT)),
        "candidate_sha256": hashlib.sha256(payload).hexdigest(),
        "evidence_count": len(dedup), "canonical_modified": False,
        "main_campaign_admitted": False, "runtime_reruns": False}, indent=2))


if __name__ == "__main__":
    main()
