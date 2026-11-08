"""Replay the retained V4 predecessor through immutable history and V8 bytes."""
from __future__ import annotations

import json


def validate_predecessor_chain(p, root, baseline_refs: dict, v8_parent: dict) -> dict:
    need = p.need
    need(isinstance(baseline_refs, dict) and set(baseline_refs) == {
        "canonical_build", "source_closure", "native_parent"},
        "PREDECESSOR_BASELINE_REFS")
    expected_canonical = {
        "path": "evidence/build/history/manifest.json.38aa24566e350c42ff88837f3419070cc0ab6c65f3adaf0ad7af179b8534ed0a.json",
        "bytes": 12278,
                          "sha256": "38aa24566e350c42ff88837f3419070cc0ab6c65f3adaf0ad7af179b8534ed0a"}
    need(baseline_refs["canonical_build"] == expected_canonical,
         "HISTORICAL_CANONICAL_REF")
    expected_closure = {
        "path": "Q/runtime99-source-delta-v1/composite-remote-closure-v7-candidate.json",
        "bytes": 94497,
        "sha256": "5f6ef77c6846b322001cc6e2a57b90d2866b94695165a7e987c81aa3ca3873c1",
    }
    need(baseline_refs["source_closure"] == expected_closure,
         "HISTORICAL_CLOSURE_REF")
    expected_parent = {"path": p.RUNTIME_PARENT_BUILD_REL, "bytes": 12278,
                       "sha256": p.PARENT_BUILD_SHA256}
    need(baseline_refs["native_parent"] == expected_parent,
         "HISTORICAL_NATIVE_PARENT_REF")

    verifier_path, verifier_raw = p.safe_path(root, p.V4_VERIFIER_REL, 2 * 1024 * 1024)
    verifier_ref = {"path": p.V4_VERIFIER_REL, "bytes": len(verifier_raw),
                    "sha256": p.sha(verifier_raw)}
    need(verifier_ref["bytes"] == p.V4_VERIFIER_BYTES
         and verifier_ref["sha256"] == p.V4_VERIFIER_SHA256,
         "HISTORICAL_V4_VERIFIER_PIN")
    verifier = p.load_exact_module(verifier_path, verifier_raw,
                                  "runtime99_rekey_v4_historical_checks")

    wire_path, wire_raw = p.safe_path(root, p.HISTORICAL_WIRE_REL, 128 * 1024)
    wire_ref = {"path": p.HISTORICAL_WIRE_REL, "bytes": len(wire_raw),
                "sha256": p.sha(wire_raw)}
    need(wire_ref["sha256"] == p.HISTORICAL_WIRE_SHA256, "HISTORICAL_WIRE_PIN")
    wire = p.load_exact_module(wire_path, wire_raw,
                               "runtime99_rekey_historical_publication_wire")
    try:
        wire_result = wire.validate_actual_historical_wire(root)
    except Exception as exc:
        raise p.RekeyError("HISTORICAL_PUBLICATION_WIRE:" + str(exc)) from None
    need(wire_result.get("result_status") == "RUNTIME99_CONTROLLER_REKEY_PUBLISHED_NOT_FRESH_NATIVE_BUILD"
         and wire_result.get("terminal_status") == "SUCCEEDED"
         and wire_result.get("current_v8_review_accepted") is False,
         "HISTORICAL_PUBLICATION_NOT_ACCEPTED")

    result_ref, result_raw = p.file_ref(root, p.HISTORICAL_RESULT_REL, 128 * 1024)
    terminal_ref, terminal_raw = p.file_ref(root, p.HISTORICAL_TERMINAL_REL, 128 * 1024)
    need(result_ref["sha256"] == p.HISTORICAL_RESULT_SHA256
         and terminal_ref["sha256"] == p.HISTORICAL_TERMINAL_SHA256,
         "HISTORICAL_PUBLICATION_RECEIPT_PIN")
    result = json.loads(result_raw)
    terminal = json.loads(terminal_raw)
    history_ref = result.get("predecessor_history_ref")
    closure_ref = result.get("predecessor_closure_ref")
    parent_ref = result.get("runtime_parent_build_ref")
    superseded_ref = result.get("superseded_canonical_predecessor_ref")
    need(result.get("status") == "RUNTIME99_CONTROLLER_REKEY_PUBLISHED_NOT_FRESH_NATIVE_BUILD"
         and isinstance(superseded_ref, dict)
         and superseded_ref.get("bytes") == expected_canonical["bytes"]
         and superseded_ref.get("sha256") == expected_canonical["sha256"],
         "HISTORICAL_CANONICAL_PUBLICATION_BINDING")
    need(isinstance(history_ref, dict) and history_ref.get("bytes") == 12278
         and history_ref.get("sha256") == expected_canonical["sha256"]
         and history_ref.get("path") == "evidence/build/history/manifest.json." + expected_canonical["sha256"] + ".json",
         "HISTORICAL_BUILD_HISTORY_REF")
    need(closure_ref == expected_closure, "HISTORICAL_PUBLICATION_CLOSURE_BINDING")
    need(parent_ref == expected_parent, "HISTORICAL_PUBLICATION_NATIVE_PARENT_BINDING")
    need(terminal.get("operation") == "runtime99-native-build-rekey-v4"
         and terminal.get("status") == "SUCCEEDED" and terminal.get("exit_code") == 0,
         "HISTORICAL_PUBLICATION_TERMINAL_STATE")
    outputs = {row.get("path"): row for row in terminal.get("outputs", [])
               if isinstance(row, dict)}
    need(outputs.get(p.HISTORICAL_RESULT_REL) == result_ref,
         "HISTORICAL_PUBLICATION_RESULT_OUTPUT")
    published_build_ref = outputs.get(p.CANONICAL_BUILD_REL)
    need(isinstance(published_build_ref, dict)
         and published_build_ref.get("bytes") == 12278
         and published_build_ref.get("sha256") == p.CANONICAL_PREDECESSOR_SHA256,
         "HISTORICAL_PUBLICATION_SUCCESSOR_OUTPUT")

    history_actual, history_raw = p.file_ref(root, history_ref["path"], p.BUILD_LIMIT)
    need(history_actual == history_ref, "HISTORICAL_BUILD_HISTORY_IDENTITY")
    historical_build = json.loads(history_raw)
    native_parent_actual, native_parent_raw = p.file_ref(root, p.RUNTIME_PARENT_BUILD_REL,
                                                         p.BUILD_LIMIT)
    need(native_parent_actual == expected_parent, "HISTORICAL_NATIVE_PARENT_IDENTITY")
    native_parent = json.loads(native_parent_raw)
    need(historical_build.get("source_freeze_sha256") == verifier.PARENT_SOURCE_FREEZE
         and historical_build.get("previous_build_manifest_sha256") == p.PARENT_BUILD_SHA256
         and historical_build.get("controller_transition", {}).get("parent_build_sha256") == p.PARENT_BUILD_SHA256,
         "HISTORICAL_BUILD_NATIVE_LINEAGE")

    closure_actual, closure_raw = p.file_ref(root, closure_ref["path"], p.BUILD_LIMIT)
    need(closure_actual == closure_ref, "HISTORICAL_CLOSURE_IDENTITY")
    closure = json.loads(closure_raw)
    try:
        verifier.closure_is_complete(closure)
        verifier.verify_parent_freeze_member(root, closure)
        actual_native = verifier.verify_actual_native_artifacts(root, historical_build)
    except Exception as exc:
        raise p.RekeyError("HISTORICAL_V4_CHECKS:" + str(exc)) from None
    for field in verifier.NATIVE_FIELDS:
        need(historical_build.get(field) == native_parent.get(field),
             "HISTORICAL_NATIVE_FIELD:" + field)
    need(historical_build.get("lambda_dir") == native_parent.get("lambda_dir")
         and historical_build.get("worker_package_path") == native_parent.get("worker_package_path")
         and historical_build.get("telemetry_layer_path") == native_parent.get("telemetry_layer_path"),
         "HISTORICAL_NATIVE_PATHS")

    input_actual, _ = p.file_ref(root, p.HISTORICAL_INPUT_REL, 128 * 1024)
    need(input_actual["sha256"] == p.HISTORICAL_INPUT_SHA256
         and result.get("input_manifest_ref") == input_actual,
         "HISTORICAL_INPUT_MANIFEST_BINDING")

    v8_closure_actual, v8_closure_raw = p.file_ref(root, p.V8_CLOSURE_REL, 2 * 1024 * 1024)
    need(v8_parent.get("closure_ref") == v8_closure_actual,
         "HISTORICAL_V8_CLOSURE_BINDING")
    v8_closure = json.loads(v8_closure_raw)
    members = v8_closure.get("source_archive", {}).get("member_audit", {}).get("members", [])
    def archive_member(name: str) -> dict:
        rows = [row for row in members if isinstance(row, dict)
                and row.get("archive_member") == name and row.get("verified") is True]
        need(len(rows) == 1, "HISTORICAL_V8_ARCHIVE_MEMBER:" + name)
        row = rows[0]
        return {"archive_member": name, "bytes": row["bytes"], "sha256": row["sha256"],
                "mode": row["mode"]}

    closure_member = archive_member("proofs/v6-base/remote-closure.json")
    input_member = archive_member("proofs/successor/publication-input-manifest.json")
    successor_build_member = archive_member("controls/evidence/build/manifest.json")
    successor_freeze_member = archive_member("controls/evidence/source/freeze.json")
    need(closure_member["bytes"] == closure_ref["bytes"]
         and closure_member["sha256"] == closure_ref["sha256"],
         "HISTORICAL_CLOSURE_NOT_IN_V8_ARCHIVE")
    need(input_member["bytes"] == input_actual["bytes"]
         and input_member["sha256"] == input_actual["sha256"],
         "HISTORICAL_INPUT_NOT_IN_V8_ARCHIVE")
    need(successor_build_member["bytes"] == published_build_ref["bytes"]
         and successor_build_member["sha256"] == published_build_ref["sha256"],
         "HISTORICAL_SUCCESSOR_BUILD_NOT_IN_V8_ARCHIVE")
    successor_binding = result.get("source_transition", {}).get("binding", {}).get("successor", {})
    need(successor_freeze_member["sha256"] == successor_binding.get("source_freeze_sha256"),
         "HISTORICAL_SUCCESSOR_FREEZE_NOT_IN_V8_ARCHIVE")

    freeze_member = next(row for row in closure["source_archive"]["member_audit"]["members"]
                         if row.get("archive_member") == "controls/evidence/source/freeze.json")
    return {
        "canonical_build_ref": history_actual,
        "source_closure_ref": closure_ref,
        "immutable_native_parent_ref": native_parent_actual,
        "source_freeze_ref": {"archive_member": freeze_member["archive_member"],
                              "bytes": freeze_member["bytes"], "sha256": freeze_member["sha256"]},
        "actual_native_artifacts": actual_native,
        "closure_outer_members": closure["member_count"],
        "closure_inherited_members": closure["parent_v5_member_count"],
        "closure_remote_full_get_objects": len(closure["objects"]),
        "historical_publication_result_ref": result_ref,
        "historical_publication_terminal_ref": terminal_ref,
        "historical_input_manifest_ref": input_actual,
        "historical_v4_checks_ref": verifier_ref,
        "historical_wire_ref": wire_ref,
        "historical_publication_wire": wire_result,
        "historical_build_history_ref": history_actual,
        "v8_archive_historical_members": [closure_member, input_member,
                                           successor_build_member, successor_freeze_member],
    }
