#!/usr/bin/env python3
"""Independent, offline member-identity audit of the prepared V6 archive."""
from __future__ import annotations

import hashlib
import io
import json
import pathlib
import tarfile
import time

CAP = pathlib.Path("/Users/harshkashyap/Projects/Research/University of Edinburgh/Level2/research/experiments/lambda/granular-v3/capture-v10")
Q = CAP / "Q/runtime99-source-delta-v1"
PKG = Q / "package-v6-candidate"
ARCHIVE = PKG / "runtime99-source-delta-v6-candidate.tar.gz"
MANIFEST = PKG / "manifest-v6-candidate.json"
AUDIT = PKG / "local-audit-v6-candidate.json"
DESCRIPTOR = PKG / "descriptor-v6-candidate.json"
INPUTS = Q / "package-v6-inputs/root-reviewed-v23-inputs-v1.json"
OUT = Q / "package-v6-actual-audit-v1.json"
EXPECTED_ARCHIVE_SHA = "6e5244224d2098e22964dc06b8fb4c443f9a99faa15a9596cf1ec3062a8a617b"
EXPECTED_INPUT_SHA = "a9c4513b31cd07800a2d8698423c15e43ee5c157b19dc98f7471495a16aa8435"
EXPECTED_WRITER_ACTION = "7bccd15d6bb34e25bd5a43c2023ea247"


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def read_json(path: pathlib.Path) -> dict:
    return json.loads(path.read_text())


def file_identity(path: pathlib.Path) -> dict:
    raw = path.read_bytes()
    return {"path": str(path.relative_to(CAP)), "bytes": len(raw), "sha256": sha(raw)}


def archive_members(data: bytes, expected: list[dict] | None = None) -> tuple[dict[str, bytes], dict]:
    result: dict[str, bytes] = {}
    rows = []
    with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as tf:
        infos = tf.getmembers()
        if len(infos) > 256:
            raise ValueError("member cap exceeded")
        for info in infos:
            if not info.isfile() or info.issym() or info.islnk() or info.name in result or info.name.startswith("/") or ".." in pathlib.PurePosixPath(info.name).parts:
                raise ValueError(f"unsafe or duplicate archive member: {info.name}")
            body = tf.extractfile(info).read()
            row = {"archive_member": info.name, "bytes": len(body), "mode": info.mode, "sha256": sha(body), "verified": True}
            if len(body) != info.size:
                raise ValueError(f"size mismatch: {info.name}")
            if expected is not None:
                by_name = {x["archive_member"]: x for x in expected}
                want = by_name.get(info.name)
                if want is None or any(row[k] != want[k] for k in ("bytes", "mode", "sha256")) or want.get("verified", True) is not True:
                    raise ValueError(f"identity mismatch: {info.name}")
            result[info.name] = body
            rows.append(row)
    if expected is not None and set(result) != {r["archive_member"] for r in expected}:
        raise ValueError("member-name set mismatch")
    return result, {"member_count": len(rows), "raw_bytes": sum(r["bytes"] for r in rows), "members": rows}


def verify_nested(data: bytes, proof_rows: list[dict], label: str) -> dict:
    members, actual = archive_members(data, proof_rows)
    return {"label": label, "member_count": actual["member_count"], "raw_bytes": actual["raw_bytes"], "archive_sha256": sha(data), "members_verified": True}


