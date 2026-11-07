#!/usr/bin/env python3
"""Prepare a bounded, non-executing release inventory for eight verified copies."""
from __future__ import annotations

import hashlib
import json
import os
import pathlib
import stat

CAP = pathlib.Path(__file__).resolve().parents[2]
OUT_REL = "Q/readiness-input-cache-release-v1/inventory-v1.json"
STRICT_REL = "Q/runtime99-controller-allowlist-v24/strict-source-transition-result-v1.json"
STRICT_SHA = "1aafc8068016ba6fa71323877a76fa466e508963623605a48fd7b6e81d4d1521"
T7_PROOF_REL = "Q/current-t01-bootstrap-witness-v7-raw-audit-v1/root-execution-v4/proof-v1.json"
T7_PROOF_SHA = "5e1bd9894dae32f5ece5ee48d61c985fc0741c83f9d68604750e2f4d172b1b69"
ACTION_REL = "evidence/actions/0deb1173b28547d6b7187c9227060231"

ROWS = [
    ("evidence/qualification/repaired-instrument-linux-qualification-v1/actual-bootstrap-al2023-v2/input/lineitem.parquet", 231669547, "fb17456ab8b1da1c2c6563f72b7253fac9aa9a5de226bd79b41a2c5fe782c151", "Q/current-t01-bootstrap-witness-v7/successful-run-42355289677/artifacts/current-t01-fetch-receipts-v7-42355289677/input-fetch.json", "inputs/378aa63a88b12a968e2ac336cd841928a449cc3e3bb9e2b8c53966417c3b296b/sf1/lineitem.parquet"),
    ("evidence/qualification/platform-group-allocation-v1/al2023-analysis/images/provided-al2023-linux-amd64-v1.tar", 120753664, "36074d65f9fc0e374385509d21ec732c3f56fe08aa38de5943e313ba32faf091", "Q/current-t01-bootstrap-witness-v7/successful-run-42355289677/artifacts/current-t01-fetch-receipts-v7-42355289677/image-fetch.json", "campaigns/lambda-granular-v3-capture-r10/qualification/hosted-x86-phase-a-v1/36074d65f9fc0e374385509d21ec732c3f56fe08aa38de5943e313ba32faf091/provided-al2023-linux-amd64-v1.tar"),
    ("evidence/qualification/telemetry-allocation-x86-archive-v1/telemetry-allocation-x86-final-packet.tar.gz", 70035878, "c047b5681848df93954a4ff6ade187fc74e631c6cb1b617ef6bc0a5c9464e597", "evidence/qualification/telemetry-allocation-x86-archive-v1/archive-receipt-v2.json", "campaigns/lambda-granular-v3-capture-r10/qualification-host/telemetry-allocation-x86-final-v1/c047b5681848df93954a4ff6ade187fc74e631c6cb1b617ef6bc0a5c9464e597/telemetry-allocation-x86-final-packet.tar.gz"),
    ("evidence/qualification/bounded-async-chunk-commit-v1/local-phase-a-evidence-archive-v1/phase-a-evidence.tar.gz", 90914973, "1ee69e74b48b046aaf8faab9c3f0a92a13625afcd17d87d5bb340ca3a6e6fafe", "evidence/qualification/bounded-async-chunk-commit-v1/local-phase-a-evidence-archive-v1/remote-proof-v1.json", "campaigns/lambda-granular-v3-capture-r10/qualification/local-phase-a-evidence-archive-v1/1ee69e74b48b046aaf8faab9c3f0a92a13625afcd17d87d5bb340ca3a6e6fafe/phase-a-evidence.tar.gz"),
    ("evidence/qualification/memory-probe/full-bootstrap-bounded-drain-v1/archive-paired-raw-v2/bounded-drain-paired-evidence.tar.gz", 86548451, "1f0602beb278c4b8ec1fd14a9f92e0633dd3f604ee26b73cafd658d5678a4cc7", "evidence/qualification/memory-probe/full-bootstrap-bounded-drain-v1/archive-paired-raw-v2/preservation-receipt.json", "campaigns/lambda-granular-v3-capture-r10/qualification-host/full-bootstrap-bounded-drain-v1/a1e6b5b1be3556b473d8ab41e8d658ef2fc79d39b7fc33c7b9719c7b38f5fac1/b994bc8910adb65464bffa6423f941521fa26aafcc7bfd4cdccff79761b928da/archive-paired-raw-v2/1f0602beb278c4b8ec1fd14a9f92e0633dd3f604ee26b73cafd658d5678a4cc7/bounded-drain-paired-evidence.tar.gz"),
    ("evidence/qualification/memory-probe/full-bootstrap-buffer-repair-v1/archive-paired-raw-v1/buffer-repair-paired-q3-q9-evidence.tar.gz", 86390125, "a9da7c3cfc2904bdfd1a17a6f494113da707c3b516cfaf1513e1d506dee293d8", "evidence/qualification/memory-probe/full-bootstrap-buffer-repair-v1/archive-paired-raw-v1/preservation-receipt.json", "campaigns/lambda-granular-v3-capture-r10/qualification-host/full-bootstrap-buffer-repair-v1/4b8ed54372a49ae885e5f874b388a488590bc465dba52b5cf0f8b6abb6b1c6f0/7705b0dde56eb805a37f8e07c9014cabbb58e10dce1ff9ea263bf2c59465f99a/archive-paired-raw-v1/a9da7c3cfc2904bdfd1a17a6f494113da707c3b516cfaf1513e1d506dee293d8/buffer-repair-paired-q3-q9-evidence.tar.gz"),
]


