"""Prepare a bounded V9 source archive from root-reviewed exact references.

This Q-only tool performs local validation and deterministic packaging. It does
not call cloud services, alter canonical files, publish metadata, or authorize
deployment, admission, or dispatch.
"""
from __future__ import annotations

import argparse
import gzip
import hashlib
import io
import json
import os
import stat
import tarfile
from pathlib import Path, PurePosixPath

CAP = Path(__file__).resolve().parents[3]
DIR = "Q/runtime99-cohort-observer-transition-v1/source-package-v1"
INPUT_REL = DIR + "/package-input-manifest-v1.json"
OUTPUT_ARCHIVE = DIR + "/runtime99-source-delta-v9-candidate.tar.gz"
OUTPUT_MANIFEST = DIR + "/manifest-v9-candidate.json"
OUTPUT_AUDIT = DIR + "/local-audit-v9-candidate.json"
OUTPUT_DESCRIPTOR = DIR + "/descriptor-v9-candidate.json"
V8_ARCHIVE = "Q/runtime99-cohort-observer-transition-v1/parent-archive-rehydration-v1/runtime99-source-delta-v8-parent.tar.gz"
V8_PUBLISHER = "Q/runtime99-cohort-observer-transition-v1/metadata-publisher-v2/publish_runtime99_build_rekey_v8_candidate.py"
V8_REPLAY_HELPER = "Q/runtime99-cohort-observer-transition-v1/metadata-publisher-v2/historical_predecessor_replay_v1.py"
V8_CLOSURE = "Q/runtime99-source-delta-v1/package-v8-preservation-candidate/remote-closure-v8-candidate.json"
V8_FINALIZER = "Q/runtime99-source-delta-v1/package-v8-preservation-candidate/finalize_runtime99_source_package_v9_candidate.py"
NATIVE_PARENT = "evidence/build/history/manifest.json.2731cf75f942e937a06d874f624c940b7031f5c4836ddde087cdb0d80fa04b3b.json"
T01_PRETRANSITION_FREEZE = {"path": "Q/current-output-role-pretransition-source-bytes-v1/evidence/source/freeze.json", "bytes": 15145652, "sha256": "c0c072092a217efc6bf4edbcf8cbc90fcc6d0f4d18358edf190321114ae66e4c"}
T01_PRETRANSITION_RECEIPT = {"path": "Q/current-output-role-pretransition-source-bytes-v1/receipt-v1.json", "bytes": 1502, "sha256": "f2cd45994d73bf7cb0e5c98b2a7aedebeb71091e725bbf18a2e99b5a46aebe3b"}
MAX_FILE = 256 * 1024 * 1024
MAX_JSON = 4 * 1024 * 1024
MAX_RAW = 384 * 1024 * 1024
MAX_ARCHIVE = 192 * 1024 * 1024
MAX_MEMBERS = 384
DISK_FLOOR = 48 * 1024 * 1024 * 1024
DISK_MARGIN = 64 * 1024 * 1024
FALSE_FLAGS = ("campaign_admission", "deployment_authorized", "dispatch_authorized",
               "query_invoked", "reserve_opened", "lambda_invoked", "cloud_calls_performed")
NATIVE = {
    "worker_package": ("worker_package_path", "package_sha256", "native/worker-package.zip", 64 * 1024 * 1024, False),
    "telemetry_layer": ("telemetry_layer_path", "telemetry_layer_sha256", "native/telemetry-layer.zip", 64 * 1024 * 1024, False),
    "worker_elf": ("lambda_dir/bootstrap/bootstrap", "bootstrap_sha256", "native/bootstrap/bootstrap", 128 * 1024 * 1024, True),
    "helper_elf": ("lambda_dir/telemetry-extension/bootstrap", "extension_sha256", "native/telemetry-extension/bootstrap", 128 * 1024 * 1024, True),
    "launcher_elf": ("launcher_path", "launcher_sha256", "native/telemetry-limit-launcher", 64 * 1024 * 1024, True),
}
EXPECTED_NATIVE = {
    "package_sha256": "abb21034d154c6129e7dd73bfd63cc4e29f4f91759c0ac7245ac3daa375d1aad",
    "telemetry_layer_sha256": "eba0ae73fd2ec7a82d466fab5e705ae3e3a6ec94d5fdda2e679349fffe00224a",
    "bootstrap_sha256": "52069d3bb97e1eaca3722fbbcf03eac34f348957a03b76ac2199fa6c20807ccf",
    "extension_sha256": "180feaee2d1a6281c99b9fc7b3c1fb70f69eba0ae54220e0c84d263548703430",
    "launcher_sha256": "171b69ce291245c2585ee45546f4e2e77bdbced1dd27a58ad0c16190d269989b",
}


class PackageError(ValueError):
    pass


def need(value: bool, code: str) -> None:
    if not value:
        raise PackageError(code)


