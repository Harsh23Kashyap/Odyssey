"""Isolated publisher candidate for a metadata-only runtime99 build rekey.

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
PUBLICATION_REVIEW_REL = "Q/runtime99-native-build-rekey-v2/root-publication-review-v1.json"
CANONICAL_BUILD_REL = "evidence/build/manifest.json"
CANONICAL_PREDECESSOR_SHA256 = "49420951b6d9fc65386337fc03269bebefb1cc0ecadcc286d39e69635a63caf1"
CANONICAL_PREDECESSOR_CLOSURE_REL = "Q/runtime99-source-delta-v1/composite-remote-closure-v4.json"
CANONICAL_PREDECESSOR_CLOSURE_SHA256 = "5fb4f118e1285911e7be559ce786ed0ab46b9c0cc63a0e0425c614944e4b7667"
PREDECESSOR_CANDIDATE_REL = "Q/runtime99-native-build-rekey-v1/canonical-predecessor-preservation-candidate-v2.json"
PREDECESSOR_CANDIDATE_SHA256 = "1db55a7035dd0fb4736e862c680bbced774a24ebb46355a298912d74d34680f7"
RUNTIME_PARENT_BUILD_REL = "evidence/build/history/manifest.json.2731cf75f942e937a06d874f624c940b7031f5c4836ddde087cdb0d80fa04b3b.json"
V18_SOURCE_FREEZE_SHA256 = "a4e62859da4a348e8545dea37e828e1d2c9d782ae6d436412480d91dfbb9672c"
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


def validate_predecessor_chain(current_ref: dict, current_raw: bytes,
                               runtime_parent_ref: dict, runtime_parent_raw: bytes,
                               closure_ref: dict, closure_raw: bytes,
                               candidate_ref: dict, candidate_raw: bytes,
                               successor_freeze_ref: dict,
                               successor_build_ref: dict) -> dict:
    """Validate V18 as the active predecessor, distinct from the runtime99 rekey parent."""
    need(current_ref == {"path": CANONICAL_BUILD_REL, "bytes": len(current_raw),
                         "sha256": CANONICAL_PREDECESSOR_SHA256}
         and sha(current_raw) == CANONICAL_PREDECESSOR_SHA256,
         "CANONICAL_PREDECESSOR_IDENTITY")
    need(runtime_parent_ref == {"path": RUNTIME_PARENT_BUILD_REL,
                                "bytes": len(runtime_parent_raw),
                                "sha256": PARENT_BUILD_SHA256}
         and sha(runtime_parent_raw) == PARENT_BUILD_SHA256,
         "RUNTIME_PARENT_BUILD_IDENTITY")
    need(closure_ref == {"path": CANONICAL_PREDECESSOR_CLOSURE_REL,
                         "bytes": len(closure_raw),
                         "sha256": CANONICAL_PREDECESSOR_CLOSURE_SHA256}
         and sha(closure_raw) == CANONICAL_PREDECESSOR_CLOSURE_SHA256,
         "PREDECESSOR_REMOTE_CLOSURE_IDENTITY")
    need(candidate_ref == {"path": PREDECESSOR_CANDIDATE_REL,
                           "bytes": len(candidate_raw),
                           "sha256": PREDECESSOR_CANDIDATE_SHA256}
         and sha(candidate_raw) == PREDECESSOR_CANDIDATE_SHA256,
         "PREDECESSOR_CANDIDATE_IDENTITY")

    current = json.loads(current_raw)
    runtime_parent = json.loads(runtime_parent_raw)
    closure = json.loads(closure_raw)
    candidate = json.loads(candidate_raw)
    need(current.get("source_freeze_sha256") == V18_SOURCE_FREEZE_SHA256
         and current.get("previous_build_manifest_sha256") == PARENT_BUILD_SHA256
         and current.get("controller_transition") == {
             "authority_sha256": "335eef2895f713f0f1365522ac0fb59bb02d9397153b52c43d1ece43148a53bd",
             "parent_build_sha256": PARENT_BUILD_SHA256,
         }, "CANONICAL_PREDECESSOR_LINEAGE")
    need(runtime_parent.get("source_freeze_sha256") == "99a0fdc081f4435d23820418dc2d0b8ba85c9f2a2e208ce276e8dc2f0078b084",
         "RUNTIME_PARENT_FREEZE")
    need(all(current.get(field) == runtime_parent.get(field) for field in NATIVE_FIELDS),
         "PREDECESSOR_NATIVE_FIELDS_DIVERGED")

    need(closure.get("schema") == "runtime99-source-package-remote-closure-v4"
         and closure.get("status") == "SOURCE_PACKAGE_AND_SIX_SIDECARS_FULL_GET_VERIFIED_NOT_FULL_QUALIFICATION"
         and closure.get("source_freeze_sha256") == V18_SOURCE_FREEZE_SHA256
         and closure.get("build_manifest_sha256") == CANONICAL_PREDECESSOR_SHA256
         and closure.get("full_qualification_claim") is False
         and closure.get("lambda_invoked") is False
         and closure.get("deployment_authorized") is False
         and closure.get("campaign_admission") is False
         and closure.get("reserve_access") is False,
         "PREDECESSOR_CLOSURE_BINDING")
    archive = closure.get("source_archive")
    need(isinstance(archive, dict) and archive.get("full_get_sha256_verified") is True,
         "PREDECESSOR_ARCHIVE_FULL_GET")
    objects = closure.get("objects")
    need(isinstance(objects, list) and len(objects) == 6, "PREDECESSOR_SIDECAR_COUNT")
    for obj in objects:
        get = obj.get("get", {})
        need(obj.get("status") == "FULL_GET_SHA256_VERIFIED"
             and type(obj.get("bytes")) is int and isinstance(obj.get("sha256"), str)
             and get.get("http_status") == 200
             and get.get("body_bytes") == obj.get("bytes")
             and get.get("body_sha256") == obj.get("sha256"),
             "PREDECESSOR_SIDECAR_FULL_GET")
    member_audit = archive.get("nested_member_audit", {})
    members = member_audit.get("members")
    need(member_audit.get("status") == "ALL_33_NESTED_SOURCE_MEMBERS_VERIFIED"
         and member_audit.get("member_count") == 33 and isinstance(members, list)
         and len(members) == 33 and all(row.get("verified") is True for row in members),
         "PREDECESSOR_MEMBER_AUDIT")
    by_member = {row.get("archive_member"): row for row in members}
    need(by_member.get("proofs/evidence/build/manifest.json", {}).get("sha256") == CANONICAL_PREDECESSOR_SHA256
         and by_member.get("proofs/evidence/build/manifest.json", {}).get("bytes") == len(current_raw)
         and by_member.get("controls/evidence/source/freeze.json", {}).get("sha256") == V18_SOURCE_FREEZE_SHA256,
         "PREDECESSOR_MEMBERS_BIND_BUILD_AND_FREEZE")

    expected_candidate = {
        "runtime_parent_build_ref": runtime_parent_ref,
        "canonical_predecessor_to_supersede_ref": current_ref,
        "canonical_predecessor_remote_closure_ref": closure_ref,
        "successor_source_freeze_ref": successor_freeze_ref,
        "successor_build_candidate_ref": successor_build_ref,
    }
    need(candidate.get("schema") == "runtime99-canonical-build-predecessor-preservation-candidate-v2"
         and candidate.get("status") == "PRESERVATION_CANDIDATE_NOT_ROOT_REVIEWED_NOT_PUBLISHED"
         and all(candidate.get(key) == value for key, value in expected_candidate.items()),
         "PREDECESSOR_CANDIDATE_BINDING")
    return {"runtime_parent_build_ref": runtime_parent_ref,
            "canonical_predecessor_ref": current_ref,
            "predecessor_closure_ref": closure_ref,
            "predecessor_candidate_ref": candidate_ref,
            "native_fields": list(NATIVE_FIELDS)}


def load_gate(root: Path):
    path, raw = safe_path(root, GATE_REL, 2 * 1024 * 1024)
    spec = importlib.util.spec_from_file_location("runtime99_build_rekey_gate", path)
    need(spec is not None and spec.loader is not None, "GATE_IMPORT")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module, raw


def verify_candidate(root: Path, build_rel: str, build_sha: str,
                     review_rel: str, review_sha: str) -> dict:
    root = root.resolve(strict=True)
    need(build_rel != CANONICAL_BUILD_REL, "BUILD_CANDIDATE_CANNOT_BE_CANONICAL")
    build_ref, build_raw = checked_ref(root, build_rel, build_sha, BUILD_LIMIT)
    source_review_ref, source_review_raw = checked_ref(root, review_rel, review_sha, 2 * 1024 * 1024)
    need(review_rel == SOURCE_REVIEW_REL, "SOURCE_REVIEW_PATH_MISMATCH")
    build_candidate = json.loads(build_raw)
    source_review = json.loads(source_review_raw)

    import campaign
    campaign.require_verified_sources(root)
    need(campaign.gate_is_current(root, "verify-local"), "VERIFY_LOCAL_NOT_CURRENT")
    need(campaign.gate_is_current(root, "freeze-source"), "SOURCE_FREEZE_NOT_CURRENT")

    gate, _ = load_gate(root)
    allocation = json.loads((root / "config/telemetry-allocation-contract-v2.json").read_bytes())
    result = gate.verify(root, allocation)
    need(result.get("status") == "QUALIFIED_NATIVE_RUNTIME99_CONTROLLER_SOURCE_TRANSITION"
         and result.get("campaign_admission") is False
         and result.get("deployment_authorized") is False
         and result.get("scientific_qualification_reuse") is False,
         "STRICT_SOURCE_GATE_NOT_QUALIFIED")
    binding = result.get("binding")
    need(isinstance(binding, dict)
         and binding.get("status") == "RUNTIME99_CONTROLLER_SOURCE_TRANSITION_VERIFIED_NOT_ADMISSION",
         "STRICT_SOURCE_GATE_BINDING")

    gate_review_ref, gate_review_raw = file_ref(root, gate.RUNTIME99_SOURCE_REVIEW_PATH, 2 * 1024 * 1024)
    need(gate_review_ref == source_review_ref and gate_review_raw == source_review_raw,
         "SOURCE_REVIEW_REF_NOT_GATE_REVIEW")
    source_candidate_ref, source_candidate_raw = file_ref(root, gate.RUNTIME99_SOURCE_CANDIDATE_PATH,
                                                         2 * 1024 * 1024)
    source_candidate = json.loads(source_candidate_raw)
    need(source_candidate.get("successor_build_ref") == build_ref,
         "BUILD_REF_NOT_SOURCE_CANDIDATE_BUILD")
    need(source_review.get("candidate_ref") == source_candidate_ref
         and source_review.get("successor_build_ref") == build_ref,
         "SOURCE_REVIEW_BUILD_BINDING")
    need(binding.get("source_review_ref") == source_review_ref,
         "STRICT_GATE_REVIEW_REF")
    successor = binding.get("successor")
    need(isinstance(successor, dict)
         and successor.get("source_freeze_sha256") == source_candidate.get("successor_freeze_ref", {}).get("sha256")
         and successor.get("build_manifest_sha256") == build_ref["sha256"],
         "STRICT_GATE_SUCCESSOR_BINDING")

    current_ref, current_raw = file_ref(root, CANONICAL_BUILD_REL, BUILD_LIMIT)
    runtime_parent_ref, runtime_parent_raw = file_ref(root, RUNTIME_PARENT_BUILD_REL, BUILD_LIMIT)
    closure_ref, closure_raw = checked_ref(root, CANONICAL_PREDECESSOR_CLOSURE_REL,
                                           CANONICAL_PREDECESSOR_CLOSURE_SHA256, 4 * 1024 * 1024)
    predecessor_candidate_ref, predecessor_candidate_raw = checked_ref(
        root, PREDECESSOR_CANDIDATE_REL, PREDECESSOR_CANDIDATE_SHA256, 128 * 1024)
    runtime_parent = json.loads(runtime_parent_raw)
    predecessor_refs = validate_predecessor_chain(
        current_ref, current_raw, runtime_parent_ref, runtime_parent_raw,
        closure_ref, closure_raw, predecessor_candidate_ref, predecessor_candidate_raw,
        source_candidate["successor_freeze_ref"], build_ref)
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

    return {
        "status": "RUNTIME99_NATIVE_PRESERVING_BUILD_REKEY_READY_NOT_PUBLISHED",
        "build_candidate_ref": build_ref,
        "source_candidate_ref": source_candidate_ref,
        "source_transition_review_ref": source_review_ref,
        "publisher_ref": file_ref(root, Path(__file__).resolve().relative_to(root).as_posix(),
                                   256 * 1024)[0],
        "runtime_parent_build_ref": runtime_parent_ref,
        "canonical_predecessor_build_ref": current_ref,
        "predecessor_closure_ref": closure_ref,
        "predecessor_preservation_candidate_ref": predecessor_candidate_ref,
        "predecessor_history_destination": "evidence/build/history/manifest.json." + CANONICAL_PREDECESSOR_SHA256 + ".json",
        "successor_source_freeze_sha256": successor["source_freeze_sha256"],
        "successor_build_manifest_sha256": build_ref["sha256"],
        "strict_gate_status": result["status"],
        "strict_gate_binding": binding,
        "predecessor_validation": predecessor_refs,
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


def publish(root: Path, build_rel: str, build_sha: str,
            review_rel: str, review_sha: str, decision_rel: str) -> dict:
    root = root.resolve(strict=True)
    need(decision_rel == PUBLICATION_REVIEW_REL, "PUBLICATION_REVIEW_PATH")
    import campaign
    from actions import run_action

    with campaign.campaign_lock(root):
        prepared = verify_candidate(root, build_rel, build_sha, review_rel, review_sha)
        decision_ref, decision_raw = file_ref(root, decision_rel, 256 * 1024)
        decision = json.loads(decision_raw)
        expected = {
            "schema": "runtime99-native-preserving-build-rekey-publication-v2",
            "status": "ROOT_REVIEWED_RUNTIME99_NATIVE_PRESERVING_BUILD_REKEY_WITH_V18_PREDECESSOR_CLOSURE",
            "reviewed_by": "root",
            "build_candidate_ref": prepared["build_candidate_ref"],
            "source_candidate_ref": prepared["source_candidate_ref"],
            "source_transition_review_ref": prepared["source_transition_review_ref"],
            "publisher_ref": prepared["publisher_ref"],
            "runtime_parent_build_ref": prepared["runtime_parent_build_ref"],
            "canonical_predecessor_build_ref": prepared["canonical_predecessor_build_ref"],
            "predecessor_closure_ref": prepared["predecessor_closure_ref"],
            "predecessor_preservation_candidate_ref": prepared["predecessor_preservation_candidate_ref"],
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
            current = verify_candidate(root, build_rel, build_sha, review_rel, review_sha)
            target = root / CANONICAL_BUILD_REL
            need(sha(target.read_bytes()) == CANONICAL_PREDECESSOR_SHA256,
                 "CANONICAL_PREDECESSOR_CHANGED_BEFORE_PUBLISH")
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
                "source_candidate_ref": current["source_candidate_ref"],
                "source_transition_review_ref": current["source_transition_review_ref"],
                "publisher_ref": current["publisher_ref"],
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

        gate, _ = load_gate(root)
        strict = verify_candidate(root, build_rel, build_sha, review_rel, review_sha)
        refs = {build_rel, review_rel, decision_rel, SOURCE_CANDIDATE_REL, GATE_REL,
                "config/telemetry-allocation-contract-v2.json", CANONICAL_BUILD_REL,
                "evidence/source/freeze.json", CANONICAL_PREDECESSOR_CLOSURE_REL,
                PREDECESSOR_CANDIDATE_REL, RUNTIME_PARENT_BUILD_REL}
        refs.add(strict["publisher_ref"]["path"])
        refs.update(row["path"] for row in strict["actual_native_artifacts"])
        refs.update(ref["path"] for ref in strict["strict_gate_binding"].get("proof_refs", []))
        refs.discard(CANONICAL_BUILD_REL)
        argv = [sys.executable, str(Path(__file__).resolve()), "--publish",
                "--build-candidate", build_rel, "--build-candidate-sha256", build_sha,
                "--source-review", review_rel, "--source-review-sha256", review_sha,
                "--decision", decision_rel]
        receipt = run_action(root, "runtime99-native-build-rekey-v2", argv, body,
                             inputs=[root / rel for rel in sorted(refs)],
        why="Publish the exact root-reviewed runtime99 controller build rekey; validate and supersede the fully preserved V18 canonical predecessor, derive metadata from immutable runtime99 build 2731, preserve native artifacts, with no compilation, deployment, index creation, or query dispatch.")
        campaign.mark_gate(root, "build", receipt)
        need(campaign.gate_is_current(root, "build"), "BUILD_GATE_NOT_CURRENT")
        return {"status": "RUNTIME99_CONTROLLER_REKEY_PUBLISHED_NOT_FRESH_NATIVE_BUILD",
                "action_id": receipt["action_id"], "fresh_native_build_performed": False,
                "deployment_authorized": False, "generation_index_created": False,
                "campaign_admission": False, "dispatch_authorized": False, "query_invoked": False}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path, default=ROOT)
    parser.add_argument("--build-candidate", required=True,
                        help="root-relative unpublished successor build manifest")
    parser.add_argument("--build-candidate-sha256", required=True)
    parser.add_argument("--source-review", required=True,
                        help="root-relative fixed source-transition review")
    parser.add_argument("--source-review-sha256", required=True)
    parser.add_argument("--publish", action="store_true")
    parser.add_argument("--decision",
                        help="root-authored publication decision; required with --publish")
    args = parser.parse_args()
    root = args.root.resolve(strict=True)
    sys.path.insert(0, str(root / "python"))
    if args.publish:
        need(args.decision is not None, "ROOT_PUBLICATION_REVIEW_REQUIRED")
        result = publish(root, args.build_candidate, args.build_candidate_sha256,
                         args.source_review, args.source_review_sha256, args.decision)
    else:
        need(args.decision is None, "DECISION_ONLY_ALLOWED_WITH_PUBLISH")
        import campaign
        with campaign.campaign_lock(root):
            result = verify_candidate(root, args.build_candidate, args.build_candidate_sha256,
                                      args.source_review, args.source_review_sha256)
    print(json.dumps(result, sort_keys=True, separators=(",", ":")))


if __name__ == "__main__":
    main()
