#!/usr/bin/env python3
"""Isolated publisher candidate for a metadata-only runtime99 build rekey v4.

Read-only verification is the default. A separate root-authored publication
review is required before the candidate can replace the canonical build
manifest. Publication preserves the exact ad368 predecessor in build history,
replays the strict source gate, and does not compile, deploy, create an index,
dispatch a query, or access reserve data.
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import os
import stat
import sys
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath

ROOT = Path(__file__).resolve().parents[2]
V4_VERIFY_REL = "Q/runtime99-native-build-rekey-v4/verify_runtime99_build_rekey_v4.py"
INPUT_PREFIX = "Q/runtime99-native-build-rekey-v4/"
PUBLICATION_REVIEW_REL = "Q/runtime99-native-build-rekey-v4/root-publication-review-v1.json"
CANONICAL_BUILD_REL = "evidence/build/manifest.json"
CANONICAL_PREDECESSOR_SHA = "ad368d561a38fcb5b78212fb6c65758ce329f2f37dd880b74705fe189d1b9504"
CANONICAL_PREDECESSOR_BYTES = 12278
NATIVE_PARENT_BUILD_REL = (
    "evidence/build/history/manifest.json.2731cf75f942e937a06d874f624c940b7031f5c4836ddde087cdb0d80fa04b3b.json"
)
NATIVE_PARENT_BUILD_SHA = "2731cf75f942e937a06d874f624c940b7031f5c4836ddde087cdb0d80fa04b3b"
PARENT_SOURCE_FREEZE_SHA = "99a0fdc081f4435d23820418dc2d0b8ba85c9f2a2e208ce276e8dc2f0078b084"
PARENT_INDEX_REL = ("evidence/deployment/generations/" + PARENT_SOURCE_FREEZE_SHA + "/"
                    + NATIVE_PARENT_BUILD_SHA + "/index.json")
CURRENT_CLOSURE_REL = "Q/runtime99-source-delta-v1/composite-remote-closure-v6-candidate.json"
CURRENT_CLOSURE_SHA = "4015d1d07dd2d9e268a596985e293d787c5f0f4bab455017fec5d31fb451b828"
CURRENT_FREEZE_SHA = "e6be8f2f3ce1e73fa1928bd407ef0ad751ac559b328a0a1da520f5f0b24fb7e1"
RUNS_REL = "Q/runtime99-native-build-rekey-v4/runs"
BUILD_LIMIT = 2 * 1024 * 1024
MAX_JSON = 4 * 1024 * 1024
MAX_MANIFEST = 128 * 1024
ARTIFACT_LIMITS = {
    "worker_package": 64 * 1024 * 1024,
    "telemetry_layer": 64 * 1024 * 1024,
    "worker_elf": 256 * 1024 * 1024,
    "helper_elf": 256 * 1024 * 1024,
    "launcher_elf": 64 * 1024 * 1024,
}


class PublishError(ValueError):
    pass


def need(condition: bool, reason: str) -> None:
    if not condition:
        raise PublishError(reason)


def sha(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def safe_read(root: Path, rel: str, cap: int) -> tuple[dict, bytes]:
    q = PurePosixPath(rel)
    need(not q.is_absolute() and q.as_posix() == rel and "\\" not in rel
         and all(p not in ("", ".", "..") for p in q.parts), "PATH_INVALID")
    need(not ({p.casefold() for p in q.parts}
              & {"reserve", "sealed", "sealed-reserve", "confirmation", "sealed-confirmation"}),
         "RESERVED_PATH")
    path = root
    for part in q.parts:
        path = path / part
        need(not path.is_symlink(), "PATH_SYMLINK:" + rel)
    st = path.lstat()
    need(stat.S_ISREG(st.st_mode) and st.st_size <= cap, "PATH_TYPE_OR_SIZE:" + rel)
    raw = path.read_bytes()
    after = path.lstat()
    need(len(raw) == st.st_size == after.st_size
         and (st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns, st.st_ctime_ns)
         == (after.st_dev, after.st_ino, after.st_size, after.st_mtime_ns, after.st_ctime_ns),
         "PATH_CHANGED:" + rel)
    return {"path": rel, "bytes": len(raw), "sha256": sha(raw)}, raw


def read_json(root: Path, rel: str, cap: int = BUILD_LIMIT) -> dict:
    raw = safe_read(root, rel, cap)[1]
    value = json.loads(raw)
    need(isinstance(value, dict), "JSON_NOT_OBJECT:" + rel)
    return value


def load_verifier(root: Path):
    verifier_path = root / V4_VERIFY_REL
    _ref, _raw = safe_read(root, V4_VERIFY_REL, 2 * 1024 * 1024)
    spec = importlib.util.spec_from_file_location("runtime99_build_rekey_v4_verifier", verifier_path)
    need(spec is not None and spec.loader is not None, "V4_VERIFIER_IMPORT")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def verify_candidate(root: Path, manifest_rel: str, manifest_sha: str) -> dict:
    need(manifest_rel.startswith(INPUT_PREFIX), "INPUT_MANIFEST_PATH")
    verifier = load_verifier(root)
    result = verifier.verify(root, manifest_rel, manifest_sha)
    need(result.get("status") == "SUCCESSOR_SOURCE_BUILD_REFS_VERIFIED_NOT_PUBLISHED"
         and result.get("root_reviewed_input_manifest") is True
         and result.get("publication_performed") is False
         and result.get("generation_index_created") is False
         and result.get("campaign_admission") is False
         and result.get("deployment_authorized") is False
         and result.get("query_invoked") is False
         and result.get("reserve_opened") is False,
         "V4_PREFLIGHT_NOT_READ_ONLY_VERIFIED")
    return result


def same_content_identity(actual: dict, candidate: dict) -> bool:
    """Compare the canonical destination to a candidate ref independent of path."""
    return (actual.get("bytes") == candidate.get("bytes")
            and actual.get("sha256") == candidate.get("sha256"))


def make_prepared(root: Path, manifest_rel: str, manifest_sha: str) -> dict:
    verification = verify_candidate(root, manifest_rel, manifest_sha)
    manifest_ref, manifest_raw = safe_read(root, manifest_rel, MAX_MANIFEST)
    manifest = json.loads(manifest_raw)
    base = verification["baseline"]
    successor = verification["successor_bindings"]
    predecessor_history = f"evidence/build/history/manifest.json.{CANONICAL_PREDECESSOR_SHA}.json"
    current_ref, current_raw = safe_read(root, CANONICAL_BUILD_REL, BUILD_LIMIT)
    need(current_ref == {"path": CANONICAL_BUILD_REL, "bytes": CANONICAL_PREDECESSOR_BYTES,
                         "sha256": CANONICAL_PREDECESSOR_SHA}, "CANONICAL_BUILD_NOT_AD368")
    native_parent_ref, _native_parent_raw = safe_read(root, NATIVE_PARENT_BUILD_REL, BUILD_LIMIT)
    need(native_parent_ref["sha256"] == NATIVE_PARENT_BUILD_SHA, "NATIVE_PARENT_DRIFT")
    closure_ref = base["source_package_closure"]["closure_ref"]
    need(closure_ref["path"] == CURRENT_CLOSURE_REL
         and closure_ref["sha256"] == CURRENT_CLOSURE_SHA, "V5_CLOSURE_REF_DRIFT")
    result = {
        "schema": "runtime99-native-build-rekey-v4-prepared-v1",
        "status": "ROOT_REVIEWED_INPUTS_VERIFIED_NOT_PUBLISHED",
        "input_manifest_ref": manifest_ref,
        "v4_verifier_ref": safe_read(root, V4_VERIFY_REL, 2 * 1024 * 1024)[0],
        "publisher_ref": safe_read(root, Path(__file__).resolve().relative_to(root).as_posix(),
                                    2 * 1024 * 1024)[0],
        "current_source_freeze_ref": base["current_source_freeze_ref"],
        "canonical_predecessor_build_ref": current_ref,
        "predecessor_history_destination": predecessor_history,
        "current_source_closure_ref": closure_ref,
        "native_parent_build_ref": native_parent_ref,
        "active_runtime_parent_index_ref": base["active_runtime_parent_index_ref"],
        "successor_refs": successor,
        "successor_build_manifest_sha256": successor["build_candidate"]["sha256"],
        "strict_gate_status": verification["strict_gate_status"],
        "strict_gate_binding": verification["strict_gate_binding"],
        "actual_native_artifacts": verification["actual_native_artifacts"],
        "native_artifact_fields_preserved": verification["native_artifact_fields_preserved"],
        "fresh_native_build_performed": False,
        "campaign_admission": False,
        "deployment_authorized": False,
        "generation_index_created": False,
        "query_invoked": False,
        "reserve_opened": False,
    }
    need(manifest.get("baseline", {}).get("canonical_build") == current_ref,
         "INPUT_CANONICAL_PREDECESSOR_BINDING")
    return result


def verify_root_review(root: Path, review_rel: str, review_sha: str, prepared: dict) -> tuple[dict, dict]:
    need(review_rel == PUBLICATION_REVIEW_REL, "ROOT_PUBLICATION_REVIEW_PATH")
    review_ref, raw = safe_read(root, review_rel, 512 * 1024)
    need(review_ref["sha256"] == review_sha, "ROOT_PUBLICATION_REVIEW_SHA")
    review = json.loads(raw)
    expected = {
        "schema": "runtime99-native-preserving-build-rekey-publication-v4",
        "status": "ROOT_REVIEWED_RUNTIME99_NATIVE_PRESERVING_BUILD_REKEY_V4",
        "reviewed_by": "root",
        "prepared_ref": {"schema": prepared["schema"], "status": prepared["status"],
                         "input_manifest_ref": prepared["input_manifest_ref"],
                         "v4_verifier_ref": prepared["v4_verifier_ref"],
                         "publisher_ref": prepared["publisher_ref"],
                         "current_source_freeze_ref": prepared["current_source_freeze_ref"],
                         "canonical_predecessor_build_ref": prepared["canonical_predecessor_build_ref"],
                         "predecessor_history_destination": prepared["predecessor_history_destination"],
                         "current_source_closure_ref": prepared["current_source_closure_ref"],
                         "native_parent_build_ref": prepared["native_parent_build_ref"],
                         "active_runtime_parent_index_ref": prepared["active_runtime_parent_index_ref"],
                         "successor_refs": prepared["successor_refs"],
                         "successor_build_manifest_sha256": prepared["successor_build_manifest_sha256"],
                         "strict_gate_status": prepared["strict_gate_status"],
                         "strict_gate_binding": prepared["strict_gate_binding"],
                         "actual_native_artifacts": prepared["actual_native_artifacts"],
                         "native_artifact_fields_preserved": prepared["native_artifact_fields_preserved"]},
        "fresh_native_build_performed": False,
        "campaign_admission": False,
        "deployment_authorized": False,
        "generation_index_created": False,
        "dispatch_authorized": False,
        "query_invoked": False,
        "reserve_opened": False,
        "cloud_calls_authorized": False,
        "full_qualification_claim": False,
        "scientific_qualification_reuse": False,
        "lambda_invoked": False,
    }
    need(all(review.get(key) == value for key, value in expected.items()), "ROOT_REVIEW_BINDING")
    need(review.get("reviewed_by") == "root", "ROOT_REVIEWER")
    timestamp = review.get("reviewed_utc")
    need(isinstance(timestamp, str) and timestamp, "ROOT_REVIEW_TIMESTAMP")
    try:
        parsed = datetime.fromisoformat(timestamp.replace("Z", "+00:00"))
    except ValueError as exc:
        raise PublishError("ROOT_REVIEW_TIMESTAMP_INVALID") from exc
    need(parsed.tzinfo is not None and parsed.utcoffset() == timezone.utc.utcoffset(parsed),
         "ROOT_REVIEW_TIMESTAMP_NOT_UTC")
    return review, review_ref


def publish(root: Path, manifest_rel: str, manifest_sha: str,
            review_rel: str, review_sha: str) -> dict:
    root = root.resolve(strict=True)
    sys.path.insert(0, str(root / "python"))
    import campaign
    from actions import run_action
    with campaign.campaign_lock(root):
        prepared = make_prepared(root, manifest_rel, manifest_sha)
        review, review_ref = verify_root_review(root, review_rel, review_sha, prepared)

        def action_body(action_dir: Path) -> dict:
            current = make_prepared(root, manifest_rel, manifest_sha)
            need(current == prepared, "PREPARED_BINDING_CHANGED_UNDER_LOCK")
            canonical_path = root / CANONICAL_BUILD_REL
            current_ref, _ = safe_read(root, CANONICAL_BUILD_REL, BUILD_LIMIT)
            need(current_ref == prepared["canonical_predecessor_build_ref"],
                 "CANONICAL_AD368_CHANGED_BEFORE_PUBLICATION")
            manifest_ref, manifest_raw = safe_read(root, manifest_rel, MAX_MANIFEST)
            manifest = json.loads(manifest_raw)
            build_ref = manifest["successor"]["build_candidate"]
            build_path, build_raw = safe_read(root, build_ref["path"], BUILD_LIMIT)
            need(build_path == build_ref, "SUCCESSOR_BUILD_CANDIDATE_DRIFT")

            campaign.supersede_json(canonical_path, json.loads(build_raw), root / "evidence/build/history")
            history_ref, history_raw = safe_read(root, prepared["predecessor_history_destination"], BUILD_LIMIT)
            need(history_ref["bytes"] == CANONICAL_PREDECESSOR_BYTES
                 and history_ref["sha256"] == CANONICAL_PREDECESSOR_SHA,
                 "AD368_PREDECESSOR_HISTORY_NOT_PRESERVED")
            published_ref, _ = safe_read(root, CANONICAL_BUILD_REL, BUILD_LIMIT)
            need(published_ref.get("path") == CANONICAL_BUILD_REL
                 and same_content_identity(published_ref, build_ref),
                 "PUBLISHED_BUILD_IDENTITY")

            gate_module_ref = prepared["successor_refs"]["strict_gate_module"]
            spec = importlib.util.spec_from_file_location("runtime99_build_rekey_v4_postpublish_gate",
                                                          root / gate_module_ref["path"])
            need(spec is not None and spec.loader is not None, "POSTPUBLICATION_GATE_IMPORT")
            gate = importlib.util.module_from_spec(spec)
            sys.modules[spec.name] = gate
            spec.loader.exec_module(gate)
            allocation = json.loads((root / "config/telemetry-allocation-contract-v2.json").read_bytes())
            strict_post = gate.verify(root, allocation)
            need(strict_post == json.loads(safe_read(
                root, prepared["successor_refs"]["strict_source_result"]["path"], MAX_JSON)[1]),
                "POSTPUBLICATION_STRICT_RESULT_REPLAY")
            need(strict_post.get("campaign_admission") is False
                 and strict_post.get("deployment_authorized") is False,
                 "POSTPUBLICATION_GATE_AUTHORITY_FLAGS")
            output = action_dir / "runtime99-native-build-rekey-v4-publication.json"
            campaign.atomic_create_json(output, {
                "schema": "runtime99-native-build-rekey-v4-publication-result-v1",
                "status": "RUNTIME99_NATIVE_PRESERVING_BUILD_REKEY_PUBLISHED_NOT_DEPLOYED",
                "input_manifest_ref": prepared["input_manifest_ref"],
                "root_review_ref": review_ref,
                "current_source_closure_ref": prepared["current_source_closure_ref"],
                "runtime_parent_native_build_ref": prepared["native_parent_build_ref"],
                "superseded_ad368_build_ref": prepared["canonical_predecessor_build_ref"],
                "superseded_ad368_history_ref": history_ref,
                "successor_source_freeze_ref": prepared["successor_refs"]["source_freeze"],
                "successor_build_ref": build_ref,
                "strict_source_result_ref": prepared["successor_refs"]["strict_source_result"],
                "strict_source_result": strict_post,
                "native_artifact_fields_preserved": prepared["native_artifact_fields_preserved"],
                "actual_native_artifacts": prepared["actual_native_artifacts"],
                "fresh_native_build_performed": False,
                "deployment_authorized": False,
                "generation_index_created": False,
                "campaign_admission": False,
                "dispatch_authorized": False,
                "query_invoked": False,
                "reserve_opened": False,
            })
            return {"status": "RUNTIME99_NATIVE_PRESERVING_BUILD_REKEY_PUBLISHED_NOT_DEPLOYED",
                    "artifact_paths": [canonical_path, output]}

        refs = {manifest_rel, review_rel, V4_VERIFY_REL, CANONICAL_BUILD_REL,
                "evidence/source/freeze.json", CURRENT_CLOSURE_REL, NATIVE_PARENT_BUILD_REL,
                PARENT_INDEX_REL, "config/telemetry-allocation-contract-v2.json"}
        manifest = json.loads(safe_read(root, manifest_rel, MAX_MANIFEST)[1])
        refs.update(row["path"] for row in manifest["successor"].values())
        refs.update(row["path"] for row in prepared["actual_native_artifacts"])
        refs.update(("Q/runtime99-source-delta-v1/package-v5-candidate/local-audit-v5-candidate.json",
                     "Q/runtime99-source-delta-v1/package-v5-preservation-candidate/root-s3-preservation-review-v5.json",
                     "Q/runtime99-source-delta-v1/composite-remote-closure-v5-candidate.json",
                     "Q/runtime99-native-build-rekey-v3/prepare_runtime99_build_rekey_v3.py"))
        strict = prepared["strict_gate_binding"]
        refs.update(row["path"] for row in strict.get("proof_refs", [])
                    if isinstance(row, dict) and isinstance(row.get("path"), str))
        argv = [sys.executable, str(Path(__file__).resolve()), "--publish",
                "--input-ref-manifest", manifest_rel,
                "--input-ref-manifest-sha256", manifest_sha,
                "--review", review_rel, "--review-sha256", review_sha]
        receipt = run_action(
            root, "runtime99-native-build-rekey-v4", argv, action_body,
            inputs=[root / rel for rel in sorted(refs)],
            why=("Publish only the root-reviewed metadata rekey after verifying the e6be/ad368 V5 full-readback closure, "
                 "the immutable runtime99 native parent 2731, five native artifact bodies, and a replayed strict source gate. "
                 "Preserve ad368 in history. No compilation, deployment, index creation, query dispatch, or reserve access."))
        campaign.mark_gate(root, "build", receipt)
        need(campaign.gate_is_current(root, "build"), "BUILD_GATE_NOT_CURRENT")
        return {"status": "RUNTIME99_NATIVE_PRESERVING_BUILD_REKEY_PUBLISHED_NOT_DEPLOYED",
                "action_id": receipt["action_id"], "fresh_native_build_performed": False,
                "deployment_authorized": False, "generation_index_created": False,
                "campaign_admission": False, "dispatch_authorized": False,
                "query_invoked": False, "reserve_opened": False}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=ROOT)
    parser.add_argument("--input-ref-manifest")
    parser.add_argument("--input-ref-manifest-sha256")
    parser.add_argument("--publish", action="store_true")
    parser.add_argument("--review")
    parser.add_argument("--review-sha256")
    args = parser.parse_args()
    root = args.root.resolve(strict=True)
    try:
        if not args.publish:
            need(args.review is None and args.review_sha256 is None, "REVIEW_ONLY_ALLOWED_WITH_PUBLISH")
            if args.input_ref_manifest is None:
                need(args.input_ref_manifest_sha256 is None, "MANIFEST_SHA_WITHOUT_PATH")
                sys.path.insert(0, str(root / "python"))
                verifier = load_verifier(root)
                result = verifier.verify_current_baseline(root)
                result.update({"schema": "runtime99-native-build-rekey-v4-publisher-plan-v1",
                               "status": "BASELINE_VERIFIED_ROOT_REVIEWED_INPUT_REQUIRED",
                               "publication_performed": False})
            else:
                need(args.input_ref_manifest_sha256 is not None, "INPUT_MANIFEST_SHA_REQUIRED")
                result = make_prepared(root, args.input_ref_manifest, args.input_ref_manifest_sha256)
                result["publication_performed"] = False
            print(json.dumps(result, sort_keys=True, separators=(",", ":")))
            return 0
        need(args.input_ref_manifest is not None and args.input_ref_manifest_sha256 is not None
             and args.review is not None and args.review_sha256 is not None,
             "PUBLISH_REQUIRES_REVIEWED_INPUT_AND_ROOT_REVIEW")
        result = publish(root, args.input_ref_manifest, args.input_ref_manifest_sha256,
                         args.review, args.review_sha256)
        print(json.dumps(result, sort_keys=True, separators=(",", ":")))
        return 0
    except (OSError, PublishError, ValueError, KeyError, TypeError) as exc:
        print(json.dumps({"status": "REFUSED", "reason": str(exc),
                          "writes_performed": False, "publication_performed": False,
                          "campaign_admission": False, "deployment_authorized": False,
                          "query_invoked": False}, sort_keys=True), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
