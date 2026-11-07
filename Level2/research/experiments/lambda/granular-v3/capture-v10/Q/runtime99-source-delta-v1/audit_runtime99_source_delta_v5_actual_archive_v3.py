"""Independent bounded audit of the prepared V5 archive; writes one proof receipt."""
from __future__ import annotations

import hashlib
import io
import json
import os
import stat
import tarfile
from pathlib import Path, PurePosixPath

CAP = Path(__file__).resolve().parents[2]
PKG = "Q/runtime99-source-delta-v1/package-v5-candidate"
ARCHIVE_REL = PKG + "/runtime99-source-delta-v5-candidate.tar.gz"
AUDIT_REL = PKG + "/local-audit-v5-candidate.json"
MANIFEST_REL = PKG + "/manifest-v5-candidate.json"
DESCRIPTOR_REL = PKG + "/descriptor-v5-candidate.json"
INPUT_REL = "Q/runtime99-source-delta-v1/package-v5-inputs/root-reviewed-input-manifest-v2.json"
RECEIPT_REL = "Q/runtime99-source-delta-v1/package-v5-actual-audit-v2.json"
V4_ARCHIVE_REL = "Q/runtime99-source-delta-v1/package-v4-candidate/runtime99-source-delta-v4-candidate.tar.gz"
V4_AUDIT_REL = "Q/runtime99-source-delta-v1/package-v4-candidate/local-audit-v4-candidate.json"
MAX_FILE = 32 * 1024 * 1024
MAX_EXPANDED = 96 * 1024 * 1024
V5_SHA = "ed066900429dfe43da844c24f31451da18626d441071b4598589b3fc4b32fb00"
INPUT_SHA = "19112a2e3d3c8add0a2c4e07874f1902cdb16edb7cacb37db9fd51325193ef09"
FREEZE_SHA = "e6be8f2f3ce1e73fa1928bd407ef0ad751ac559b328a0a1da520f5f0b24fb7e1"
BUILD_SHA = "ad368d561a38fcb5b78212fb6c65758ce329f2f37dd880b74705fe189d1b9504"
V4_SHA = "35547e4f1686f5668c0204cbbc3cd4b7a92f355af9ea98d6e2f04a5e0c3425af"
V4_CLOSURE_REL = "Q/runtime99-source-delta-v1/composite-remote-closure-v5-candidate.json"
V4_CLOSURE_SHA = "d279a9146af94dd4ff7344ee1f974e9d9998b951919dd9d07a85529fb46f1c03"
DELTA = {
    "python/readiness_budget_epoch_admission.py",
    "python/readiness_cell_cap_extension.py",
    "tests/test_readiness_budget_epoch_admission.py",
}


class AuditError(ValueError):
    pass


def need(ok: bool, code: str) -> None:
    if not ok:
        raise AuditError(code)


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def read_rel(rel: str, cap: int = MAX_FILE) -> bytes:
    q = PurePosixPath(rel)
    need(not q.is_absolute() and q.as_posix() == rel and "\\" not in rel
         and all(part not in ("", ".", "..") for part in q.parts), "PATH_INVALID")
    path = CAP
    for index, part in enumerate(q.parts):
        path = path / part
        st = path.lstat()
        need(not stat.S_ISLNK(st.st_mode)
             and (index == len(q.parts) - 1 or stat.S_ISDIR(st.st_mode)), "PATH_SYMLINK_OR_TYPE:" + rel)
    need(stat.S_ISREG(st.st_mode) and st.st_size <= cap, "FILE_CAP_OR_TYPE:" + rel)
    body = path.read_bytes()
    need(len(body) == st.st_size, "FILE_CHANGED:" + rel)
    return body


def object_json(body: bytes, label: str) -> dict:
    try:
        value = json.loads(body)
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise AuditError("JSON_INVALID:" + label) from None
    need(isinstance(value, dict), "JSON_NOT_OBJECT:" + label)
    return value