def sha(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def canonical(value: object) -> bytes:
    return (json.dumps(value, sort_keys=True, indent=2, ensure_ascii=False) + "\n").encode()


def safe_rel(rel: str) -> str:
    need(isinstance(rel, str) and rel and "\\" not in rel, "PATH_TYPE")
    pure = PurePosixPath(rel)
    need(not pure.is_absolute() and pure.as_posix() == rel
         and all(part not in ("", ".", "..") for part in pure.parts), "PATH_INVALID:" + str(rel))
    need(not ({part.casefold() for part in pure.parts} & {"reserve", "sealed", "sealed-reserve", "confirmation", "sealed-confirmation"}),
         "PATH_RESERVED:" + rel)
    return rel


def read_ref(root: Path, ref: dict, maximum: int = MAX_FILE) -> tuple[dict, bytes, int]:
    need(isinstance(ref, dict) and set(ref) == {"path", "bytes", "sha256"}, "REF_SHAPE")
    rel = safe_rel(ref["path"])
    path = root
    parts = PurePosixPath(rel).parts
    for i, part in enumerate(parts):
        path = path / part
        st = path.lstat()
        need(not stat.S_ISLNK(st.st_mode) and (i == len(parts) - 1 or stat.S_ISDIR(st.st_mode)), "REF_SYMLINK_OR_TYPE:" + rel)
    st = path.lstat()
    need(stat.S_ISREG(st.st_mode) and st.st_size <= maximum and st.st_size == ref["bytes"], "REF_SIZE_TYPE:" + rel)
    body = path.read_bytes()
    after = path.lstat()
    need(len(body) == st.st_size and sha(body) == ref["sha256"]
         and (st.st_dev, st.st_ino, st.st_mtime_ns) == (after.st_dev, after.st_ino, after.st_mtime_ns),
         "REF_BYTES_CHANGED:" + rel)
    return ref, body, stat.S_IMODE(st.st_mode)


def actual_ref(root: Path, rel: str, maximum: int = MAX_FILE) -> tuple[dict, bytes, int]:
    path = root / safe_rel(rel)
    st = path.lstat()
    need(stat.S_ISREG(st.st_mode) and not stat.S_ISLNK(st.st_mode) and st.st_size <= maximum, "FILE_TYPE_SIZE:" + rel)
    body = path.read_bytes()
    return {"path": rel, "bytes": len(body), "sha256": sha(body)}, body, stat.S_IMODE(st.st_mode)


def checked_json(root: Path, ref: dict, label: str, maximum: int = MAX_JSON) -> dict:
    _, raw, _ = read_ref(root, ref, maximum)
    try:
        obj = json.loads(raw)
    except (UnicodeError, json.JSONDecodeError) as exc:
        raise PackageError("JSON_INVALID:" + label) from exc
    need(isinstance(obj, dict), "JSON_OBJECT:" + label)
    return obj


def verify_v8(root: Path, refs: dict) -> tuple[dict, bytes, list[tuple[str, dict, bytes, int]]]:
    """Reuse the versioned V8 publisher's exact-byte predecessor replay."""
    module_ref, module_raw, _ = actual_ref(root, V8_PUBLISHER, 512 * 1024)
    module_ns: dict = {"__name__": "_v8_parent_verifier", "__file__": str(root / V8_PUBLISHER)}
    exec(compile(module_raw, str(root / V8_PUBLISHER), "exec"), module_ns)
    replay = module_ns["validate_v8_predecessor_package"](root)
    archive_ref = replay["archive_ref"]
    need(archive_ref["path"] == V8_ARCHIVE and replay["member_count"] == 102
         and replay["full_get_objects"] == 6, "V8_PARENT_REPLAY")
    fixed = (
        ("parent_v8_archive_ref", archive_ref),
        ("parent_v8_manifest_ref", {"path": "Q/runtime99-source-delta-v1/package-v8-candidate/manifest-v8-candidate.json", "bytes": 6060, "sha256": "fc5cc88e1b77b1779e4a16a2745fce6e2a348cae52c77fd36997c26aaf69c632"}),
        ("parent_v8_local_audit_ref", {"path": "Q/runtime99-source-delta-v1/package-v8-candidate/local-audit-v8-candidate.json", "bytes": 29618, "sha256": "75a10c47ce1a6a4f976514312cf5b7074c219c0855f9e9dd25159e8e8bc6f140"}),
        ("parent_v8_descriptor_ref", {"path": "Q/runtime99-source-delta-v1/package-v8-candidate/descriptor-v8-candidate.json", "bytes": 1109, "sha256": "5dd27d099f729c26cbc43d3308cf067281e4ecb22dd5bccb1d7926c2d0cab632"}),
        ("parent_v8_input_manifest_ref", {"path": "Q/runtime99-source-delta-v1/package-v8-inputs/root-reviewed-input-manifest-v1.json", "bytes": 35976, "sha256": "f34a372233d6de19aa19e258e2b58bb7a9c0fe6f5e4d01c8f3a70875b40b58b9"}),
        ("parent_v8_closure_ref", {"path": V8_CLOSURE, "bytes": 64984, "sha256": "416fb627863202a8e40e0427d0d8b999d14a3fd6179d70a80b34263098188b62"}),
        ("parent_v8_root_review_ref", {"path": "Q/runtime99-source-delta-v1/package-v8-preservation-candidate/root-s3-preservation-review-v8.json", "bytes": 3940, "sha256": "80cecbd8d735ad82783359fa374574342c85773283bd261d2e00ed650dd3dfa4"}),
    )
    v8_rows = []
    for key, expected in fixed:
        actual = refs.get(key)
        if key == "parent_v8_archive_ref":
            need(actual == expected, "V8_ARCHIVE_REHYDRATION_REF")
        else:
            read_ref(root, actual)
            need(actual == expected, "V8_PARENT_REF:" + key)
        role = key.removeprefix("parent_v8_")
        member = "proofs/v8-parent/runtime99-source-delta-v8-parent.tar.gz" if key == "parent_v8_archive_ref" else "proofs/v8-parent/" + role.replace("_", "-") + ".json"
        _, body, mode = read_ref(root, actual, 192 * 1024 * 1024)
        v8_rows.append((member, actual, body, mode))
    # Retain the exact publisher/finalizer sources that performed the closure replay.
    review_ref = refs["parent_v8_root_review_ref"]
    review = checked_json(root, review_ref, "v8-root-review")
    uploader_ref = review.get("uploader_ref")
    need(isinstance(uploader_ref, dict), "V8_UPLOADER_REF")
    v8_manifest = checked_json(root, refs["parent_v8_manifest_ref"], "v8-manifest")
    approved = review.get("approved_object_refs")
    need(review.get("schema") == "runtime99-source-package-v8-s3-preservation-review-v1"
         and review.get("status") == "ROOT_APPROVED_RUNTIME99_V8_SOURCE_PACKAGE_S3_PRESERVATION_ONLY"
         and review.get("campaign_admission") is False
         and review.get("deployment_authorized") is False
         and review.get("query_invoked") is False
         and review.get("reserve_access") is False
         and isinstance(approved, list) and len(approved) == 5,
         "V8_REVIEW_AUTHORITY_OR_OBJECTS")
    approved_by_path = {row.get("path"): row for row in approved if isinstance(row, dict)}
    need(len(approved_by_path) == 5, "V8_REVIEW_DUPLICATE_OBJECT")
    expected_v8_archive = v8_manifest.get("archive", {})
    archive_rows = [row for row in approved if isinstance(row, dict)
                    and PurePosixPath(row.get("path", "")).name == expected_v8_archive.get("path")]
    need(len(archive_rows) == 1, "V8_REVIEW_ARCHIVE_PATH")
    approved_archive = archive_rows[0]
    need(approved_archive.get("bytes") == archive_ref["bytes"]
         and approved_archive.get("sha256") == archive_ref["sha256"],
         "V8_REVIEW_ARCHIVE_REHYDRATION_IDENTITY")
    for key in ("parent_v8_manifest_ref", "parent_v8_local_audit_ref", "parent_v8_descriptor_ref"):
        row = refs[key]
        approved_row = approved_by_path.get(row["path"])
        need(approved_row is not None and approved_row.get("bytes") == row["bytes"]
             and approved_row.get("sha256") == row["sha256"], "V8_REVIEW_OBJECT:" + key)
    need(uploader_ref.get("path") in approved_by_path
         and approved_by_path[uploader_ref["path"]].get("sha256") == uploader_ref.get("sha256"),
         "V8_REVIEW_UPLOADER_BINDING")
    uref, ubody, umode = read_ref(root, uploader_ref)
    v8_rows.append(("proofs/v8-parent/uploader-source.py", uref, ubody, umode))
    for rel, member in ((V8_PUBLISHER, "proofs/v9-verification/v8-metadata-publisher.py"),
                        (V8_REPLAY_HELPER, "proofs/v9-verification/v8-historical-predecessor-replay.py"),
                        (V8_FINALIZER, "proofs/v8-parent/finalizer.py")):
        ref, body, mode = actual_ref(root, rel, 2 * 1024 * 1024)
        v8_rows.append((member, ref, body, mode))
    return module_ref, module_raw, v8_rows


def verify_native(root: Path, build: dict, rows: list[dict]) -> list[tuple[str, dict, bytes, int]]:
    need(isinstance(rows, list) and len(rows) == 5, "NATIVE_ROW_COUNT")
    lambda_dir = build.get("lambda_dir")
    need(isinstance(lambda_dir, str) and lambda_dir, "NATIVE_LAMBDA_DIR")
    expected_paths = {
        "worker_package": build.get("worker_package_path"),
        "telemetry_layer": build.get("telemetry_layer_path"),
        "worker_elf": lambda_dir + "/bootstrap/bootstrap",
        "helper_elf": lambda_dir + "/telemetry-extension/bootstrap",
        "launcher_elf": str(PurePosixPath(lambda_dir).parent / "telemetry-limit-launcher"),
    }
    by_role: dict[str, tuple[str, dict, bytes, int]] = {}
    for row in rows:
        need(isinstance(row, dict) and set(row) == {"role", "archive_member", "ref", "mode"}, "NATIVE_ROW")
        role = row["role"]
        need(role in NATIVE and role not in by_role, "NATIVE_ROLE")
        path_field, hash_field, member, maximum, elf = NATIVE[role]
        ref, body, mode = read_ref(root, row["ref"], maximum)
        need(ref["path"] == expected_paths[role] and row["archive_member"] == member
             and row["mode"] == mode and ref["sha256"] == build.get(hash_field) == EXPECTED_NATIVE[hash_field],
             "NATIVE_IDENTITY:" + role)
        if elf:
            need(body[:6] == b"\x7fELF\x02\x01" and int.from_bytes(body[18:20], "little") == 62,
                 "NATIVE_ELF_ID:" + role)
        else:
            need(body.startswith(b"PK\x03\x04"), "NATIVE_ZIP_ID:" + role)
        by_role[role] = (member, ref, body, mode)
    need(set(by_role) == set(NATIVE), "NATIVE_ROLE_SET")
    return [by_role[role] for role in NATIVE]


def verify_source_rows(root: Path, contract_ref: dict, contract: dict,
                       source_rows: list[dict]) -> list[tuple[str, dict, bytes, int]]:
    paths = contract.get("source_patch_paths")
    patch = contract.get("source_patch_map")
    files = contract.get("files")
    need(isinstance(paths, list) and paths == sorted(set(paths)) and len(paths) == 29
         and isinstance(patch, dict) and set(patch) == set(paths)
         and isinstance(files, list) and len(files) == 29, "SOURCE_PATCH_PATHS")
    expected_files = {row["path"]: row for row in files}
    need(isinstance(source_rows, list) and len(source_rows) == len(paths), "SOURCE_BODY_ROWS")
    by_path: dict[str, tuple[str, dict, bytes, int]] = {}
    for row in source_rows:
        need(isinstance(row, dict) and set(row) == {"path", "archive_member", "ref"}, "SOURCE_BODY_ROW")
        rel = row["path"]
        need(rel in patch and rel not in by_path and row["archive_member"] == "source-delta/v9/" + rel,
             "SOURCE_BODY_PATH:" + str(rel))
        ref, body, mode = read_ref(root, row["ref"])
        after = expected_files[rel].get("after", {})
        need(ref["path"] == rel and {"bytes": len(body), "sha256": sha(body), "mode": mode} == after
             and patch[rel].get("after") == {k: after[k] for k in ("bytes", "sha256")}, "SOURCE_AFTER_MISMATCH:" + rel)
        by_path[rel] = (row["archive_member"], ref, body, mode)
    need(set(by_path) == set(paths), "SOURCE_BODY_SET")
    return [by_path[rel] for rel in paths]


def add_rows(plan: list[dict], rows: list[tuple[str, dict, bytes, int]], kind: str) -> None:
    names = {row["archive_member"] for row in plan}
    for member, ref, body, mode in rows:
        safe_rel(member)
        need(member not in names and len(member.encode()) <= 99, "MEMBER_DUPLICATE_OR_LONG:" + member)
        names.add(member)
        plan.append({"archive_member": member, "source_ref": ref, "bytes": len(body),
                     "sha256": sha(body), "mode": mode, "body": body, "kind": kind})


def verify_archive(archive: bytes, expected: list[dict]) -> tuple[int, int]:
    by_name = {row["archive_member"]: row for row in expected}
    need(len(by_name) == len(expected) <= MAX_MEMBERS, "ARCHIVE_MEMBER_SET")
    seen: set[str] = set()
    total = 0
    try:
        with tarfile.open(fileobj=io.BytesIO(archive), mode="r:gz") as tf:
            for info in tf:
                name = safe_rel(info.name)
                need(name in by_name and name not in seen and info.isfile()
                     and not info.issym() and not info.islnk() and not info.isdev(), "ARCHIVE_MEMBER_TYPE:" + name)
                row = by_name[name]
                need(info.size == row["bytes"] and stat.S_IMODE(info.mode) == row["mode"], "ARCHIVE_MEMBER_MODE_SIZE:" + name)
                stream = tf.extractfile(info)
                need(stream is not None, "ARCHIVE_MEMBER_STREAM:" + name)
                h = hashlib.sha256()
                size = 0
                while True:
                    chunk = stream.read(1024 * 1024)
                    if not chunk:
                        break
                    size += len(chunk)
                    total += len(chunk)
                    need(size <= MAX_FILE and total <= MAX_RAW, "ARCHIVE_RAW_CAP")
                    h.update(chunk)
                need(size == row["bytes"] and h.hexdigest() == row["sha256"], "ARCHIVE_MEMBER_HASH:" + name)
                seen.add(name)
    except (OSError, tarfile.TarError, EOFError) as exc:
        raise PackageError("ARCHIVE_INVALID") from exc
    need(seen == set(by_name), "ARCHIVE_MEMBER_SET_MISMATCH")
    return len(seen), total


def build(root: Path, input_rel: str, input_sha: str, prepare: bool = False) -> dict:
    need(input_rel == INPUT_REL, "INPUT_PATH")
    input_ref, input_raw, _ = actual_ref(root, input_rel, MAX_JSON)
    need(input_ref["sha256"] == input_sha, "INPUT_SHA256")
    inp = json.loads(input_raw)
    need(inp.get("schema") == "runtime99-source-delta-v9-input-manifest-v1"
         and inp.get("status") == "ROOT_REVIEWED_SOURCE_PACKAGE_INPUTS_V9_NOT_ADMISSION"
         and inp.get("reviewed_by") == "root" and inp.get("campaign_id") == "lambda-granular-v3-capture-r10",
         "ROOT_INPUT_STATE")
    for flag in FALSE_FLAGS:
        if flag in inp:
            need(inp[flag] is False, "INPUT_AUTHORITY:" + flag)
    refs = inp.get("refs")
    if refs is None:
        ref_keys = (
            "source_contract_ref", "source_transition_candidate_ref", "source_transition_root_review_ref",
            "strict_source_result_ref", "successor_source_freeze_ref", "successor_build_candidate_ref",
            "parent_v8_archive_ref", "parent_v8_manifest_ref", "parent_v8_local_audit_ref",
            "parent_v8_descriptor_ref", "parent_v8_input_manifest_ref", "parent_v8_closure_ref",
            "parent_v8_root_review_ref", "t01_source_freeze_snapshot_ref",
            "t01_pretransition_snapshot_receipt_ref", "active_runtime_index_ref", "canonical_build_ref",
            "controller_source_build_snapshot_ref", "controller_source_freeze_snapshot_ref",
            "graph_pack_descriptor_ref", "graph_pack_root_decision_ref",
            "metadata_publication_protocol_ref", "metadata_publisher_input_manifest_ref",
            "metadata_publisher_source_ref", "metadata_publisher_root_review_ref", "metadata_preflight_result_ref",
            "metadata_publication_terminal_ref", "metadata_publication_result_ref",
        )
        refs = {key: inp.get(key) for key in ref_keys}
        for new_key, old_key in (
            ("metadata_publisher_input_manifest_ref", "publication_input_manifest_ref"),
            ("metadata_publisher_source_ref", "publication_source_ref"),
            ("metadata_publisher_root_review_ref", "publication_review_ref"),
            ("metadata_preflight_result_ref", "publication_preflight_ref"),
            ("metadata_publication_terminal_ref", "publication_terminal_ref"),
            ("metadata_publication_result_ref", "publication_result_ref"),
        ):
            if refs[new_key] is None:
                refs[new_key] = inp.get(old_key)
    need(isinstance(refs, dict), "INPUT_REFS")
    for key in ("parent_v8_archive_ref", "parent_v8_manifest_ref", "parent_v8_local_audit_ref",
                "parent_v8_descriptor_ref", "parent_v8_input_manifest_ref", "parent_v8_closure_ref",
                "parent_v8_root_review_ref"):
        need(inp.get(key) == refs.get(key), "V8_LINEAGE_INPUT_REF:" + key)
    v8_lineage = verify_v8(root, refs)
    t01_freeze_ref, t01_freeze_body, t01_freeze_mode = read_ref(root, refs.get("t01_source_freeze_snapshot_ref"), MAX_FILE)
    t01_receipt_ref, t01_receipt_body, t01_receipt_mode = read_ref(root, refs.get("t01_pretransition_snapshot_receipt_ref"), MAX_JSON)
    need(t01_freeze_ref == T01_PRETRANSITION_FREEZE and t01_receipt_ref == T01_PRETRANSITION_RECEIPT,
         "T01_PRETRANSITION_SNAPSHOT_IDENTITY")
    contract_ref, contract_raw, _ = read_ref(root, refs.get("source_contract_ref"), 4 * 1024 * 1024)
    contract = json.loads(contract_raw)
    need(contract.get("schema") == "runtime99-cohort-observer-source-contract-candidate-v1"
         and contract.get("status") == "COHORT_OBSERVER_SOURCE_CONTRACT_CANDIDATE_NOT_INSTALLED",
         "SOURCE_CONTRACT_SCHEMA_STATUS")
    candidate_ref, candidate_raw, _ = read_ref(root, refs.get("source_transition_candidate_ref"), MAX_JSON)
    review_ref, review_raw, _ = read_ref(root, refs.get("source_transition_root_review_ref"), MAX_JSON)
    strict_ref, strict_raw, _ = read_ref(root, refs.get("strict_source_result_ref"), MAX_JSON)
    freeze_ref, freeze_raw, _ = read_ref(root, refs.get("successor_source_freeze_ref"), MAX_FILE)
    candidate, review, strict = json.loads(candidate_raw), json.loads(review_raw), json.loads(strict_raw)
    freeze = json.loads(freeze_raw)
    source_paths = contract.get("source_patch_paths")
    source_patch = contract.get("source_patch_map")
    runtime_parent = contract.get("parent_runtime")
    need(candidate.get("schema") == "runtime99-controller-source-transition-candidate-v3"
         and candidate.get("status") == "RUNTIME99_CONTROLLER_SOURCE_TRANSITION_CANDIDATE_V3_NOT_ADMISSION"
         and candidate.get("source_contract_ref") == contract_ref
         and candidate.get("source_patch_paths") == source_paths
         and candidate.get("source_patch_map") == source_patch
         and candidate.get("runtime_parent") == runtime_parent
         and candidate.get("controller_source_parent") == contract.get("controller_source_parent")
         and candidate.get("successor_freeze_ref") == freeze_ref
         and candidate.get("successor_build_ref") == refs.get("successor_build_candidate_ref"),
         "SOURCE_CANDIDATE_BINDING")
    need(review.get("schema") == "native-readiness-epoch-source-review-v3"
         and review.get("status") == "ROOT_REVIEWED_NATIVE_READINESS_SOURCE_TRANSITION_V3"
         and review.get("candidate_ref") == candidate_ref
         and review.get("source_contract_ref") == contract_ref
         and review.get("successor_freeze_ref") == freeze_ref
         and review.get("successor_build_ref") == refs.get("successor_build_candidate_ref")
         and review.get("runtime_parent") == runtime_parent
         and review.get("controller_source_parent") == contract.get("controller_source_parent"),
         "SOURCE_REVIEW_BINDING")
    strict_binding = strict.get("binding")
    need(strict.get("status") == "QUALIFIED_NATIVE_RUNTIME99_CONTROLLER_SOURCE_TRANSITION"
         and isinstance(strict_binding, dict)
         and strict_binding.get("source_contract_ref") == contract_ref
         and strict_binding.get("source_candidate_ref") == candidate_ref
         and strict_binding.get("source_review_ref") == review_ref
         and strict_binding.get("source_patch_paths") == source_paths
         and strict_binding.get("successor") == {
             "source_freeze_sha256": freeze_ref["sha256"],
             "build_manifest_sha256": refs.get("successor_build_candidate_ref", {}).get("sha256")}
         and strict.get("campaign_admission") is False
         and strict.get("deployment_authorized") is False
         and strict.get("scientific_qualification_reuse") is False,
         "STRICT_RESULT_BINDING")
    build_ref, build_raw, _ = read_ref(root, refs.get("successor_build_candidate_ref"), MAX_JSON)
    build_doc = json.loads(build_raw)
    native_parent_ref, native_parent_raw, _ = actual_ref(root, NATIVE_PARENT, MAX_JSON)
    need(native_parent_ref["sha256"] == "2731cf75f942e937a06d874f624c940b7031f5c4836ddde087cdb0d80fa04b3b",
         "NATIVE_PARENT_BUILD_PIN")
    native_parent = json.loads(native_parent_raw)
    # Use the actual published verifier source and its pinned gate authority
    # constant to recheck the three-field metadata-only rekey.
    verifier_ref, verifier_raw, _ = actual_ref(root, V8_PUBLISHER, 512 * 1024)
    verifier_ns = {"__name__": "_v9_exact_rekey_verifier", "__file__": str(root / V8_PUBLISHER)}
    exec(compile(verifier_raw, str(root / V8_PUBLISHER), "exec"), verifier_ns)
    gate, _ = verifier_ns["load_gate"](root)
    expected_build = verifier_ns["expected_three_field_rekey"](
        native_parent, freeze_ref["sha256"], gate.RUNTIME99_SOURCE_AUTHORITY_SHA256)
    need(build_doc == expected_build and build_raw == canonical(build_doc), "BUILD_NOT_EXACT_NATIVE_REKEY")
    need(contract.get("parent_runtime", {}).get("build_manifest_sha256") == native_parent_ref["sha256"]
         and contract.get("parent_runtime", {}).get("source_freeze_sha256") == native_parent.get("source_freeze_sha256"),
         "CONTRACT_RUNTIME_PARENT_NATIVE_BINDING")
    need(build_ref.get("sha256") == strict_binding["successor"]["build_manifest_sha256"]
         and build_doc.get("source_freeze_sha256") == freeze_ref["sha256"],
         "SUCCESSOR_BUILD_BINDING")
    publication = {}
    publication_roles = {
        "metadata_publisher_input_manifest_ref": "metadata_publisher_input_manifest_ref",
        "metadata_publisher_source_ref": "metadata_publisher_source_ref",
        "metadata_publisher_root_review_ref": "metadata_publisher_root_review_ref",
        "metadata_preflight_result_ref": "metadata_preflight_result_ref",
        "metadata_publication_terminal_ref": "metadata_publication_terminal_ref",
        "metadata_publication_result_ref": "metadata_publication_result_ref",
        "metadata_publication_protocol_ref": "metadata_publication_protocol_ref",
    }
    for key, role in publication_roles.items():
        publication[role], body, _ = read_ref(root, refs.get(key), MAX_JSON if "source" not in key else 512 * 1024)
        publication[key + "_body"] = body
    pub_input = json.loads(publication["metadata_publisher_input_manifest_ref_body"])
    pub_review = json.loads(publication["metadata_publisher_root_review_ref_body"])
    pub_preflight = json.loads(publication["metadata_preflight_result_ref_body"])
    pub_terminal = json.loads(publication["metadata_publication_terminal_ref_body"])
    pub_result = json.loads(publication["metadata_publication_result_ref_body"])
    protocol = json.loads(publication["metadata_publication_protocol_ref_body"])
    need(pub_input.get("schema") == "runtime99-build-rekey-v4-input-ref-manifest-v1"
         and pub_input.get("status") == "ROOT_REVIEWED_RUNTIME99_BUILD_REKEY_V4_INPUT_REFS"
         and pub_input.get("reviewed_by") == "root" and pub_input.get("campaign_admission") is False
         and pub_input.get("deployment_authorized") is False and pub_input.get("query_invoked") is False
         and pub_input.get("reserve_opened") is False,
         "PUBLICATION_INPUT_BINDING")
    need(pub_review.get("status") == "ROOT_REVIEWED_RUNTIME99_NATIVE_PRESERVING_BUILD_REKEY_WITH_V8_PREDECESSOR_CLOSURE"
         and pub_review.get("input_manifest_ref") == publication["metadata_publisher_input_manifest_ref"]
         and pub_review.get("publisher_ref") == publication["metadata_publisher_source_ref"]
         and pub_review.get("actual_preflight_ref") == publication["metadata_preflight_result_ref"]
         and pub_review.get("strict_source_result_ref") == strict_ref
         and pub_review.get("source_contract_ref") == contract_ref
         and pub_review.get("source_candidate_ref") == candidate_ref
         and pub_review.get("source_transition_review_ref") == review_ref
         and pub_review.get("build_candidate_ref") == build_ref
         and pub_review.get("predecessor_closure_ref") == refs.get("parent_v8_closure_ref")
         and pub_review.get("campaign_admission") is False
         and pub_review.get("deployment_authorized") is False
         and pub_review.get("query_invoked") is False,
         "PUBLICATION_ROOT_REVIEW_BINDING")
    need(pub_preflight.get("status") == "RUNTIME99_NATIVE_PRESERVING_BUILD_REKEY_READY_NOT_PUBLISHED"
         and pub_preflight.get("source_contract_ref") == contract_ref
         and pub_preflight.get("source_candidate_ref") == candidate_ref
         and pub_preflight.get("source_transition_review_ref") == review_ref
         and pub_preflight.get("strict_source_result_ref") == strict_ref
         and pub_preflight.get("source_freeze_ref") == freeze_ref
         and pub_preflight.get("build_candidate_ref") == build_ref
         and pub_preflight.get("predecessor_closure_ref") == refs.get("parent_v8_closure_ref"),
         "PUBLICATION_PREFLIGHT_BINDING")
    need(pub_terminal.get("status") == "SUCCEEDED" and pub_terminal.get("exit_code") == 0
         and pub_terminal.get("operation") == "runtime99-native-build-rekey-v4"
         and pub_terminal.get("result", {}).get("status") == "RUNTIME99_CONTROLLER_REKEY_PUBLISHED_NOT_FRESH_NATIVE_BUILD",
         "PUBLICATION_TERMINAL_BINDING")
    need(pub_result.get("status") == "RUNTIME99_CONTROLLER_REKEY_PUBLISHED_NOT_FRESH_NATIVE_BUILD"
         and pub_result.get("source_transition", {}).get("binding") == strict_binding
         and pub_result.get("source_contract_ref") == contract_ref
         and pub_result.get("source_candidate_ref") == candidate_ref
         and pub_result.get("source_transition_review_ref") == review_ref
         and pub_result.get("successor_build_ref") == build_ref
         and pub_result.get("predecessor_closure_ref") == refs.get("parent_v8_closure_ref")
         and pub_result.get("query_invoked") is False
         and pub_result.get("campaign_admission") is False
         and pub_result.get("deployment_authorized") is False,
         "PUBLICATION_RESULT_BINDING")
    need(protocol.get("schema") == "runtime99-cohort-observer-publication-protocol-v2"
         and protocol.get("status") == "WIRE_INTERFACE_DEFINED_NO_PUBLICATION"
         and protocol.get("publication_performed") is False
         and protocol.get("publication_operation") == "runtime99-native-build-rekey-v4",
         "PUBLICATION_PROTOCOL_BINDING")
    freeze_artifacts = {row.get("path"): {"bytes": row.get("bytes"), "sha256": row.get("sha256")}
                        for row in freeze.get("artifacts", []) if isinstance(row, dict)}
    for path, row in source_patch.items():
        after = row.get("after", {})
        need(freeze_artifacts.get(path) == {"bytes": after.get("bytes"), "sha256": after.get("sha256")},
             "SOURCE_FREEZE_ROW:" + path)
    body_rows = verify_source_rows(root, contract_ref, contract, inp.get("source_body_refs"))
    native_rows = verify_native(root, build_doc, inp.get("native_artifact_refs"))
    need(refs.get("successor_source_freeze_ref", {}).get("sha256") == build_doc.get("source_freeze_sha256"),
         "SUCCESSOR_FREEZE_BUILD_BINDING")
    # Every supplied proof reference is explicit and becomes an archive member.
    evidence = inp.get("additional_evidence_refs")
    need(isinstance(evidence, list) and evidence, "ADDITIONAL_EVIDENCE")
    plan: list[dict] = []
    _, input_body, input_mode = actual_ref(root, input_rel, MAX_JSON)
    add_rows(plan, [("controls/package-input-manifest.json", input_ref, input_body, input_mode)], "root-reviewed-input")
    add_rows(plan, [("proofs/t01-pretransition/source-freeze.json", t01_freeze_ref, t01_freeze_body, t01_freeze_mode),
                    ("proofs/t01-pretransition/receipt.json", t01_receipt_ref, t01_receipt_body, t01_receipt_mode)],
             "t01-pretransition-source-proof")
    add_rows(plan, [(row[0], row[1], row[2], row[3]) for row in v8_lineage[2]], "verified-v8-parent-proof")
    add_rows(plan, body_rows, "source-body-v9")
    add_rows(plan, native_rows, "native-artifact")
    for i, row in enumerate(evidence):
        need(isinstance(row, dict) and set(row) == {"archive_member", "ref", "kind"}
             and isinstance(row["kind"], str) and row["kind"], "EVIDENCE_ROW:" + str(i))
        ref, body, mode = read_ref(root, row["ref"])
        add_rows(plan, [(row["archive_member"], ref, body, mode)], "additional:" + row["kind"])
    refs_needed = ["source_contract_ref", "source_transition_candidate_ref", "source_transition_root_review_ref",
                   "strict_source_result_ref", "successor_source_freeze_ref", "successor_build_candidate_ref",
                   "metadata_publication_protocol_ref", "metadata_publisher_input_manifest_ref", "metadata_publisher_source_ref",
                   "metadata_publisher_root_review_ref", "metadata_preflight_result_ref", "metadata_publication_terminal_ref",
                   "metadata_publication_result_ref"]
    proof_refs = inp.get("proof_refs")
    need(isinstance(proof_refs, list), "PROOF_REFS")
    need(set(refs_needed) <= set(refs), "REQUIRED_REFS_MISSING")
    proof_ref_values = [row.get("ref") for row in proof_refs if isinstance(row, dict)]
    need(all(refs[key] in proof_ref_values for key in refs_needed), "REQUIRED_PROOF_REF_NOT_ARCHIVED")
    for i, row in enumerate(proof_refs):
        need(isinstance(row, dict) and set(row) == {"archive_member", "ref", "kind"}, "PROOF_REF_ROW:" + str(i))
        ref, body, mode = read_ref(root, row["ref"])
        add_rows(plan, [(row["archive_member"], ref, body, mode)], "proof:" + row["kind"])
    source_paths = contract["source_patch_paths"]
    source_rows = sorted(source_paths)
    patch = contract["source_patch_map"]
    source_map = {rel: {"before": patch[rel]["before"], "after": patch[rel]["after"]} for rel in source_rows}
    tar_io = io.BytesIO()
    with tarfile.open(fileobj=tar_io, mode="w", format=tarfile.USTAR_FORMAT) as tf:
        for row in sorted(plan, key=lambda x: x["archive_member"]):
            info = tarfile.TarInfo(row["archive_member"])
            info.size = row["bytes"]
            info.mode = row["mode"] & 0o777
            info.mtime = 0
            info.uid = info.gid = 0
            info.uname = info.gname = ""
            tf.addfile(info, io.BytesIO(row["body"]))
    archive = gzip.compress(tar_io.getvalue(), compresslevel=9, mtime=0)
    need(len(plan) <= MAX_MEMBERS and sum(row["bytes"] for row in plan) <= MAX_RAW, "PACKAGE_RAW_OR_MEMBER_CAP")
    need(len(archive) <= MAX_ARCHIVE, "PACKAGE_COMPRESSED_CAP")
    member_count, raw_bytes = verify_archive(archive, plan)
    archive_ref = {"path": OUTPUT_ARCHIVE, "bytes": len(archive), "sha256": sha(archive)}
    members = [{"archive_member": row["archive_member"], "bytes": row["bytes"], "sha256": row["sha256"],
                "mode": row["mode"], "kind": row["kind"], "verified": True}
               for row in sorted(plan, key=lambda x: x["archive_member"])]
    audit = {"schema": "runtime99-source-delta-v9-local-audit-v1", "status": "ALL_V9_ARCHIVE_MEMBERS_HASHED_MODE_AND_TYPE_VERIFIED",
             "archive": archive_ref, "member_count": member_count, "raw_bytes": raw_bytes,
             "parent_v8_archive_ref": refs["parent_v8_archive_ref"], "members": members}
    audit_raw = canonical(audit)
    manifest = {"schema": "runtime99-source-delta-v9-manifest-v1", "status": "LOCAL_ONLY_UNPUBLISHED_CANDIDATE_NOT_ADMISSION",
                "campaign_id": "lambda-granular-v3-capture-r10", "schema_version": 9,
                "input_manifest_ref": input_ref, **{key: refs[key] for key in ("parent_v8_archive_ref", "parent_v8_manifest_ref", "parent_v8_local_audit_ref", "parent_v8_descriptor_ref", "parent_v8_input_manifest_ref", "parent_v8_closure_ref", "parent_v8_root_review_ref")},
                "successor_source_freeze_ref": refs["successor_source_freeze_ref"],
                "successor_build_candidate_ref": build_ref, "source_patch_paths": source_rows,
                "source_patch_map": source_map, "source_body_count": len(body_rows),
                "native_artifact_refs": [{"role": row["role"], "archive_member": row["archive_member"], "ref": row["ref"], "mode": row["mode"]} for row in inp["native_artifact_refs"]],
                "archive": archive_ref, "member_count": member_count, "raw_bytes": raw_bytes,
                "local_audit_sha256": sha(audit_raw), "campaign_admission": False,
                "deployment_authorized": False, "dispatch_authorized": False, "query_invoked": False,
                "reserve_access": False, "full_qualification_claim": False, "lambda_invoked": False}
    manifest_raw = canonical(manifest)
    descriptor = {"schema": "runtime99-source-delta-v9-descriptor-v1", "status": "LOCAL_ONLY_UNPUBLISHED_CANDIDATE_NOT_ADMISSION",
                  "campaign_id": manifest["campaign_id"], "schema_version": 9, "archive": archive_ref,
                  "input_manifest_ref": input_ref, "manifest": {"path": OUTPUT_MANIFEST, "bytes": len(manifest_raw), "sha256": sha(manifest_raw)},
                  "local_audit": {"path": OUTPUT_AUDIT, "bytes": len(audit_raw), "sha256": sha(audit_raw)},
                  "parent_v8_archive_ref": refs["parent_v8_archive_ref"], "member_count": member_count,
                  "raw_bytes": raw_bytes, "campaign_admission": False, "deployment_authorized": False,
                  "dispatch_authorized": False, "network_used": False}
    descriptor_raw = canonical(descriptor)
    report = {"status": "ROOT_REVIEWED_V9_INPUTS_VALIDATED_PACKAGE_PREPARED", "input_manifest_ref": input_ref,
              "archive": archive_ref, "member_count": member_count, "raw_bytes": raw_bytes,
              "source_body_count": len(body_rows), "native_artifact_count": len(native_rows),
              "files_written": False, "network_used": False, "campaign_admission": False,
              "deployment_authorized": False, "full_qualification_claim": False}
    if prepare:
        out = root / DIR
        outputs = ((OUTPUT_ARCHIVE, archive), (OUTPUT_MANIFEST, manifest_raw),
                   (OUTPUT_AUDIT, audit_raw), (OUTPUT_DESCRIPTOR, descriptor_raw))
        statvfs = os.statvfs(root)
        free_bytes = statvfs.f_bavail * statvfs.f_frsize
        required_bytes = DISK_FLOOR + sum(len(body) for _, body in outputs) + DISK_MARGIN
        need(free_bytes >= required_bytes, "DISK_HEADROOM")
        for rel, _ in outputs:
            need(not (root / rel).exists() and not (root / rel).is_symlink(), "OUTPUT_EXISTS:" + rel)
        out.mkdir(parents=True, exist_ok=True)
        try:
            for rel, body in outputs:
                with (root / rel).open("xb") as stream:
                    stream.write(body)
                    stream.flush()
                    os.fsync(stream.fileno())
            fd = os.open(out, os.O_RDONLY)
            os.fsync(fd)
            os.close(fd)
        except Exception:
            report["files_written"] = any((root / rel).exists() for rel, _ in outputs)
            report["partial_outputs_possible"] = report["files_written"]
            raise
        report.update({"files_written": True, "output_directory": DIR})
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--plan-only", action="store_true")
    mode.add_argument("--prepare", action="store_true")
    parser.add_argument("--input-manifest-sha256", required=True)
    parser.add_argument("--root", type=Path, default=CAP)
    args = parser.parse_args()
    try:
        result = build(args.root.resolve(strict=True), INPUT_REL, args.input_manifest_sha256, args.prepare)
    except (OSError, PackageError, ValueError, KeyError, TypeError, tarfile.TarError) as exc:
        partial = any((args.root / rel).exists() for rel in
                      (OUTPUT_ARCHIVE, OUTPUT_MANIFEST, OUTPUT_AUDIT, OUTPUT_DESCRIPTOR))
        print(json.dumps({"status": "REFUSED", "reason": str(exc), "files_written": partial,
                          "partial_outputs_possible": partial, "network_used": False,
                          "campaign_admission": False}, sort_keys=True))
        return 2
    print(json.dumps(result, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
