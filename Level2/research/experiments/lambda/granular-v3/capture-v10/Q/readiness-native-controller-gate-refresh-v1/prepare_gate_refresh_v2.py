#!/usr/bin/env python3
"""Correct the cap-bootstrap provenance in the v1 Q-only refresh proposal."""
from __future__ import annotations

import argparse
import ast
import hashlib
import importlib.util
import json
import os
import stat
from pathlib import Path
from types import ModuleType

CAP = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
BASE = "Q/readiness-native-controller-gate-refresh-v1"
OUT = BASE + "/proposal-v2"
V1_PROPOSAL = BASE + "/proposal-v1/proposal.json"
V1_PREPARER = BASE + "/prepare_gate_refresh_v1.py"
V1_PREPARER_SHA256 = "987aa9fdfb74b8ec929ac29b3901e2c7356e12fe8428e346d9adcf751d213af1"
CAP_MODULE = "python/readiness_cell_cap_extension.py"
CAP_MODULE_SHA256 = "451be7bf5d6c1339a3c0b55f1d3b33fed40ccf4cf444d6372033351351414d30"
STRAY_CAP_CANDIDATE = (
    "evidence/qualification/readiness-budget-epoch-v1/"
    "cell-cap-extension-three-cells-v1/candidate-v6.json"
)
VALIDATOR = "Q/readiness-native-runtime-bridge-fix-v1/root_metadata_refresh_v1.py"


def sha(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def encode(value: object) -> bytes:
    return (json.dumps(value, sort_keys=True, indent=2, ensure_ascii=False) + "\n").encode()


def ref(path: str, raw: bytes) -> dict:
    return {"path": path, "bytes": len(raw), "sha256": sha(raw)}


def load_module(path: Path) -> ModuleType:
    raw = path.read_bytes()
    if sha(raw) != V1_PREPARER_SHA256:
        raise ValueError("V1_PREPARER_CHANGED")
    spec = importlib.util.spec_from_file_location("native_gate_refresh_v1_frozen", path)
    if spec is None or spec.loader is None:
        raise ValueError("V1_PREPARER_LOAD_FAILED")
    module = importlib.util.module_from_spec(spec)
    exec(compile(raw, str(path), "exec"), module.__dict__)
    return module


def literal_assignment(raw: bytes, name: str) -> str:
    tree = ast.parse(raw.decode("utf-8"))
    for node in tree.body:
        targets = node.targets if isinstance(node, ast.Assign) else [node.target] if isinstance(node, ast.AnnAssign) else []
        if any(isinstance(target, ast.Name) and target.id == name for target in targets):
            value = ast.literal_eval(node.value)
            if not isinstance(value, str):
                break
            return value
    raise ValueError("CAP_SELECTOR_CONSTANT_NOT_LITERAL:" + name)


def write_exclusive(path: Path, raw: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "wb") as stream:
        stream.write(raw)
        stream.flush()
        os.fsync(stream.fileno())


def make_proposal() -> tuple[dict[str, bytes], dict]:
    helper = load_module(CAP / V1_PREPARER)
    proposed, proposal = helper.make_proposal()
    cap_module_raw = (CAP / CAP_MODULE).read_bytes()
    if sha(cap_module_raw) != CAP_MODULE_SHA256:
        raise ValueError("CAP_MODULE_CHANGED")
    selected_path = literal_assignment(cap_module_raw, "TRI_CANDIDATE_REL")
    selected_raw = (CAP / selected_path).read_bytes()
    stray_raw = (CAP / STRAY_CAP_CANDIDATE).read_bytes()
    if selected_raw != stray_raw:
        raise ValueError("SELECTED_AND_STRAY_CAP_CANDIDATE_BODY_DIFFERS")
    prior_candidate_ref = proposal["active_cap_documents"]["candidate"]
    if prior_candidate_ref["sha256"] != sha(selected_raw) or prior_candidate_ref["bytes"] != len(selected_raw):
        raise ValueError("V1_CAP_CANDIDATE_BYTES_MISMATCH")
    proposal["active_cap_documents"]["candidate"] = ref(selected_path, selected_raw)
    proposal["unselected_cap_candidate_artifact_ref"] = ref(STRAY_CAP_CANDIDATE, stray_raw)
    proposal["cap_candidate_selector_source_ref"] = ref(CAP_MODULE, cap_module_raw)
    proposal["supersedes_proposal_ref"] = ref(V1_PROPOSAL, (CAP / V1_PROPOSAL).read_bytes())
    proposal["schema"] = "readiness-native-controller-gate-refresh-proposal-v2"
    proposal["status"] = "Q_ONLY_PROPOSAL_ROOT_REVIEW_REQUIRED_NOT_INSTALLED"
    proposal["proposal_notes"] = {
        "candidate_v6_binding": "The selected candidate path is read from the pinned TRI_CANDIDATE_REL source constant.",
        "unselected_evidence_copy": "The matching evidence-path candidate-v6 file is retained as an explicitly unselected artifact ref.",
        "native_documents_changed_from_v1": False,
    }
    # Proposed native document bodies must remain exactly those in preserved v1.
    prior = json.loads((CAP / V1_PROPOSAL).read_bytes())
    if proposal["proposed_document_refs"] != prior["proposed_document_refs"]:
        raise ValueError("PROPOSED_NATIVE_DOCUMENT_REFS_CHANGED_FROM_V1")
    validator_raw = (CAP / VALIDATOR).read_bytes()
    proposal["production_overlay_validator_ref"] = ref(VALIDATOR, validator_raw)
    return proposed, proposal


def write_proposal() -> dict:
    proposed, proposal = make_proposal()
    out = CAP / OUT
    out.mkdir(parents=True, exist_ok=False)
    (out / "beforeimages").mkdir()
    (out / "proposed").mkdir()
    for name, path in load_module(CAP / V1_PREPARER).DOCS.items():
        write_exclusive(out / "beforeimages" / f"{name}.json", (CAP / path).read_bytes())
        write_exclusive(out / "proposed" / f"{name}.json", proposed[name])
    raw = encode(proposal)
    write_exclusive(out / "proposal.json", raw)
    dirfd = os.open(out, os.O_RDONLY)
    try:
        os.fsync(dirfd)
    finally:
        os.close(dirfd)
    return {"status": proposal["status"], "proposal_ref": ref(OUT + "/proposal.json", raw),
            "proposed_document_refs": proposal["proposed_document_refs"],
            "active_cap_candidate_ref": proposal["active_cap_documents"]["candidate"],
            "unselected_cap_candidate_artifact_ref": proposal["unselected_cap_candidate_artifact_ref"],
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
