#!/usr/bin/env python3
"""Read-only integration check for V2 continuity naming and rendered refs.

The test runs the real input validator and V3 renderer in memory. Its synthetic
decision timestamp/ref are test-only and no authority documents are written.
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
ISSUER_REL = "Q/runtime99-bridge-cap-graph-issuer-v4/issue_graph_v4_document_candidate_v2.py"
EXPECTED_CONTINUITY_KEYS = {"contract_ref", "verifier_ref", "result_ref"}


def load_issuer():
    path = ROOT / ISSUER_REL
    spec = importlib.util.spec_from_file_location("runtime99_v4_doc_issuer_v2_test", path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def ref(path: str, raw: bytes) -> dict:
    return {"path": path, "bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest()}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--input-manifest", required=True)
    parser.add_argument("--input-sha256", required=True)
    args = parser.parse_args()

    issuer = load_issuer()
    prepared = issuer.manifest_context(args.input_manifest, args.input_sha256)
    graph = prepared["graph"]
    candidate = graph["bridge_candidate"]
    continuity = candidate["runtime_continuity"]
    assert set(continuity) == EXPECTED_CONTINUITY_KEYS
    assert continuity == graph["continuity"]

    decision_ref = {"ref": {"path": "TEST_ONLY_NO_AUTHORITY", "bytes": 0,
                             "sha256": "0" * 64},
                    "reviewed_utc": "TEST_ONLY_NO_AUTHORITY"}
    docs = prepared["renderer"].build_docs(
        graph, {}, decision_ref, "TEST_ONLY_NO_AUTHORITY")
    expected_paths = set(prepared["write_paths"]) - {
        prepared["renderer"].HISTORY_REL}
    assert len(expected_paths) == 6 and set(docs) == expected_paths
    parsed = {path: json.loads(raw) for path, raw in docs.items()}

    candidate_path = issuer.BRIDGE_CANDIDATE
    review_path = issuer.BRIDGE_REVIEW
    activation_path = issuer.BRIDGE_ACTIVATION
    cap_candidate_path = issuer.CAP_CANDIDATE
    cap_review_path = issuer.CAP_REVIEW
    cap_activation_path = issuer.CAP_ACTIVATION
    candidate_ref = ref(candidate_path, docs[candidate_path])
    review_ref = ref(review_path, docs[review_path])
    cap_candidate_ref = ref(cap_candidate_path, docs[cap_candidate_path])
    cap_review_ref = ref(cap_review_path, docs[cap_review_path])

    assert parsed[candidate_path] == candidate
    assert parsed[review_path]["candidate_ref"] == candidate_ref
    assert parsed[review_path]["runtime_continuity_result_ref"] == continuity["result_ref"]
    assert parsed[activation_path]["candidate_ref"] == candidate_ref
    assert parsed[activation_path]["root_review_ref"] == review_ref
    assert parsed[activation_path]["runtime_continuity_result_ref"] == continuity["result_ref"]

    cap_candidate = parsed[cap_candidate_path]
    bridge_refs = {"candidate_ref": candidate_ref, "root_review_ref": review_ref,
                   "activation_ref": ref(activation_path, docs[activation_path])}
    assert cap_candidate["runtime99_bridge_refs"] == bridge_refs
    assert parsed[cap_review_path]["candidate_ref"] == cap_candidate_ref
    assert parsed[cap_review_path]["runtime99_bridge_refs"] == bridge_refs
    assert parsed[cap_review_path]["runtime_continuity"] == continuity
    assert parsed[cap_activation_path]["candidate_ref"] == cap_candidate_ref
    assert parsed[cap_activation_path]["root_review_ref"] == cap_review_ref
    assert parsed[cap_activation_path]["runtime99_bridge_refs"] == bridge_refs

    print(json.dumps({"status": "PASS_READ_ONLY_RENDER_CONTRACT",
                      "manifest_ref": prepared["context"]["manifest_ref"],
                      "continuity_keys": sorted(continuity),
                      "rendered_document_count": len(docs),
                      "rendered_paths": sorted(docs),
                      "writes_performed": False,
                      "campaign_admission": False,
                      "deployment_authorized": False,
                      "query_invoked": False}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
