#!/usr/bin/env python3
"""Rebind a saved pre-freeze gate result to a corrected Q staged-manifest ref.

The canonical freeze has advanced, so the old pre-freeze gate cannot be
re-executed against the current root. This derives a new bare result only when
the refreshed manifest differs from the gate-run manifest by the top-level
patch map alone, and the saved gate result's map exactly matches the source
contract. It does not represent a new gate execution.
"""
from __future__ import annotations

import hashlib
import json
import os
import stat
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
BASE = "Q/runtime99-v8-controller-transition-v1/source-contract/"
CONTRACT_REL = BASE + "source-contract-v1.json"
MANIFEST_V1_REL = BASE + "staged-manifest-v1.json"
MANIFEST_V2_REL = BASE + "staged-manifest-v2.json"
WRAPPER_V2_REL = BASE + "root-actual-preflight-v2.json"
PREFLIGHT_V3_REL = BASE + "root-actual-preflight-v3.json"
DERIVATION_REL = BASE + "root-actual-preflight-v3-derivation.json"
STAGED_GATE_REL = BASE + "staged/python/current_native_qualification_transition.py"


def sha(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def read(rel: str) -> tuple[dict, bytes]:
    p = ROOT / rel
    if p.is_symlink() or not p.is_file():
        raise RuntimeError("REGULAR_FILE_REQUIRED:" + rel)
    raw = p.read_bytes()
    return json.loads(raw), raw


def ref(rel: str) -> dict:
    p = ROOT / rel
    raw = p.read_bytes()
    if p.is_symlink() or not p.is_file():
        raise RuntimeError("REGULAR_FILE_REQUIRED:" + rel)
    return {"path": rel, "bytes": len(raw), "sha256": sha(raw)}


def exclusive(rel: str, raw: bytes) -> dict:
    p = ROOT / rel
    if p.exists() or p.is_symlink():
        raise RuntimeError("REFUSE_OVERWRITE:" + rel)
    with p.open("xb") as f:
        f.write(raw)
        f.flush()
        os.fsync(f.fileno())
    return {"path": rel, "bytes": len(raw), "sha256": sha(raw)}


def main() -> None:
    contract, _ = read(CONTRACT_REL)
    manifest_v1, _ = read(MANIFEST_V1_REL)
    manifest_v2, _ = read(MANIFEST_V2_REL)
    wrapper, _ = read(WRAPPER_V2_REL)
    need_schema = (
        wrapper.get("schema") == "runtime99-v8-refreshed-root-preflight-v1"
        and wrapper.get("status") == "PREFLIGHT_VALIDATED_PENDING_ROOT_REVIEW"
        and wrapper.get("canonical_selectors_written") is False
        and wrapper.get("campaign_admission") is False
        and wrapper.get("deployment_authorized") is False
        and wrapper.get("query_invoked") is False
    )
    if not need_schema:
        raise RuntimeError("SAVED_PREFLIGHT_WRAPPER_STATE")
    if wrapper.get("staged_manifest_ref") != ref(MANIFEST_V1_REL):
        raise RuntimeError("SAVED_WRAPPER_MANIFEST_REF")
    if wrapper.get("gate_source_ref") != ref(STAGED_GATE_REL):
        raise RuntimeError("SAVED_WRAPPER_GATE_SOURCE_REF")

    # Confirm the new manifest changes only the stale top-level map, and that
    # this map is exactly the current reviewed source-contract map.
    for key in set(manifest_v1) | set(manifest_v2):
        if key == "source_patch_map":
            continue
        if manifest_v1.get(key) != manifest_v2.get(key):
            raise RuntimeError("MANIFEST_NON_MAP_DIFF:" + key)
    if manifest_v2.get("source_patch_map") != contract.get("source_patch_map"):
        raise RuntimeError("REFRESHED_MANIFEST_CONTRACT_MAP")
    paths = contract.get("source_patch_paths")
    if len(paths or []) != 25 or paths != sorted(paths):
        raise RuntimeError("CURRENT_SOURCE_PATCH_PATHS")
    rows = {row["path"]: row for row in manifest_v2.get("files", [])}
    if set(rows) != set(paths):
        raise RuntimeError("STAGED_FILE_PATHSET")
    for rel in paths:
        row = rows[rel]
        for base in (ROOT / BASE / "staged", ROOT):
            p = base / rel
            if p.is_symlink() or not p.is_file():
                raise RuntimeError("SOURCE_NOT_REGULAR:" + rel)
            raw = p.read_bytes()
            if len(raw) != row.get("staged_bytes") or sha(raw) != row.get("staged_sha256"):
                raise RuntimeError("SOURCE_BYTES_MISMATCH:" + rel)
            if stat.S_IMODE(p.stat().st_mode) != row.get("staged_mode"):
                raise RuntimeError("SOURCE_MODE_MISMATCH:" + rel)

    result = wrapper.get("preflight")
    if not isinstance(result, dict):
        raise RuntimeError("SAVED_PREFLIGHT_RESULT_MISSING")
    if result.get("status") != "RUNTIME99_CONTROLLER_SUCCESSOR_PREFLIGHT_VALIDATED_PENDING_ROOT_REVIEW":
        raise RuntimeError("SAVED_PREFLIGHT_STATUS")
    if result.get("source_patch_paths") != paths or result.get("source_patch_map") != contract.get("source_patch_map"):
        raise RuntimeError("SAVED_PREFLIGHT_CURRENT_MAP")
    if result.get("runtime_parent") != contract.get("parent_runtime"):
        raise RuntimeError("SAVED_PREFLIGHT_PARENT_RUNTIME")
    if result.get("controller_source_parent") != contract.get("controller_source_parent"):
        raise RuntimeError("SAVED_PREFLIGHT_CONTROLLER_PARENT")
    result = dict(result)
    result["staged_manifest_ref"] = ref(MANIFEST_V2_REL)
    # Assert the single permitted result change is the corrected metadata ref.
    old_result = wrapper["preflight"]
    if {k: v for k, v in result.items() if k != "staged_manifest_ref"} != {
        k: v for k, v in old_result.items() if k != "staged_manifest_ref"
    }:
        raise RuntimeError("PREFLIGHT_REBIND_CHANGED_RESULT")

    bare_ref = exclusive(PREFLIGHT_V3_REL, (json.dumps(result, sort_keys=True, indent=2) + "\n").encode())
    derivation = {
        "schema": "runtime99-prefreeze-result-manifest-ref-rebind-v1",
        "status": "SAVED_ROOT_PREFLIGHT_REBOUND_TO_MAP_ONLY_REFRESHED_MANIFEST_NOT_REEXECUTED",
        "preflight_result_ref": bare_ref,
        "saved_wrapper_ref": ref(WRAPPER_V2_REL),
        "saved_gate_source_ref": wrapper["gate_source_ref"],
        "saved_preflight_result_sha256": sha((json.dumps(wrapper["preflight"], sort_keys=True, indent=2) + "\n").encode()),
        "saved_source_patch_paths": paths,
        "saved_source_patch_map": contract["source_patch_map"],
        "saved_source_patch_map_sha256": sha((json.dumps(contract["source_patch_map"], sort_keys=True, indent=2) + "\n").encode()),
        "old_staged_manifest_ref": ref(MANIFEST_V1_REL),
        "refreshed_staged_manifest_ref": ref(MANIFEST_V2_REL),
        "source_contract_ref": ref(CONTRACT_REL),
        "changed_saved_result_fields": ["staged_manifest_ref"],
        "manifest_v1_v2_changed_fields": ["source_patch_map"],
        "source_patch_count": len(paths),
        "source_rows": [{"path": rel, "bytes": rows[rel]["staged_bytes"],
                         "sha256": rows[rel]["staged_sha256"], "mode": rows[rel]["staged_mode"]}
                        for rel in paths],
        "reason_not_reexecuted": "The verified pre-freeze gate reads CONTROLLER_SOURCE_CURRENT from canonical evidence/source/freeze.json; that path is now post-freeze, so replay refuses REF_BYTES. The saved pre-freeze wrapper embeds the successful bare gate result. The v2 manifest differs only by the contract-current map, and the gate result map already equals that contract map.",
        "new_native_qualification_claimed": False,
        "campaign_admission": False,
        "deployment_authorized": False,
        "dispatch_authorized": False,
        "query_invoked": False,
    }
    derivation_ref = exclusive(DERIVATION_REL, (json.dumps(derivation, sort_keys=True, indent=2) + "\n").encode())
    print(json.dumps({"status": derivation["status"], "preflight_result_ref": bare_ref,
                      "derivation_ref": derivation_ref, "source_patch_count": len(paths)}, sort_keys=True))


if __name__ == "__main__":
    main()
