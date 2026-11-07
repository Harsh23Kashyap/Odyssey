#!/usr/bin/env python3
"""Read-only validator for a V4 runtime99 bridge/cap graph input manifest.

This deliberately prepares no authority documents and has no write/apply mode.
Every evolving artifact is supplied by an exact path/size/SHA ref in a separately
root-reviewed manifest; the immutable runtime99 parent, owner scope, and 37-row
continuity contract remain fixed here.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import stat
from pathlib import Path, PurePosixPath

ROOT = Path(__file__).resolve().parents[2]
ISSUER_REL = "Q/runtime99-bridge-cap-graph-issuer-v4/prepare_graph_v4_candidate.py"
MANIFEST_SCHEMA = "runtime99-bridge-cap-graph-v4-input-manifest"
MANIFEST_STATUS = "ROOT_REVIEWED_V4_GRAPH_INPUTS_NOT_ADMISSION"

PARENT = {
    "source_freeze_sha256": "99a0fdc081f4435d23820418dc2d0b8ba85c9f2a2e208ce276e8dc2f0078b084",
    "build_manifest_sha256": "2731cf75f942e937a06d874f624c940b7031f5c4836ddde087cdb0d80fa04b3b",
    "deployment_index_sha256": "ee0745761bfaf68125cf4051736e0e11ea2b5455d81b5fc21cee3af650ef7fee",
    "worker_package_sha256": "abb21034d154c6129e7dd73bfd63cc4e29f4f91759c0ac7245ac3daa375d1aad",
    "telemetry_layer_sha256": "eba0ae73fd2ec7a82d466fab5e705ae3e3a6ec94d5fdda2e679349fffe00224a",
    "function_prefix": "harsh-lambda-granular-v3-r10-g99a0fdc081f4-2731cf75",
}
CAPS = {
    "Q1-sf5-m10240-n1": 7,
    "Q3-sf2-m10240-n1": 9,
    "Q6-sf2-m10240-n1": 7,
    "Q6-sf5-m10240-n2": 6,
}
CONTINUITY_SHA = "13cf3eb13e7bcd7596acaf95200edcadbf7ff5b3aa37db48359d94790e5293f2"
OWNER_SHA = "108ef096a82761318484006ab09373f22a603780c4d4a22b9d1822c716c2dc85"


class Refusal(ValueError):
    pass


def need(ok: bool, code: str) -> None:
    if not ok:
        raise Refusal(code)


def sha(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def safe_path(rel: str) -> Path:
    q = PurePosixPath(rel)
    need(isinstance(rel, str) and rel and not q.is_absolute() and q.as_posix() == rel
         and "\\" not in rel and all(part not in ("", ".", "..") for part in q.parts),
         "PATH_INVALID")
    blocked = {"reserve", "sealed", "sealed-reserve", "confirmation", "sealed-confirmation"}
    need(not any(part.lower() in blocked for part in q.parts), "PATH_RESERVED_SCOPE")
    p = ROOT
    for part in q.parts:
        p = p / part
        need(not p.is_symlink(), "PATH_SYMLINK")
    return p


def read_ref(row: object, limit: int = 32 * 1024 * 1024) -> tuple[dict, bytes]:
    need(isinstance(row, dict) and set(row) == {"path", "bytes", "sha256"}, "REF_SHAPE")
    rel = row["path"]
    p = safe_path(rel)
    need(p.is_file(), "REF_MISSING:" + str(rel))
    before = p.stat()
    need(stat.S_ISREG(before.st_mode) and isinstance(row["bytes"], int)
         and 0 <= row["bytes"] <= limit and before.st_size == row["bytes"], "REF_SIZE")
    data = p.read_bytes()
    after = p.stat()
    need(len(data) == before.st_size == after.st_size
         and (before.st_dev, before.st_ino, before.st_mtime_ns) ==
         (after.st_dev, after.st_ino, after.st_mtime_ns), "REF_CHANGED")
    actual = {"path": rel, "bytes": len(data), "sha256": sha(data)}
    need(actual == row, "REF_SHA")
    return actual, data


def json_ref(row: object, limit: int = 32 * 1024 * 1024) -> tuple[dict, dict]:
    ref, raw = read_ref(row, limit)
    try:
        value = json.loads(raw)
    except (UnicodeError, json.JSONDecodeError) as exc:
        raise Refusal("REF_JSON") from exc
    need(isinstance(value, dict), "REF_JSON_OBJECT")
    return ref, value


def validate_manifest(path: str, expected_sha256: str) -> dict:
    manifest_ref, m = json_ref({"path": path, "bytes": safe_path(path).stat().st_size,
                                "sha256": sha(safe_path(path).read_bytes())}, 512 * 1024)
    need(isinstance(expected_sha256, str) and len(expected_sha256) == 64
         and manifest_ref["sha256"] == expected_sha256, "MANIFEST_SHA")
    need(m.get("schema") == MANIFEST_SCHEMA and m.get("status") == MANIFEST_STATUS,
         "MANIFEST_STATE")
    need(m.get("campaign_admission") is False and m.get("deployment_authorized") is False
         and m.get("query_invoked") is False and m.get("cloud_calls_performed") is False,
         "MANIFEST_AUTHORITY_FLAGS")
    issuer = m.get("issuer_ref")
    need(issuer == {"path": ISSUER_REL, "bytes": safe_path(ISSUER_REL).stat().st_size,
                    "sha256": sha(safe_path(ISSUER_REL).read_bytes())}, "ISSUER_REF")
    parent = m.get("runtime_parent")
    need(parent == PARENT, "RUNTIME_PARENT_DRIFT")

    # Exact stable approvals; these are carried across controller rekeys and
    # cannot be replaced by the V3 publication/closure evidence.
    refs = m.get("stable_refs", {})
    need(refs.get("owner_consent_ref", {}).get("sha256") == OWNER_SHA
         and refs.get("owner_consent_ref", {}).get("path") ==
         "evidence/qualification/readiness-budget-epoch-v1/cell-cap-extension-three-cells-v1/owner-consent-v1.json",
         "OWNER_REF")
    need(refs.get("continuity_contract_ref", {}).get("sha256") ==
         "5dc30b8c3103a95ee06ddf44038e6f45e33eff54dd7c1364aca39362f3294f5f"
         and refs.get("continuity_verifier_ref", {}).get("sha256") ==
         "3f5bec9dce404f9c39b13009f05e08ff095c33b5c0b4a5bc8657b67fd7b6938a",
         "CONTINUITY_SOURCE_REFS")
    _, owner = json_ref(refs.get("owner_consent_ref"), 64 * 1024)
    need(owner.get("schema") == "readiness-three-cell-owner-consent-v1"
         and owner.get("status") == "OWNER_APPROVED_NOT_ACTIVATED"
         and owner.get("maximum_additional_attempts") == 6
         and owner.get("shared_readiness_ceiling") == 231
         and owner.get("global_attempt_ceiling") == 15584
         and owner.get("cells") == [
             {"cell_id": "Q6-sf2-m10240-n1", "old_absolute_cap": 5,
              "new_absolute_cap": 7, "additional_attempts_max": 2},
             {"cell_id": "Q1-sf5-m10240-n1", "old_absolute_cap": 5,
              "new_absolute_cap": 7, "additional_attempts_max": 2},
             {"cell_id": "Q6-sf5-m10240-n2", "old_absolute_cap": 4,
              "new_absolute_cap": 6, "additional_attempts_max": 2},
         ]
         and owner.get("all_previous_dispatches_remain_charged") is True
         and owner.get("all_other_cells_unchanged") is True
         and owner.get("dispatch_refunds") is False, "OWNER_SCOPE")
    need(refs.get("continuity_result_ref", {}).get("sha256") == CONTINUITY_SHA,
         "CONTINUITY_REF")
    _, continuity = json_ref(refs.get("continuity_result_ref"), 2 * 1024 * 1024)
    need(continuity.get("source_freeze_sha256") == PARENT["source_freeze_sha256"]
         and continuity.get("build_manifest_sha256") == PARENT["build_manifest_sha256"]
         and continuity.get("deployment_index_sha256") == PARENT["deployment_index_sha256"]
         and continuity.get("current_dispatches") == 37
         and continuity.get("current_settled") == 37
         and continuity.get("current_eligible") == 37
         and continuity.get("query_invoked") is False
         and continuity.get("campaign_admission") is False, "CONTINUITY_SCOPE")

    successor = m.get("successor", {})
    expected = ("freeze_ref", "build_candidate_ref", "strict_transition_ref",
                "publication_terminal_ref", "publication_result_ref",
                "source_candidate_ref", "source_review_ref", "source_package_closure_ref",
                "source_package_review_ref", "cap_candidate_ref", "admission_module_ref",
                "cap_module_ref")
    need(set(successor) == set(expected), "SUCCESSOR_REF_SET")
    loaded = {}
    values = {}
    for name in expected:
        if name in ("admission_module_ref", "cap_module_ref"):
            r, _ = read_ref(successor[name], 1024 * 1024)
            value = None
        else:
            r, value = json_ref(successor[name], 32 * 1024 * 1024)
        loaded[name] = r
        values[name] = value
    freeze = values["freeze_ref"]
    build = values["build_candidate_ref"]
    need(freeze.get("status") == "FROZEN" and isinstance(freeze.get("artifacts"), list),
         "SUCCESSOR_FREEZE_STATE")
    need(build.get("source_freeze_sha256") == loaded["freeze_ref"]["sha256"]
         and build.get("previous_build_manifest_sha256") == PARENT["build_manifest_sha256"]
         and build.get("controller_transition", {}).get("parent_build_sha256") ==
         PARENT["build_manifest_sha256"]
         and isinstance(build.get("controller_transition", {}).get("authority_sha256"), str)
         and isinstance(build.get("schema_version"), int),
         "SUCCESSOR_BUILD_BINDING")
    native_fields = ("package_sha256", "telemetry_layer_sha256", "bootstrap_sha256",
                     "extension_sha256", "launcher_sha256", "remote_trace_memory_identity",
                     "build_toolchain", "architecture", "bootstrap_build_profile",
                     "extension_build_profile", "extension_profile_override",
                     "extension_payload_install_path", "launcher_rlimit_as_bytes")
    need(all(build.get(field) is not None for field in native_fields),
         "SUCCESSOR_NATIVE_FIELDS_MISSING")
    old_build_path = ("evidence/qualification/readiness-budget-epoch-v1/"
                      "cell-cap-extension-three-cells-v1/candidate-v1/"
                      "runtime99-parent-v1/build-manifest.json")
    old_build_raw = safe_path(old_build_path).read_bytes()
    old_build = json.loads(old_build_raw)
    need(sha(old_build_raw) == PARENT["build_manifest_sha256"]
         and all(old_build.get(field) == build.get(field) for field in native_fields)
         and build.get("package_sha256") == PARENT["worker_package_sha256"]
         and build.get("telemetry_layer_sha256") == PARENT["telemetry_layer_sha256"],
         "NATIVE_PARENT_FIELDS_CHANGED")
    strict = values["strict_transition_ref"].get("binding", {})
    need(values["strict_transition_ref"].get("status") ==
         "QUALIFIED_NATIVE_RUNTIME99_CONTROLLER_SOURCE_TRANSITION"
         and strict.get("successor") == {
             "source_freeze_sha256": loaded["freeze_ref"]["sha256"],
             "build_manifest_sha256": loaded["build_candidate_ref"]["sha256"]}
         and values["strict_transition_ref"].get("campaign_admission") is False
         and strict.get("deployment_authorized") is False, "STRICT_TRANSITION_BINDING")
    source = values["source_candidate_ref"]
    review = values["source_review_ref"]
    need(review.get("candidate_ref") == loaded["source_candidate_ref"]
         and review.get("successor_freeze_ref") == loaded["freeze_ref"]
         and review.get("successor_build_ref") == loaded["build_candidate_ref"],
         "SOURCE_REVIEW_BINDING")
    need(build.get("controller_transition", {}).get("authority_sha256") ==
         review.get("authority_sha256"), "BUILD_SOURCE_AUTHORITY_BINDING")
    need(strict.get("active_current", {}).get("source_freeze_sha256") ==
         PARENT["source_freeze_sha256"]
         and strict.get("active_current", {}).get("build_manifest_sha256") ==
         PARENT["build_manifest_sha256"]
         and strict.get("active_current", {}).get("deployment_index_sha256") ==
         PARENT["deployment_index_sha256"]
         and strict.get("source_review_ref") == loaded["source_review_ref"],
         "STRICT_PARENT_OR_REVIEW_BINDING")
    terminal = values["publication_terminal_ref"]
    publication = values["publication_result_ref"]
    need(m.get("publication_operation") == "runtime99-native-build-rekey-v4"
         and terminal.get("status") == "SUCCEEDED" and terminal.get("exit_code") == 0
         and terminal.get("operation") == "runtime99-native-build-rekey-v4"
         and publication.get("status") ==
         "RUNTIME99_NATIVE_PRESERVING_BUILD_REKEY_PUBLISHED_NOT_DEPLOYED"
         and publication.get("query_invoked") is False
         and publication.get("deployment_authorized") is False,
         "PUBLICATION_NOT_SUCCESSFULLY_BOUND")
    need(publication.get("successor_build_ref") == loaded["build_candidate_ref"],
         "PUBLICATION_BUILD_REF")
    published_strict = publication.get("strict_source_result")
    need(publication.get("strict_source_result_ref") == loaded["strict_transition_ref"]
         and published_strict == values["strict_transition_ref"]
         and published_strict.get("status") == "QUALIFIED_NATIVE_RUNTIME99_CONTROLLER_SOURCE_TRANSITION"
         and published_strict.get("campaign_admission") is False
         and published_strict.get("deployment_authorized") is False
         and published_strict.get("scientific_qualification_reuse") is False
         and published_strict.get("binding", {}).get("successor") == {
             "source_freeze_sha256": loaded["freeze_ref"]["sha256"],
             "build_manifest_sha256": loaded["build_candidate_ref"]["sha256"]}
         and published_strict.get("binding", {}).get("source_review_ref") == loaded["source_review_ref"]
         and published_strict.get("binding", {}).get("active_current", {}).get("source_freeze_sha256") ==
         PARENT["source_freeze_sha256"]
         and published_strict.get("binding", {}).get("active_current", {}).get("build_manifest_sha256") ==
         PARENT["build_manifest_sha256"]
         and published_strict.get("binding", {}).get("active_current", {}).get("deployment_index_sha256") ==
         PARENT["deployment_index_sha256"]
         and publication.get("fresh_native_build_performed") is False
         and publication.get("generation_index_created") is False
         and publication.get("query_invoked") is False,
         "PUBLICATION_TRANSITION_BINDING")

    closure = values["source_package_closure_ref"]
    closure_review = values["source_package_review_ref"]
    need(closure.get("source_freeze_sha256") == loaded["freeze_ref"]["sha256"]
         and closure.get("build_manifest_sha256") == loaded["build_candidate_ref"]["sha256"],
         "CLOSURE_SUCCESSOR_BINDING")
    need(closure.get("status") == m.get("source_package_closure_status")
         and closure.get("schema") == m.get("source_package_closure_schema")
         and closure.get("query_invoked") is False
         and closure.get("campaign_admission") is False
         and closure.get("deployment_authorized") is False,
         "CLOSURE_STATE")
    objects = closure.get("objects")
    members = closure.get("members")
    need(isinstance(objects, list) and len(objects) == 6
         and all(isinstance(o, dict) and o.get("status") == "FULL_GET_SHA256_VERIFIED"
                 and isinstance(o.get("get"), dict)
                 and o["get"].get("http_status") == 200
                 and o["get"].get("body_sha256") == o.get("sha256")
                 and o["get"].get("body_bytes") == o.get("bytes")
                 and o["get"].get("content_length") == o.get("bytes")
                 and o["get"].get("request_id") for o in objects)
         and isinstance(members, list) and len(members) == closure.get("member_count")
         and len({row.get("archive_member") for row in members if isinstance(row, dict)}) == len(members)
         and all(isinstance(row, dict) and row.get("verified") is True
                 and isinstance(row.get("bytes"), int) and row.get("bytes") >= 0
                 and isinstance(row.get("sha256"), str) and len(row.get("sha256")) == 64
                 for row in members), "CLOSURE_SIX_GETS_AND_MEMBER_AUDIT")
    approved_objects = [
        {key: obj[key] for key in ("path", "bytes", "sha256", "object_name")}
        for obj in objects if obj.get("path") != loaded["source_package_review_ref"]["path"]
    ]
    need(closure.get("root_preservation_review_ref") == loaded["source_package_review_ref"]
         and closure_review.get("descriptor_ref") == closure.get("source_descriptor_ref")
         and closure_review.get("uploader_ref") == closure.get("uploader_ref")
         and closure_review.get("schema") == m.get("source_package_review_schema")
         and closure_review.get("status") == m.get("source_package_review_status")
         and closure_review.get("approved_object_refs") == approved_objects
         and closure_review.get("campaign_admission") is False
         and closure_review.get("deployment_authorized") is False,
         "CLOSURE_REVIEW_BINDING")

    cap = values["cap_candidate_ref"]
    need(cap.get("status") == "OWNER_APPROVED_ROOT_REVIEW_PENDING"
         and cap.get("scope", {}).get("shared_readiness_ceiling_after") == 231
         and cap.get("scope", {}).get("global_attempt_ceiling_after") == 15584
         and cap.get("scope", {}).get("all_previous_dispatches_remain_charged") is True
         and cap.get("scope", {}).get("dispatch_refunds") is False,
         "CAP_CANDIDATE_SCOPE")
    current_caps = cap.get("current_absolute_cell_caps")
    proposed_caps = cap.get("proposed_absolute_cell_caps")
    need(isinstance(current_caps, dict) and isinstance(proposed_caps, dict)
         and len(current_caps) == 40 and set(proposed_caps) == set(current_caps),
         "CAP_TARGET_KEYSET")
    expected_before = {
        "Q1-sf5-m10240-n1": 5,
        "Q3-sf2-m10240-n1": 9,
        "Q6-sf2-m10240-n1": 5,
        "Q6-sf5-m10240-n2": 4,
    }
    need(all(current_caps.get(cell) == value for cell, value in expected_before.items()),
         "CAP_TARGET_PREIMAGE")
    need(all(proposed_caps.get(cell) == value for cell, value in CAPS.items()),
         "CAP_TARGET_VALUES")
    need(all(proposed_caps[cell] == current_caps[cell]
             for cell in current_caps if cell not in CAPS),
         "CAP_UNCHANGED_CELLS")
    need(loaded["cap_candidate_ref"]["path"] ==
         "evidence/qualification/readiness-budget-epoch-v1/cell-cap-extension-three-cells-v1/candidate-v4.json",
         "CAP_PATH")
    for key in ("admission_module_ref", "cap_module_ref"):
        # Ensure these are exact regular source files, but do not import or execute them.
        read_ref(successor[key], 1024 * 1024)

    return {
        "manifest_ref": manifest_ref,
        "runtime_parent": PARENT,
        "successor_refs": loaded,
        "successor_values": values,
        "manifest": m,
        "stable_refs": refs,
        "approved_caps": CAPS,
        "current_runtime_continuity_rows": 37,
        "source_package_object_count": 6,
        "writes_performed": False,
        "campaign_admission": False,
        "deployment_authorized": False,
        "query_invoked": False,
        "cloud_calls_performed": False,
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--input-manifest", required=True)
    parser.add_argument("--input-manifest-sha256", required=True)
    args = parser.parse_args()
    try:
        print(json.dumps(validate_manifest(args.input_manifest, args.input_manifest_sha256),
                         sort_keys=True, indent=2))
        return 0
    except (Refusal, OSError, ValueError, TypeError, KeyError) as exc:
        print(json.dumps({"status": "REFUSED", "reason": str(exc),
                          "writes_performed": False, "campaign_admission": False,
                          "deployment_authorized": False, "query_invoked": False},
                         sort_keys=True), file=__import__("sys").stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
