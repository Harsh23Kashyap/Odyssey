#!/usr/bin/env python3
"""Build a read-only candidate inventory for exact SF1 dataset duplicates and target cache."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import time

ROOT = Path(__file__).resolve().parents[3]
OUT = Path(__file__).resolve().parent
INPUTS = ROOT / "evidence/inputs/full-reads"
MEMORY = ROOT / "evidence/qualification/memory-probe"


def sha(path: Path) -> tuple[int, str]:
    h = hashlib.sha256()
    n = 0
    with path.open("rb") as f:
        while b := f.read(1024 * 1024):
            n += len(b)
            h.update(b)
    return n, h.hexdigest()


def main() -> None:
    proofs = {}
    for p in INPUTS.glob("*/verified.json"):
        d = json.loads(p.read_text())
        if d.get("scale_factor") == 1 and d.get("table") in {"lineitem", "orders", "customer"}:
            proofs[d["expected_sha256"]] = {"receipt": str(p.relative_to(ROOT)), "receipt_sha256": sha(p)[1], **d}

    all_local = []
    for p in sorted(MEMORY.rglob("*.parquet")):
        n, h = sha(p)
        row = {"path": str(p.relative_to(ROOT)), "bytes": n, "sha256": h}
        proof = proofs.get(h)
        if proof and n == proof["bytes"]:
            row["canonical_remote_full_get_proof"] = proof
            row["classification"] = "EXACT_MATCH_TO_FULL_OBJECT_VERIFIED_SF1_INPUT"
        else:
            row["classification"] = "NO_MATCHING_SF1_FULL_GET_PROOF"
        all_local.append(row)

    # Keep the initial bootstrap lineitem as the local canonical copy and keep the
    # current Q3 fixture's complete three-input set. Report only other exact copies.
    keep_prefix = "evidence/qualification/memory-probe/full-bootstrap-join-q3-v1/input/"
    keeper = {r["sha256"] for r in all_local if r["path"].startswith(keep_prefix)}
    candidates = [r for r in all_local if r["classification"] == "EXACT_MATCH_TO_FULL_OBJECT_VERIFIED_SF1_INPUT"
                  and r["sha256"] in keeper and not r["path"].startswith(keep_prefix)
                  and r["path"] != "evidence/qualification/memory-probe/full-bootstrap-x86-v1/input/lineitem.parquet"]

    target = ROOT / "target"
    target_rows = []
    for p in sorted(target.rglob("*")):
        if p.is_file() and not p.is_symlink():
            n, h = sha(p)
            target_rows.append({"path": str(p.relative_to(ROOT)), "bytes": n, "sha256": h})

    manifest = {
        "schema_version": 1,
        "created_unix": int(time.time()),
        "purpose": "READ_ONLY_CANDIDATE_INVENTORY_NO_DELETION",
        "scope": "Exact SF1 input duplicates are matched by byte count and SHA-256 to existing DOWNLOADED_FULL_OBJECT_SHA256 receipts. The initial bootstrap lineitem and complete Q3 fixture input set are retained in the proposal. Target files are inventory only; no remote archive coverage or safe-prune status is inferred.",
        "sf1_input_candidates": candidates,
        "sf1_input_candidate_bytes": sum(x["bytes"] for x in candidates),
        "all_local_parquet": all_local,
        "target_cache_inventory": target_rows,
        "target_cache_bytes": sum(x["bytes"] for x in target_rows),
        "target_cache_note": "Rebuildable-build-cache candidate inventory only. Do not prune without explicit rebuild-impact and active-process review.",
        "no_actions": ["no deletion", "no VM launch", "no compilation", "no cloud operation"],
    }
    out = OUT / "readonly-inventory.json"
    out.write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n")
    print(json.dumps({"output": str(out), "parquet_files": len(all_local),
                      "sf1_candidates": len(candidates), "candidate_bytes": manifest["sf1_input_candidate_bytes"],
                      "target_files": len(target_rows), "target_bytes": manifest["target_cache_bytes"]}, sort_keys=True))


if __name__ == "__main__":
    main()
