#!/usr/bin/env python3
"""Create Q-only V24 metadata refreshes from the current source contract.

The existing v1 staged manifest, wrapper preflight, gate source, and canonical
source are read only. The new manifest changes only its stale top-level patch
map; the new preflight is the bare result from the unmodified source gate.
"""
from __future__ import annotations

import hashlib
import json
import os
import stat
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT / "python"))
CONTRACT_REL = "Q/runtime99-v8-controller-transition-v1/source-contract/source-contract-v1.json"
MANIFEST_V1_REL = "Q/runtime99-v8-controller-transition-v1/source-contract/staged-manifest-v1.json"
MANIFEST_V2_REL = "Q/runtime99-v8-controller-transition-v1/source-contract/staged-manifest-v2.json"
PREFLIGHT_V3_REL = "Q/runtime99-v8-controller-transition-v1/source-contract/root-actual-preflight-v3.json"
GATE_REL = "python/current_native_qualification_transition.py"


def sha(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def read_json(rel: str) -> tuple[dict, bytes]:
    p = ROOT / rel
    if p.is_symlink() or not p.is_file():
        raise RuntimeError("REGULAR_INPUT_REQUIRED:" + rel)
    raw = p.read_bytes()
    return json.loads(raw), raw


def ref(rel: str) -> dict:
    p = ROOT / rel
    raw = p.read_bytes()
    if p.is_symlink() or not p.is_file():
        raise RuntimeError("REGULAR_REF_REQUIRED:" + rel)
    return {"path": rel, "bytes": len(raw), "sha256": sha(raw)}


def exclusive_json(rel: str, value: dict) -> dict:
    p = ROOT / rel
    if p.exists() or p.is_symlink():
        raise RuntimeError("REFUSE_OVERWRITE:" + rel)
    raw = (json.dumps(value, sort_keys=True, indent=2) + "\n").encode()
    p.parent.mkdir(parents=True, exist_ok=True)
    with p.open("xb") as f:
        f.write(raw)
        f.flush()
        os.fsync(f.fileno())
    return {"path": rel, "bytes": len(raw), "sha256": sha(raw)}


def load_gate():
    path = ROOT / GATE_REL
    raw = path.read_bytes()
    mod = type(sys)("v24_refresh_unmodified_gate")
    mod.__file__ = str(path)
    exec(compile(raw, str(path), "exec"), mod.__dict__)
    return mod, raw


def main() -> None:
    contract, _ = read_json(CONTRACT_REL)
    old, old_raw = read_json(MANIFEST_V1_REL)
    if contract.get("schema") != "runtime99-v8-controller-source-contract-v1" or len(contract.get("source_patch_paths", [])) != 25:
        raise RuntimeError("CURRENT_SOURCE_CONTRACT_SCOPE")
    if old.get("source_patch_paths") != contract.get("source_patch_paths"):
        raise RuntimeError("MANIFEST_PATH_SCOPE_DRIFT")
    if old.get("files") is None or len(old["files"]) != 25:
        raise RuntimeError("MANIFEST_FILE_ROWS")

    fresh = dict(old)
    fresh["source_patch_map"] = contract["source_patch_map"]
    only_map_update = dict(fresh)
    only_map_update["source_patch_map"] = old.get("source_patch_map")
    if only_map_update != old:
        raise RuntimeError("MANIFEST_REFRESH_CHANGED_NON_MAP_FIELDS")
    if fresh["source_patch_paths"] != sorted(fresh["source_patch_map"]):
        raise RuntimeError("MANIFEST_MAP_SCOPE")

    staged_root = (ROOT / MANIFEST_V2_REL).parent / "staged"
    file_rows = {row["path"]: row for row in fresh["files"]}
    if set(file_rows) != set(fresh["source_patch_paths"]):
        raise RuntimeError("MANIFEST_ROWS_NOT_EXACT")
    for rel in fresh["source_patch_paths"]:
        row = file_rows[rel]
        expected_map = fresh["source_patch_map"][rel]
        if expected_map.get("after") != {"bytes": row.get("staged_bytes"), "sha256": row.get("staged_sha256")}:
            raise RuntimeError("MANIFEST_FILE_MAP_JOIN:" + rel)
        staged = staged_root / rel
        live = ROOT / rel
        if staged.is_symlink() or not staged.is_file() or live.is_symlink() or not live.is_file():
            raise RuntimeError("STAGED_OR_CURRENT_SOURCE_NOT_REGULAR:" + rel)
        for label, path in (("staged", staged), ("current", live)):
            raw = path.read_bytes()
            if len(raw) != row["staged_bytes"] or sha(raw) != row["staged_sha256"]:
                raise RuntimeError(label.upper() + "_SOURCE_ROW_MISMATCH:" + rel)
            if stat.S_IMODE(path.stat().st_mode) != row["staged_mode"]:
                raise RuntimeError(label.upper() + "_SOURCE_MODE_MISMATCH:" + rel)

    manifest_ref = exclusive_json(MANIFEST_V2_REL, fresh)
    allocation = json.loads((ROOT / "config/telemetry-allocation-contract-v2.json").read_bytes())
    gate, gate_raw = load_gate()
    actual = gate.preflight_runtime99_controller_successor(ROOT, allocation, manifest_ref)
    if actual.get("source_patch_paths") != fresh["source_patch_paths"]:
        raise RuntimeError("PREFLIGHT_PATHS_NOT_EXACT")
    if actual.get("source_patch_map") != contract["source_patch_map"]:
        raise RuntimeError("PREFLIGHT_MAP_NOT_CONTRACT")
    if actual.get("staged_manifest_ref") != manifest_ref:
        raise RuntimeError("PREFLIGHT_MANIFEST_REF")
    if actual.get("runtime_parent") != contract.get("parent_runtime"):
        raise RuntimeError("PREFLIGHT_RUNTIME_PARENT")
    if actual.get("campaign_admission") is not False or actual.get("deployment_authorized") is not False:
        raise RuntimeError("PREFLIGHT_AUTHORITY_FLAGS")
    preflight_ref = exclusive_json(PREFLIGHT_V3_REL, actual)
    print(json.dumps({"status": "CURRENT_25_PATH_PREFLIGHT_REFRESHED_NOT_REVIEWED",
                      "staged_manifest_ref": manifest_ref,
                      "preflight_result_ref": preflight_ref,
                      "source_contract_ref": ref(CONTRACT_REL),
                      "unmodified_gate_ref": {"path": GATE_REL, "bytes": len(gate_raw), "sha256": sha(gate_raw)},
                      "source_row_count": 25,
                      "v1_staged_manifest_ref": ref(MANIFEST_V1_REL),
                      "canonical_source_changes": False,
                      "root_review_issued": False,
                      "campaign_admission": False,
                      "deployment_authorized": False,
                      "query_invoked": False}, sort_keys=True))


if __name__ == "__main__":
    main()
