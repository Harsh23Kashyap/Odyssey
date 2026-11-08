"""Strict reader for the already-used native-preserving publication wire.

This module validates actual publication metadata only. It does not publish,
write canonical evidence, or authorize a build, deployment, or query.
"""
from __future__ import annotations

import json
from pathlib import Path

CAP = Path(__file__).resolve().parents[3]
PROTOCOL_REL = "Q/runtime99-cohort-observer-transition-v1/metadata-publisher-v1/publication-protocol-v2.json"
RESULT_STATUS = "RUNTIME99_CONTROLLER_REKEY_PUBLISHED_NOT_FRESH_NATIVE_BUILD"
STRICT_STATUS = "QUALIFIED_NATIVE_RUNTIME99_CONTROLLER_SOURCE_TRANSITION"


class PublicationWireError(ValueError):
    pass


def _need(condition: bool, code: str) -> None:
    if not condition:
        raise PublicationWireError(code)


def _load(root: Path, ref: dict, max_bytes: int = 4 * 1024 * 1024) -> tuple[dict, bytes]:
    _need(isinstance(ref, dict) and set(ref) == {"path", "bytes", "sha256"}, "REF_SHAPE")
    rel = ref["path"]
    _need(isinstance(rel, str) and rel and not Path(rel).is_absolute() and ".." not in Path(rel).parts and "\\" not in rel, "REF_PATH")
    path = root / rel
    _need(path.resolve().is_relative_to(root.resolve()), "REF_ESCAPE")
    _need(not path.is_symlink() and path.is_file(), "REF_FILE")
    raw = path.read_bytes()
    import hashlib
    _need(len(raw) == ref["bytes"] and len(raw) <= max_bytes and hashlib.sha256(raw).hexdigest() == ref["sha256"], "REF_IDENTITY")
    try:
        doc = json.loads(raw)
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise PublicationWireError("REF_JSON") from None
    _need(isinstance(doc, dict), "REF_JSON_OBJECT")
    return doc, raw


def validate_result_wire(result: dict, strict: dict, refs: dict) -> str:
    """Check fields actually emitted by the V4 publisher against strict refs."""
    _need(result.get("status") == RESULT_STATUS, "RESULT_STATUS")
    _need(strict.get("status") == STRICT_STATUS, "STRICT_STATUS")
    binding = strict.get("binding")
    transition = result.get("source_transition")
    _need(isinstance(transition, dict)
          and set(transition) == {"binding", "campaign_admission", "deployment_authorized",
                                  "scientific_qualification_reuse", "status"}
          and isinstance(binding, dict) and transition.get("binding") == binding,
          "RESULT_STRICT_BINDING")
    _need(transition.get("status") == strict.get("status"),
          "RESULT_STRICT_STATUS_BINDING")
    for flag in ("campaign_admission", "deployment_authorized", "scientific_qualification_reuse"):
        _need(transition.get(flag) is False, "RESULT_TRANSITION_AUTHORITY:" + flag)
    for field, key in (
        ("source_contract_ref", "source_contract_ref"),
        ("source_candidate_ref", "source_candidate_ref"),
        ("source_transition_review_ref", "source_review_ref"),
        ("successor_build_ref", "build_candidate_ref"),
        ("input_manifest_ref", "publication_input_manifest_ref"),
        ("publisher_ref", "publication_source_ref"),
    ):
        _need(result.get(field) == refs.get(key), "RESULT_REF:" + field)
    for flag in ("campaign_admission", "deployment_authorized", "dispatch_authorized",
                 "query_invoked", "reserve_opened", "fresh_native_build_performed",
                 "generation_index_created"):
        _need(result.get(flag) is False, "RESULT_AUTHORITY:" + flag)
    return RESULT_STATUS


def validate_terminal_wire(terminal: dict, result_ref: dict, build_ref: dict,
                           publisher_ref: dict, input_ref: dict, review_ref: dict,
                           protocol: dict, root: Path = CAP) -> str:
    """Bind the real record_command terminal, including actual output refs."""
    _need(terminal.get("operation") == protocol.get("publication_operation")
          and terminal.get("status") == "SUCCEEDED" and terminal.get("exit_code") == 0,
          "TERMINAL_STATE")
    argv = terminal.get("argv")
    _need(isinstance(argv, list) and len(argv) >= 2
          and Path(argv[1]).resolve() == (root / publisher_ref["path"]).resolve(),
          "TERMINAL_PUBLISHER")
    def arg(flag: str) -> str:
        ix = [i for i, value in enumerate(argv) if value == flag]
        _need(len(ix) == 1 and ix[0] + 1 < len(argv), "TERMINAL_ARG:" + flag)
        return argv[ix[0] + 1]
    _need(arg("--input-ref-manifest") == input_ref["path"], "TERMINAL_INPUT_PATH")
    _need(arg("--input-ref-manifest-sha256") == input_ref["sha256"], "TERMINAL_INPUT_SHA")
    _need(arg("--decision") == review_ref["path"], "TERMINAL_REVIEW_PATH")
    outputs = terminal.get("outputs")
    _need(isinstance(outputs, list), "TERMINAL_OUTPUTS")
    by_path = {row.get("path"): row for row in outputs if isinstance(row, dict)}
    _need(len(by_path) == len(outputs), "TERMINAL_OUTPUT_DUPLICATE")
    for ref in (result_ref, build_ref):
        actual = by_path.get(ref["path"])
        _need(isinstance(actual, dict) and actual.get("bytes") == ref["bytes"]
              and actual.get("sha256") == ref["sha256"], "TERMINAL_OUTPUT_BINDING")
    return "SUCCEEDED"