def audit_tar(source, rows: list[dict], count: int, collect=frozenset()) -> tuple[dict, int]:
    expected = {row.get("archive_member"): row for row in rows if isinstance(row, dict)}
    need(len(rows) == count and len(expected) == count, "AUDIT_ROW_COUNT_OR_DUPLICATE")
    collected, seen, expanded = {}, set(), 0
    with tarfile.open(fileobj=source, mode="r:gz") as tar:
        infos = tar.getmembers()
        need(len(infos) == count, "TAR_COUNT")
        for info in infos:
            name = info.name
            q = PurePosixPath(name)
            need(not q.is_absolute() and q.as_posix() == name and "\\" not in name
                 and all(part not in ("", ".", "..") for part in q.parts), "TAR_PATH:" + name)
            need(name not in seen and name in expected and info.isfile()
                 and not info.issym() and not info.islnk() and not info.isdev()
                 and 0 <= info.size <= MAX_FILE, "TAR_TYPE_OR_DUP:" + name)
            seen.add(name)
            row = expected[name]
            need(type(row.get("bytes")) is int and row["bytes"] == info.size
                 and type(row.get("mode")) is int and row["mode"] == info.mode,
                 "TAR_SIZE_MODE:" + name)
            stream = tar.extractfile(info)
            need(stream is not None, "TAR_MEMBER_STREAM:" + name)
            digest, length, saved = hashlib.sha256(), 0, bytearray()
            while True:
                part = stream.read(1024 * 1024)
                if not part:
                    break
                length += len(part)
                expanded += len(part)
                need(length <= MAX_FILE and expanded <= MAX_EXPANDED, "TAR_EXPANSION_CAP")
                digest.update(part)
                if name in collect:
                    saved.extend(part)
            need(length == row["bytes"] and digest.hexdigest() == row.get("sha256"),
                 "TAR_MEMBER_HASH_LENGTH:" + name)
            if name in collect:
                collected[name] = bytes(saved)
    need(seen == set(expected) and set(collected) == set(collect), "TAR_MEMBER_SET_OR_COLLECTION")
    return collected, expanded


