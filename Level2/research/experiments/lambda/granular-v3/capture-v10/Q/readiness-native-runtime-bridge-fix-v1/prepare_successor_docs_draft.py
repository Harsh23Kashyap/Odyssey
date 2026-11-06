#!/usr/bin/env python3
"""Prepare non-authoritative readiness-doc successors for independent root review."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

CAMPAIGN_FREEZE = "evidence/source/freeze.json"
CAMPAIGN_BUILD = "evidence/build/manifest.json"
DOC_DIR = "evidence/qualification/readiness-budget-epoch-v1/native-epoch-successor-v1"
DOCS = {
    "candidate": DOC_DIR + "/candidate.json",
    "review": DOC_DIR + "/root-review-v1.json",
    "activation": DOC_DIR + "/activation-v1.json",
    "restart": DOC_DIR + "/readiness-restart-review-v1.json",
}
BRIDGE_DIR = "evidence/qualification/readiness-budget-epoch-v1/cell-cap-extension-three-cells-v1/controller-runtime99-bridge-candidate-v1"
BRIDGE_CANDIDATE = BRIDGE_DIR + "/bridge-candidate-v1.json"


def ref(root: Path, relative: str) -> dict:
    path = root / relative
    if path.is_symlink() or not path.is_file():
        raise ValueError("DRAFT_INPUT_MISSING_OR_SYMLINK:" + relative)
    raw = path.read_bytes()
    return {"path": relative, "bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest()}


def read_json(root: Path, relative: str) -> dict:
    return json.loads((root / relative).read_bytes())


def write_json(path: Path, value: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    raw = (json.dumps(value, sort_keys=True, indent=2) + "\n").encode()
    with path.open("xb") as stream:
        stream.write(raw)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path, required=True)
    args = parser.parse_args()
    root = args.root.resolve(strict=True)
    out = Path(__file__).resolve().parent / "successor-docs-draft-v2"
    out.mkdir(parents=True, exist_ok=True)

    old_candidate_ref = ref(root, DOCS["candidate"])
    old_review_ref = ref(root, DOCS["review"])
    old_activation_ref = ref(root, DOCS["activation"])
    restart_ref = ref(root, DOCS["restart"])
    old_candidate = read_json(root, DOCS["candidate"])
    old_review = read_json(root, DOCS["review"])
    old_activation = read_json(root, DOCS["activation"])
    history_dir = out / "immutable-beforeimages"
    history_dir.mkdir(parents=True, exist_ok=True)
    preserved_beforeimages = {}
    for label, old_ref in (("candidate", old_candidate_ref), ("review", old_review_ref),
                           ("activation", old_activation_ref)):
        raw = (root / old_ref["path"]).read_bytes()
        history_path = history_dir / (old_ref["sha256"] + ".json")
        with history_path.open("xb") as stream:
            stream.write(raw)
        if hashlib.sha256(history_path.read_bytes()).hexdigest() != old_ref["sha256"]:
            raise ValueError("DRAFT_BEFOREIMAGE_COPY_MISMATCH:" + label)
        preserved_beforeimages[label] = {"path": str(history_path.relative_to(Path(__file__).resolve().parent)),
                                         "bytes": len(raw), "sha256": old_ref["sha256"]}
    bridge = read_json(root, BRIDGE_CANDIDATE)
    owner_path = "evidence/qualification/readiness-budget-epoch-v1/cell-cap-extension-three-cells-v1/owner-consent-v1.json"
    owner_ref = ref(root, owner_path)
    owner = read_json(root, owner_path)
    current_freeze = read_json(root, CAMPAIGN_FREEZE)
    current_rows = {row.get("path"): row for row in current_freeze.get("artifacts", [])}
    current_gate_row = current_rows.get("python/current_native_qualification_transition.py")
    live_gate_ref = ref(root, "python/current_native_qualification_transition.py")
    if (not isinstance(current_gate_row, dict)
            or current_gate_row.get("bytes") != live_gate_ref["bytes"]
            or current_gate_row.get("sha256") != live_gate_ref["sha256"]):
        raise ValueError("DRAFT_CURRENT_GATE_NOT_IN_CURRENT_FREEZE")

    candidate = dict(old_candidate)
    candidate["native_transition_gate_ref"] = live_gate_ref
    candidate_ref = {"path": DOCS["candidate"],
                     "bytes": len((json.dumps(candidate, sort_keys=True, indent=2) + "\n").encode()),
                     "sha256": hashlib.sha256((json.dumps(candidate, sort_keys=True, indent=2) + "\n").encode()).hexdigest()}
    # Canonical JSON formatting for the candidate ref must match the body written below.
    candidate_raw = (json.dumps(candidate, sort_keys=True, indent=2) + "\n").encode()
    candidate_ref["bytes"] = len(candidate_raw)
    candidate_ref["sha256"] = hashlib.sha256(candidate_raw).hexdigest()

    review = dict(old_review)
    review["candidate_ref"] = candidate_ref
    review["status"] = "PENDING_ROOT_REVIEW"
    review["generation"] = old_candidate["successor_generation"]
    review["generation_index_sha256"] = old_candidate["successor_index_ref"]["sha256"]
    review["deployment_identity"] = old_candidate["successor_deployment_identity"]
    review["restart_review_ref"] = restart_ref

    activation = dict(old_activation)
    activation["candidate_ref"] = candidate_ref
    activation["status"] = "PENDING_ROOT_ACTIVATION"
    activation["root_review_sha256"] = None
    activation["generation"] = old_candidate["successor_generation"]
    activation["generation_index_sha256"] = old_candidate["successor_index_ref"]["sha256"]
    activation["deployment_identity"] = old_candidate["successor_deployment_identity"]
    activation["restart_review_ref"] = restart_ref

    write_json(out / "candidate-document-draft.json", {
        "draft_status": "PENDING_ROOT_REVIEW",
        "intended_canonical_path": DOCS["candidate"],
        "document": candidate,
    })
    write_json(out / "root-review-document-draft.json", {
        "draft_status": "PENDING_ROOT_REVIEW",
        "intended_canonical_path": DOCS["review"],
        "document": review,
    })
    write_json(out / "activation-document-draft.json", {
        "draft_status": "PENDING_ROOT_ACTIVATION",
        "intended_canonical_path": DOCS["activation"],
        "document": activation,
    })
    write_json(out / "beforeimages-and-bindings.json", {
        "schema": "readiness-native-epoch-successor-doc-draft-v1",
        "status": "DRAFT_ONLY_NO_AUTHORITY_NO_ADMISSION",
        "old_docs": {"candidate": old_candidate_ref, "review": old_review_ref,
                     "activation": old_activation_ref, "restart_review": restart_ref},
        "preserved_beforeimages": preserved_beforeimages,
        "current_controller": {"freeze": ref(root, CAMPAIGN_FREEZE),
                               "build": ref(root, CAMPAIGN_BUILD),
                               "gate": live_gate_ref},
        "runtime_parent": bridge.get("parent_runtime"),
        "runtime_native_generation": old_candidate.get("successor_generation"),
        "runtime_deployment_index": old_candidate.get("successor_index_ref"),
        "candidate_ref_after_canonical_serialization": candidate_ref,
        "owner_consent_ref": owner_ref,
        "owner_cap_scope": {"cells": owner.get("cells"),
                            "maximum_additional_attempts": owner.get("maximum_additional_attempts"),
                            "shared_readiness_ceiling": owner.get("shared_readiness_ceiling"),
                            "global_attempt_ceiling": owner.get("global_attempt_ceiling"),
                            "all_other_cells_unchanged": owner.get("all_other_cells_unchanged"),
                            "all_previous_dispatches_remain_charged": owner.get("all_previous_dispatches_remain_charged"),
                            "dispatch_refunds": owner.get("dispatch_refunds")},
        "campaign_admission": False,
        "deployment_authorized": False,
        "dispatch_authorized": False,
        "query_invoked": False,
        "note": "These Q-only wrapper documents are non-authoritative. A root reviewer must independently validate and issue canonical successor documents; no status or authority is conferred here.",
    })
    print(json.dumps({"status": "DRAFTS_WRITTEN_NONAUTHORITATIVE",
                      "output_dir": str(out), "candidate_ref": candidate_ref,
                      "current_gate_ref": live_gate_ref, "restart_review_ref": restart_ref},
                     sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
