"""Read-only plan for a future source-package successor to the V5 archive.

No archive is generated. A root-reviewed input manifest is required before the
future source delta can be planned; the default invocation refuses.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import stat
from pathlib import Path, PurePosixPath

CAP = Path(__file__).resolve().parents[2]
V5_ARCHIVE_REL = "Q/runtime99-source-delta-v1/package-v5-candidate/runtime99-source-delta-v5-candidate.tar.gz"
V5_MANIFEST_REL = "Q/runtime99-source-delta-v1/package-v5-candidate/manifest-v5-candidate.json"
V5_AUDIT_REL = "Q/runtime99-source-delta-v1/package-v5-candidate/local-audit-v5-candidate.json"
V5_CLOSURE_REL = "Q/runtime99-source-delta-v1/composite-remote-closure-v6-candidate.json"
V5_ACTUAL_AUDIT_REL = "Q/runtime99-source-delta-v1/package-v5-actual-audit-v2.json"
V5_ARCHIVE_SHA = "ed066900429dfe43da844c24f31451da18626d441071b4598589b3fc4b32fb00"
V5_ARCHIVE_BYTES = 27230756
V5_CLOSURE_SHA = "4015d1d07dd2d9e268a596985e293d787c5f0f4bab455017fec5d31fb451b828"
V5_ACTUAL_AUDIT_SHA = "8ea92b8b754fa249e384073e7c351e8bb201751d655173146947569f61977c7e"
V5_FREEZE_SHA = "e6be8f2f3ce1e73fa1928bd407ef0ad751ac559b328a0a1da520f5f0b24fb7e1"
V5_BUILD_SHA = "ad368d561a38fcb5b78212fb6c65758ce329f2f37dd880b74705fe189d1b9504"
V3_GRAPH_STARTED_REL = "Q/runtime99-bridge-cap-graph-issuer-v3/runs/aa2b08970f0545c28a60f2c354cbafbe/started.json"
V3_GRAPH_TERMINAL_REL = "Q/runtime99-bridge-cap-graph-issuer-v3/runs/aa2b08970f0545c28a60f2c354cbafbe/terminal.json"
FAILED_READINESS_REL = "evidence/actions/f625a09bd2314cf2840e34073700e97d/terminal.json"
FAILED_READINESS_STARTED_REL = "evidence/actions/f625a09bd2314cf2840e34073700e97d/command-started.json"
FAILED_READINESS_STDERR_REL = "evidence/actions/f625a09bd2314cf2840e34073700e97d/command.stderr.log"
FAILED_READINESS_EXIT_REL = "evidence/actions/f625a09bd2314cf2840e34073700e97d/command-exit.json"
FAILED_READINESS_INNER_STARTED_REL = "evidence/actions/22ad7f1a54914b8d93c8e246ad394305/started.json"
FAILED_READINESS_INNER_TERMINAL_REL = "evidence/actions/22ad7f1a54914b8d93c8e246ad394305/terminal.json"
MAX_FILE = 32 * 1024 * 1024
MAX_JSON = 2 * 1024 * 1024
MAX_RAW_BYTES = 96 * 1024 * 1024
MAX_ARCHIVE_BYTES = 32 * 1024 * 1024
MAX_MEMBERS = 256


class PlanError(ValueError):
    pass


def need(ok: bool, code: str) -> None:
    if not ok:
        raise PlanError(code)


def sha(body: bytes) -> str:
    return hashlib.sha256(body).hexdigest()


def read_rel(rel: str, cap: int = MAX_FILE) -> bytes:
    q = PurePosixPath(rel)
    need(not q.is_absolute() and q.as_posix() == rel and "\\" not in rel
         and all(part not in ("", ".", "..") for part in q.parts), "PATH_INVALID")
    path = CAP
    for i, part in enumerate(q.parts):
        path = path / part
        st = path.lstat()
        need(not stat.S_ISLNK(st.st_mode)
             and (i == len(q.parts) - 1 or stat.S_ISDIR(st.st_mode)), "PATH_SYMLINK_OR_TYPE:" + rel)
    need(stat.S_ISREG(st.st_mode) and st.st_size <= cap, "FILE_CAP_OR_TYPE:" + rel)
    body = path.read_bytes()
    need(len(body) == st.st_size, "FILE_CHANGED:" + rel)
    return body


def object_json(body: bytes, label: str) -> dict:
    try:
        value = json.loads(body)
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise PlanError("JSON_INVALID:" + label) from None
    need(isinstance(value, dict), "JSON_NOT_OBJECT:" + label)
    return value


def actual_ref(rel: str, cap: int = MAX_FILE) -> tuple[dict, bytes]:
    body = read_rel(rel, cap)
    return {"path": rel, "bytes": len(body), "sha256": sha(body)}, body


def checked_ref(value: object, name: str, cap: int = MAX_FILE) -> tuple[dict, bytes]:
    need(isinstance(value, dict) and set(value) == {"path", "bytes", "sha256"},
         "REF_SHAPE:" + name)
    ref, body = actual_ref(value.get("path"), cap)
    need(value == ref, "REF_IDENTITY:" + name)
    return ref, body


def resolve_graph_document_sources(written: list, beforeimages: list) -> list:
    """Join retired graph outputs to exact retained copies, preserving provenance."""
    copies = {}
    for index, row in enumerate(beforeimages):
        need(isinstance(row, dict) and set(row) == {"kind", "ref"},
             "BEFOREIMAGE_ROW_SHAPE:" + str(index))
        ref = row["ref"]
        need(isinstance(ref, dict) and set(ref) == {"path", "bytes", "sha256"},
             "BEFOREIMAGE_REF_SHAPE:" + str(index))
        identity = (ref["bytes"], ref["sha256"])
        copies.setdefault(identity, []).append({"kind": row["kind"], "ref": ref})
    resolved = []
    for index, original in enumerate(written):
        identity = (original.get("bytes"), original.get("sha256"))
        candidates = copies.get(identity, [])
        need(candidates, "V3_GRAPH_BEFOREIMAGE_BODY_MISSING:" + str(index))
        # Reuse one exact beforeimage body path; original canonical path is
        # retained as provenance but never read as the archived source.
        selected = candidates[0]
        resolved.append({
            "archive_member": f"proofs/v3-graph/document-{index + 1:02d}.json",
            "source_ref": selected["ref"],
            "original_ref": {"path": original.get("path"),
                             "bytes": original.get("bytes"),
                             "sha256": original.get("sha256")},
            "beforeimage_kind": selected["kind"],
        })
    return resolved


def publication_review_binds(review: dict, build_ref: dict, freeze_ref: dict) -> bool:
    """Accept exact V3 flat or V4 prepared_ref bindings to the same outputs."""
    if (review.get("successor_build_manifest_sha256") == build_ref.get("sha256")
            and review.get("successor_source_freeze_sha256") == freeze_ref.get("sha256")
            and review.get("build_candidate_ref") == build_ref):
        return True
    prepared = review.get("prepared_ref")
    if not isinstance(prepared, dict):
        return False
    successor = prepared.get("successor_refs")
    if not isinstance(successor, dict):
        return False
    return (
        prepared.get("schema") == "runtime99-native-build-rekey-v4-prepared-v1"
        and prepared.get("status") == "ROOT_REVIEWED_INPUTS_VERIFIED_NOT_PUBLISHED"
        and successor.get("build_candidate") == build_ref
        and successor.get("source_freeze") == freeze_ref
    )


def verify_v5_parent() -> dict:
    archive_ref, archive = actual_ref(V5_ARCHIVE_REL, MAX_ARCHIVE_BYTES)
    manifest_ref, manifest_raw = actual_ref(V5_MANIFEST_REL, MAX_JSON)
    audit_ref, audit_raw = actual_ref(V5_AUDIT_REL, 2 * 1024 * 1024)
    closure_ref, closure_raw = actual_ref(V5_CLOSURE_REL, MAX_JSON)
    receipt_ref, receipt_raw = actual_ref(V5_ACTUAL_AUDIT_REL, MAX_JSON)
    manifest = object_json(manifest_raw, V5_MANIFEST_REL)
    audit = object_json(audit_raw, V5_AUDIT_REL)
    closure = object_json(closure_raw, V5_CLOSURE_REL)
    receipt = object_json(receipt_raw, V5_ACTUAL_AUDIT_REL)
    need(archive_ref["bytes"] == V5_ARCHIVE_BYTES and archive_ref["sha256"] == V5_ARCHIVE_SHA,
         "V5_ARCHIVE_PIN")
    need(closure_ref["sha256"] == V5_CLOSURE_SHA and receipt_ref["sha256"] == V5_ACTUAL_AUDIT_SHA,
         "V5_CLOSURE_OR_ACTUAL_AUDIT_PIN")
    need(manifest.get("status") == "LOCAL_ONLY_UNPUBLISHED_CANDIDATE_NOT_ADMISSION"
         and manifest.get("archive", {}).get("sha256") == V5_ARCHIVE_SHA
         and manifest.get("archive", {}).get("bytes") == V5_ARCHIVE_BYTES
         and manifest.get("member_count") == 76
         and manifest.get("raw_bytes") == 41578237, "V5_LOCAL_MANIFEST")
    need(audit.get("member_count") == 76 and audit.get("archive", {}).get("sha256") == V5_ARCHIVE_SHA
         and receipt.get("status") == "ACTUAL_V5_ARCHIVE_AND_NESTED_CLOSURE_VERIFIED"
         and receipt.get("archive_ref", {}).get("sha256") == V5_ARCHIVE_SHA
         and receipt.get("outer_member_count") == 76
         and receipt.get("v4_outer_member_count") == 80
         and receipt.get("v18_inherited_member_count") == 33, "V5_AUDIT_CHAIN")
    source = closure.get("source_archive", {})
    objects = closure.get("objects", [])
    member_audit = source.get("member_audit", {})
    need(closure.get("status") == "V5_SOURCE_PACKAGE_AND_SIX_OBJECTS_FULL_GET_VERIFIED_NOT_FULL_QUALIFICATION"
         and source.get("full_get_sha256_verified") is True
         and source.get("sha256") == V5_ARCHIVE_SHA
         and source.get("bytes") == V5_ARCHIVE_BYTES
         and isinstance(member_audit, dict)
         and member_audit.get("status") == "ALL_V5_ARCHIVE_MEMBERS_VERIFIED"
         and member_audit.get("member_count") == 76
         and member_audit.get("raw_bytes") == 41578237
         and len(member_audit.get("members", [])) == 76
         and all(row.get("verified") is True for row in member_audit.get("members", []))
         and len(objects) == 6
         and closure.get("request_counts", {}).get("object_count") == 6
         and closure.get("request_counts", {}).get("complete_get_attempts") == 6,
         "V5_REMOTE_CLOSURE")
    for i, obj in enumerate(objects):
        get = obj.get("get", {})
        need(obj.get("status") == "FULL_GET_SHA256_VERIFIED"
             and get.get("http_status") == 200
             and get.get("body_bytes") == obj.get("bytes")
             and get.get("body_sha256") == obj.get("sha256"), "V5_OBJECT_FULL_GET:" + str(i))
    need(objects[0].get("bytes") == V5_ARCHIVE_BYTES
         and objects[0].get("sha256") == V5_ARCHIVE_SHA, "V5_ARCHIVE_OBJECT_SLOT")
    # The first closure object is represented by the one embedded package body.
    # Only the other five object bodies are separate planned members.
    return {
        "archive_ref": archive_ref, "manifest_ref": manifest_ref, "audit_ref": audit_ref,
        "closure_ref": closure_ref, "actual_audit_ref": receipt_ref,
        "archive_body": archive, "objects": objects,
        "freeze_sha256": V5_FREEZE_SHA, "build_sha256": V5_BUILD_SHA,
    }


def plan_future(input_rel: str, input_sha: str) -> dict:
    input_rel = PurePosixPath(input_rel).as_posix()
    need(input_rel.startswith("Q/runtime99-source-delta-v1/package-v6-inputs/"),
         "FUTURE_INPUT_PATH")
    base = verify_v5_parent()
    input_raw = read_rel(input_rel, MAX_JSON)
    need(sha(input_raw) == input_sha, "FUTURE_INPUT_SHA")
    inputs = object_json(input_raw, input_rel)
    need(inputs.get("schema") == "runtime99-source-delta-v6-input-manifest-v1"
         and inputs.get("status") == "ROOT_REVIEWED_RUNTIME99_SOURCE_DELTA_V6_INPUTS"
         and inputs.get("reviewed_by") == "root"
         and inputs.get("campaign_id") == "lambda-granular-v3-capture-r10",
         "FUTURE_INPUT_NOT_ROOT_REVIEWED")
    for name in ("campaign_admission", "deployment_authorized", "dispatch_authorized",
                 "full_qualification_claim", "query_invoked", "lambda_invoked", "reserve_access"):
        if name in inputs:
            need(inputs[name] is False, "FUTURE_INPUT_FLAG:" + name)

    required = (
        "parent_freeze_ref", "parent_build_ref", "source_freeze_ref", "canonical_build_ref",
        "build_candidate_ref", "source_candidate_ref", "source_review_ref", "strict_result_ref",
        "preflight_ref", "stage_manifest_ref", "publication_review_ref",
        "publication_terminal_ref", "publication_result_ref",
        "v3_graph_started_ref", "v3_graph_terminal_ref", "failed_readiness_receipt_ref",
        "failed_readiness_started_ref", "failed_readiness_stderr_ref", "failed_readiness_exit_ref",
        "failed_readiness_inner_started_ref", "failed_readiness_inner_terminal_ref",
    )
    refs, bodies = {}, {}
    for key in required:
        refs[key], bodies[key] = checked_ref(inputs.get(key), key, MAX_FILE)
    need(refs["parent_freeze_ref"]["sha256"] == V5_FREEZE_SHA
         and refs["parent_build_ref"]["sha256"] == V5_BUILD_SHA,
         "PARENT_FREEZE_OR_BUILD_BINDING")
    need(refs["failed_readiness_receipt_ref"]["path"] == FAILED_READINESS_REL
         and refs["failed_readiness_started_ref"]["path"] == FAILED_READINESS_STARTED_REL
         and refs["failed_readiness_stderr_ref"]["path"] == FAILED_READINESS_STDERR_REL
         and refs["failed_readiness_exit_ref"]["path"] == FAILED_READINESS_EXIT_REL
         and refs["failed_readiness_inner_started_ref"]["path"] == FAILED_READINESS_INNER_STARTED_REL
         and refs["failed_readiness_inner_terminal_ref"]["path"] == FAILED_READINESS_INNER_TERMINAL_REL,
         "FAILED_READINESS_RECEIPT_PATH")
    failure = object_json(bodies["failed_readiness_receipt_ref"], "failed-readiness-receipt")
    need(failure.get("action_id") == "f625a09bd2314cf2840e34073700e97d"
         and failure.get("status") == "FAILED", "FAILED_READINESS_RECEIPT_STATUS")
    inner_start = object_json(bodies["failed_readiness_inner_started_ref"], "failed-readiness-inner-started")
    inner_failure = object_json(bodies["failed_readiness_inner_terminal_ref"], "failed-readiness-inner-terminal")
    need(inner_start.get("action_id") == inner_failure.get("action_id") == "22ad7f1a54914b8d93c8e246ad394305"
         and inner_start.get("operation") == inner_failure.get("operation") == "readiness"
         and inner_failure.get("status") == "FAILED"
         and inner_failure.get("error", {}).get("type") == "ValueError"
         and inner_failure.get("error", {}).get("message") == "READINESS_EPOCH_BUILD_MANIFEST_IDENTITY_MISMATCH",
         "INNER_READINESS_FAILURE_BINDING")

    future_freeze = object_json(bodies["source_freeze_ref"], "future-freeze")
    old_freeze = object_json(bodies["parent_freeze_ref"], "parent-freeze")
    future_candidate = object_json(bodies["build_candidate_ref"], "future-build-candidate")
    canonical = object_json(bodies["canonical_build_ref"], "canonical-build")
    parent_build = object_json(bodies["parent_build_ref"], "parent-build")
    need(canonical == future_candidate, "FUTURE_CANONICAL_BUILD_NOT_CANDIDATE")
    native_fields = inputs.get("native_preserved_fields")
    need(isinstance(native_fields, list) and len(native_fields) >= 5
         and all(isinstance(name, str) and name for name in native_fields)
         and len(set(native_fields)) == len(native_fields), "NATIVE_FIELDS_NOT_EXPLICITLY_PINNED")
    need(all(parent_build.get(name) == future_candidate.get(name) for name in native_fields),
         "NATIVE_BUILD_FIELDS_CHANGED")
    delta = inputs.get("source_delta_refs")
    need(isinstance(delta, list) and len(delta) == 3, "EXACT_THREE_SOURCE_DELTA_REQUIRED")
    old_rows = {row["path"]: {"bytes": row["bytes"], "sha256": row["sha256"]}
                for row in old_freeze.get("artifacts", [])}
    new_rows = {row["path"]: {"bytes": row["bytes"], "sha256": row["sha256"]}
                for row in future_freeze.get("artifacts", [])}
    need(set(old_rows) == set(new_rows), "FUTURE_FREEZE_PATHSET")
    changed = sorted(path for path in new_rows if old_rows[path] != new_rows[path])
    need(len(changed) == 3, "FUTURE_FREEZE_CHANGED_PATH_COUNT")
    delta_map, delta_bodies = {}, {}
    for index, row in enumerate(delta):
        need(isinstance(row, dict) and set(row) == {"archive_member", "ref"},
             "DELTA_ROW_SHAPE:" + str(index))
        member = row["archive_member"]
        need(isinstance(member, str) and member.startswith("source-delta/v6/")
             and len(member.encode()) <= 99, "DELTA_MEMBER_NAME:" + str(index))
        ref, body = checked_ref(row["ref"], "delta_" + str(index), MAX_FILE)
        path = ref["path"]
        need(path in changed and path not in delta_map, "DELTA_PATH_NOT_EXACT:" + path)
        need(new_rows[path] == {"bytes": len(body), "sha256": sha(body)},
             "DELTA_FREEZE_BODY:" + path)
        delta_map[path], delta_bodies[path] = member, body
    need(set(delta_map) == set(changed), "DELTA_SET_NOT_FREEZE_DIFF")

    candidate = object_json(bodies["source_candidate_ref"], "source-candidate")
    review = object_json(bodies["source_review_ref"], "source-review")
    strict = object_json(bodies["strict_result_ref"], "strict-result")
    strict_binding = strict.get("binding", {})
    build_ref = refs["build_candidate_ref"]
    freeze_ref = refs["source_freeze_ref"]
    need(review.get("candidate_ref") == refs["source_candidate_ref"]
         and review.get("successor_freeze_ref") == freeze_ref
         and review.get("successor_build_ref") == build_ref
         and candidate.get("successor_freeze_ref") == freeze_ref
         and candidate.get("successor_build_ref") == build_ref
         and strict.get("status") == "QUALIFIED_NATIVE_RUNTIME99_CONTROLLER_SOURCE_TRANSITION"
         and strict_binding.get("source_review_ref") == refs["source_review_ref"]
         and strict_binding.get("successor") == {
             "source_freeze_sha256": freeze_ref["sha256"],
             "build_manifest_sha256": build_ref["sha256"]},
         "FUTURE_SOURCE_GATE_BINDING")

    started = object_json(bodies["v3_graph_started_ref"], "v3-graph-started")
    terminal = object_json(bodies["v3_graph_terminal_ref"], "v3-graph-terminal")
    need(started.get("run_id") == terminal.get("run_id") == "aa2b08970f0545c28a60f2c354cbafbe"
         and terminal.get("status") == "LOCAL_BRIDGE_CAP_GRAPH_VALIDATED_NOT_CAMPAIGN_ADMISSION"
         and terminal.get("campaign_admission") is False
         and terminal.get("query_invoked") is False, "V3_GRAPH_RECEIPT_STATE")
    written = terminal.get("written_refs", [])
    planned = started.get("planned_document_refs", [])
    need(len(written) == len(planned) == 6 and
         {(x.get("path"), x.get("bytes"), x.get("sha256")) for x in written}
         == {(x.get("path"), x.get("bytes"), x.get("sha256")) for x in planned},
         "V3_GRAPH_WRITTEN_DOCUMENT_BINDING")
    beforeimages = inputs.get("v3_graph_beforeimage_refs")
    need(isinstance(beforeimages, list) and len(beforeimages) >= 7, "V3_GRAPH_BEFOREIMAGE_LIST")
    history_ref = terminal.get("cap_candidate_history_ref")
    need(any(row.get("ref") == history_ref for row in beforeimages if isinstance(row, dict)),
         "V3_CAP_BEFOREIMAGE_REQUIRED")
    history_body = read_rel(history_ref.get("path"), MAX_FILE)
    need(len(history_body) == history_ref.get("bytes") and sha(history_body) == history_ref.get("sha256"),
         "V3_CAP_BEFOREIMAGE_IDENTITY")
    current_graph_ids = {(row.get("bytes"), row.get("sha256")) for row in written}
    copied_graph_ids = {
        (row.get("ref", {}).get("bytes"), row.get("ref", {}).get("sha256"))
        for row in beforeimages if isinstance(row, dict)
    }
    need(current_graph_ids.issubset(copied_graph_ids), "V3_CURRENT_GRAPH_BEFOREIMAGES_MISSING")
    resolved_graph_documents = resolve_graph_document_sources(written, beforeimages)
    for index, item in enumerate(resolved_graph_documents):
        ref, body = checked_ref(item["source_ref"], "graph_document_beforeimage_" + str(index + 1), MAX_FILE)
        original = item["original_ref"]
        need(ref["bytes"] == original["bytes"] and ref["sha256"] == original["sha256"]
             and len(body) == original["bytes"] and sha(body) == original["sha256"],
             "V3_GRAPH_BEFOREIMAGE_CONTENT_BINDING:" + str(index + 1))

    published = object_json(bodies["canonical_build_ref"], "published-build")
    publication_review = object_json(bodies["publication_review_ref"], "publication-review")
    publication_terminal = object_json(bodies["publication_terminal_ref"], "publication-terminal")
    publication_result = object_json(bodies["publication_result_ref"], "publication-result")
    expected_pub_operation = inputs.get("publication_operation")
    need(isinstance(expected_pub_operation, str)
         and expected_pub_operation.startswith("runtime99-native-build-rekey")
         and refs["publication_terminal_ref"]["path"].startswith("evidence/actions/")
         and publication_terminal.get("operation") == expected_pub_operation
         and publication_terminal.get("status") == "SUCCEEDED"
         and publication_terminal.get("exit_code") == 0
         and publication_terminal.get("result", {}).get("status") == publication_result.get("status")
         and publication_result.get("status") == inputs.get("publication_result_status")
         and publication_result.get("successor_build_ref") == build_ref
         and publication_review.get("reviewed_by") == "root"
         and publication_review_binds(publication_review, build_ref, freeze_ref),
         "FUTURE_PUBLICATION_PROOF")
    action_id = PurePosixPath(refs["publication_terminal_ref"]["path"]).parts[2]
    need(publication_terminal.get("action_id") == action_id, "PUBLICATION_ACTION_PATH_BINDING")
    outputs = {row.get("path"): row for row in publication_terminal.get("outputs", [])
               if isinstance(row, dict)}
    need(outputs.get(refs["publication_result_ref"]["path"]) == refs["publication_result_ref"]
         and outputs.get(refs["canonical_build_ref"]["path"]) == refs["canonical_build_ref"],
         "PUBLICATION_OUTPUT_REFS")
    need(published == future_candidate, "PUBLISHED_BUILD_NOT_CANDIDATE")

    proof_rows = inputs.get("additional_evidence_refs")
    need(isinstance(proof_rows, list) and len(proof_rows) >= 1, "ADDITIONAL_PROOFS_REQUIRED")
    plan = []
    def add(name: str, ref: dict) -> None:
        name = PurePosixPath(name).as_posix()
        need(name and not PurePosixPath(name).is_absolute()
             and all(part not in ("", ".", "..") for part in PurePosixPath(name).parts)
             and len(name.encode()) <= 99, "MEMBER_PATH_INVALID:" + name)
        need(len(plan) < MAX_MEMBERS, "MEMBER_COUNT_CAP")
        need(type(ref.get("bytes")) is int and 0 <= ref["bytes"] <= MAX_FILE,
             "MEMBER_FILE_CAP:" + name)
        need(not any(row["archive_member"] == name for row in plan), "MEMBER_DUPLICATE:" + name)
        plan.append({"archive_member": name, "source_ref": ref,
                     "bytes": ref["bytes"], "sha256": ref["sha256"]})

    input_ref = {"path": input_rel, "bytes": len(input_raw), "sha256": sha(input_raw)}
    add("controls/package-input-manifest.json", input_ref)
    # One occurrence for the V5 archive. Its object-0 readback is an identity
    # link to this body, never a second archive member.
    add("proofs/v5-base/runtime99-source-delta-v5.tar.gz", base["archive_ref"])
    add("proofs/v5-base/remote-closure-v6.json", base["closure_ref"])
    add("proofs/v5-base/independent-audit-v2.json", base["actual_audit_ref"])
    for index, obj in enumerate(base["objects"][1:], 1):
        ref, body = actual_ref(obj.get("path"), MAX_FILE)
        need(ref["bytes"] == obj.get("bytes") and ref["sha256"] == obj.get("sha256"),
             "PARENT_SIDECAR_BODY:" + str(index))
        add(f"proofs/v5-base/readback-sidecar-{index:02d}.bin", ref)
    standard = (
        ("controls/evidence/source/freeze.json", refs["source_freeze_ref"]),
        ("controls/evidence/build/manifest.json", refs["canonical_build_ref"]),
        ("controls/published-build-candidate.json", refs["build_candidate_ref"]),
        ("proofs/successor/source-candidate.json", refs["source_candidate_ref"]),
        ("proofs/successor/source-review.json", refs["source_review_ref"]),
        ("proofs/successor/strict-source-result.json", refs["strict_result_ref"]),
        ("proofs/successor/preflight.json", refs["preflight_ref"]),
        ("proofs/successor/stage-manifest.json", refs["stage_manifest_ref"]),
        ("proofs/successor/publication-review.json", refs["publication_review_ref"]),
        ("proofs/successor/publication-terminal.json", refs["publication_terminal_ref"]),
        ("proofs/successor/publication-result.json", refs["publication_result_ref"]),
        ("proofs/v3-graph/started.json", refs["v3_graph_started_ref"]),
        ("proofs/v3-graph/terminal.json", refs["v3_graph_terminal_ref"]),
        ("proofs/failed-readiness/terminal.json", refs["failed_readiness_receipt_ref"]),
        ("proofs/failed-readiness/started.json", refs["failed_readiness_started_ref"]),
        ("proofs/failed-readiness/stderr.log", refs["failed_readiness_stderr_ref"]),
        ("proofs/failed-readiness/exit.json", refs["failed_readiness_exit_ref"]),
        ("proofs/failed-readiness/inner-started.json", refs["failed_readiness_inner_started_ref"]),
        ("proofs/failed-readiness/inner-terminal.json", refs["failed_readiness_inner_terminal_ref"]),
    )
    for name, ref in standard:
        add(name, ref)
    for row in delta:
        add(row["archive_member"], row["ref"])
    for row in resolved_graph_documents:
        add(row["archive_member"], row["source_ref"])
    for index, row in enumerate(beforeimages, 1):
        need(isinstance(row, dict) and set(row) == {"kind", "ref"}, "BEFOREIMAGE_ROW_SHAPE")
        ref, _ = checked_ref(row["ref"], "graph_beforeimage_" + str(index), MAX_FILE)
        add(f"proofs/v3-graph/beforeimage-{index:02d}.bin", ref)
    for index, row in enumerate(proof_rows, 1):
        need(isinstance(row, dict) and set(row) == {"archive_member", "ref", "kind"}
             and isinstance(row.get("kind"), str) and row["kind"], "ADDITIONAL_PROOF_ROW")
        ref, _ = checked_ref(row["ref"], "additional_" + str(index), MAX_FILE)
        add(row["archive_member"], ref)

    raw_total = sum(row["bytes"] for row in plan)
    need(raw_total <= MAX_RAW_BYTES, "PLANNED_RAW_BYTES_CAP")
    need(V5_ARCHIVE_BYTES <= MAX_ARCHIVE_BYTES, "PARENT_ARCHIVE_WITHIN_COMPRESSED_CAP")
    # Fail during planning if any future writer input path is stale or aliases
    # bytes other than the exact reviewed identity.
    for index, row in enumerate(plan):
        ref, body = checked_ref(row["source_ref"], "planned_source_" + str(index + 1), MAX_FILE)
        need(ref["bytes"] == row["bytes"] and ref["sha256"] == row["sha256"]
             and len(body) == row["bytes"] and sha(body) == row["sha256"],
             "PLANNED_SOURCE_BODY_BINDING:" + str(index + 1))
    # This is only a member plan. Future gzip size is unknown until the reviewed
    # archive is actually prepared; the later builder must enforce 32 MiB.
    return {
        "schema": "runtime99-source-delta-v6-successor-member-plan-v1",
        "status": "ROOT_REVIEWED_FUTURE_INPUTS_VALIDATED_PLAN_ONLY",
        "campaign_id": "lambda-granular-v3-capture-r10",
        "input_manifest_ref": input_ref,
        "parent_v5_archive_ref": base["archive_ref"],
        "parent_v5_archive_occurrences": 1,
        "parent_readback_archive_object_embedded_as_duplicate": False,
        "parent_v5_readback_sidecars": 5,
        "parent_v5_member_count": 76,
        "new_source_delta_paths": changed,
        "new_source_delta_count": 3,
        "v3_graph_documents": len(written),
        "v3_graph_document_provenance": resolved_graph_documents,
        "v3_graph_beforeimages": len(beforeimages),
        "failed_readiness_receipt_sha256": refs["failed_readiness_receipt_ref"]["sha256"],
        "planned_member_count": len(plan),
        "planned_raw_bytes": raw_total,
        "compressed_v6_archive_size_not_generated_or_estimated": True,
        "member_plan": plan,
        "campaign_admission": False,
        "deployment_authorized": False,
        "full_qualification_claim": False,
        "archive_created": False,
        "network_used": False,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--plan-only", action="store_true")
    parser.add_argument("--input-manifest")
    parser.add_argument("--input-manifest-sha256")
    args = parser.parse_args()
    if not args.plan_only:
        print("REFUSED: specify --plan-only; no archive can be generated by this script")
        return 2
    if not args.input_manifest or not args.input_manifest_sha256:
        print("REFUSED: exact root-reviewed future input manifest path and SHA are required")
        return 2
    try:
        report = plan_future(args.input_manifest, args.input_manifest_sha256)
    except (OSError, PlanError, ValueError, KeyError, TypeError) as exc:
        print(json.dumps({"status": "REFUSED", "reason": str(exc), "archive_created": False,
                          "network_used": False}, sort_keys=True))
        return 2
    print(json.dumps(report, sort_keys=True, separators=(",", ":")))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
