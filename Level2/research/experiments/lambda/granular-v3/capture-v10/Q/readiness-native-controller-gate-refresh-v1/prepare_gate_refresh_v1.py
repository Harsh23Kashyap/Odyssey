#!/usr/bin/env python3
"""Prepare a Q-only three-document native-epoch gate-ref refresh proposal."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import stat
from pathlib import Path, PurePosixPath

CAP = Path(__file__).resolve().parents[2]
OUT = "Q/readiness-native-controller-gate-refresh-v1/proposal-v1"
DOCS = {
    "candidate": "evidence/qualification/readiness-budget-epoch-v1/native-epoch-successor-v1/candidate.json",
    "review": "evidence/qualification/readiness-budget-epoch-v1/native-epoch-successor-v1/root-review-v1.json",
    "activation": "evidence/qualification/readiness-budget-epoch-v1/native-epoch-successor-v1/activation-v1.json",
}
FREEZE = "evidence/source/freeze.json"
BUILD = "evidence/build/manifest.json"
GATE = "python/current_native_qualification_transition.py"
CAP_DIR = "evidence/qualification/readiness-budget-epoch-v1/cell-cap-extension-three-cells-v1"


def sha(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def encode(value: object) -> bytes:
    return (json.dumps(value, sort_keys=True, indent=2, ensure_ascii=False) + "\n").encode()


def ref(path: str, raw: bytes) -> dict:
    return {"path": path, "bytes": len(raw), "sha256": sha(raw)}


def read(path: str, maximum: int) -> bytes:
    pure = PurePosixPath(path)
    if not path or pure.is_absolute() or pure.as_posix() != path or "\\" in path or any(
            part in ("", ".", "..") for part in pure.parts):
        raise ValueError("UNSAFE_PATH:" + path)
    target = CAP
    for part in pure.parts:
        target = target / part
        if target.is_symlink():
            raise ValueError("SYMLINK_REFUSED:" + path)
    st = target.stat()
    if not stat.S_ISREG(st.st_mode) or not 0 < st.st_size <= maximum:
        raise ValueError("REGULAR_BOUNDED_FILE_REQUIRED:" + path)
    raw = target.read_bytes()
    after = target.stat()
    if len(raw) != st.st_size or (st.st_dev, st.st_ino, st.st_mtime_ns) != (
            after.st_dev, after.st_ino, after.st_mtime_ns):
        raise ValueError("SOURCE_CHANGED_DURING_READ:" + path)
    return raw


def parse(raw: bytes, label: str) -> dict:
    value = json.loads(raw)
    if not isinstance(value, dict):
        raise ValueError("JSON_OBJECT_REQUIRED:" + label)
    return value


def make_proposal() -> tuple[dict[str, bytes], dict]:
    before = {name: read(path, 2 * 1024 * 1024) for name, path in DOCS.items()}
    old = {name: parse(raw, name) for name, raw in before.items()}
    freeze_raw = read(FREEZE, 32 * 1024 * 1024)
    build_raw = read(BUILD, 2 * 1024 * 1024)
    gate_raw = read(GATE, 2 * 1024 * 1024)
    freeze = parse(freeze_raw, FREEZE)
    build = parse(build_raw, BUILD)
    gate_ref = ref(GATE, gate_raw)
    rows = [row for row in freeze.get("artifacts", []) if row.get("path") == GATE]
    if len(rows) != 1 or {key: rows[0].get(key) for key in ("path", "bytes", "sha256")} != gate_ref:
        raise ValueError("CURRENT_NATIVE_GATE_NOT_IN_ACTIVE_FREEZE")
    if build.get("source_freeze_sha256") != sha(freeze_raw):
        raise ValueError("ACTIVE_BUILD_SOURCE_FREEZE_MISMATCH")

    candidate = dict(old["candidate"])
    candidate["native_transition_gate_ref"] = gate_ref
    candidate_raw = encode(candidate)
    candidate_ref = ref(DOCS["candidate"], candidate_raw)
    if any(candidate.get(key) != value for key, value in old["candidate"].items()
           if key != "native_transition_gate_ref"):
        raise ValueError("CANDIDATE_NON_GATE_FIELD_CHANGED")

    review = dict(old["review"])
    review["candidate_ref"] = candidate_ref
    review_raw = encode(review)
    activation = dict(old["activation"])
    activation["candidate_ref"] = candidate_ref
    activation["root_review_sha256"] = sha(review_raw)
    activation_raw = encode(activation)
    if any(review.get(key) != value for key, value in old["review"].items() if key != "candidate_ref"):
        raise ValueError("REVIEW_NON_REFERENCE_FIELD_CHANGED")
    if any(activation.get(key) != value for key, value in old["activation"].items()
           if key not in ("candidate_ref", "root_review_sha256")):
        raise ValueError("ACTIVATION_NON_REFERENCE_FIELD_CHANGED")

    cap_candidate_path = CAP_DIR + "/candidate-v6.json"
    cap_review_path = CAP_DIR + "/root-review-v6.json"
    cap_activation_path = CAP_DIR + "/activation-v6.json"
    cap_raws = {name: read(path, 512 * 1024) for name, path in {
        "candidate": cap_candidate_path, "review": cap_review_path, "activation": cap_activation_path}.items()}
    cap_docs = {name: parse(raw, name) for name, raw in cap_raws.items()}
    bridge_refs = cap_docs["candidate"].get("runtime99_bridge_refs")
    if not isinstance(bridge_refs, dict) or set(bridge_refs) != {"candidate_ref", "root_review_ref", "activation_ref"}:
        raise ValueError("ACTIVE_BRIDGE_V3_REFS_INVALID")
    if cap_docs["review"].get("runtime99_bridge_refs") != bridge_refs or cap_docs["activation"].get(
            "runtime99_bridge_refs") != bridge_refs:
        raise ValueError("ACTIVE_BRIDGE_V3_REFERENCE_DISAGREEMENT")
    bridge_docs = {}
    for name, bridge_ref in bridge_refs.items():
        if not isinstance(bridge_ref, dict) or set(bridge_ref) != {"path", "bytes", "sha256"}:
            raise ValueError("ACTIVE_BRIDGE_V3_REF_SHAPE")
        raw = read(bridge_ref["path"], 512 * 1024)
        if ref(bridge_ref["path"], raw) != bridge_ref:
            raise ValueError("ACTIVE_BRIDGE_V3_REF_MISMATCH")
        bridge_docs[name] = bridge_ref

    before_refs = {name: ref(DOCS[name], raw) for name, raw in before.items()}
    proposed = {"candidate": candidate_raw, "review": review_raw, "activation": activation_raw}
    proposed_refs = {name: ref(DOCS[name], raw) for name, raw in proposed.items()}
    proposal = {
        "schema": "readiness-native-controller-gate-refresh-proposal-v1",
        "status": "Q_ONLY_PROPOSAL_ROOT_REVIEW_REQUIRED_NOT_INSTALLED",
        "campaign_id": "lambda-granular-v3-capture-r10",
        "canonical_targets": DOCS,
        "beforeimage_refs": before_refs,
        "proposed_document_refs": proposed_refs,
        "active_source_freeze_ref": ref(FREEZE, freeze_raw),
        "active_build_manifest_ref": ref(BUILD, build_raw),
        "current_controller_gate_ref": gate_ref,
        "active_cap_documents": {name: ref(path, cap_raws[name]) for name, path in {
            "candidate": cap_candidate_path, "review": cap_review_path,
            "activation": cap_activation_path}.items()},
        "active_bridge_v3_refs": bridge_docs,
        "changed_fields": {
            "candidate": ["native_transition_gate_ref"],
            "review": ["candidate_ref"],
            "activation": ["candidate_ref", "root_review_sha256"],
        },
        "preserved_limits": {"readiness_attempt_limit": 231, "global_attempt_limit": 15584,
                             "all_previous_dispatches_remain_charged": True},
        "authority": {"root_review_issued": False, "canonical_files_written": False,
                      "query_invoked": False, "campaign_admission": False,
                      "deployment_authorized": False, "cloud_calls": False,
                      "reserve_access": False},
    }
    return proposed, proposal


def write_proposal() -> dict:
    proposed, proposal = make_proposal()
    out = CAP / OUT
    out.mkdir(parents=True, exist_ok=False)
    (out / "beforeimages").mkdir()
    (out / "proposed").mkdir()
    for name, path in DOCS.items():
        raw = read(path, 2 * 1024 * 1024)
        (out / "beforeimages" / f"{name}.json").write_bytes(raw)
        (out / "proposed" / f"{name}.json").write_bytes(proposed[name])
    proposal_raw = encode(proposal)
    (out / "proposal.json").write_bytes(proposal_raw)
    return {"status": proposal["status"], "proposal_ref": ref(OUT + "/proposal.json", proposal_raw),
            "proposed_document_refs": proposal["proposed_document_refs"],
            "canonical_files_written": False, "root_review_issued": False,
            "query_invoked": False, "campaign_admission": False}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--prepare", action="store_true")
    args = parser.parse_args()
    if not args.prepare:
        print(json.dumps({"status": "REFUSED_DEFAULT", "required_flag": "--prepare"}))
        return 2
    print(json.dumps(write_proposal(), sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
