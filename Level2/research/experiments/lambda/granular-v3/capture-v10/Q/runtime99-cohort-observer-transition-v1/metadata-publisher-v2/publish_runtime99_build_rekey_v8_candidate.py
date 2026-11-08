"""Isolated V8 publisher candidate for a metadata-only runtime99 build rekey.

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
import tarfile
from types import SimpleNamespace
from pathlib import Path, PurePosixPath

ROOT = Path(__file__).resolve().parents[3]
PARENT_BUILD_SHA256 = "2731cf75f942e937a06d874f624c940b7031f5c4836ddde087cdb0d80fa04b3b"
GATE_REL = "python/current_native_qualification_transition.py"
SOURCE_DIR = "evidence/qualification/readiness-budget-epoch-v1/cell-cap-extension-three-cells-v1/controller-runtime99-cohort-observer-v1"
SOURCE_CANDIDATE_REL = SOURCE_DIR + "/source-transition-candidate-v3.json"
SOURCE_REVIEW_REL = SOURCE_DIR + "/source-transition-root-review-v3.json"
PUBLICATION_REVIEW_REL = "Q/runtime99-cohort-observer-transition-v1/metadata-publisher-v2/root-publication-review-v1.json"
CANONICAL_BUILD_REL = "evidence/build/manifest.json"
CANONICAL_PREDECESSOR_SHA256 = "60f33b3f881838e0a48f7b49b16196ee9ad334c72b77cdc113451d7af16d0648"
CANONICAL_PREDECESSOR_CLOSURE_REL = "Q/runtime99-source-delta-v1/package-v8-preservation-candidate/remote-closure-v8-candidate.json"
CANONICAL_PREDECESSOR_CLOSURE_SHA256 = "416fb627863202a8e40e0427d0d8b999d14a3fd6179d70a80b34263098188b62"
RUNTIME_PARENT_BUILD_REL = "evidence/build/history/manifest.json.2731cf75f942e937a06d874f624c940b7031f5c4836ddde087cdb0d80fa04b3b.json"
PREDECESSOR_SOURCE_FREEZE_SHA256 = "c0c072092a217efc6bf4edbcf8cbc90fcc6d0f4d18358edf190321114ae66e4c"
V4_VERIFIER_REL = "Q/runtime99-v8-controller-transition-v1/metadata-publisher/prepare_runtime99_build_rekey_v4.py"
V4_INPUT_MANIFEST_PREFIX = "Q/runtime99-cohort-observer-transition-v1/metadata-publisher-v2/"
HISTORICAL_REPLAY_HELPER_REL = "Q/runtime99-cohort-observer-transition-v1/metadata-publisher-v2/historical_predecessor_replay_v1.py"
HISTORICAL_REPLAY_HELPER_SHA256 = "2bac3036d58dd5ae6f524e1c29f9850b8853fcb003fe472769e13194a1792390"
V4_VERIFIER_SHA256 = "00c72a208184c211eb2e46408c8522cdeadb66c42e6c2bbcbbbef5fb4c345087"
V4_VERIFIER_BYTES = 32340
HISTORICAL_WIRE_REL = "Q/runtime99-cohort-observer-transition-v1/metadata-publisher-v1/publication_wire_v2.py"
HISTORICAL_WIRE_SHA256 = "50b23cb526b91321e3a3da1b94719e975b2bcfe991c20212ce81d8d3ca001260"
HISTORICAL_RESULT_REL = "evidence/actions/3ff4a3516b0647cfbb4b32ca55f9077a/runtime99-native-build-rekey-publication.json"
HISTORICAL_RESULT_SHA256 = "0b8e51f4a6e046a962c24a9444965c83f862df3c36633931f93c5e94c1a62b74"
HISTORICAL_TERMINAL_REL = "evidence/actions/3ff4a3516b0647cfbb4b32ca55f9077a/terminal.json"
HISTORICAL_TERMINAL_SHA256 = "c7801ed98876087503c320d678f8eae819a7d88cbf5a2b5893ec9f084a8a5d30"
HISTORICAL_INPUT_REL = "Q/runtime99-v8-controller-transition-v1/metadata-publisher/actual-input-refs-v1.json"
HISTORICAL_INPUT_SHA256 = "ec90c069f70bde47648844549e84f8c6a54d1469bfbde751b9f0387d88f0bc47"
V8_FINALIZER_REL = "Q/runtime99-source-delta-v1/package-v8-preservation-candidate/finalize_runtime99_source_package_v9_candidate.py"
V8_CLOSURE_REL = "Q/runtime99-source-delta-v1/package-v8-preservation-candidate/remote-closure-v8-candidate.json"
V8_ARCHIVE_REL = "Q/runtime99-source-delta-v1/package-v8-candidate/runtime99-source-delta-v8-candidate.tar.gz"
V9_PACKAGE_PREFIX = "Q/runtime99-source-delta-v1/package-v9-candidate/"
PUBLICATION_PROTOCOL_REL = "Q/runtime99-cohort-observer-transition-v1/metadata-publisher-v1/publication-protocol-v2.json"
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


def load_exact_module(path: Path, raw: bytes, name: str):
    """Execute the already-hashed source bytes, bypassing stale .pyc files."""
    spec = importlib.util.spec_from_file_location(name, path)
    need(spec is not None, "MODULE_SPEC:" + name)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    exec(compile(raw, str(path), "exec"), module.__dict__)
    return module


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


def validate_predecessor_chain(root: Path, baseline_refs: dict,
                               v8_parent: dict | None = None) -> dict:
    """Replay historical V4 evidence from immutable history and the V8 package."""
    helper_path, helper_raw = safe_path(root, HISTORICAL_REPLAY_HELPER_REL, 256 * 1024)
    need(sha(helper_raw) == HISTORICAL_REPLAY_HELPER_SHA256,
         "HISTORICAL_REPLAY_HELPER_PIN")
    helper = load_exact_module(helper_path, helper_raw, "runtime99_v8_historical_predecessor_replay")
    if v8_parent is None:
        v8_parent = validate_v8_predecessor_package(root)
    publisher_view = SimpleNamespace(**globals())
    return helper.validate_predecessor_chain(publisher_view, root, baseline_refs, v8_parent)


def validate_v8_predecessor_package(root: Path) -> dict:
    """Replay the retained V8 full-GET closure and rehydrated exact archive bytes."""
    finalizer_ref, _ = file_ref(root, V8_FINALIZER_REL, 2 * 1024 * 1024)
    closure_ref, closure_raw = file_ref(root, V8_CLOSURE_REL, 2 * 1024 * 1024)
    rehydration_rel = "Q/runtime99-cohort-observer-transition-v1/parent-archive-rehydration-v1/result.json"
    rehydration_ref, rehydration_raw = file_ref(root, rehydration_rel, 64 * 1024)
    rehydration = json.loads(rehydration_raw)
    need(rehydration.get("status") == "EXACT_PARENT_SOURCE_ARCHIVE_REHYDRATED_FULL_GET_VERIFIED"
         and rehydration.get("path") == "Q/runtime99-cohort-observer-transition-v1/parent-archive-rehydration-v1/runtime99-source-delta-v8-parent.tar.gz"
         and rehydration.get("get_requests") == 1 and rehydration.get("lambda_calls") == 0
         and rehydration.get("source_or_gate_mutation") is False
         and rehydration.get("reserve_access") is False,
         "V8_REHYDRATION_RECEIPT")
    archive_hash_ref, _archive_prefix = hash_file(root, rehydration["path"], 192 * 1024 * 1024)
    archive_ref = {key: archive_hash_ref[key] for key in ("path", "bytes", "sha256")}
    closure = json.loads(closure_raw)
    source = closure.get("source_archive", {})
    expected = validate_v8_closure_binding(closure, archive_ref, rehydration)
    # Reopen the exact recovered gzip archive and replay names, type, modes,
    # lengths and SHA-256s against the independently retained member audit.
    # The archive bytes are streamed; no second 100 MiB copy is made.
    path = root / archive_ref["path"]
    expected_by_name = {row["archive_member"]: row for row in expected}
    seen = set()
    raw_total = 0
    with tarfile.open(path, mode="r:gz") as tf:
        infos = tf.getmembers()
        need(len(infos) == 102, "V8_PREDECESSOR_TAR_MEMBER_COUNT")
        for info in infos:
            name = info.name
            row = expected_by_name.get(name)
            need(row is not None and name not in seen and info.isfile() and not info.issym()
                 and not info.islnk() and not info.isdev(), "V8_PREDECESSOR_TAR_MEMBER:" + name)
            need(info.size == row["bytes"] and (info.mode & 0o777) == row["mode"],
                 "V8_PREDECESSOR_TAR_MODE_SIZE:" + name)
            stream = tf.extractfile(info)
            need(stream is not None, "V8_PREDECESSOR_TAR_STREAM:" + name)
            digest = hashlib.sha256()
            count = 0
            while True:
                chunk = stream.read(1024 * 1024)
                if not chunk:
                    break
                count += len(chunk)
                raw_total += len(chunk)
                need(count <= 256 * 1024 * 1024 and raw_total <= 384 * 1024 * 1024,
                     "V8_PREDECESSOR_TAR_RAW_CAP")
                digest.update(chunk)
            need(count == row["bytes"] and digest.hexdigest() == row["sha256"],
                 "V8_PREDECESSOR_TAR_HASH:" + name)
            seen.add(name)
    need(seen == set(expected_by_name) and raw_total == source["raw_bytes"],
         "V8_PREDECESSOR_TAR_MEMBER_SET")
    return {"closure_ref": closure_ref, "archive_ref": archive_ref,
            "finalizer_ref": finalizer_ref, "rehydration_ref": rehydration_ref,
            "member_count": len(expected), "full_get_objects": 6,
            "raw_bytes": raw_total}


def validate_immediate_controller_parent(root: Path, refs: dict) -> tuple[dict, dict]:
    """Verify the exact pretransition 75d/60f bodies and current build pointer."""
    expected = {
        "source_freeze_ref": {"path": "Q/runtime99-cohort-observer-transition-v1/pretransition-snapshots-v1/evidence/source/freeze.json", "bytes": 15147700, "sha256": "75d130aaabf943daea8c538c73a16621614b09708033547e886d8322f39df8c5"},
        "build_manifest_ref": {"path": "Q/runtime99-cohort-observer-transition-v1/pretransition-snapshots-v1/evidence/build/manifest.json", "bytes": 12278, "sha256": CANONICAL_PREDECESSOR_SHA256},
    }
    need(isinstance(refs, dict) and refs == expected, "IMMEDIATE_CONTROLLER_PARENT_PIN")
    for label, ref in refs.items():
        actual, _ = file_ref(root, ref["path"], 32 * 1024 * 1024)
        need(actual == ref, "IMMEDIATE_CONTROLLER_PARENT_SNAPSHOT:" + label)
    current_build_ref, current_build_raw = file_ref(root, CANONICAL_BUILD_REL, BUILD_LIMIT)
    need(current_build_ref["bytes"] == expected["build_manifest_ref"]["bytes"]
         and current_build_ref["sha256"] == expected["build_manifest_ref"]["sha256"],
         "CURRENT_CONTROLLER_BUILD_PREIMAGE")
    current_build = json.loads(current_build_raw)
    native_parent_ref, native_parent_raw = file_ref(root, RUNTIME_PARENT_BUILD_REL, BUILD_LIMIT)
    native_parent = json.loads(native_parent_raw)
    need(native_parent_ref["sha256"] == PARENT_BUILD_SHA256
         and current_build.get("previous_build_manifest_sha256") == PARENT_BUILD_SHA256
         and current_build.get("controller_transition", {}).get("parent_build_sha256") == PARENT_BUILD_SHA256,
         "CURRENT_BUILD_NATIVE_PARENT_BINDING")
    return expected, {"current_build_ref": current_build_ref,
                      "native_parent_ref": native_parent_ref}


def validate_v8_closure_binding(closure: dict, archive_ref: dict,
                                rehydration: dict) -> list[dict]:
    source = closure.get("source_archive", {}) if isinstance(closure, dict) else {}
    need(closure.get("schema") == "runtime99-source-package-v8-remote-closure-candidate-v1"
         and closure.get("status") == "V8_SOURCE_PACKAGE_AND_SIX_OBJECTS_FULL_GET_VERIFIED_NOT_FULL_QUALIFICATION"
         and source.get("full_get_sha256_verified") is True
         and source.get("bytes") == archive_ref.get("bytes")
         and source.get("sha256") == archive_ref.get("sha256")
         and source.get("member_audit", {}).get("member_count") == 102,
         "V8_PREDECESSOR_REMOTE_CLOSURE")
    need(archive_ref == {"path": rehydration.get("path"), "bytes": source.get("bytes"),
                         "sha256": source.get("sha256")}
         and archive_ref == {"path": rehydration.get("path"), "bytes": rehydration.get("bytes"),
                             "sha256": rehydration.get("sha256")},
         "V8_PREDECESSOR_REHYDRATED_ARCHIVE_IDENTITY")
    members = source.get("member_audit", {}).get("members", [])
    need(len(members) == 102 and all(row.get("verified") is True for row in members),
         "V8_PREDECESSOR_MEMBER_CLOSURE")
    objects = closure.get("objects", [])
    counts = closure.get("request_counts", {})
    need(len(objects) == 6 and counts.get("object_count") == 6
         and counts.get("complete_get_attempts") == 6
         and counts.get("conditional_put_attempts") == 6,
         "V8_PREDECESSOR_OBJECT_COUNTS")
    for i, obj in enumerate(objects):
        get = obj.get("get", {})
        need(obj.get("status") == "FULL_GET_SHA256_VERIFIED"
             and get.get("http_status") == 200
             and get.get("body_bytes") == obj.get("bytes")
             and get.get("body_sha256") == obj.get("sha256"),
             "V8_PREDECESSOR_OBJECT_GET:" + str(i))
    for flag in ("campaign_admission", "deployment_authorized", "dispatch_authorized",
                 "full_qualification_claim", "query_invoked", "lambda_invoked", "reserve_access"):
        if flag in closure:
            need(closure[flag] is False, "V8_PREDECESSOR_AUTHORITY:" + flag)
    return members


def load_gate(root: Path):
    path, raw = safe_path(root, GATE_REL, 2 * 1024 * 1024)
    return load_exact_module(path, raw, "runtime99_build_rekey_gate"), raw


def expected_three_field_rekey(native_parent: dict, successor_freeze_sha256: str,
                                authority_sha256: str) -> dict:
    need(isinstance(native_parent, dict), "NATIVE_PARENT_NOT_OBJECT")
    need(isinstance(successor_freeze_sha256, str) and len(successor_freeze_sha256) == 64,
         "SUCCESSOR_FREEZE_SHA_SCHEMA")
    need(isinstance(authority_sha256, str) and len(authority_sha256) == 64,
         "AUTHORITY_SHA_SCHEMA")
    expected = dict(native_parent)
    expected["source_freeze_sha256"] = successor_freeze_sha256
    expected["previous_build_manifest_sha256"] = PARENT_BUILD_SHA256
    expected["controller_transition"] = {
        "authority_sha256": authority_sha256,
        "parent_build_sha256": PARENT_BUILD_SHA256,
    }
    return expected


def validate_exact_rekey(build_raw: bytes, build_candidate: dict, native_parent: dict,
                         successor_freeze_sha256: str, authority_sha256: str) -> None:
    expected = expected_three_field_rekey(native_parent, successor_freeze_sha256, authority_sha256)
    need(build_candidate == expected, "BUILD_NOT_EXACT_THREE_FIELD_REKEY")
    need(set(build_candidate) == set(native_parent) | {"previous_build_manifest_sha256", "controller_transition"},
         "BUILD_KEYSET_NOT_EXACT_REKEY")
    from actions import json_bytes
    need(build_raw == json_bytes(build_candidate), "BUILD_CANDIDATE_NOT_CANONICAL_JSON")


def load_v4_manifest(root: Path, manifest_rel: str, manifest_sha: str):
    need(manifest_rel.startswith(V4_INPUT_MANIFEST_PREFIX), "V4_INPUT_MANIFEST_PATH")
    manifest_ref, manifest_raw = checked_ref(root, manifest_rel, manifest_sha, 128 * 1024)
    try:
        manifest = json.loads(manifest_raw)
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise RekeyError("V4_INPUT_MANIFEST_INVALID") from None
    need(manifest.get("schema") == "runtime99-build-rekey-v4-input-ref-manifest-v1"
         and manifest.get("status") == "ROOT_REVIEWED_RUNTIME99_BUILD_REKEY_V4_INPUT_REFS"
         and manifest.get("reviewed_by") == "root"
         and manifest.get("campaign_id") == "lambda-granular-v3-capture-r10",
         "V4_INPUT_MANIFEST_NOT_REVIEWED")
    for field in ("campaign_admission", "deployment_authorized", "dispatch_authorized",
                  "query_invoked", "reserve_opened"):
        need(manifest.get(field) is False, "V4_INPUT_MANIFEST_FLAG:" + field)
    return manifest_ref, manifest


def verify_candidate(root: Path, manifest_rel: str, manifest_sha: str) -> dict:
    root = root.resolve(strict=True)
    manifest_ref, input_manifest = load_v4_manifest(root, manifest_rel, manifest_sha)
    verifier_path, verifier_raw = safe_path(root, V4_VERIFIER_REL, 2 * 1024 * 1024)
    v4 = load_exact_module(verifier_path, verifier_raw, "runtime99_build_rekey_v4_verifier")
    # The V4 verifier's public verify() selector is pinned to the old V2/C0
    # source namespace. Reuse only its historical parent replay below; the new
    # V3 source gate and refs are replayed directly from the actual current tree.
    refs = input_manifest.get("successor")
    baseline = input_manifest.get("baseline")
    need(isinstance(refs, dict) and set(refs) == {
        "source_freeze", "source_contract", "source_candidate", "source_review", "strict_source_result", "build_candidate"},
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

    v8_parent = validate_v8_predecessor_package(root)
    predecessor = validate_predecessor_chain(root, baseline, v8_parent)
    current_ref, _current_raw = file_ref(root, CANONICAL_BUILD_REL, BUILD_LIMIT)
    runtime_parent_ref, runtime_parent_raw = file_ref(root, RUNTIME_PARENT_BUILD_REL, BUILD_LIMIT)
    closure_ref, _closure_raw = file_ref(root, CANONICAL_PREDECESSOR_CLOSURE_REL, BUILD_LIMIT)
    runtime_parent = json.loads(runtime_parent_raw)
    # The V4 replay is historical lineage (C0/38aa/V6). The immediate
    # pre-publication controller parent is independently pinned at 75d/60f;
    # the immutable deployed native parent remains 99a0/2731.
    immediate = input_manifest.get("immediate_controller_parent")
    need(isinstance(immediate, dict) and set(immediate) == {"source_freeze_ref", "build_manifest_ref"},
         "IMMEDIATE_CONTROLLER_PARENT_REFS")
    expected_immediate, immediate_replay = validate_immediate_controller_parent(root, immediate)
    need(current_ref == immediate_replay["current_build_ref"]
         and runtime_parent_ref == predecessor["immutable_native_parent_ref"]
         and closure_ref == v8_parent["closure_ref"],
         "PREDECESSOR_REF_REPLAY_MISMATCH")
    native_artifact_refs = actual_native_artifacts(root, runtime_parent)
    validate_exact_rekey(build_raw, build_candidate, runtime_parent,
                         successor["source_freeze_sha256"], gate.RUNTIME99_SOURCE_AUTHORITY_SHA256)
    for field in gate.NATIVE_FIELDS:
        need(build_candidate.get(field) == runtime_parent.get(field), "NATIVE_FIELD_CHANGED:" + field)
    need(build_candidate.get("lambda_dir") == runtime_parent.get("lambda_dir")
         and build_candidate.get("worker_package_path") == runtime_parent.get("worker_package_path")
         and build_candidate.get("telemetry_layer_path") == runtime_parent.get("telemetry_layer_path"),
         "NATIVE_ARTIFACT_PATH_CHANGED")
    actual_v4_verifier_ref, _ = file_ref(root, V4_VERIFIER_REL, 2 * 1024 * 1024)
    return {
        "status": "RUNTIME99_NATIVE_PRESERVING_BUILD_REKEY_READY_NOT_PUBLISHED",
        "input_manifest_ref": manifest_ref,
        "v4_preflight_verifier_ref": actual_v4_verifier_ref,
        "v4_preflight_status": "HISTORICAL_PARENT_REPLAY_ONLY",
        "build_candidate_ref": build_ref,
        "source_freeze_ref": freeze_ref,
        "source_contract_ref": refs["source_contract"],
        "source_candidate_ref": source_candidate_ref,
        "source_transition_review_ref": source_review_ref,
        "strict_source_result_ref": source_result_ref,
        "publisher_ref": file_ref(root, Path(__file__).resolve().relative_to(root).as_posix(),
                                   256 * 1024)[0],
        "runtime_parent_build_ref": runtime_parent_ref,
        "canonical_predecessor_build_ref": current_ref,
        # The predecessor closure is the already full-GET-verified V8 package.
        # The V4 verifier's V6 composite remains separately recorded inside the
        # baseline replay and is not relabeled as the publication predecessor.
        "predecessor_closure_ref": v8_parent["closure_ref"],
        "predecessor_history_destination": "evidence/build/history/manifest.json." + CANONICAL_PREDECESSOR_SHA256 + ".json",
        "successor_source_freeze_sha256": successor["source_freeze_sha256"],
        "successor_build_manifest_sha256": build_ref["sha256"],
        "strict_gate_status": strict["status"],
        "strict_gate_binding": binding,
        "predecessor_validation": predecessor,
        "immediate_controller_parent": expected_immediate,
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
            "schema": "runtime99-native-preserving-build-rekey-publication-v4",
            "status": "ROOT_REVIEWED_RUNTIME99_NATIVE_PRESERVING_BUILD_REKEY_WITH_V8_PREDECESSOR_CLOSURE",
            "reviewed_by": "root",
            "input_manifest_ref": prepared["input_manifest_ref"],
            "v4_preflight_verifier_ref": prepared["v4_preflight_verifier_ref"],
            "build_candidate_ref": prepared["build_candidate_ref"],
            "source_freeze_ref": prepared["source_freeze_ref"],
            "source_contract_ref": prepared["source_contract_ref"],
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
                "v4_preflight_verifier_ref": current["v4_preflight_verifier_ref"],
                "publisher_ref": current["publisher_ref"],
                "source_candidate_ref": current["source_candidate_ref"],
                "source_contract_ref": current["source_contract_ref"],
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
                    "artifact_paths": [str(target), str(output)]}

        manifest_raw = safe_path(root, manifest_rel, 128 * 1024)[1]
        successor_refs = json.loads(manifest_raw)["successor"]
        refs = {manifest_rel, decision_rel, V4_VERIFIER_REL, CANONICAL_PREDECESSOR_CLOSURE_REL,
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
            root, "runtime99-native-build-rekey-v4", argv, body,
            inputs=[root / rel for rel in sorted(refs)],
            why="Publish only the root-reviewed runtime99 controller build rekey; preserve the immediate 75d/60f controller parent and the full-GET-verified V8 predecessor closure, derive metadata from immutable runtime99 build 2731, and preserve all five native artifact bodies. No compilation, deployment, index creation, or query dispatch.")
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