def main() -> None:
    started = time.time()
    if OUT.exists():
        raise FileExistsError(f"refusing to overwrite {OUT}")
    manifest, audit, descriptor = read_json(MANIFEST), read_json(AUDIT), read_json(DESCRIPTOR)
    input_raw = INPUTS.read_bytes()
    if sha(input_raw) != EXPECTED_INPUT_SHA:
        raise ValueError("reviewed input manifest hash mismatch")
    archive_raw = ARCHIVE.read_bytes()
    if sha(archive_raw) != EXPECTED_ARCHIVE_SHA or len(archive_raw) != 32092753:
        raise ValueError("V6 archive identity mismatch")
    if manifest["member_count"] != 153 or manifest["raw_bytes"] != 53753994 or audit["member_count"] != 153:
        raise ValueError("V6 manifest/audit counts mismatch")
    if descriptor["archive"]["sha256"] != EXPECTED_ARCHIVE_SHA or manifest["archive"]["sha256"] != EXPECTED_ARCHIVE_SHA:
        raise ValueError("descriptor or manifest archive hash mismatch")
    outer, outer_audit = archive_members(archive_raw, audit["members"])
    if outer_audit["raw_bytes"] != 53753994:
        raise ValueError("V6 raw-byte total mismatch")

    v5_name = "proofs/v5-base/runtime99-source-delta-v5.tar.gz"
    v5_raw = outer[v5_name]
    if sha(v5_raw) != "ed066900429dfe43da844c24f31451da18626d441071b4598589b3fc4b32fb00" or len(v5_raw) != 27230756:
        raise ValueError("embedded V5 identity mismatch")
    v5, _ = archive_members(v5_raw)
    v5proof = json.loads(outer["proofs/v5-base/remote-closure-v6.json"])
    if v5proof["campaign_id"] != "lambda-granular-v3-capture-r10" or v5proof["member_count"] != 76 or v5proof["status"] == "":
        raise ValueError("V5 closure identity/count invalid")
    v5_audit_proof = json.loads(outer["proofs/v5-base/independent-audit-v2.json"])
    if v5_audit_proof["outer_member_count"] != 76 or v5_audit_proof["v4_outer_member_count"] != 80 or v5_audit_proof["v18_inherited_member_count"] != 33:
        raise ValueError("retained V5 independent audit counts mismatch")
    if sum(1 for name in outer if name.endswith("runtime99-source-delta-v5.tar.gz")) != 1:
        raise ValueError("V5 archive not present exactly once")
    closure_rows = v5proof["source_archive"]["member_audit"]["members"]
    verify_nested(v5_raw, closure_rows, "V5")
    if v5proof["source_archive"].get("full_get_sha256_verified") is not True:
        raise ValueError("V5 source archive full-GET proof missing")
    v5_sidecars = [x for x in v5proof["objects"] if x.get("kind") != "source_archive"]
    for obj in v5proof["objects"]:
        get = obj.get("get", {})
        if obj.get("status") != "FULL_GET_SHA256_VERIFIED" or get.get("body_sha256") != obj.get("sha256") or get.get("body_bytes") != obj.get("bytes") or get.get("http_status") != 200:
            raise ValueError("V5 object lacks successful full-GET proof")
        candidates = [b for n, b in outer.items() if n.startswith("proofs/v5-base/") and len(b) == obj.get("bytes") and sha(b) == obj.get("sha256")]
        if not candidates:
            raise ValueError("V5 full-GET object body absent from V6 archive")

    v4_name = "proofs/v4-base/runtime99-source-delta-v4.tar.gz"
    if v4_name not in v5:
        raise ValueError("V4 embedded archive missing from V5")
    v4_raw = v5[v4_name]
    if len(v4_raw) != 12631397 or sha(v4_raw) != "35547e4f1686f5668c0204cbbc3cd4b7a92f355af9ea98d6e2f04a5e0c3425af":
        raise ValueError("V4 embedded archive identity mismatch")
    v4, _ = archive_members(v4_raw)
    v4closure = json.loads(v5["proofs/v4-base/remote-closure-v5.json"])
    verify_nested(v4_raw, v4closure["source_archive"]["outer_member_audit"]["members"], "V4")
    if v4closure["source_archive"]["outer_member_audit"]["member_count"] != 80:
        raise ValueError("V4 proof count mismatch")
    v18_raw = v4["proofs/v18-base-source-delta-v3.tar.gz"]
    v18proof = v4closure["v18_inherited_source_archive"]
    if len(v18_raw) != v18proof["bytes"] or sha(v18_raw) != v18proof["sha256"] or v18proof["nested_member_count"] != 33:
        raise ValueError("V18 embedded archive identity/count mismatch")
    verify_nested(v18_raw, v18proof["nested_member_audit"], "V18")

    planner = Q / "plan_runtime99_source_delta_v6_successor_v2.py"
    writer = Q / "prepare_runtime99_source_delta_v6_successor_candidate.py"
    terminal = CAP / "evidence/actions" / EXPECTED_WRITER_ACTION / "terminal.json"
    term = read_json(terminal)
    if term.get("status") != "SUCCEEDED":
        raise ValueError("writer action terminal is not successful")
    receipt = {
        "schema": "runtime99-source-delta-v6-independent-actual-audit-v1",
        "schema_version": 1,
        "campaign_id": "lambda-granular-v3-capture-r10",
        "status": "ACTUAL_V6_ARCHIVE_AND_NESTED_CLOSURE_VERIFIED",
        "archive": file_identity(ARCHIVE),
        "outer_member_count": outer_audit["member_count"],
        "outer_raw_bytes": outer_audit["raw_bytes"],
        "v5_embedded_archive": {"bytes": len(v5_raw), "sha256": sha(v5_raw), "occurrences": 1, "member_count": len(v5)},
        "v4_embedded_archive": {"bytes": len(v4_raw), "sha256": sha(v4_raw), "member_count": 80},
        "v18_embedded_archive": {"bytes": len(v18_raw), "sha256": sha(v18_raw), "member_count": 33},
        "input_manifest": file_identity(INPUTS),
        "planner_source": file_identity(planner),
        "writer_source": file_identity(writer),
        "writer_action_terminal": file_identity(terminal),
        "writer_action_id": EXPECTED_WRITER_ACTION,
        "writer_terminal_status": term["status"],
        "campaign_admission": False,
        "deployment_authorized": False,
        "full_qualification_claim": False,
        "lambda_invoked": False,
        "query_invoked": False,
        "reserve_access": False,
        "audit_elapsed_seconds": round(time.time() - started, 3),
    }
    with OUT.open("x") as f:
        json.dump(receipt, f, sort_keys=True, indent=2)
        f.write("\n")
        f.flush()
        import os
        os.fsync(f.fileno())
    print(json.dumps({"status": receipt["status"], "outer_members": receipt["outer_member_count"], "raw_bytes": receipt["outer_raw_bytes"], "v5": receipt["v5_embedded_archive"], "v4": receipt["v4_embedded_archive"], "v18": receipt["v18_embedded_archive"], "receipt": str(OUT)}))


if __name__ == "__main__":
    main()
