"""Local-only builder for a cumulative runtime99 source package successor.

The v5 input manifest must be separately reviewed and pin the actual successor
freeze, source candidate/review, strict result, native epoch docs and receipts.
This script only reads inputs and, with --prepare, writes under package-v5-candidate.
It performs no network, AWS, GitHub, approval, deployment, query, reserve or
canonical writes. Default invocation refuses to run.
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

ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
OUT = HERE / "package-v5-candidate"
V4_DIR_REL = "Q/runtime99-source-delta-v1/package-v4-candidate"
V4_DIR = ROOT / V4_DIR_REL
V4_ARCHIVE = "runtime99-source-delta-v4-candidate.tar.gz"
V4_ARCHIVE_SHA = "35547e4f1686f5668c0204cbbc3cd4b7a92f355af9ea98d6e2f04a5e0c3425af"
V4_ARCHIVE_BYTES = 12631397
V4_AUDIT_SHA = "0d5187071cdaf38e28ebae241b7186e029fc7fea6baec7e54e7d43d019b73f78"
V4_CLOSURE_REL = "Q/runtime99-source-delta-v1/composite-remote-closure-v5-candidate.json"
V4_CLOSURE_SHA = "d279a9146af94dd4ff7344ee1f974e9d9998b951919dd9d07a85529fb46f1c03"
V4_FREEZE_SHA = "f693a310c76c48ed359cc51daf2a1fc6999421d153ebe02b1a44b633daf610d6"
V4_BUILD_SHA = "8f366f6d11a95b7ab385b666b34954522064a008e1c57824908ca82d07f5936b"
NATIVE_BUILD_SHA = "2731cf75f942e937a06d874f624c940b7031f5c4836ddde087cdb0d80fa04b3b"
NATIVE_BUILD_REL = "evidence/build/history/manifest.json." + NATIVE_BUILD_SHA + ".json"
CANONICAL_BUILD_REL = "evidence/build/manifest.json"
SOURCE_CANDIDATE_REL = (
    "evidence/qualification/readiness-budget-epoch-v1/cell-cap-extension-three-cells-v1/"
    "controller-runtime99-bridge-candidate-v1/source-transition-candidate-v1.json"
)
SOURCE_REVIEW_REL = (
    "evidence/qualification/readiness-budget-epoch-v1/cell-cap-extension-three-cells-v1/"
    "controller-runtime99-bridge-candidate-v1/source-transition-root-review-v1.json"
)
EXPECTED_DELTA_PATHS = {
    "python/readiness_budget_epoch_admission.py",
    "python/readiness_cell_cap_extension.py",
    "tests/test_readiness_budget_epoch_admission.py",
}
SOURCE_PARENT_BUILD_SHA = NATIVE_BUILD_SHA
AUTHORITY_SHA = "335eef2895f713f0f1365522ac0fb59bb02d9397153b52c43d1ece43148a53bd"
MAX_JSON = 2 * 1024 * 1024
MAX_FILE = 32 * 1024 * 1024
MAX_ARCHIVE = 32 * 1024 * 1024
MAX_RAW = 96 * 1024 * 1024
MAX_MEMBERS = 256
FALSE_FLAGS = ("campaign_admission", "deployment_authorized", "dispatch_authorized",
               "scientific_qualification_reuse", "full_qualification_claim", "query_invoked",
               "lambda_invoked", "reserve_access")


class PackageError(ValueError):
    pass


def need(ok: bool, code: str) -> None:
    if not ok:
        raise PackageError(code)


def sha(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def relative(value: object) -> str:
    need(isinstance(value, str) and value and "\\" not in value and ":" not in value,
         "PATH_TYPE")
    p = PurePosixPath(value)
    need(not p.is_absolute() and p.as_posix() == value
         and all(part not in ("", ".", "..") for part in p.parts), "PATH_INVALID")
    need(not ({part.casefold() for part in p.parts}
              & {"reserve", "sealed", "sealed-reserve", "confirmation", "sealed-confirmation"}),
         "RESERVED_PATH")
    return value


def read_rel(rel: str, cap: int = MAX_FILE) -> bytes:
    rel = relative(rel)
    p = ROOT
    for i, part in enumerate(PurePosixPath(rel).parts):
        p = p / part
        st = p.lstat()
        need(not stat.S_ISLNK(st.st_mode)
             and (i == len(PurePosixPath(rel).parts) - 1 or stat.S_ISDIR(st.st_mode)),
             "SYMLINK_OR_PATH_TYPE:" + rel)
    need(stat.S_ISREG(st.st_mode) and st.st_size <= cap, "FILE_CAP_OR_TYPE:" + rel)
    raw = p.read_bytes()
    need(len(raw) == st.st_size, "SHORT_READ:" + rel)
    return raw


def checked_ref(ref: object, name: str, cap: int = MAX_FILE) -> tuple[dict, bytes]:
    need(isinstance(ref, dict) and set(ref) == {"path", "bytes", "sha256"},
         "REF_SHAPE:" + name)
    rel = relative(ref.get("path"))
    raw = read_rel(rel, cap)
    actual = {"path": rel, "bytes": len(raw), "sha256": sha(raw)}
    need(type(ref.get("bytes")) is int and ref == actual, "REF_IDENTITY:" + name)
    return actual, raw


def check_tar(archive: bytes, audit: dict, *, count: int, total_cap: int) -> tuple[dict, int]:
    need(len(archive) <= MAX_ARCHIVE, "TAR_COMPRESSED_SIZE_CAP")
    indexed, expanded = {}, 0
    with tarfile.open(fileobj=io.BytesIO(archive), mode="r:gz") as tf:
        infos = tf.getmembers()
        need(len(infos) == count <= MAX_MEMBERS, "TAR_MEMBER_COUNT")
        for info in infos:
            name = relative(info.name)
            need(name not in indexed and info.isfile() and not info.issym() and not info.islnk()
                 and not info.isdev() and info.size <= MAX_FILE, "TAR_MEMBER_TYPE_OR_DUP:" + name)
            stream = tf.extractfile(info)
            need(stream is not None, "TAR_MEMBER_STREAM:" + name)
            body = stream.read(info.size + 1)
            need(len(body) == info.size, "TAR_MEMBER_SIZE:" + name)
            expanded += len(body)
            need(expanded <= total_cap, "TAR_EXPANDED_CAP")
            indexed[name] = {"body": body, "bytes": len(body), "sha256": sha(body),
                             "mode": info.mode}
    rows = audit.get("members")
    need(isinstance(rows, list) and len(rows) == count, "AUDIT_MEMBER_COUNT")
    expected = {row.get("archive_member"): row for row in rows if isinstance(row, dict)}
    need(len(expected) == count and set(expected) == set(indexed), "AUDIT_MEMBER_SET")
    for name, item in indexed.items():
        row = expected[name]
        need(row.get("bytes") == item["bytes"] and row.get("sha256") == item["sha256"]
             and row.get("mode") == item["mode"], "AUDIT_MEMBER_BODY:" + name)
    return indexed, expanded


def add_member(members: list[dict], name: str, source: str, body: bytes, mode: int) -> None:
    name = relative(name)
    need(len(body) <= MAX_FILE, "MEMBER_SIZE_CAP:" + name)
    need(not any(row["archive_member"] == name for row in members), "DUPLICATE_MEMBER:" + name)
    members.append({"archive_member": name, "source_path": source, "bytes": len(body),
                    "sha256": sha(body), "mode": mode & 0o777, "body": body})


def make_tar(members: list[dict]) -> bytes:
    tar_io = io.BytesIO()
    with tarfile.open(fileobj=tar_io, mode="w", format=tarfile.USTAR_FORMAT) as tf:
        for row in sorted(members, key=lambda item: item["archive_member"]):
            info = tarfile.TarInfo(row["archive_member"])
            info.size = row["bytes"]
            info.mode = row["mode"]
            info.mtime = 0
            info.uid = info.gid = 0
            info.uname = info.gname = ""
            tf.addfile(info, io.BytesIO(row["body"]))
    return gzip.compress(tar_io.getvalue(), compresslevel=9, mtime=0)


def verify_parent_v4() -> tuple[dict, bytes, dict, dict, dict, dict]:
    closure_raw = read_rel(V4_CLOSURE_REL, MAX_JSON)
    need(sha(closure_raw) == V4_CLOSURE_SHA, "V4_CLOSURE_PIN")
    closure = json.loads(closure_raw)
    need(closure.get("schema") == "runtime99-source-package-v4-remote-closure-candidate-v1"
         and closure.get("status") == "V4_SOURCE_PACKAGE_AND_SIX_OBJECTS_FULL_GET_VERIFIED_NOT_FULL_QUALIFICATION"
         and closure.get("source_freeze_sha256") == V4_FREEZE_SHA
         and closure.get("build_manifest_sha256") == V4_BUILD_SHA,
         "V4_CLOSURE_STATE")
    for flag in FALSE_FLAGS:
        if flag in closure:
            need(closure.get(flag) is False, "V4_CLOSURE_FLAG:" + flag)
    archive_identity = closure.get("source_archive", {})
    need(archive_identity.get("full_get_sha256_verified") is True
         and archive_identity.get("bytes") == V4_ARCHIVE_BYTES
         and archive_identity.get("sha256") == V4_ARCHIVE_SHA
         and archive_identity.get("outer_member_count") == 80,
         "V4_REMOTE_ARCHIVE_FULL_GET")
    objects = closure.get("objects")
    counts = closure.get("request_counts", {})
    need(isinstance(objects, list) and len(objects) == 6
         and counts.get("object_count") == 6
         and counts.get("conditional_put_attempts") == 6
         and counts.get("complete_get_attempts") == 6, "V4_OBJECT_COUNTS")
    for obj in objects:
        get = obj.get("get", {})
        need(obj.get("status") == "FULL_GET_SHA256_VERIFIED"
             and get.get("http_status") == 200
             and get.get("body_bytes") == obj.get("bytes")
             and get.get("body_sha256") == obj.get("sha256"), "V4_OBJECT_GET")
        body = read_rel(obj.get("path"), MAX_FILE)
        need(len(body) == obj.get("bytes") and sha(body) == obj.get("sha256"),
             "V4_LOCAL_REMOTE_OBJECT_BODY")
    archive = read_rel(V4_DIR_REL + "/" + V4_ARCHIVE, MAX_ARCHIVE)
    need(len(archive) == V4_ARCHIVE_BYTES and sha(archive) == V4_ARCHIVE_SHA,
         "V4_ARCHIVE_IDENTITY")
    audit_raw = read_rel(V4_DIR_REL + "/local-audit-v4-candidate.json", MAX_JSON)
    need(sha(audit_raw) == V4_AUDIT_SHA, "V4_AUDIT_PIN")
    audit = json.loads(audit_raw)
    need(audit.get("member_count") == 80 and audit.get("archive", {}).get("sha256") == V4_ARCHIVE_SHA,
         "V4_AUDIT_STATE")
    indexed, expanded = check_tar(archive, audit, count=80, total_cap=MAX_RAW)
    base_freeze = indexed.get("controls/evidence/source/freeze.json")
    need(base_freeze is not None and sha(base_freeze["body"]) == V4_FREEZE_SHA,
         "V4_FREEZE_MEMBER")
    manifest = json.loads(read_rel(V4_DIR_REL + "/manifest-v4-candidate.json", MAX_JSON))
    descriptor = json.loads(read_rel(V4_DIR_REL + "/descriptor-v4-candidate.json", MAX_JSON))
    need(manifest.get("member_count") == 80 and descriptor.get("archive", {}).get("sha256") == V4_ARCHIVE_SHA,
         "V4_SIDECAR_BINDING")
    return closure, archive, audit, manifest, descriptor, indexed


def validate(input_rel: str, input_sha: str) -> dict:
    closure, base_archive, base_audit, base_manifest, base_descriptor, base_index = verify_parent_v4()
    input_rel = relative(input_rel)
    need(input_rel.startswith("Q/runtime99-source-delta-v1/package-v5-inputs/"),
         "INPUT_MANIFEST_PATH")
    input_raw = read_rel(input_rel, MAX_JSON)
    need(sha(input_raw) == input_sha, "INPUT_MANIFEST_SHA")
    source = json.loads(input_raw)
    need(source.get("schema") == "runtime99-source-delta-v5-input-manifest-v1"
         and source.get("status") == "ROOT_REVIEWED_RUNTIME99_SOURCE_DELTA_V5_INPUTS"
         and source.get("reviewed_by") == "root"
         and source.get("campaign_id") == "lambda-granular-v3-capture-r10",
         "INPUT_MANIFEST_REVIEW_STATE")
    for flag in FALSE_FLAGS:
        if flag in source:
            need(source.get(flag) is False, "INPUT_MANIFEST_FLAG:" + flag)
    required = ("source_freeze_ref", "canonical_build_ref", "build_candidate_ref",
                "source_candidate_ref", "source_review_ref", "strict_result_ref",
                "preflight_ref", "stage_manifest_ref", "publication_review_ref",
                "publication_terminal_ref", "publication_result_ref")
    refs = {}
    bodies = {}
    for key in required:
        ref, body = checked_ref(source.get(key), key, MAX_FILE)
        refs[key], bodies[key] = ref, body
    need(refs["source_freeze_ref"]["path"] == "evidence/source/freeze.json",
         "SUCCESSOR_FREEZE_PATH")
    need(refs["canonical_build_ref"]["path"] == CANONICAL_BUILD_REL,
         "CANONICAL_BUILD_PATH")
    need(refs["build_candidate_ref"]["path"].startswith("Q/runtime99-controller-allowlist-v22/"),
         "SUCCESSOR_BUILD_CANDIDATE_PATH")
    need(refs["source_candidate_ref"]["path"] == SOURCE_CANDIDATE_REL
         and refs["source_review_ref"]["path"] == SOURCE_REVIEW_REL,
         "LIVE_STRICT_GATE_SELECTOR_PATHS")
    need(refs["strict_result_ref"]["path"].startswith("Q/runtime99-controller-allowlist-v22/"),
         "STRICT_RESULT_PATH")
    need(refs["publication_review_ref"]["path"] == "Q/runtime99-native-build-rekey-v3/root-publication-review-v1.json",
         "PUBLICATION_REVIEW_PATH")
    need(refs["publication_terminal_ref"]["path"].startswith("evidence/actions/")
         and refs["publication_terminal_ref"]["path"].endswith("/terminal.json"),
         "PUBLICATION_TERMINAL_PATH")
    need(refs["publication_result_ref"]["path"].startswith("evidence/actions/")
         and refs["publication_result_ref"]["path"].endswith("/runtime99-native-build-rekey-publication.json"),
         "PUBLICATION_RESULT_PATH")
    freeze = json.loads(bodies["source_freeze_ref"])
    candidate = json.loads(bodies["source_candidate_ref"])
    review = json.loads(bodies["source_review_ref"])
    strict = json.loads(bodies["strict_result_ref"])
    build_candidate = json.loads(bodies["build_candidate_ref"])
    canonical_build = json.loads(bodies["canonical_build_ref"])
    publication_review = json.loads(bodies["publication_review_ref"])
    publication_terminal = json.loads(bodies["publication_terminal_ref"])
    publication_result = json.loads(bodies["publication_result_ref"])
    native_parent_raw = read_rel(NATIVE_BUILD_REL, MAX_JSON)
    need(sha(native_parent_raw) == NATIVE_BUILD_SHA, "IMMUTABLE_NATIVE_PARENT_PIN")
    native_parent = json.loads(native_parent_raw)
    freeze_ref = refs["source_freeze_ref"]
    build_ref = refs["build_candidate_ref"]
    expected_build = dict(native_parent)
    expected_build["source_freeze_sha256"] = freeze_ref["sha256"]
    expected_build["previous_build_manifest_sha256"] = NATIVE_BUILD_SHA
    expected_build["controller_transition"] = {
        "authority_sha256": AUTHORITY_SHA,
        "parent_build_sha256": NATIVE_BUILD_SHA,
    }
    need(build_candidate == expected_build, "BUILD_CANDIDATE_NOT_EXACT_2731_REKEY")
    need(canonical_build == build_candidate, "PUBLISHED_CANONICAL_BUILD_NOT_CANDIDATE")
    publication_action_id = refs["publication_terminal_ref"]["path"].split("/")[2]
    need(publication_review.get("schema") == "runtime99-native-preserving-build-rekey-publication-v3"
         and publication_review.get("status") == "ROOT_REVIEWED_RUNTIME99_NATIVE_PRESERVING_BUILD_REKEY_WITH_V22_PREDECESSOR_CLOSURE"
         and publication_review.get("reviewed_by") == "root"
         and publication_review.get("successor_build_manifest_sha256") == build_ref["sha256"]
         and publication_review.get("successor_source_freeze_sha256") == freeze_ref["sha256"],
         "PUBLICATION_REVIEW_NOT_BOUND")
    need(publication_terminal.get("schema_version") == 3
         and publication_terminal.get("action_id") == publication_action_id
         and publication_terminal.get("operation") == "runtime99-native-build-rekey-v3"
         and publication_terminal.get("status") == "SUCCEEDED"
         and publication_terminal.get("exit_code") == 0
         and publication_terminal.get("result", {}).get("status") == "RUNTIME99_CONTROLLER_REKEY_PUBLISHED_NOT_FRESH_NATIVE_BUILD",
         "PUBLICATION_TERMINAL_NOT_SUCCEEDED")
    for flag in FALSE_FLAGS:
        if flag in publication_terminal.get("result", {}):
            need(publication_terminal["result"][flag] is False, "PUBLICATION_RESULT_FLAG:" + flag)
    terminal_outputs = {item.get("path"): item for item in publication_terminal.get("outputs", [])
                        if isinstance(item, dict)}
    need(terminal_outputs.get(refs["publication_result_ref"]["path"]) == refs["publication_result_ref"]
         and terminal_outputs.get(CANONICAL_BUILD_REL) == refs["canonical_build_ref"],
         "PUBLICATION_OUTPUT_BINDING")
    need(publication_result.get("status") == "RUNTIME99_CONTROLLER_REKEY_PUBLISHED_NOT_FRESH_NATIVE_BUILD"
         and publication_result.get("successor_build_ref") == build_ref
         and publication_result.get("source_transition", {}).get("status") == strict.get("status")
         and publication_result.get("source_transition", {}).get("binding", {}).get("successor") == {
             "source_freeze_sha256": freeze_ref["sha256"],
             "build_manifest_sha256": build_ref["sha256"],
         }, "PUBLICATION_RESULT_BINDING")
    need(candidate.get("schema") == "runtime99-controller-source-transition-candidate-v1"
         and candidate.get("successor_freeze_ref") == freeze_ref
         and candidate.get("successor_build_ref") == build_ref,
         "SOURCE_CANDIDATE_SUCCESSOR_BINDING")
    need(review.get("schema") == "native-readiness-epoch-source-review-v1"
         and review.get("status") == "ROOT_REVIEWED_NATIVE_READINESS_SOURCE_TRANSITION"
         and review.get("candidate_ref") == refs["source_candidate_ref"]
         and review.get("successor_freeze_ref") == freeze_ref
         and review.get("successor_build_ref") == build_ref,
         "SOURCE_REVIEW_SUCCESSOR_BINDING")
    strict_binding = strict.get("binding", {})
    need(strict.get("status") == "QUALIFIED_NATIVE_RUNTIME99_CONTROLLER_SOURCE_TRANSITION"
         and strict_binding.get("source_review_ref") == refs["source_review_ref"]
         and strict_binding.get("successor") == {
             "source_freeze_sha256": freeze_ref["sha256"],
             "build_manifest_sha256": build_ref["sha256"],
         }, "STRICT_SOURCE_SUCCESSOR_BINDING")
    for doc_name, doc in (("source_candidate", candidate), ("source_review", review),
                          ("strict_result", strict)):
        for flag in FALSE_FLAGS:
            if flag in doc:
                need(doc.get(flag) is False, "SUCCESSOR_FLAG:" + doc_name + ":" + flag)

    old_freeze_member = base_index.get("controls/evidence/source/freeze.json")
    need(old_freeze_member is not None, "BASE_MEMBER_MISSING:controls/evidence/source/freeze.json")
    old_freeze = json.loads(old_freeze_member["body"])
    old_rows = {row["path"]: {"bytes": row["bytes"], "sha256": row["sha256"]}
                for row in old_freeze.get("artifacts", [])}
    new_rows = {row["path"]: {"bytes": row["bytes"], "sha256": row["sha256"]}
                for row in freeze.get("artifacts", [])}
    need(len(old_rows) == len(new_rows) and set(old_rows) == set(new_rows), "FREEZE_PATHSET")
    changed = sorted(path for path in new_rows if old_rows[path] != new_rows[path])
    need(set(changed) == EXPECTED_DELTA_PATHS, "EXPECTED_THREE_SOURCE_DELTA")
    for path in changed:
        body = read_rel(path, MAX_FILE)
        need(new_rows[path] == {"bytes": len(body), "sha256": sha(body)},
             "FROZEN_SOURCE_BODY:" + path)

    extra = source.get("evidence_refs")
    need(isinstance(extra, list) and len(extra) >= 10, "EVIDENCE_REF_INVENTORY")
    kinds = {}
    normalized_extra = []
    for i, row in enumerate(extra):
        need(isinstance(row, dict) and set(row) == {"kind", "archive_member", "ref"},
             "EVIDENCE_REF_SHAPE:" + str(i))
        kind, member = row["kind"], relative(row["archive_member"])
        need(isinstance(kind, str) and kind and member.startswith("proofs/v22/"),
             "EVIDENCE_REF_LABEL:" + str(i))
        ref, body = checked_ref(row["ref"], "evidence_" + str(i), MAX_FILE)
        normalized_extra.append({"kind": kind, "archive_member": member,
                                 "ref": ref, "body": body})
        kinds[kind] = kinds.get(kind, 0) + 1
    need(kinds.get("native_epoch_current_doc", 0) == 3
         and kinds.get("native_epoch_beforeimage", 0) >= 3
         and kinds.get("retired_graph_beforeimage", 0) >= 8
         and kinds.get("failed_source_issuance_receipt", 0) >= 1
         and kinds.get("source_review_repair_receipt", 0) >= 1
         and kinds.get("successful_source_issuance_receipt", 0) >= 1
         and kinds.get("focused_test_receipt", 0) >= 1,
         "REQUIRED_HISTORY_PROOF_SET")

    members: list[dict] = []
    add_member(members, "controls/package-input-manifest.json", input_rel, input_raw,
               stat.S_IMODE((ROOT / input_rel).stat().st_mode))
    base_archive_path = V4_DIR_REL + "/" + V4_ARCHIVE
    add_member(members, "proofs/v4-base/runtime99-source-delta-v4.tar.gz",
               base_archive_path, base_archive, stat.S_IMODE((ROOT / base_archive_path).stat().st_mode))
    closure_raw = read_rel(V4_CLOSURE_REL, MAX_JSON)
    add_member(members, "proofs/v4-base/remote-closure-v5.json", V4_CLOSURE_REL,
               closure_raw, stat.S_IMODE((ROOT / V4_CLOSURE_REL).stat().st_mode))
    base_objects = closure.get("objects", [])
    for idx, obj in enumerate(base_objects):
        body = read_rel(obj["path"], MAX_FILE)
        add_member(members, f"proofs/v4-base/readback-object-{idx:02d}.bin", obj["path"], body,
                   stat.S_IMODE((ROOT / obj["path"]).stat().st_mode))
    add_member(members, "controls/evidence/source/freeze.json", freeze_ref["path"],
               bodies["source_freeze_ref"], stat.S_IMODE((ROOT / freeze_ref["path"]).stat().st_mode))
    add_member(members, "controls/evidence/build/manifest.json", refs["canonical_build_ref"]["path"],
               bodies["canonical_build_ref"], stat.S_IMODE((ROOT / CANONICAL_BUILD_REL).stat().st_mode))
    add_member(members, "controls/published-build-candidate.json", build_ref["path"],
               bodies["build_candidate_ref"], stat.S_IMODE((ROOT / build_ref["path"]).stat().st_mode))
    for path in sorted(changed):
        body = read_rel(path, MAX_FILE)
        add_member(members, "source-delta/v22/" + path, path, body,
                   stat.S_IMODE((ROOT / path).stat().st_mode))
    for key, label in (("source_candidate_ref", "source-candidate.json"),
                       ("source_review_ref", "source-review.json"),
                       ("strict_result_ref", "strict-source-result.json"),
                       ("preflight_ref", "v22-preflight.json"),
                       ("stage_manifest_ref", "v22-stage-manifest.json"),
                       ("publication_review_ref", "native-rekey-review.json"),
                       ("publication_terminal_ref", "native-rekey-terminal.json"),
                       ("publication_result_ref", "native-rekey-result.json")):
        add_member(members, "proofs/v22/" + label, refs[key]["path"], bodies[key],
                   stat.S_IMODE((ROOT / refs[key]["path"]).stat().st_mode))
    for row in normalized_extra:
        add_member(members, row["archive_member"], row["ref"]["path"], row["body"],
                   stat.S_IMODE((ROOT / row["ref"]["path"]).stat().st_mode))

    known_ids = {(row["bytes"], row["sha256"]) for row in members}
    base_ids = {(row["bytes"], row["sha256"]) for row in base_audit["members"]}
    strict_refs = strict_binding.get("proof_refs")
    need(isinstance(strict_refs, list) and len(strict_refs) == 35, "STRICT_PROOF_REFS_COUNT")
    direct_added = []
    for idx, ref in enumerate(strict_refs):
        need(isinstance(ref, dict) and set(ref) == {"path", "bytes", "sha256"},
             "STRICT_PROOF_REF_SHAPE:" + str(idx))
        rel = relative(ref["path"])
        ident = (ref.get("bytes"), ref.get("sha256"))
        need(type(ref.get("bytes")) is int and isinstance(ref.get("sha256"), str)
             and len(ref["sha256"]) == 64, "STRICT_PROOF_REF_ID:" + str(idx))
        if ident in known_ids or ident in base_ids:
            continue
        body = read_rel(rel, MAX_FILE)
        need(len(body) == ref["bytes"] and sha(body) == ref["sha256"],
             "STRICT_PROOF_BODY:" + rel)
        member_name = "proofs/strict-refs/" + rel
        add_member(members, member_name, rel, body, stat.S_IMODE((ROOT / rel).stat().st_mode))
        known_ids.add(ident)
        direct_added.append(ref)

    raw_total = sum(row["bytes"] for row in members)
    need(len(members) <= MAX_MEMBERS and raw_total <= MAX_RAW, "PACKAGE_EXPANDED_CAP")
    archive = make_tar(members)
    need(len(archive) <= MAX_ARCHIVE, "PACKAGE_ARCHIVE_CAP")
    index, expanded = check_tar(archive, {"members": members}, count=len(members), total_cap=MAX_RAW)
    need(expanded == raw_total, "PACKAGE_TOTAL_BINDING")
    inventory = {
        "schema": "runtime99-source-delta-v5-inventory-v1",
        "campaign_id": "lambda-granular-v3-capture-r10",
        "source_freeze_ref": refs["source_freeze_ref"],
        "build_candidate_ref": refs["build_candidate_ref"],
        "parent_v4_closure_ref": {"path": V4_CLOSURE_REL, "bytes": len(closure_raw),
                                  "sha256": V4_CLOSURE_SHA},
        "delta_paths_from_v21": changed,
        "native_epoch_docs": kinds.get("native_epoch_current_doc", 0),
        "native_epoch_beforeimages": kinds.get("native_epoch_beforeimage", 0),
        "retired_graph_beforeimages": kinds.get("retired_graph_beforeimage", 0),
        "strict_proof_ref_count": len(strict_refs),
        "strict_proof_refs_added_directly": direct_added,
        "historical_failure_and_repair_receipts_preserved": True,
    }
    control = {
        "schema": "runtime99-source-delta-v5-control-v1",
        "status": "LOCAL_SUCCESSOR_PACKAGE_INPUTS_VALIDATED_UNPUBLISHED_NOT_ADMISSION",
        "campaign_admission": False, "deployment_authorized": False,
        "scientific_qualification_reuse": False, "full_qualification_claim": False,
        "native_recompiled_by_archiver": False, "lambda_invoked": False,
        "query_invoked": False, "reserve_access": False,
        "parent_package_closure": "FULL_GET_VERIFIED_V4_BASE_EMBEDDED",
        "successor_source_transition": strict.get("status"),
    }
    audit_members = [{key: row[key] for key in ("archive_member", "source_path", "bytes", "sha256", "mode")}
                     for row in sorted(members, key=lambda item: item["archive_member"])]
    return {"input_manifest": source, "input_manifest_ref": {"path": input_rel,
            "bytes": len(input_raw), "sha256": sha(input_raw)}, "members": members,
            "archive": archive, "audit_members": audit_members, "raw_total": raw_total,
            "expanded_total": expanded, "inventory": inventory, "control": control,
            "parent_manifest": base_manifest, "parent_descriptor": base_descriptor}


def write_candidate(validated: dict) -> dict:
    need(not OUT.exists() and not OUT.is_symlink(), "OUTPUT_ALREADY_EXISTS")
    OUT.mkdir(parents=True, exist_ok=False)
    archive_path = OUT / "runtime99-source-delta-v5-candidate.tar.gz"
    with archive_path.open("xb") as stream:
        stream.write(validated["archive"])
        stream.flush()
        os.fsync(stream.fileno())
    archive_ref = {"path": archive_path.name, "bytes": len(validated["archive"]),
                   "sha256": sha(validated["archive"])}
    audit = {"schema": "runtime99-source-delta-v5-local-audit-v1",
             "status": "ALL_ARCHIVE_MEMBERS_HASHED_AND_MODE_VERIFIED",
             "archive": archive_ref, "member_count": len(validated["audit_members"]),
             "raw_bytes": validated["raw_total"], "members": validated["audit_members"]}
    audit_raw = (json.dumps(audit, sort_keys=True, indent=2) + "\n").encode()
    manifest = {"schema": "runtime99-source-delta-v5-manifest-v1",
                "status": "LOCAL_ONLY_UNPUBLISHED_CANDIDATE_NOT_ADMISSION",
                "campaign_id": "lambda-granular-v3-capture-r10", "schema_version": 5,
                "control": validated["control"], "inventory": validated["inventory"],
                "input_manifest_ref": validated["input_manifest_ref"], "archive": archive_ref,
                "local_audit_sha256": sha(audit_raw), "member_count": len(validated["audit_members"]),
                "raw_bytes": validated["raw_total"], "campaign_admission": False,
                "deployment_authorized": False, "full_qualification_claim": False}
    manifest_raw = (json.dumps(manifest, sort_keys=True, indent=2) + "\n").encode()
    descriptor = {"schema": "runtime99-source-delta-v5-descriptor-v1",
                  "status": "LOCAL_ONLY_UNPUBLISHED_CANDIDATE_NOT_ADMISSION",
                  "campaign_id": manifest["campaign_id"], "schema_version": 5,
                  "archive": archive_ref,
                  "manifest": {"path": "manifest-v5-candidate.json", "bytes": len(manifest_raw),
                               "sha256": sha(manifest_raw)},
                  "local_audit": {"path": "local-audit-v5-candidate.json", "bytes": len(audit_raw),
                                  "sha256": sha(audit_raw)},
                  "campaign_admission": False, "deployment_authorized": False,
                  "full_qualification_claim": False}
    files = (("manifest-v5-candidate.json", manifest_raw),
             ("local-audit-v5-candidate.json", audit_raw),
             ("descriptor-v5-candidate.json", (json.dumps(descriptor, sort_keys=True, indent=2) + "\n").encode()))
    for name, body in files:
        with (OUT / name).open("xb") as stream:
            stream.write(body)
            stream.flush()
            os.fsync(stream.fileno())
    return {"status": audit["status"], "output": OUT.relative_to(ROOT).as_posix(),
            "archive": archive_ref, "member_count": len(audit["members"]),
            "raw_bytes": validated["raw_total"], "files_written": True,
            "network_used": False, "campaign_admission": False, "deployment_authorized": False}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--check-only", action="store_true")
    mode.add_argument("--prepare", action="store_true")
    parser.add_argument("--input-manifest")
    parser.add_argument("--input-manifest-sha256")
    args = parser.parse_args()
    if not args.check_only and not args.prepare:
        print("REFUSED: specify --check-only or --prepare; no files written")
        return 2
    if not args.input_manifest or not args.input_manifest_sha256:
        print("REFUSED: exact reviewed input manifest path and SHA are required")
        return 2
    try:
        value = validate(args.input_manifest, args.input_manifest_sha256)
    except (OSError, PackageError, ValueError, KeyError, TypeError) as exc:
        print(json.dumps({"status": "REFUSED", "reason": str(exc),
                          "files_written": False, "network_used": False}, sort_keys=True))
        return 2
    if args.check_only:
        print(json.dumps({"status": "IN_MEMORY_V5_PACKAGE_AUDIT_PASSED_NO_FILES_WRITTEN",
                          "input_manifest_ref": value["input_manifest_ref"],
                          "source_delta_paths": value["inventory"]["delta_paths_from_v21"],
                          "native_epoch_docs": value["inventory"]["native_epoch_docs"],
                          "retired_graph_beforeimages": value["inventory"]["retired_graph_beforeimages"],
                          "strict_proof_ref_count": value["inventory"]["strict_proof_ref_count"],
                          "member_count": len(value["audit_members"]),
                          "raw_bytes": value["raw_total"], "archive_bytes": len(value["archive"]),
                          "archive_sha256": sha(value["archive"]), "campaign_admission": False,
                          "deployment_authorized": False, "files_written": False,
                          "network_used": False}, sort_keys=True))
        return 0
    print(json.dumps(write_candidate(value), sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
