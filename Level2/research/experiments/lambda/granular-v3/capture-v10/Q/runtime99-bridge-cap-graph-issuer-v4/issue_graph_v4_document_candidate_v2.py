#!/usr/bin/env python3
"""Candidate-only V4 bridge/cap graph issuer.

The default command validates a root-reviewed input manifest and prints the
planned graph. Applying is available only with an exact, separate root decision.
It writes local authority documents only; it has no cloud, deployment, or query
operation. V3 is used solely as a hash-pinned document renderer.
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import os
import stat
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath

ROOT = Path(__file__).resolve().parents[2]
ISSUER_REL = "Q/runtime99-bridge-cap-graph-issuer-v4/issue_graph_v4_document_candidate_v2.py"
VALIDATOR_REL = "Q/runtime99-bridge-cap-graph-issuer-v4/prepare_graph_v4_candidate.py"
TEMPLATE_REL = "Q/runtime99-bridge-cap-graph-issuer-v3/issue_graph_v3_candidate.py"
# V3 renderer is immutable input: only build_docs is reused, after this exact hash check.
TEMPLATE_SHA256 = "e8f4499b5fbb74de17f52979ce1653d077fb42bd2a531f75c94f58831c680ff5"
VALIDATOR_SHA256 = "4b6b874266159b418ff773622572c84fe13188700cce8f19493566f9b7863a8b"
MANIFEST_DEFAULT = "Q/runtime99-bridge-cap-graph-issuer-v4/issuer-input-manifest-v2.json"
DECISION_REL = "Q/runtime99-bridge-cap-graph-issuer-v4/root-decision-v2.json"
RUN_ROOT = "Q/runtime99-bridge-cap-graph-issuer-v4/runs-v2"
HISTORY_ROOT = "Q/runtime99-bridge-cap-graph-issuer-v4/history-v2"
TRI = "evidence/qualification/readiness-budget-epoch-v1/cell-cap-extension-three-cells-v1"
BRIDGE = TRI + "/controller-runtime99-bridge-candidate-v1"
BRIDGE_CANDIDATE = BRIDGE + "/bridge-candidate-v1.json"
BRIDGE_REVIEW = BRIDGE + "/root-review-v1.json"
BRIDGE_ACTIVATION = BRIDGE + "/activation-v1.json"
CAP_CANDIDATE = TRI + "/candidate-v4.json"
CAP_REVIEW = TRI + "/root-review-v4.json"
CAP_ACTIVATION = TRI + "/activation-v4.json"
PARENT = {
    "source_freeze_sha256": "99a0fdc081f4435d23820418dc2d0b8ba85c9f2a2e208ce276e8dc2f0078b084",
    "build_manifest_sha256": "2731cf75f942e937a06d874f624c940b7031f5c4836ddde087cdb0d80fa04b3b",
    "deployment_index_sha256": "ee0745761bfaf68125cf4051736e0e11ea2b5455d81b5fc21cee3af650ef7fee",
    "worker_package_sha256": "abb21034d154c6129e7dd73bfd63cc4e29f4f91759c0ac7245ac3daa375d1aad",
    "telemetry_layer_sha256": "eba0ae73fd2ec7a82d466fab5e705ae3e3a6ec94d5fdda2e679349fffe00224a",
    "function_prefix": "harsh-lambda-granular-v3-r10-g99a0fdc081f4-2731cf75",
}
CAPS = {"Q1-sf5-m10240-n1": 7, "Q3-sf2-m10240-n1": 9,
        "Q6-sf2-m10240-n1": 7, "Q6-sf5-m10240-n2": 6}
WRITE_STARTED = False


class Refusal(ValueError):
    pass


def need(ok: bool, code: str) -> None:
    if not ok:
        raise Refusal(code)


def sha(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def canonical(value: object) -> bytes:
    return (json.dumps(value, sort_keys=True, indent=2, ensure_ascii=False) + "\n").encode()


def safe_path(rel: str) -> Path:
    q = PurePosixPath(rel)
    need(isinstance(rel, str) and rel and not q.is_absolute() and q.as_posix() == rel
         and "\\" not in rel and all(p not in ("", ".", "..") for p in q.parts), "PATH_INVALID")
    blocked = {"reserve", "sealed", "sealed-reserve", "confirmation", "sealed-confirmation"}
    need(not any(p.lower() in blocked for p in q.parts), "PATH_RESERVED_SCOPE")
    out = ROOT
    for part in q.parts:
        out = out / part
        need(not out.is_symlink(), "PATH_SYMLINK")
    return out


def read_bytes(rel: str, limit: int = 32 * 1024 * 1024) -> bytes:
    p = safe_path(rel)
    need(p.is_file(), "PATH_MISSING:" + rel)
    before = p.stat()
    need(stat.S_ISREG(before.st_mode) and before.st_size <= limit, "PATH_TYPE_SIZE:" + rel)
    raw = p.read_bytes()
    after = p.stat()
    need(len(raw) == before.st_size == after.st_size
         and (before.st_dev, before.st_ino, before.st_mtime_ns) ==
         (after.st_dev, after.st_ino, after.st_mtime_ns), "PATH_CHANGED:" + rel)
    return raw


def read_json_ref(row: dict, limit: int = 32 * 1024 * 1024) -> tuple[dict, dict]:
    raw = read_bytes(row["path"], limit)
    actual = {"path": row["path"], "bytes": len(raw), "sha256": sha(raw)}
    need(row == actual, "REF_DRIFT:" + row["path"])
    value = json.loads(raw)
    need(isinstance(value, dict), "REF_NOT_OBJECT:" + row["path"])
    return actual, value


def load_validator():
    raw = read_bytes(VALIDATOR_REL, 256 * 1024)
    need(sha(raw) == VALIDATOR_SHA256, "VALIDATOR_SOURCE_DRIFT")
    spec = importlib.util.spec_from_file_location("runtime99_v4_graph_validator", safe_path(VALIDATOR_REL))
    need(spec is not None and spec.loader is not None, "VALIDATOR_IMPORT")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def load_renderer():
    raw = read_bytes(TEMPLATE_REL, 128 * 1024)
    need(sha(raw) == TEMPLATE_SHA256, "V3_RENDERER_SOURCE_DRIFT")
    spec = importlib.util.spec_from_file_location("runtime99_v3_doc_renderer", safe_path(TEMPLATE_REL))
    need(spec is not None and spec.loader is not None, "RENDERER_IMPORT")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def manifest_context(path: str, expected_sha: str) -> dict:
    validator = load_validator()
    context = validator.validate_manifest(path, expected_sha)
    m = context["manifest"]
    refs, values = context["successor_refs"], context["successor_values"]
    stable = context["stable_refs"]
    need(stable.get("parent_index_ref", {}).get("sha256") == PARENT["deployment_index_sha256"],
         "PARENT_INDEX_REF")
    index_ref, index = read_json_ref(stable["parent_index_ref"], 4 * 1024 * 1024)
    need(index.get("generation", {}).get("source_freeze_sha256") == PARENT["source_freeze_sha256"]
         and index.get("generation", {}).get("build_manifest_sha256") == PARENT["build_manifest_sha256"]
         and index.get("generation", {}).get("worker_package_sha256") == PARENT["worker_package_sha256"]
         and index.get("generation", {}).get("telemetry_layer_sha256") == PARENT["telemetry_layer_sha256"]
         and index.get("generation", {}).get("function_prefix") == PARENT["function_prefix"],
         "PARENT_INDEX_IDENTITY")

    # Use V3's reviewed renderer only for the established v1/v4 output schemas.
    renderer = load_renderer()
    renderer.ISSUER_REL = ISSUER_REL
    renderer.ROOT_DECISION_REL = DECISION_REL
    renderer.RUNS_REL = RUN_ROOT
    renderer.HISTORY_REL = HISTORY_ROOT + "/candidate-v4-before-" + refs["cap_candidate_ref"]["sha256"] + ".json"
    renderer.BRIDGE_CANDIDATE_REL = BRIDGE_CANDIDATE
    renderer.BRIDGE_REVIEW_REL = BRIDGE_REVIEW
    renderer.BRIDGE_ACTIVATION_REL = BRIDGE_ACTIVATION
    renderer.CAP_CANDIDATE_REL = CAP_CANDIDATE
    renderer.CAP_REVIEW_REL = CAP_REVIEW
    renderer.CAP_ACTIVATION_REL = CAP_ACTIVATION
    renderer.OWNER_REL = stable["owner_consent_ref"]["path"]
    renderer.CONTINUITY_REL = stable["continuity_result_ref"]["path"]
    renderer.CONTINUITY_CONTRACT_REL = stable["continuity_contract_ref"]["path"]
    renderer.CONTINUITY_VERIFIER_REL = stable["continuity_verifier_ref"]["path"]
    renderer.SOURCE_CANDIDATE_REL = refs["source_candidate_ref"]["path"]
    renderer.SOURCE_REVIEW_REL = refs["source_review_ref"]["path"]
    renderer.SOURCE_GATE_REL = refs["strict_transition_ref"]["path"]
    renderer.SUCCESSOR_BUILD_CANDIDATE_REL = refs["build_candidate_ref"]["path"]
    renderer.BUILD_REKEY_TERMINAL_REL = refs["publication_terminal_ref"]["path"]
    renderer.BUILD_REKEY_RESULT_REL = refs["publication_result_ref"]["path"]
    cap_raw = read_bytes(CAP_CANDIDATE, 512 * 1024)
    need(sha(cap_raw) == refs["cap_candidate_ref"]["sha256"]
         and len(cap_raw) == refs["cap_candidate_ref"]["bytes"], "CAP_BEFOREIMAGE_DRIFT")
    renderer.CAP_V4_BYTES, renderer.CAP_V4_SHA = len(cap_raw), sha(cap_raw)

    source = values["source_candidate_ref"]
    review = values["source_review_ref"]
    strict = values["strict_transition_ref"]["binding"]
    closure = m["source_package_closure"]
    owner = stable["owner_consent_ref"]
    continuity = {key: stable[key] for key in
                  ("continuity_contract_ref", "continuity_verifier_ref", "continuity_result_ref")}
    parent_refs = source.get("parent_refs", {})
    need(set(parent_refs) == {"freeze", "build", "index"}, "SOURCE_PARENT_REFS")
    source_ref, source_review_ref = refs["source_candidate_ref"], refs["source_review_ref"]
    successor_freeze_ref, successor_build_ref = refs["freeze_ref"], refs["build_candidate_ref"]
    closure_ref, closure_review_ref = refs["source_package_closure_ref"], refs["source_package_review_ref"]
    bridge_runtime_continuity = {
        "contract_ref": continuity["continuity_contract_ref"],
        "verifier_ref": continuity["continuity_verifier_ref"],
        "result_ref": continuity["continuity_result_ref"],
    }
    need(set(bridge_runtime_continuity) == {"contract_ref", "verifier_ref", "result_ref"},
         "BRIDGE_CONTINUITY_SHAPE")
    bridge_candidate = {
        "schema": "runtime99-controller-bridge-candidate-v1",
        "status": "RUNTIME99_CONTROLLER_SUCCESSOR_BRIDGE_CANDIDATE_NOT_ACTIVE",
        "parent_runtime": PARENT,
        "parent_freeze_ref": parent_refs["freeze"],
        "parent_build_ref": parent_refs["build"],
        "parent_index_ref": parent_refs["index"],
        "owner_consent_ref": owner,
        "runtime_continuity": bridge_runtime_continuity,
        "source_transition_candidate_ref": source_ref,
        "source_transition_review_ref": source_review_ref,
        "source_package_closure_ref": closure_ref,
        "source_package_closure_review_ref": closure_review_ref,
        "issuer_input_manifest_ref": context["manifest_ref"],
        "successor_freeze_ref": successor_freeze_ref,
        "successor_build_ref": successor_build_ref,
        "controller_patch_paths": strict["changed_paths"],
        "current_runtime_identity_unchanged": True,
        "predecessor_551_rows_eligible": False,
        "new_measurements_claimed": False,
        "campaign_admission": False,
        "deployment_authorized": False,
        "scientific_qualification_reuse": False,
    }
    candidate_raw = canonical(bridge_candidate)
    graph = {
        "source": {"candidate_ref": source_ref, "review_ref": source_review_ref,
                   "strict_gate_ref": refs["strict_transition_ref"]},
        "successor": {"freeze_ref": successor_freeze_ref, "build_ref": successor_build_ref},
        "publication": {"build_rekey_terminal_ref": refs["publication_terminal_ref"],
                        "build_rekey_result_ref": refs["publication_result_ref"]},
        "parent_runtime": {"freeze_sha256": PARENT["source_freeze_sha256"],
                           "build_sha256": PARENT["build_manifest_sha256"],
                           "index_ref": index_ref,
                           "worker_package_sha256": PARENT["worker_package_sha256"],
                           "telemetry_layer_sha256": PARENT["telemetry_layer_sha256"],
                           "function_prefix": PARENT["function_prefix"]},
        "owner": owner,
        "continuity": {"contract_ref": continuity["continuity_contract_ref"],
                       "verifier_ref": continuity["continuity_verifier_ref"],
                       "result_ref": continuity["continuity_result_ref"]},
        "issuer_input_manifest_ref": context["manifest_ref"],
        "source_package_closure_ref": closure_ref,
        "source_package_closure_review_ref": closure_review_ref,
        "bridge_candidate": bridge_candidate,
        "bridge_candidate_raw": candidate_raw,
        "bridge_candidate_ref": {"path": BRIDGE_CANDIDATE, "bytes": len(candidate_raw),
                                  "sha256": sha(candidate_raw)},
        "cap_candidate_original_ref": refs["cap_candidate_ref"],
        "cap_candidate_original_raw": cap_raw,
    }
    renderer_paths = (BRIDGE_CANDIDATE, BRIDGE_REVIEW, BRIDGE_ACTIVATION,
                      CAP_CANDIDATE, CAP_REVIEW, CAP_ACTIVATION,
                      renderer.HISTORY_REL)
    return {"context": context, "renderer": renderer, "graph": graph,
            "write_paths": sorted(renderer_paths)}


def root_decision(path: str, expected_sha: str, graph: dict, write_paths: list[str]) -> tuple[dict, dict]:
    need(path == DECISION_REL, "ROOT_DECISION_PATH")
    raw = read_bytes(path, 256 * 1024)
    need(sha(raw) == expected_sha, "ROOT_DECISION_SHA")
    d = json.loads(raw)
    need(d.get("schema") == "runtime99-bridge-cap-graph-v4-root-decision"
         and d.get("status") == "ROOT_APPROVED_LOCAL_BRIDGE_CAP_GRAPH_WRITES_ONLY_V4"
         and d.get("mode") == "LOCAL_GRAPH_ISSUANCE_ONLY", "ROOT_DECISION_STATE")
    need(d.get("issuer_ref") == {"path": ISSUER_REL,
                                  "bytes": safe_path(ISSUER_REL).stat().st_size,
                                  "sha256": sha(read_bytes(ISSUER_REL, 512 * 1024))},
         "ROOT_DECISION_ISSUER_REF")
    need(d.get("issuer_input_manifest_ref") == graph["issuer_input_manifest_ref"]
         and d.get("source_package_closure_ref") == graph["source_package_closure_ref"]
         and d.get("source_package_closure_review_ref") == graph["source_package_closure_review_ref"],
         "ROOT_DECISION_INPUT_BINDING")
    want = {
        "source_freeze_ref": graph["successor"]["freeze_ref"],
        "successor_build_ref": graph["successor"]["build_ref"],
        "build_rekey_terminal_ref": graph["publication"]["build_rekey_terminal_ref"],
        "build_rekey_result_ref": graph["publication"]["build_rekey_result_ref"],
        "strict_source_gate_ref": graph["source"]["strict_gate_ref"],
        "source_candidate_ref": graph["source"]["candidate_ref"],
        "source_review_ref": graph["source"]["review_ref"],
        "runtime_parent": graph["parent_runtime"],
        "owner_consent_ref": graph["owner"],
        "runtime_continuity_result_ref": graph["continuity"]["result_ref"],
        "allowed_write_paths": write_paths,
        "pre_cap_candidate_ref": graph["cap_candidate_original_ref"],
        "campaign_admission": False, "deployment_authorized": False,
        "query_invoked": False, "cloud_calls_authorized": False,
    }
    need(all(d.get(k) == v for k, v in want.items()), "ROOT_DECISION_BINDINGS")
    need(d.get("reviewed_by") == "root" and isinstance(d.get("reviewed_utc"), str),
         "ROOT_REVIEWER_TIME")
    return d, {"ref": {"path": path, "bytes": len(raw), "sha256": sha(raw)},
               "reviewed_utc": d["reviewed_utc"]}


def preview(manifest_path: str, manifest_sha: str) -> dict:
    prepared = manifest_context(manifest_path, manifest_sha)
    graph = prepared["graph"]
    return {"schema": "runtime99-bridge-cap-graph-v4-plan",
            "status": "V4_INPUTS_VERIFIED_ROOT_DECISION_REQUIRED",
            "issuer_ref": {"path": ISSUER_REL, "bytes": safe_path(ISSUER_REL).stat().st_size,
                           "sha256": sha(read_bytes(ISSUER_REL, 512 * 1024))},
            "manifest_ref": graph["issuer_input_manifest_ref"],
            "source": graph["source"], "successor": graph["successor"],
            "publication": graph["publication"], "runtime_parent": graph["parent_runtime"],
            "source_package_closure_ref": graph["source_package_closure_ref"],
            "source_package_closure_review_ref": graph["source_package_closure_review_ref"],
            "owner_consent_ref": graph["owner"], "runtime_continuity": graph["continuity"],
            "bridge_candidate_preview": graph["bridge_candidate"],
            "pre_cap_candidate_ref": graph["cap_candidate_original_ref"],
            "allowed_write_paths": prepared["write_paths"],
            "writes_performed": False, "campaign_admission": False,
            "deployment_authorized": False, "query_invoked": False,
            "cloud_calls_performed": False}


def write_exclusive(path: Path, raw: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o644)
    try:
        with os.fdopen(fd, "wb", closefd=False) as out:
            out.write(raw); out.flush(); os.fsync(out.fileno())
    finally:
        os.close(fd)
    os.chmod(path, 0o644)
    dfd = os.open(path.parent, os.O_RDONLY)
    try:
        os.fsync(dfd)
    finally:
        os.close(dfd)


def apply(decision_sha: str, manifest_path: str, manifest_sha: str) -> dict:
    global WRITE_STARTED
    import campaign
    with campaign.campaign_lock(ROOT):
        prepared = manifest_context(manifest_path, manifest_sha)
        graph, renderer, paths = prepared["graph"], prepared["renderer"], prepared["write_paths"]
        decision, decision_meta = root_decision(DECISION_REL, decision_sha, graph, paths)
        for rel in (BRIDGE_CANDIDATE, BRIDGE_REVIEW, BRIDGE_ACTIVATION, CAP_REVIEW, CAP_ACTIVATION):
            need(not safe_path(rel).exists(), "TARGET_EXISTS:" + rel)
        cap_path = safe_path(CAP_CANDIDATE)
        before = read_bytes(CAP_CANDIDATE, 512 * 1024)
        need({"path": CAP_CANDIDATE, "bytes": len(before), "sha256": sha(before)} ==
             graph["cap_candidate_original_ref"], "CAP_BEFOREIMAGE_DRIFT")
        history = safe_path(renderer.HISTORY_REL)
        need(not history.exists(), "HISTORY_EXISTS")
        issued = datetime.now(timezone.utc).isoformat()
        docs = renderer.build_docs(graph, decision, decision_meta, issued)
        expected_document_paths = set(paths) - {renderer.HISTORY_REL}
        need(len(expected_document_paths) == 6 and set(docs) == expected_document_paths,
             "DOC_WRITE_SET")
        run_id = uuid.uuid4().hex
        run_rel = RUN_ROOT + "/" + run_id
        run_dir = safe_path(run_rel)
        now = datetime.now(timezone.utc).isoformat()
        started = {"schema": "runtime99-bridge-cap-graph-v4-started",
                   "status": "STARTED_BEFORE_GRAPH_WRITES", "run_id": run_id,
                   "started_utc": now, "decision_ref": decision_meta["ref"],
                   "manifest_ref": graph["issuer_input_manifest_ref"],
                   "planned_refs": [{"path": p, "bytes": len(b), "sha256": sha(b)}
                                    for p, b in sorted(docs.items())],
                   "cap_before_ref": graph["cap_candidate_original_ref"],
                   "cap_history_path": renderer.HISTORY_REL,
                   "campaign_admission": False, "deployment_authorized": False,
                   "query_invoked": False, "cloud_calls_performed": False}
        WRITE_STARTED = True
        run_dir.mkdir(parents=True, exist_ok=False)
        write_exclusive(run_dir / "started.json", canonical(started))
        write_exclusive(history, before)
        need(read_bytes(renderer.HISTORY_REL, 512 * 1024) == before, "HISTORY_VERIFY")
        for rel in (BRIDGE_CANDIDATE, BRIDGE_REVIEW, BRIDGE_ACTIVATION):
            write_exclusive(safe_path(rel), docs[rel])
        cap_doc = docs[CAP_CANDIDATE]
        tmp = cap_path.with_name(cap_path.name + ".v4-tmp-" + uuid.uuid4().hex)
        write_exclusive(tmp, cap_doc)
        os.replace(tmp, cap_path)
        for rel in (CAP_REVIEW, CAP_ACTIVATION):
            write_exclusive(safe_path(rel), docs[rel])
        validation = renderer.validate_postwrite()
        terminal = {"schema": "runtime99-bridge-cap-graph-v4-terminal",
                    "status": "LOCAL_BRIDGE_CAP_GRAPH_VALIDATED_NOT_CAMPAIGN_ADMISSION",
                    "run_id": run_id,
                    "started_ref": {"path": run_rel + "/started.json",
                                    "bytes": (run_dir / "started.json").stat().st_size,
                                    "sha256": sha((run_dir / "started.json").read_bytes())},
                    "decision_ref": decision_meta["ref"],
                    "manifest_ref": graph["issuer_input_manifest_ref"],
                    "written_refs": [{"path": p, "bytes": len(read_bytes(p, 2 * 1024 * 1024)),
                                      "sha256": sha(read_bytes(p, 2 * 1024 * 1024))}
                                     for p in sorted(docs)],
                    "cap_before_ref": graph["cap_candidate_original_ref"],
                    "cap_history_ref": {"path": renderer.HISTORY_REL, "bytes": len(before),
                                        "sha256": sha(before)},
                    "postwrite_validation": validation,
                    "campaign_admission": False, "deployment_authorized": False,
                    "query_invoked": False, "cloud_calls_performed": False,
                    "completed_utc": datetime.now(timezone.utc).isoformat()}
        write_exclusive(run_dir / "terminal.json", canonical(terminal))
        return terminal


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--input-manifest", default=MANIFEST_DEFAULT)
    p.add_argument("--input-manifest-sha256", required=True)
    p.add_argument("--apply-root-reviewed-graph", action="store_true")
    p.add_argument("--root-decision-sha256")
    args = p.parse_args()
    try:
        if args.apply_root_reviewed_graph:
            need(args.root_decision_sha256 is not None, "ROOT_DECISION_SHA_REQUIRED")
            out = apply(args.root_decision_sha256, args.input_manifest, args.input_manifest_sha256)
        else:
            need(args.root_decision_sha256 is None, "DECISION_SHA_REQUIRES_APPLY")
            out = preview(args.input_manifest, args.input_manifest_sha256)
        print(json.dumps(out, sort_keys=True, indent=2))
        return 0
    except (Refusal, OSError, ValueError, TypeError, KeyError) as exc:
        print(json.dumps({"status": "REFUSED", "reason": str(exc),
                          "writes_performed": "unknown_after_started" if WRITE_STARTED else False,
                          "campaign_admission": False, "deployment_authorized": False,
                          "query_invoked": False, "cloud_calls_performed": False},
                         sort_keys=True), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