def validate_protocol(root: Path = CAP) -> dict:
    import hashlib
    raw = (root / PROTOCOL_REL).read_bytes()
    doc = json.loads(raw)
    _need(doc.get("schema") == "runtime99-cohort-observer-publication-protocol-v2"
          and doc.get("status") == "WIRE_INTERFACE_DEFINED_NO_PUBLICATION"
          and doc.get("publication_operation") == "runtime99-native-build-rekey-v4"
          and doc.get("publication_result_status") == RESULT_STATUS
          and doc.get("root_review_status") == "ROOT_REVIEWED_RUNTIME99_NATIVE_PRESERVING_BUILD_REKEY_WITH_V8_PREDECESSOR_CLOSURE"
          and doc.get("publication_performed") is False
          and doc.get("native_recompile_authorized") is False
          and doc.get("query_invocation_authorized") is False
          and doc.get("source_or_gate_mutation") is False, "PROTOCOL_STATE")
    return {"path": PROTOCOL_REL, "bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest(), "document": doc}


def validate_actual_historical_wire(root: Path = CAP) -> dict:
    """Exercise the V4-shaped result against its retained actual V6-era record.

    This is a wire-shape regression only. The historical V6 predecessor review
    is not accepted as a current V8-predecessor publication authorization.
    """
    result_rel = "evidence/actions/3ff4a3516b0647cfbb4b32ca55f9077a/runtime99-native-build-rekey-publication.json"
    terminal_rel = "evidence/actions/3ff4a3516b0647cfbb4b32ca55f9077a/terminal.json"
    strict_rel = "Q/runtime99-controller-allowlist-v24/strict-source-transition-result-v1.json"
    manifest_rel = "Q/runtime99-v8-controller-transition-v1/metadata-publisher/actual-input-refs-v1.json"
    review_rel = "Q/runtime99-v8-controller-transition-v1/metadata-publisher/root-publication-review-v1.json"
    publisher_rel = "Q/runtime99-v8-controller-transition-v1/metadata-publisher/publish_runtime99_build_rekey_v5_candidate.py"
    result_raw=(root/result_rel).read_bytes(); terminal_raw=(root/terminal_rel).read_bytes()
    strict_raw=(root/strict_rel).read_bytes(); manifest_raw=(root/manifest_rel).read_bytes()
    review_raw=(root/review_rel).read_bytes(); publisher_raw=(root/publisher_rel).read_bytes()
    import hashlib
    ref=lambda path,raw:{"path":path,"bytes":len(raw),"sha256":hashlib.sha256(raw).hexdigest()}
    result=json.loads(result_raw); terminal=json.loads(terminal_raw); strict=json.loads(strict_raw)
    manifest=json.loads(manifest_raw); review=json.loads(review_raw)
    refs={"source_contract_ref":result["source_contract_ref"],"source_candidate_ref":result["source_candidate_ref"],
          "source_review_ref":result["source_transition_review_ref"],"build_candidate_ref":result["successor_build_ref"],
          "publication_input_manifest_ref":result["input_manifest_ref"],"publication_source_ref":result["publisher_ref"]}
    _need(result["source_transition"]["binding"]==strict["binding"],"HISTORICAL_STRICT_BINDING")
    result_status=validate_result_wire(result,strict,refs)
    publisher_ref=ref(publisher_rel,publisher_raw); input_ref=ref(manifest_rel,manifest_raw); review_ref=ref(review_rel,review_raw)
    _need(terminal["result"]["status"]==result_status,"HISTORICAL_TERMINAL_STATUS")
    outputs={x["path"]:x for x in terminal["outputs"]}
    result_ref=ref(result_rel,result_raw); build_ref=outputs["evidence/build/manifest.json"]
    _need(outputs[result_rel]==result_ref,"HISTORICAL_RESULT_OUTPUT")
    validate_terminal_wire(terminal,result_ref,build_ref,publisher_ref,input_ref,review_ref,
                           validate_protocol(root)["document"], root)
    _need(manifest.get("schema")==validate_protocol(root)["document"]["input_manifest_schema"],"HISTORICAL_INPUT_SCHEMA")
    _need(review.get("schema")==validate_protocol(root)["document"]["root_review_schema"],"HISTORICAL_REVIEW_SCHEMA")
    # The old V6 review is deliberately rejected under the current V8 label.
    _need(review.get("status")!="ROOT_REVIEWED_RUNTIME99_NATIVE_PRESERVING_BUILD_REKEY_WITH_V8_PREDECESSOR_CLOSURE",
          "HISTORICAL_REVIEW_MUST_NOT_PROMOTE")
    return {"result_status":result_status,"terminal_status":"SUCCEEDED","historical_review_status":review.get("status"),
            "current_v8_review_accepted":False,"source_transition_binding_join":True}
