#!/usr/bin/env python3
"""Issue a narrowly scoped install decision after explicit root approval.

This helper only creates a Q decision document. It does not call the installer,
write canonical targets, run campaign admission, or access cloud/query/reserve
paths. Run it only after reviewing the emitted candidate pack and V9 proof.
"""
from __future__ import annotations

import argparse
import datetime
import hashlib
import importlib.util
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
INSTALLER_REL = "Q/runtime99-cohort-observer-transition-v1/graph-install-v1/install_graph_pack_v1_candidate.py"
OUTPUT_REL = "Q/runtime99-cohort-observer-transition-v1/graph-install-v1/root-install-decision-v1.json"
DECISION_SCHEMA = "runtime99-cohort-observer-graph-install-decision-v1"
DECISION_STATUS = "ROOT_REVIEWED_COHORT_OBSERVER_GRAPH_CANONICAL_INSTALL_V1"
FREEZE_SHA = "7f4e1ae2b2f8b6ebb4f97dbb5b17c6417248f411055da52c6b43cf66363c7dc1"
BUILD_SHA = "20d07d1449d41ffc8207c448fe28552d67257c7de6603424cbdce6ed96bb1811"
NATIVE_PACKAGE_SHA = "abb21034d154c6129e7dd73bfd63cc4e29f4f91759c0ac7245ac3daa375d1aad"
LAYER_SHA = "eba0ae73fd2ec7a82d466fab5e705ae3e3a6ec94d5fdda2e679349fffe00224a"


def sha(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def ref(root: Path, rel: str) -> dict:
    raw = (root / rel).read_bytes()
    return {"path": rel, "bytes": len(raw), "sha256": sha(raw)}


def load_installer(root: Path):
    path = root / INSTALLER_REL
    raw = path.read_bytes()
    if sha(raw) != "f7ef4b12593ff5818a9032d7230bbaa4d1cbf5f2d4e5e1393d74f764590dedfc":
        raise RuntimeError("ROOT_REVIEWED_INSTALLER_SHA_MISMATCH")
    spec = importlib.util.spec_from_file_location("cohort_graph_installer_for_decision", path)
    if spec is None or spec.loader is None:
        raise RuntimeError("INSTALLER_IMPORT_SPEC")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module, raw


def make_decision(root: Path, installer, installer_raw: bytes, reviewed_utc: str) -> dict:
    descriptor, before, members = installer.load_package(root)
    installer.check_targets_before_write(root, descriptor, before, members)
    pack = installer.PACK_REL
    descriptor_ref = installer.ref(pack + "/pack-descriptor-v1.json",
                                   installer.read_bytes(root, pack + "/pack-descriptor-v1.json", 256 * 1024))
    bridge = json.loads(members[descriptor["planned_targets"]["bridge_candidate"]["package_member"]])
    freeze_ref = bridge.get("successor_freeze_ref")
    build_ref = bridge.get("successor_build_ref")
    closure_ref = bridge.get("source_package_closure_ref")
    review_ref = bridge.get("source_package_closure_review_ref")
    if freeze_ref is None or build_ref is None or closure_ref is None or review_ref is None:
        raise installer.Refusal("PACK_DECISION_SOURCE_OR_CLOSURE_REFS_MISSING")
    if freeze_ref.get("sha256") != FREEZE_SHA or build_ref.get("sha256") != BUILD_SHA:
        raise installer.Refusal("PACK_DECISION_SUCCESSOR_PINS")
    current_freeze = installer.read_bytes(root, "evidence/source/freeze.json", 32 * installer.MIB)
    current_build = installer.read_bytes(root, "evidence/build/manifest.json", 2 * installer.MIB)
    if installer.read_ref(root, freeze_ref, 32 * installer.MIB) != current_freeze:
        raise installer.Refusal("PACK_DECISION_FREEZE_NOT_CURRENT")
    if installer.read_ref(root, build_ref, 2 * installer.MIB) != current_build:
        raise installer.Refusal("PACK_DECISION_BUILD_NOT_CURRENT")
    build_doc = json.loads(current_build)
    if build_doc.get("source_freeze_sha256") != FREEZE_SHA or build_doc.get("package_sha256") != NATIVE_PACKAGE_SHA or build_doc.get("telemetry_layer_sha256") != LAYER_SHA:
        raise installer.Refusal("PACK_DECISION_NATIVE_IDENTITY")
    closure, review = installer._validate_successor_closure(
        root, closure_ref, review_ref, freeze_ref["sha256"], build_ref["sha256"])
    return {
        "schema": DECISION_SCHEMA,
        "status": DECISION_STATUS,
        "schema_version": 1,
        "mode": "LOCAL_CANONICAL_GRAPH_INSTALL_ONLY",
        "campaign_id": "lambda-granular-v3-capture-r10",
        "reviewed_by": "root",
        "reviewed_utc": reviewed_utc,
        "descriptor_ref": descriptor_ref,
        "installer_ref": installer.ref(INSTALLER_REL, installer_raw),
        "planned_targets": descriptor["planned_targets"],
        "bootstrap_beforeimage_ref": {k: before[k] for k in ("path", "bytes", "sha256")},
        "successor_source_freeze_ref": freeze_ref,
        "successor_build_ref": build_ref,
        "successor_archive_closure_ref": closure_ref,
        "successor_archive_root_review_ref": review_ref,
        "successor_archive_binding": {
            "closure_ref": closure_ref,
            "root_review_ref": review_ref,
            "closure_status": closure["status"],
            "root_review_status": review["status"],
        },
        "authority": {
            "canonical_graph_install": True,
            "campaign_admission": False,
            "deployment_authorized": False,
            "cloud_calls": False,
            "lambda_invoked": False,
            "query_invoked": False,
            "reserve_access": False,
        },
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path, default=ROOT)
    parser.add_argument("--reviewed-utc", help="UTC timestamp recorded in the reviewed decision")
    parser.add_argument("--root-approve-canonical-graph-install", action="store_true",
                        help="required acknowledgment that this decision authorizes only local canonical graph installation")
    args = parser.parse_args()
    if not args.root_approve_canonical_graph_install:
        parser.error("explicit --root-approve-canonical-graph-install is required")
    root = args.root.resolve(strict=True)
    reviewed_utc = args.reviewed_utc or datetime.datetime.now(datetime.timezone.utc).isoformat()
    sys.path.insert(0, str(root / "python"))
    from actions import atomic_create_json, campaign_lock

    installer, installer_raw = load_installer(root)
    decision = make_decision(root, installer, installer_raw, reviewed_utc)
    output = root / OUTPUT_REL
    with campaign_lock(root):
        # Repeat every read-only prerequisite while holding the same campaign lock
        # the installer will use. This command still creates only the Q decision.
        installer2, installer_raw2 = load_installer(root)
        if installer_raw2 != installer_raw:
            raise installer.Refusal("INSTALLER_CHANGED_DURING_REVIEW")
        current = make_decision(root, installer2, installer_raw2, reviewed_utc)
        if current != decision:
            raise installer.Refusal("INSTALL_DECISION_INPUTS_CHANGED")
        atomic_create_json(output, decision)
    print(json.dumps({"status": DECISION_STATUS,
                      "decision_ref": ref(root, OUTPUT_REL),
                      "canonical_targets_written": False,
                      "campaign_admission": False, "deployment_authorized": False,
                      "cloud_calls": False, "query_invoked": False,
                      "reserve_access": False}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