def verify() -> dict:
    archive = read_rel(ARCHIVE_REL, MAX_EXPANDED)
    audit_raw = read_rel(AUDIT_REL, 2 * 1024 * 1024)
    manifest_raw = read_rel(MANIFEST_REL, 2 * 1024 * 1024)
    descriptor_raw = read_rel(DESCRIPTOR_REL, 2 * 1024 * 1024)
    input_raw = read_rel(INPUT_REL, 2 * 1024 * 1024)
    audit, manifest = object_json(audit_raw, AUDIT_REL), object_json(manifest_raw, MANIFEST_REL)
    descriptor, input_manifest = object_json(descriptor_raw, DESCRIPTOR_REL), object_json(input_raw, INPUT_REL)
    archive_ref = {"path": Path(ARCHIVE_REL).name, "bytes": len(archive), "sha256": sha(archive)}
    need(archive_ref["sha256"] == V5_SHA and len(archive) == 27230756
         and manifest.get("archive") == archive_ref and audit.get("archive") == archive_ref,
         "V5_ARCHIVE_IDENTITY")
    need(sha(audit_raw) == manifest.get("local_audit_sha256")
         and audit.get("member_count") == manifest.get("member_count") == 76
         and audit.get("raw_bytes") == manifest.get("raw_bytes") == 41578237,
         "V5_AUDIT_MANIFEST_BINDING")
    input_ref = {"path": INPUT_REL, "bytes": len(input_raw), "sha256": sha(input_raw)}
    need(input_ref["sha256"] == INPUT_SHA and manifest.get("input_manifest_ref") == input_ref
         and input_manifest.get("status") == "ROOT_REVIEWED_RUNTIME99_SOURCE_DELTA_V5_INPUTS"
         and input_manifest.get("reviewed_by") == "root", "V5_ROOT_INPUT_BINDING")
    need(descriptor.get("archive") == archive_ref
         and descriptor.get("manifest", {}).get("sha256") == sha(manifest_raw)
         and descriptor.get("local_audit", {}).get("sha256") == sha(audit_raw),
         "V5_DESCRIPTOR_BINDING")
    need(manifest.get("campaign_admission") is False and manifest.get("deployment_authorized") is False
         and manifest.get("full_qualification_claim") is False, "V5_FLAGS")

    outer_names = {
        "controls/package-input-manifest.json", "controls/evidence/source/freeze.json",
        "controls/evidence/build/manifest.json", "controls/published-build-candidate.json",
        "proofs/v4-base/runtime99-source-delta-v4.tar.gz",
        "proofs/v4-base/remote-closure-v5.json",
    } | {"source-delta/v22/" + item for item in DELTA}
    outer_names.update(f"proofs/v4-base/readback-object-{index:02d}.bin" for index in range(6))
    outer, outer_raw = audit_tar(io.BytesIO(archive), audit.get("members", []), 76, outer_names)
    need(outer_raw == 41578237 and outer["controls/package-input-manifest.json"] == input_raw,
         "V5_OUTER_TOTAL_OR_INPUT_MEMBER")
    freeze_body = outer["controls/evidence/source/freeze.json"]
    build_body = outer["controls/evidence/build/manifest.json"]
    candidate_body = outer["controls/published-build-candidate.json"]
    need(sha(freeze_body) == FREEZE_SHA and sha(build_body) == BUILD_SHA
         and build_body == candidate_body, "V22_FREEZE_OR_PUBLISHED_BUILD")
    need(sha(read_rel("evidence/source/freeze.json")) == FREEZE_SHA
         and sha(read_rel("evidence/build/manifest.json", 2 * 1024 * 1024)) == BUILD_SHA,
         "LIVE_SOURCE_OR_BUILD")

    v5_freeze = object_json(freeze_body, "v5-freeze")
    v4_archive = outer["proofs/v4-base/runtime99-source-delta-v4.tar.gz"]
    need(sha(v4_archive) == V4_SHA and len(v4_archive) == 12631397
         and v4_archive == read_rel(V4_ARCHIVE_REL, MAX_EXPANDED), "V4_NESTED_ARCHIVE")
    closure_body = outer["proofs/v4-base/remote-closure-v5.json"]
    need(sha(closure_body) == V4_CLOSURE_SHA and closure_body == read_rel(V4_CLOSURE_REL, 2 * 1024 * 1024),
         "V4_REMOTE_CLOSURE_MEMBER")
    v4_closure = object_json(closure_body, "v4-closure")
    objects = v4_closure.get("objects", [])
    remote_v4_archive = v4_closure.get("source_archive", {})
    need(v4_closure.get("status") == "V4_SOURCE_PACKAGE_AND_SIX_OBJECTS_FULL_GET_VERIFIED_NOT_FULL_QUALIFICATION"
         and len(objects) == 6
         and remote_v4_archive.get("full_get_sha256_verified") is True
         and remote_v4_archive.get("bytes") == len(v4_archive)
         and remote_v4_archive.get("sha256") == V4_SHA
         and remote_v4_archive.get("outer_member_count") == 80,
         "V4_CLOSURE_STATE")
    for index, obj in enumerate(objects):
        readback = outer[f"proofs/v4-base/readback-object-{index:02d}.bin"]
        need(obj.get("status") == "FULL_GET_SHA256_VERIFIED"
             and obj.get("get", {}).get("http_status") == 200
             and len(readback) == obj.get("bytes") and sha(readback) == obj.get("sha256")
             and readback == read_rel(obj.get("path"), MAX_FILE),
             "V4_FULL_GET_READBACK_BODY:" + str(index))
    v4_audit_raw = read_rel(V4_AUDIT_REL, 2 * 1024 * 1024)
    v4_audit = object_json(v4_audit_raw, V4_AUDIT_REL)
    need(v4_audit.get("archive", {}).get("sha256") == V4_SHA
         and v4_audit.get("member_count") == 80 and v4_audit.get("raw_bytes") == 64396928,
         "V4_LOCAL_AUDIT_BINDING")
    nested_names = {
        "controls/evidence/source/freeze.json", "proofs/v18-base-source-delta-v3.tar.gz",
        "proofs/v18-composite-remote-closure.json", "proofs/v18-base/local-audit-v3.json",
    }
    v4, v4_raw = audit_tar(io.BytesIO(v4_archive), v4_audit.get("members", []), 80, nested_names)
    need(v4_raw == 64396928, "V4_EXPANDED_SIZE")
    outer_remote_rows = v4_closure.get("source_archive", {}).get("outer_member_audit", {}).get("members", [])
    local_v4_rows = v4_audit.get("members", [])
    normalize = lambda rows: sorted((r.get("archive_member"), r.get("bytes"), r.get("sha256"),
                                     r.get("mode"), r.get("verified", True)) for r in rows)
    need(len(outer_remote_rows) == len(local_v4_rows) == 80
         and all(row.get("verified") is True for row in outer_remote_rows)
         and normalize(outer_remote_rows) == normalize(local_v4_rows),
         "V4_REMOTE_FULL_GET_MEMBER_BINDING")
    old_freeze = object_json(v4["controls/evidence/source/freeze.json"], "v4-freeze")
    old_rows = {r["path"]: {"bytes": r["bytes"], "sha256": r["sha256"]} for r in old_freeze["artifacts"]}
    new_rows = {r["path"]: {"bytes": r["bytes"], "sha256": r["sha256"]} for r in v5_freeze["artifacts"]}
    need(set(old_rows) == set(new_rows), "SOURCE_FREEZE_PATHSET")
    changed = sorted(path for path in new_rows if old_rows[path] != new_rows[path])
    need(set(changed) == DELTA, "SOURCE_DELTA_PATHS")
    for rel in DELTA:
        body = outer["source-delta/v22/" + rel]
        need(new_rows[rel] == {"bytes": len(body), "sha256": sha(body)}
             and body == read_rel(rel), "SOURCE_DELTA_LIVE_BODY:" + rel)

    v18_archive = v4["proofs/v18-base-source-delta-v3.tar.gz"]
    v18_audit = object_json(v4["proofs/v18-base/local-audit-v3.json"], "v18-audit")
    v18_closure = object_json(v4["proofs/v18-composite-remote-closure.json"], "v18-closure")
    remote = v18_closure.get("source_archive", {})
    nested = remote.get("nested_member_audit", {})
    need(v18_audit.get("member_count") == 33 and v18_audit.get("raw_bytes") == 16143515
         and remote.get("full_get_sha256_verified") is True
         and remote.get("bytes") == len(v18_archive) and remote.get("sha256") == sha(v18_archive)
         and remote.get("nested_member_count") == 33 and nested.get("status") == "ALL_33_NESTED_SOURCE_MEMBERS_VERIFIED"
         and len(nested.get("members", [])) == 33
         and all(row.get("verified") is True for row in nested["members"]), "V18_REMOTE_CLOSURE")
    need(normalize(nested["members"]) == normalize(v18_audit.get("members", [])),
         "V18_REMOTE_MEMBER_BINDING")
    _, v18_raw = audit_tar(io.BytesIO(v18_archive), v18_audit.get("members", []), 33)
    need(v18_raw == 16143515, "V18_EXPANDED_SIZE")
    return {
        "schema": "runtime99-source-delta-v5-independent-actual-archive-audit-v1",
        "status": "ACTUAL_V5_ARCHIVE_AND_NESTED_CLOSURE_VERIFIED",
        "campaign_id": "lambda-granular-v3-capture-r10",
        "archive_ref": {**archive_ref, "path": ARCHIVE_REL},
        "manifest_ref": {"path": MANIFEST_REL, "bytes": len(manifest_raw), "sha256": sha(manifest_raw)},
        "local_audit_ref": {"path": AUDIT_REL, "bytes": len(audit_raw), "sha256": sha(audit_raw)},
        "root_input_manifest_ref": input_ref,
        "outer_member_count": 76, "outer_expanded_bytes": outer_raw,
        "outer_members_rehashed_and_mode_checked": True, "input_manifest_member_exact": True,
        "source_freeze_sha256": sha(freeze_body), "published_build_sha256": sha(build_body),
        "source_delta_paths": changed, "source_delta_bodies_match_live": True,
        "v4_archive_sha256": sha(v4_archive), "v4_archive_bytes": len(v4_archive),
        "v4_outer_member_count": 80, "v4_expanded_bytes": v4_raw,
        "v18_inherited_member_count": 33, "v18_expanded_bytes": v18_raw,
        "v18_full_get_closure_embedded": True,
        "campaign_admission": False, "deployment_authorized": False,
        "full_qualification_claim": False, "network_used": False,
    }


def main() -> None:
    receipt = verify()
    raw = (json.dumps(receipt, sort_keys=True, indent=2) + "\n").encode()
    target = CAP / RECEIPT_REL
    target.parent.mkdir(parents=True, exist_ok=True)
    need(not target.exists() and not target.is_symlink(), "AUDIT_RECEIPT_EXISTS")
    with target.open("xb") as out:
        out.write(raw)
        out.flush()
        os.fsync(out.fileno())
    fd = os.open(target.parent, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)
    print(json.dumps({"status": receipt["status"], "receipt_path": RECEIPT_REL,
                      "receipt_bytes": len(raw), "receipt_sha256": sha(raw),
                      "archive_sha256": receipt["archive_ref"]["sha256"],
                      "outer_member_count": receipt["outer_member_count"],
                      "v4_outer_member_count": receipt["v4_outer_member_count"],
                      "v18_inherited_member_count": receipt["v18_inherited_member_count"],
                      "network_used": False}, sort_keys=True))


if __name__ == "__main__":
    try:
        main()
    except (OSError, AuditError, ValueError, KeyError, TypeError, tarfile.TarError) as exc:
        raise SystemExit("ACTUAL_ARCHIVE_AUDIT_FAILED: " + str(exc)) from None
