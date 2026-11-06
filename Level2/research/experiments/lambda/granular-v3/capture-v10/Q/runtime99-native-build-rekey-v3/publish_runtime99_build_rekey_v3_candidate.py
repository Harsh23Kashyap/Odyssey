"""Isolated V3 publisher candidate for a metadata-only runtime99 build rekey.

Default invocation is read-only. Publication requires a separate root-authored
decision document and revalidates the source-transition gate under the campaign
lock. It does not build, deploy, create a generation index, or dispatch queries.
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import os
import stat
import sys
from pathlib import Path, PurePosixPath

ROOT = Path(__file__).resolve().parents[2]
PARENT_BUILD_SHA256 = "2731cf75f942e937a06d874f624c940b7031f5c4836ddde087cdb0d80fa04b3b"
GATE_REL = "python/current_native_qualification_transition.py"
SOURCE_DIR = "evidence/qualification/readiness-budget-epoch-v1/cell-cap-extension-three-cells-v1/controller-runtime99-bridge-candidate-v1"
SOURCE_CANDIDATE_REL = SOURCE_DIR + "/source-transition-candidate-v1.json"
SOURCE_REVIEW_REL = SOURCE_DIR + "/source-transition-root-review-v1.json"
PUBLICATION_REVIEW_REL = "Q/runtime99-native-build-rekey-v3/root-publication-review-v1.json"
CANONICAL_BUILD_REL = "evidence/build/manifest.json"
CANONICAL_PREDECESSOR_SHA256 = "8f366f6d11a95b7ab385b666b34954522064a008e1c57824908ca82d07f5936b"
CANONICAL_PREDECESSOR_CLOSURE_REL = "Q/runtime99-source-delta-v1/composite-remote-closure-v5-candidate.json"
CANONICAL_PREDECESSOR_CLOSURE_SHA256 = "d279a9146af94dd4ff7344ee1f974e9d9998b951919dd9d07a85529fb46f1c03"
RUNTIME_PARENT_BUILD_REL = "evidence/build/history/manifest.json.2731cf75f942e937a06d874f624c940b7031f5c4836ddde087cdb0d80fa04b3b.json"
PREDECESSOR_SOURCE_FREEZE_SHA256 = "f693a310c76c48ed359cc51daf2a1fc6999421d153ebe02b1a44b633daf610d6"
V3_VERIFIER_REL = "Q/runtime99-native-build-rekey-v3/prepare_runtime99_build_rekey_v3.py"
V3_INPUT_MANIFEST_PREFIX = "Q/runtime99-native-build-rekey-v3/"
BUILD_LIMIT = 2 * 1024 * 1024
ARTIFACT_LIMITS = {
    "worker_package": 64 * 1024 * 1024,
    "telemetry_layer": 64 * 1024 * 1024,
    "worker_elf": 256 * 1024 * 1024,
    "helper_elf": 256 * 1024 * 1024,
    "launcher_elf": 64 * 1024 * 1024,
}
NATIVE_FIELDS = (
    "package_sha256", "telemetry_layer_sha256", "bootstrap_sha256", "extension_sha256",
    "launcher_sha256", "remote_trace_memory_identity", "build_toolchain", "architecture",
    "bootstrap_build_profile", "extension_build_profile", "extension_profile_override",
    "extension_payload_install_path", "launcher_rlimit_as_bytes",
)


class RekeyError(ValueError):
    pass


def need(ok: bool, code: str) -> None:
    if not ok:
        raise RekeyError(code)


def sha(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def safe_path(root: Path, rel: str, maximum: int) -> tuple[Path, bytes]:
    q = PurePosixPath(rel)
    need(not q.is_absolute() and q.as_posix() == rel and "\\" not in rel
         and all(part not in ("", ".", "..") for part in q.parts), "PATH_INVALID")
    parts = {part.casefold() for part in q.parts}
    need(not (parts & {"reserve", "sealed", "sealed-reserve"}), "RESERVED_PATH")
    path = root
    for part in q.parts:
        path = path / part
        need(not path.is_symlink(), "PATH_SYMLINK:" + rel)
    st = path.lstat()
    need(stat.S_ISREG(st.st_mode) and st.st_size <= maximum, "PATH_TYPE_OR_SIZE:" + rel)
    raw = path.read_bytes()
    need(len(raw) == st.st_size, "PATH_CHANGED:" + rel)
    return path, raw


def file_ref(root: Path, rel: str, maximum: int) -> tuple[dict, bytes]:
    path, raw = safe_path(root, rel, maximum)
    return {"path": rel, "bytes": len(raw), "sha256": sha(raw)}, raw


def checked_ref(root: Path, rel: str, expected_sha: str, maximum: int) -> tuple[dict, bytes]:
    ref, raw = file_ref(root, rel, maximum)
    need(ref["sha256"] == expected_sha, "CLI_SHA_MISMATCH:" + rel)
    return ref, raw


def hash_file(root: Path, rel: str, maximum: int) -> tuple[dict, bytes]:
    """Hash a bounded regular file with a small buffer and stable-stat check."""
    q = PurePosixPath(rel)
    need(not q.is_absolute() and q.as_posix() == rel and "\\" not in rel
         and all(part not in ("", ".", "..") for part in q.parts), "ARTIFACT_PATH_INVALID")
    parts = {part.casefold() for part in q.parts}
    need(not (parts & {"reserve", "sealed", "sealed-reserve"}), "RESERVED_PATH")
    path = root
    for part in q.parts:
        path = path / part
        need(not path.is_symlink(), "ARTIFACT_SYMLINK:" + rel)
    before = path.lstat()
    need(stat.S_ISREG(before.st_mode) and before.st_size <= maximum,
         "ARTIFACT_TYPE_OR_SIZE:" + rel)
    digest = hashlib.sha256()
    prefix = bytearray()
    count = 0
    with path.open("rb") as stream:
        while True:
            chunk = stream.read(1024 * 1024)
            if not chunk:
                break
            if len(prefix) < 20:
                prefix.extend(chunk[:20 - len(prefix)])
            count += len(chunk)
            digest.update(chunk)
    after = path.lstat()
    before_identity = (before.st_dev, before.st_ino, before.st_mode, before.st_size,
                       before.st_mtime_ns, before.st_ctime_ns)
    after_identity = (after.st_dev, after.st_ino, after.st_mode, after.st_size,
                      after.st_mtime_ns, after.st_ctime_ns)
    need(count == before.st_size and before_identity == after_identity,
         "ARTIFACT_CHANGED_DURING_HASH:" + rel)
    return {"path": rel, "bytes": count, "sha256": digest.hexdigest(),
            "mode": stat.S_IMODE(before.st_mode)}, bytes(prefix)


def actual_native_artifacts(root: Path, parent: dict) -> list[dict]:
    lambda_dir = parent.get("lambda_dir")
    need(isinstance(lambda_dir, str) and lambda_dir, "NATIVE_ARTIFACT_ROOT_MISSING")
    specs = (
        ("worker_package", parent.get("worker_package_path"), "package_sha256", False),
        ("telemetry_layer", parent.get("telemetry_layer_path"), "telemetry_layer_sha256", False),
        ("worker_elf", lambda_dir + "/bootstrap/bootstrap", "bootstrap_sha256", True),
        ("helper_elf", lambda_dir + "/telemetry-extension/bootstrap", "extension_sha256", True),
        ("launcher_elf", (PurePosixPath(lambda_dir).parent / "telemetry-limit-launcher").as_posix(),
         "launcher_sha256", True),
    )
    rows = []
    for role, rel, digest_field, is_elf in specs:
        need(isinstance(rel, str) and rel, "NATIVE_ARTIFACT_PATH_MISSING:" + role)
        ref, prefix = hash_file(root, rel, ARTIFACT_LIMITS[role])
        need(ref["sha256"] == parent.get(digest_field), "NATIVE_ARTIFACT_HASH_MISMATCH:" + role)
        row = {"role": role, **ref}
        if is_elf:
            need(prefix[:6] == b"\x7fELF\x02\x01"
                 and int.from_bytes(prefix[18:20], "little") == 62,
                 "NATIVE_ELF_IDENTITY:" + role)
            row.update({"elf_class": 64, "elf_endianness": "little", "elf_machine": 62})
        rows.append(row)
    return rows


def validate_predecessor_chain(root: Path, baseline_refs: dict) -> dict:
    """Replay the V3 pinned predecessor closure, including nested V18 members."""
    need(isinstance(baseline_refs, dict), "PREDECESSOR_BASELINE_REFS")
    verifier_path, _raw = safe_path(root, V3_VERIFIER_REL, 2 * 1024 * 1024)
    spec = importlib.util.spec_from_file_location("runtime99_rekey_v3_predecessor_verifier", verifier_path)
    need(spec is not None and spec.loader is not None, "V3_PREDECESSOR_VERIFIER_IMPORT")
    verifier = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = verifier
    spec.loader.exec_module(verifier)
    result = verifier.verify_parent_baseline(root, baseline_refs, require_current_freeze=False)
    need(result.get("canonical_build_ref", {}).get("sha256") == CANONICAL_PREDECESSOR_SHA256
         and result.get("source_closure_ref", {}).get("sha256") == CANONICAL_PREDECESSOR_CLOSURE_SHA256
         and result.get("immutable_native_parent_ref", {}).get("sha256") == PARENT_BUILD_SHA256
         and result.get("source_freeze_ref", {}).get("sha256") == PREDECESSOR_SOURCE_FREEZE_SHA256
         and result.get("closure_outer_members") == 80
         and result.get("closure_inherited_members") == 33
         and result.get("closure_remote_full_get_objects") == 6,
         "PREDECESSOR_V3_CLOSURE_NOT_VERIFIED")
    return result


def load_gate(root: Path):
    path, raw = safe_path(root, GATE_REL, 2 * 1024 * 1024)
    spec = importlib.util.spec_from_file_location("runtime99_build_rekey_gate", path)
    need(spec is not None and spec.loader is not None, "GATE_IMPORT")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module, raw


def load_v3_manifest(root: Path, manifest_rel: str, manifest_sha: str):
    need(manifest_rel.startswith(V3_INPUT_MANIFEST_PREFIX), "V3_INPUT_MANIFEST_PATH")
    manifest_ref, manifest_raw = checked_ref(root, manifest_rel, manifest_sha, 128 * 1024)
    try:
        manifest = json.loads(manifest_raw)
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise RekeyError("V3_INPUT_MANIFEST_INVALID") from None
    need(manifest.get("schema") == "runtime99-build-rekey-v3-input-ref-manifest-v1"
         and manifest.get("status") == "ROOT_REVIEWED_RUNTIME99_BUILD_REKEY_V3_INPUT_REFS"
         and manifest.get("reviewed_by") == "root"
         and manifest.get("campaign_id") == "lambda-granular-v3-capture-r10",
         "V3_INPUT_MANIFEST_NOT_REVIEWED")
    for field in ("campaign_admission", "deployment_authorized", "dispatch_authorized",
                  "query_invoked", "reserve_opened"):
        need(manifest.get(field) is False, "V3_INPUT_MANIFEST_FLAG:" + field)
    return manifest_ref, manifest


def verify_candidate(root: Path, manifest_rel: str, manifest_sha: str) -> dict:
    root = root.resolve(strict=True)
    manifest_ref, input_manifest = load_v3_manifest(root, manifest_rel, manifest_sha)
    verifier_path, _ = safe_path(root, V3_VERIFIER_REL, 2 * 1024 * 1024)
    spec = importlib.util.spec_from_file_location("runtime99_build_rekey_v3_verifier", verifier_path)
    need(spec is not None and spec.loader is not None, "V3_VERIFIER_IMPORT")
    v3 = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = v3
    spec.loader.exec_module(v3)
    v3_result = v3.verify(root, manifest_rel, manifest_sha)
    need(v3_result.get("status") == "SUCCESSOR_SOURCE_BUILD_REFS_VERIFIED_NOT_PUBLISHED"
         and v3_result.get("campaign_admission") is False
         and v3_result.get("deployment_authorized") is False
         and v3_result.get("publication_performed") is False
         and v3_result.get("generation_index_created") is False
         and v3_result.get("query_invoked") is False
         and v3_result.get("reserve_opened") is False,
         "V3_SUCCESSOR_PREFLIGHT_NOT_VERIFIED")
    refs = input_manifest.get("successor")
    baseline = input_manifest.get("baseline")
    need(isinstance(refs, dict) and set(refs) == {
        "source_freeze", "source_candidate", "source_review", "strict_source_result", "build_candidate"},
        "SUCCESSOR_REFS_INVALID")
    need(isinstance(baseline, dict) and set(baseline) == {"canonical_build", "source_closure", "native_parent"},
         "BASELINE_REFS_INVALID")
    build_ref, build_raw = checked_ref(root, refs["build_candidate"]["path"],
                                       refs["build_candidate"]["sha256"], BUILD_LIMIT)
    source_candidate_ref, source_candidate_raw = checked_ref(root, refs["source_candidate"]["path"],
                                                              refs["source_candidate"]["sha256"], BUILD_LIMIT)
    source_review_ref, source_review_raw = checked_ref(root, refs["source_review"]["path"],
                                                        refs["source_review"]["sha256"], BUILD_LIMIT)
    source_result_ref, source_result_raw = checked_ref(root, refs["strict_source_result"]["path"],
                                                        refs["strict_source_result"]["sha256"], BUILD_LIMIT)
    freeze_ref, _freeze_raw = checked_ref(root, refs["source_freeze"]["path"],
                                          refs["source_freeze"]["sha256"], 32 * 1024 * 1024)
    build_candidate = json.loads(build_raw)
    source_candidate = json.loads(source_candidate_raw)
    source_review = json.loads(source_review_raw)
    strict_saved = json.loads(source_result_raw)

    import campaign
    campaign.require_verified_sources(root)
    need(campaign.gate_is_current(root, "verify-local"), "VERIFY_LOCAL_NOT_CURRENT")
    need(campaign.gate_is_current(root, "freeze-source"), "SOURCE_FREEZE_NOT_CURRENT")

    gate, _ = load_gate(root)
    allocation = json.loads((root / "config/telemetry-allocation-contract-v2.json").read_bytes())
    strict = gate.verify(root, allocation)
    need(strict == strict_saved, "STRICT_SOURCE_RESULT_REPLAY_MISMATCH")
    need(strict.get("status") == "QUALIFIED_NATIVE_RUNTIME99_CONTROLLER_SOURCE_TRANSITION"
         and strict.get("campaign_admission") is False
         and strict.get("deployment_authorized") is False
         and strict.get("scientific_qualification_reuse") is False,
         "STRICT_SOURCE_GATE_NOT_QUALIFIED")
    binding = strict.get("binding")
    need(isinstance(binding, dict)
         and binding.get("status") == "RUNTIME99_CONTROLLER_SOURCE_TRANSITION_VERIFIED_NOT_ADMISSION",
         "STRICT_SOURCE_GATE_BINDING")
    need(source_candidate_ref["path"] == gate.RUNTIME99_SOURCE_CANDIDATE_PATH
         and source_review_ref["path"] == gate.RUNTIME99_SOURCE_REVIEW_PATH,
         "SOURCE_REVIEW_PATH_MISMATCH")
    need(binding.get("source_review_ref") == source_review_ref,
         "STRICT_GATE_REVIEW_REF")
    successor = binding.get("successor")
    need(successor == {"source_freeze_sha256": freeze_ref["sha256"],
                       "build_manifest_sha256": build_ref["sha256"]},
         "STRICT_GATE_SUCCESSOR_BINDING")
    need(source_candidate.get("successor_freeze_ref") == freeze_ref
         and source_candidate.get("successor_build_ref") == build_ref
         and source_review.get("candidate_ref") == source_candidate_ref
         and source_review.get("successor_build_ref") == build_ref,
         "SOURCE_CANDIDATE_REVIEW_BUILD_BINDING")

    predecessor = validate_predecessor_chain(root, baseline)
    current_ref, _current_raw = file_ref(root, CANONICAL_BUILD_REL, BUILD_LIMIT)
    runtime_parent_ref, runtime_parent_raw = file_ref(root, RUNTIME_PARENT_BUILD_REL, BUILD_LIMIT)
    closure_ref, _closure_raw = file_ref(root, CANONICAL_PREDECESSOR_CLOSURE_REL, BUILD_LIMIT)
    runtime_parent = json.loads(runtime_parent_raw)
    need(current_ref == predecessor["canonical_build_ref"]
         and runtime_parent_ref == predecessor["immutable_native_parent_ref"]
         and closure_ref == predecessor["source_closure_ref"],
         "PREDECESSOR_REF_REPLAY_MISMATCH")
    native_artifact_refs = actual_native_artifacts(root, runtime_parent)
    expected = dict(runtime_parent)
    expected["source_freeze_sha256"] = successor["source_freeze_sha256"]
    expected["previous_build_manifest_sha256"] = PARENT_BUILD_SHA256
    expected["controller_transition"] = {
        "authority_sha256": gate.RUNTIME99_SOURCE_AUTHORITY_SHA256,
        "parent_build_sha256": PARENT_BUILD_SHA256,
    }
    need(build_candidate == expected, "BUILD_NOT_EXACT_THREE_FIELD_REKEY")
    need(set(build_candidate) == set(runtime_parent) | {"previous_build_manifest_sha256", "controller_transition"},
         "BUILD_KEYSET_NOT_EXACT_REKEY")
    for field in gate.NATIVE_FIELDS:
        need(build_candidate.get(field) == runtime_parent.get(field), "NATIVE_FIELD_CHANGED:" + field)
    need(build_candidate.get("lambda_dir") == runtime_parent.get("lambda_dir")
         and build_candidate.get("worker_package_path") == runtime_parent.get("worker_package_path")
         and build_candidate.get("telemetry_layer_path") == runtime_parent.get("telemetry_layer_path"),
         "NATIVE_ARTIFACT_PATH_CHANGED")
    actual_v3_verifier_ref, _ = file_ref(root, V3_VERIFIER_REL, 2 * 1024 * 1024)
    return {
        "status": "RUNTIME99_NATIVE_PRESERVING_BUILD_REKEY_READY_NOT_PUBLISHED",
        "input_manifest_ref": manifest_ref,
        "v3_preflight_verifier_ref": actual_v3_verifier_ref,
        "v3_preflight_status": v3_result["status"],
        "build_candidate_ref": build_ref,
        "source_freeze_ref": freeze_ref,
        "source_candidate_ref": source_candidate_ref,
        "source_transition_review_ref": source_review_ref,
        "strict_source_result_ref": source_result_ref,
        "publisher_ref": file_ref(root, Path(__file__).resolve().relative_to(root).as_posix(),
                                   256 * 1024)[0],
        "runtime_parent_build_ref": runtime_parent_ref,
        "canonical_predecessor_build_ref": current_ref,
        "predecessor_closure_ref": closure_ref,
        "predecessor_history_destination": "evidence/build/history/manifest.json." + CANONICAL_PREDECESSOR_SHA256 + ".json",
        "successor_source_freeze_sha256": successor["source_freeze_sha256"],
        "successor_build_manifest_sha256": build_ref["sha256"],
        "strict_gate_status": strict["status"],
        "strict_gate_binding": binding,
        "predecessor_validation": predecessor,
        "native_artifact_fields_preserved": list(gate.NATIVE_FIELDS),
        "actual_native_artifacts": native_artifact_refs,
        "fresh_native_build_performed": False,
        "deployment_authorized": False,
        "generation_index_created": False,
        "campaign_admission": False,
        "dispatch_authorized": False,
        "query_invoked": False,
        "reserve_opened": False,
    }


def publish(root: Path, manifest_rel: str, manifest_sha: str, decision_rel: str) -> dict:
    root = root.resolve(strict=True)
    need(decision_rel == PUBLICATION_REVIEW_REL, "PUBLICATION_REVIEW_PATH")
    import campaign
    from actions import run_action
    with campaign.campaign_lock(root):
        prepared = verify_candidate(root, manifest_rel, manifest_sha)
        decision_ref, decision_raw = file_ref(root, decision_rel, 256 * 1024)
        decision = json.loads(decision_raw)
        expected = {
            "schema": "runtime99-native-preserving-build-rekey-publication-v3",
            "status": "ROOT_REVIEWED_RUNTIME99_NATIVE_PRESERVING_BUILD_REKEY_WITH_V22_PREDECESSOR_CLOSURE",
            "reviewed_by": "root",
            "input_manifest_ref": prepared["input_manifest_ref"],
            "v3_preflight_verifier_ref": prepared["v3_preflight_verifier_ref"],
            "build_candidate_ref": prepared["build_candidate_ref"],
            "source_freeze_ref": prepared["source_freeze_ref"],
            "source_candidate_ref": prepared["source_candidate_ref"],
            "source_transition_review_ref": prepared["source_transition_review_ref"],
            "strict_source_result_ref": prepared["strict_source_result_ref"],
            "publisher_ref": prepared["publisher_ref"],
            "runtime_parent_build_ref": prepared["runtime_parent_build_ref"],
            "canonical_predecessor_build_ref": prepared["canonical_predecessor_build_ref"],
            "predecessor_closure_ref": prepared["predecessor_closure_ref"],
            "predecessor_history_destination": prepared["predecessor_history_destination"],
            "successor_source_freeze_sha256": prepared["successor_source_freeze_sha256"],
            "successor_build_manifest_sha256": prepared["successor_build_manifest_sha256"],
            "strict_gate_status": prepared["strict_gate_status"],
            "actual_native_artifacts": prepared["actual_native_artifacts"],
            "fresh_native_build_performed": False,
            "deployment_authorized": False,
            "generation_index_created": False,
            "campaign_admission": False,
            "dispatch_authorized": False,
            "query_invoked": False,
            "reserve_opened": False,
        }
        need(all(decision.get(key) == value for key, value in expected.items()),
             "ROOT_PUBLICATION_REVIEW_BINDING")

        def body(action_dir: Path) -> dict:
            current = verify_candidate(root, manifest_rel, manifest_sha)
            target = root / CANONICAL_BUILD_REL
            need(sha(target.read_bytes()) == CANONICAL_PREDECESSOR_SHA256,
                 "CANONICAL_PREDECESSOR_CHANGED_BEFORE_PUBLISH")
            manifest_raw = safe_path(root, manifest_rel, 128 * 1024)[1]
            manifest = json.loads(manifest_raw)
            build_rel = manifest["successor"]["build_candidate"]["path"]
            proposal = json.loads(safe_path(root, build_rel, BUILD_LIMIT)[1])
            campaign.supersede_json(target, proposal, target.parent / "history")
            history_target = target.parent / "history" / (target.name + "." + CANONICAL_PREDECESSOR_SHA256 + ".json")
            _, history_raw = safe_path(root, history_target.relative_to(root).as_posix(), BUILD_LIMIT)
            need(sha(history_raw) == CANONICAL_PREDECESSOR_SHA256,
                 "PREDECESSOR_HISTORY_PRESERVATION_FAILED")
            _, canonical_raw = safe_path(root, CANONICAL_BUILD_REL, BUILD_LIMIT)
            need(sha(canonical_raw) == current["successor_build_manifest_sha256"],
                 "PUBLISHED_BUILD_IDENTITY")
            gate, _ = load_gate(root)
            allocation = json.loads((root / "config/telemetry-allocation-contract-v2.json").read_bytes())
            post = gate.verify(root, allocation)
            need(post.get("status") == "QUALIFIED_NATIVE_RUNTIME99_CONTROLLER_SOURCE_TRANSITION"
                 and post.get("campaign_admission") is False
                 and post.get("deployment_authorized") is False,
                 "POSTPUBLICATION_STRICT_GATE")
            output = action_dir / "runtime99-native-build-rekey-publication.json"
            campaign.atomic_create_json(output, {
                "status": "RUNTIME99_CONTROLLER_REKEY_PUBLISHED_NOT_FRESH_NATIVE_BUILD",
                "source_transition": post,
                "input_manifest_ref": current["input_manifest_ref"],
                "v3_preflight_verifier_ref": current["v3_preflight_verifier_ref"],
                "source_candidate_ref": current["source_candidate_ref"],
                "source_transition_review_ref": current["source_transition_review_ref"],
                "successor_build_ref": current["build_candidate_ref"],
                "runtime_parent_build_ref": current["runtime_parent_build_ref"],
                "superseded_canonical_predecessor_ref": current["canonical_predecessor_build_ref"],
                "predecessor_closure_ref": current["predecessor_closure_ref"],
                "predecessor_history_ref": file_ref(root, history_target.relative_to(root).as_posix(), BUILD_LIMIT)[0],
                "native_artifact_fields_preserved": current["native_artifact_fields_preserved"],
                "actual_native_artifacts": current["actual_native_artifacts"],
                "fresh_native_build_performed": False,
                "deployment_authorized": False,
                "generation_index_created": False,
                "campaign_admission": False,
                "dispatch_authorized": False,
                "query_invoked": False,
                "reserve_opened": False,
            })
            return {"status": "RUNTIME99_CONTROLLER_REKEY_PUBLISHED_NOT_FRESH_NATIVE_BUILD",
                    "artifact_paths": [target, output]}

        manifest_raw = safe_path(root, manifest_rel, 128 * 1024)[1]
        successor_refs = json.loads(manifest_raw)["successor"]
        refs = {manifest_rel, decision_rel, V3_VERIFIER_REL, CANONICAL_PREDECESSOR_CLOSURE_REL,
                RUNTIME_PARENT_BUILD_REL, GATE_REL, "config/telemetry-allocation-contract-v2.json",
                "evidence/source/freeze.json"}
        refs.update(successor_refs[name]["path"] for name in successor_refs)
        refs.add(prepared["publisher_ref"]["path"])
        refs.update(row["path"] for row in prepared["actual_native_artifacts"])
        refs.update(ref["path"] for ref in prepared["strict_gate_binding"].get("proof_refs", []))
        refs.discard(CANONICAL_BUILD_REL)
        argv = [sys.executable, str(Path(__file__).resolve()), "--publish",
                "--input-ref-manifest", manifest_rel, "--input-ref-manifest-sha256", manifest_sha,
                "--decision", decision_rel]
        receipt = run_action(
            root, "runtime99-native-build-rekey-v3", argv, body,
            inputs=[root / rel for rel in sorted(refs)],
            why="Publish only the root-reviewed runtime99 controller build rekey; preserve the verified 8f366 predecessor and d279 full-readback closure, derive metadata from immutable runtime99 build 2731, and preserve the five native artifact bodies. No compilation, deployment, index creation, or query dispatch.")
        campaign.mark_gate(root, "build", receipt)
        need(campaign.gate_is_current(root, "build"), "BUILD_GATE_NOT_CURRENT")
        return {"status": "RUNTIME99_CONTROLLER_REKEY_PUBLISHED_NOT_FRESH_NATIVE_BUILD",
                "action_id": receipt["action_id"], "fresh_native_build_performed": False,
                "deployment_authorized": False, "generation_index_created": False,
                "campaign_admission": False, "dispatch_authorized": False,
                "query_invoked": False, "reserve_opened": False}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path, default=ROOT)
    parser.add_argument("--input-ref-manifest", required=True)
    parser.add_argument("--input-ref-manifest-sha256", required=True)
    parser.add_argument("--publish", action="store_true")
    parser.add_argument("--decision", help="root-authored publication review; required with --publish")
    args = parser.parse_args()
    root = args.root.resolve(strict=True)
    sys.path.insert(0, str(root / "python"))
    if args.publish:
        need(args.decision is not None, "ROOT_PUBLICATION_REVIEW_REQUIRED")
        result = publish(root, args.input_ref_manifest, args.input_ref_manifest_sha256, args.decision)
    else:
        need(args.decision is None, "DECISION_ONLY_ALLOWED_WITH_PUBLISH")
        import campaign
        with campaign.campaign_lock(root):
            result = verify_candidate(root, args.input_ref_manifest, args.input_ref_manifest_sha256)
    print(json.dumps(result, sort_keys=True, separators=(",", ":")))


if __name__ == "__main__":
    main()