def ref(rel: str) -> dict:
    raw = (CAP / rel).read_bytes()
    return {"path": rel, "bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest()}


def receipt_object(value: object, key: str, size: int, digest: str) -> bool:
    if isinstance(value, dict):
        key_ok = value.get("key") == key or value.get("s3_key") == key
        full_get = value.get("full_get")
        verified_statuses = {"FULL_OBJECT_SHA256_VERIFIED", "ALL_PACKET_OBJECTS_AND_RECEIPT_FULL_GET_VERIFIED", "CONDITIONAL_ARCHIVE_FULL_REMOTE_READBACK_VERIFIED", "BOUNDED_DRAIN_PRESERVATION_FULL_GET_VERIFIED", "BUFFER_REPAIR_COMPONENT_PACKET_FULL_GET_VERIFIED"}
        verified = value.get("full_get_sha256_verified") is True or value.get("status") in verified_statuses or (isinstance(full_get, dict) and full_get.get("verified") is True and full_get.get("bytes") == size and full_get.get("sha256") == digest)
        if key_ok and value.get("bytes") == size and value.get("sha256") == digest and verified:
            return True
        return any(receipt_object(v, key, size, digest) for v in value.values())
    if isinstance(value, list):
        return any(receipt_object(v, key, size, digest) for v in value)
    return False


def main() -> None:
    strict_raw = (CAP / STRICT_REL).read_bytes()
    if hashlib.sha256(strict_raw).hexdigest() != STRICT_SHA:
        raise SystemExit("STRICT_SOURCE_PIN_DRIFT")
    strict = json.loads(strict_raw)
    binding = strict.get("binding", {})
    protected = {x["path"] for x in binding.get("proof_refs", []) if isinstance(x, dict) and isinstance(x.get("path"), str)}
    changed = set(binding.get("changed_paths", []))
    source_contract = json.loads((CAP / "Q/runtime99-v8-controller-transition-v1/source-contract/source-contract-v1.json").read_bytes())
    source_paths = set(source_contract.get("allowed_source_paths", []))
    old_inventory = json.loads((CAP / "Q/historical-inactive-artifact-preservation-v5/inventory-v5.json").read_bytes())
    protected |= set(old_inventory.get("current_strict_proof_paths", []))
    protected |= set(old_inventory.get("current_native_paths_protected", []))
    protected |= set(old_inventory.get("current_toolchain_input_paths", []))
    protected_prefixes = list(old_inventory.get("current_w_protected_prefixes", []))
    v8_manifest_rel = "Q/runtime99-v8-controller-transition-v1/graph-issuer/actual-input-manifest-v3.json"
    v8_manifest = json.loads((CAP / v8_manifest_rel).read_bytes())
    def collect_refs(value: object) -> None:
        if isinstance(value, dict):
            if isinstance(value.get("path"), str):
                protected.add(value["path"])
            for child in value.values():
                collect_refs(child)
        elif isinstance(value, list):
            for child in value:
                collect_refs(child)
    collect_refs(v8_manifest.get("refs", {}))
    collect_refs(v8_manifest.get("source_contract_binding", {}))
    members = []
    for path, size, digest, receipt_rel, key in ROWS:
        p = CAP / path
        st = p.lstat()
        if not stat.S_ISREG(st.st_mode) or st.st_nlink != 1 or st.st_size != size or p.is_symlink():
            raise SystemExit("LOCAL_FILE_TYPE_OR_STAT_DRIFT:" + path)
        h = hashlib.sha256()
        with p.open("rb") as stream:
            for block in iter(lambda: stream.read(1024 * 1024), b""):
                h.update(block)
        if h.hexdigest() != digest:
            raise SystemExit("LOCAL_FILE_SHA_DRIFT:" + path)
        if path in protected or path in changed or path in source_paths or any(path.startswith(prefix + "/") for prefix in protected_prefixes):
            raise SystemExit("STRICT_OR_SOURCE_PROTECTED:" + path)
        receipt = json.loads((CAP / receipt_rel).read_bytes())
        if not receipt_object(receipt, key, size, digest):
            raise SystemExit("REMOTE_FULL_GET_RECEIPT_JOIN:" + path)
        allowed_statuses = ("FULL_OBJECT_SHA256_VERIFIED", "ALL_PACKET_OBJECTS_AND_RECEIPT_FULL_GET_VERIFIED", "CONDITIONAL_ARCHIVE_FULL_REMOTE_READBACK_VERIFIED", "BOUNDED_DRAIN_PRESERVATION_FULL_GET_VERIFIED", "BUFFER_REPAIR_COMPONENT_PACKET_FULL_GET_VERIFIED")
        if receipt.get("status") not in allowed_statuses:
            raise SystemExit("REMOTE_RECEIPT_STATUS:" + path)
        members.append({
            "path": path, "bytes": size, "sha256": digest,
            "mode": stat.S_IMODE(st.st_mode), "uid": st.st_uid, "gid": st.st_gid,
            "mtime_ns": st.st_mtime_ns, "device": st.st_dev, "inode": st.st_ino, "nlink": st.st_nlink,
            "remote_receipt_ref": ref(receipt_rel), "remote_bucket": "harsh-lambda-full-v1-356764711652", "remote_key": key,
        })
    if len(members) != 6:
        raise SystemExit("MEMBER_COUNT")
    doc = {
        "schema": "readiness-input-cache-release-inventory-v1",
        "status": "PREPARED_NOT_ROOT_REVIEWED_NOT_RELEASED",
        "current_strict_source_result_ref": ref(STRICT_REL),
        "current_strict_source_status": strict.get("status"),
        "v7_raw_audit_proof_ref": {"path": T7_PROOF_REL, "bytes": 31094, "sha256": T7_PROOF_SHA},
        "six_archive_full_get_command_terminal_ref": ref(ACTION_REL + "/terminal.json"),
        "six_archive_full_get_command_stdout_ref": ref(ACTION_REL + "/command.stdout.log"),
        "source_contract_ref": ref("Q/runtime99-v8-controller-transition-v1/source-contract/source-contract-v1.json"),
        "members": members,
        "member_count": len(members),
        "logical_bytes": sum(m["bytes"] for m in members),
        "campaign_admission": False, "deployment_authorized": False,
        "dispatch_authorized": False, "query_invoked": False,
        "local_removal_authorized": False,
        "recovery_policy": "Before any per-file unlink intent, persist and fsync a restore sidecar containing the exact path, bytes, SHA-256, mode, uid, gid, mtime_ns, remote bucket/key, and receipt ref. Require actual root review over this inventory/tool plus fresh identity checks. Reconcile each UNLINK_STARTED against path absence/presence; never repeat an ambiguous unlink; restore only from exact remote key after full response size/SHA validation.",
    }
    out = CAP / OUT_REL
    out.parent.mkdir(parents=True, exist_ok=True)
    raw = (json.dumps(doc, sort_keys=True, indent=2) + "\n").encode()
    if out.exists():
        raise SystemExit("OUTPUT_ALREADY_EXISTS")
    out.write_bytes(raw)
    print(json.dumps({"inventory_ref": {"path": OUT_REL, "bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest()}, "members": len(members), "logical_bytes": doc["logical_bytes"], "status": doc["status"]}, sort_keys=True))


if __name__ == "__main__":
    main()
