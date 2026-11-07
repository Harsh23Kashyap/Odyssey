"""Write a bounded V6 source-package candidate only from a root-reviewed input.

Default invocation refuses. --prepare writes only package-v6-candidate. It
does not call AWS/GitHub, approve anything, or modify canonical campaign files.
"""
from __future__ import annotations

import argparse
import gzip
import hashlib
import importlib.util
import io
import json
import os
import stat
import sys
import tarfile
from pathlib import Path, PurePosixPath

CAP = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
OUTPUT_REL = "Q/runtime99-source-delta-v1/package-v6-candidate"
OUTPUT = CAP / OUTPUT_REL
PLANNER_REL = "Q/runtime99-source-delta-v1/plan_runtime99_source_delta_v6_successor_v2.py"
PLANNER_SHA = "480cb10b5500c70c0deeb5b8ebfb28f9313951140e5f2d92193bac0cb66d4b34"
MAX_JSON = 2 * 1024 * 1024
MAX_FILE = 32 * 1024 * 1024
MAX_ARCHIVE = 32 * 1024 * 1024
MAX_RAW = 96 * 1024 * 1024
MAX_MEMBERS = 256
FALSE_FLAGS = (
    "campaign_admission", "deployment_authorized", "dispatch_authorized",
    "full_qualification_claim", "query_invoked", "lambda_invoked", "reserve_access",
)
WRITER_REL = "Q/runtime99-source-delta-v1/prepare_runtime99_source_delta_v6_successor_candidate.py"


class WriterError(ValueError):
    pass


def need(ok: bool, code: str) -> None:
    if not ok:
        raise WriterError(code)


def sha(body: bytes) -> str:
    return hashlib.sha256(body).hexdigest()


def safe_rel(rel: object) -> str:
    need(isinstance(rel, str) and rel and "\\" not in rel, "PATH_TYPE")
    q = PurePosixPath(rel)
    need(not q.is_absolute() and q.as_posix() == rel
         and all(part not in ("", ".", "..") for part in q.parts), "PATH_INVALID")
    need(not ({part.casefold() for part in q.parts}
              & {"reserve", "sealed", "sealed-reserve", "confirmation", "sealed-confirmation"}),
         "RESERVED_PATH")
    return rel


def read_file(rel: object, cap: int = MAX_FILE) -> tuple[bytes, int]:
    rel = safe_rel(rel)
    path = CAP
    parts = PurePosixPath(rel).parts
    for i, part in enumerate(parts):
        path = path / part
        st = path.lstat()
        need(not stat.S_ISLNK(st.st_mode)
             and (i == len(parts) - 1 or stat.S_ISDIR(st.st_mode)), "PATH_SYMLINK_OR_TYPE:" + rel)
    need(stat.S_ISREG(st.st_mode) and st.st_size <= cap, "FILE_TYPE_OR_CAP:" + rel)
    body = path.read_bytes()
    need(len(body) == st.st_size, "FILE_CHANGED:" + rel)
    return body, stat.S_IMODE(st.st_mode)


def load_planner():
    raw, _mode = read_file(PLANNER_REL, MAX_JSON)
    need(sha(raw) == PLANNER_SHA, "PLANNER_PIN")
    path = CAP / PLANNER_REL
    spec = importlib.util.spec_from_file_location("runtime99_source_delta_v6_planner_pinned", path)
    need(spec is not None and spec.loader is not None, "PLANNER_IMPORT")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    need(callable(getattr(module, "plan_future", None)), "PLANNER_API")
    return module, raw


def check_tar(archive: bytes, rows: list[dict], *, max_raw: int) -> int:
    expected = {row["archive_member"]: row for row in rows}
    need(len(expected) == len(rows) <= MAX_MEMBERS, "AUDIT_DUPLICATE_OR_MEMBER_CAP")
    found, expanded = set(), 0
    with tarfile.open(fileobj=io.BytesIO(archive), mode="r:gz") as tf:
        infos = tf.getmembers()
        need(len(infos) == len(rows), "TAR_MEMBER_COUNT")
        for info in infos:
            name = safe_rel(info.name)
            need(name not in found and name in expected and info.isfile()
                 and not info.issym() and not info.islnk() and not info.isdev()
                 and 0 <= info.size <= MAX_FILE, "TAR_TYPE_OR_DUPLICATE:" + name)
            found.add(name)
            row = expected[name]
            need(info.size == row["bytes"] and info.mode == row["mode"],
                 "TAR_MEMBER_SIZE_OR_MODE:" + name)
            stream = tf.extractfile(info)
            need(stream is not None, "TAR_MEMBER_STREAM:" + name)
            digest, count = hashlib.sha256(), 0
            while True:
                chunk = stream.read(1024 * 1024)
                if not chunk:
                    break
                count += len(chunk)
                expanded += len(chunk)
                need(count <= MAX_FILE and expanded <= max_raw, "TAR_EXPANSION_CAP")
                digest.update(chunk)
            need(count == row["bytes"] and digest.hexdigest() == row["sha256"],
                 "TAR_MEMBER_HASH:" + name)
    need(found == set(expected), "TAR_MEMBER_SET")
    return expanded


def prepare(input_rel: str, input_sha: str) -> dict:
    planner, planner_raw = load_planner()
    input_rel = safe_rel(input_rel)
    need(input_rel.startswith("Q/runtime99-source-delta-v1/package-v6-inputs/"),
         "INPUT_MANIFEST_PATH")
    input_raw, input_mode = read_file(input_rel, MAX_JSON)
    need(sha(input_raw) == input_sha, "INPUT_MANIFEST_SHA")
    report = planner.plan_future(input_rel, input_sha)
    need(report.get("status") == "ROOT_REVIEWED_FUTURE_INPUTS_VALIDATED_PLAN_ONLY"
         and report.get("campaign_admission") is False
         and report.get("deployment_authorized") is False
         and report.get("archive_created") is False
         and report.get("network_used") is False,
         "PLANNER_RESULT_NOT_VALID")
    manifest = json.loads(input_raw)
    need(manifest.get("schema") == "runtime99-source-delta-v6-input-manifest-v1"
         and manifest.get("status") == "ROOT_REVIEWED_RUNTIME99_SOURCE_DELTA_V6_INPUTS"
         and manifest.get("reviewed_by") == "root", "ROOT_INPUT_NOT_REVIEWED")
    for flag in FALSE_FLAGS:
        if flag in manifest:
            need(manifest.get(flag) is False, "ROOT_INPUT_FLAG:" + flag)

    evidence = manifest.get("additional_evidence_refs")
    need(isinstance(evidence, list), "ADDITIONAL_EVIDENCE_LIST")
    writer_raw, writer_mode = read_file(WRITER_REL, MAX_JSON)
    want_recipe_ids = {
        (PLANNER_REL, len(planner_raw), sha(planner_raw)),
        (WRITER_REL, len(writer_raw), sha(writer_raw)),
    }
    found_recipe_ids = set()
    for row in evidence:
        if not isinstance(row, dict):
            continue
        ref = row.get("ref")
        if isinstance(ref, dict):
            found_recipe_ids.add((ref.get("path"), ref.get("bytes"), ref.get("sha256")))
    need(want_recipe_ids.issubset(found_recipe_ids), "PLANNER_AND_WRITER_SOURCE_REFS_REQUIRED")

    planned = report.get("member_plan")
    need(isinstance(planned, list) and planned
         and len(planned) == report.get("planned_member_count") <= MAX_MEMBERS,
         "PLANNER_MEMBER_LIST")
    need(report.get("parent_v5_archive_occurrences") == 1
         and report.get("parent_readback_archive_object_embedded_as_duplicate") is False
         and report.get("parent_v5_readback_sidecars") == 5,
         "V5_PARENT_ARCHIVE_DEDUP_RULE")
    base_archive_member = "proofs/v5-base/runtime99-source-delta-v5.tar.gz"
    need(sum(1 for row in planned if row.get("archive_member") == base_archive_member) == 1,
         "V5_PARENT_ARCHIVE_OCCURRENCE_COUNT")
    need(not any(row.get("source_ref", {}).get("sha256") == report["parent_v5_archive_ref"]["sha256"]
                 and row.get("archive_member") != base_archive_member for row in planned),
         "V5_ARCHIVE_DUPLICATE_BODY")

    members: list[dict] = []
    names = set()
    for index, row in enumerate(planned):
        need(isinstance(row, dict) and set(row) == {
            "archive_member", "source_ref", "bytes", "sha256"}, "PLAN_ROW_SHAPE:" + str(index))
        name = safe_rel(row["archive_member"])
        need(len(name.encode()) <= 99 and name not in names, "PLAN_MEMBER_NAME_OR_DUP:" + name)
        ref = row["source_ref"]
        need(isinstance(ref, dict) and set(ref) == {"path", "bytes", "sha256"},
             "PLAN_SOURCE_REF:" + name)
        body, mode = read_file(ref["path"], MAX_FILE)
        need(len(body) == ref["bytes"] == row["bytes"]
             and sha(body) == ref["sha256"] == row["sha256"], "PLAN_BODY_IDENTITY:" + name)
        names.add(name)
        members.append({"archive_member": name, "source_path": ref["path"],
                        "bytes": len(body), "sha256": sha(body), "mode": mode, "body": body})

    raw_total = sum(row["bytes"] for row in members)
    need(len(members) <= MAX_MEMBERS and raw_total <= MAX_RAW, "PACKAGE_RAW_OR_COUNT_CAP")
    tar_io = io.BytesIO()
    with tarfile.open(fileobj=tar_io, mode="w", format=tarfile.USTAR_FORMAT) as tf:
        for row in sorted(members, key=lambda item: item["archive_member"]):
            info = tarfile.TarInfo(row["archive_member"])
            info.size = row["bytes"]
            info.mode = row["mode"] & 0o777
            info.mtime = 0
            info.uid = info.gid = 0
            info.uname = info.gname = ""
            tf.addfile(info, io.BytesIO(row["body"]))
    archive = gzip.compress(tar_io.getvalue(), compresslevel=9, mtime=0)
    need(len(archive) <= MAX_ARCHIVE, "PACKAGE_COMPRESSED_CAP")
    audit_members = [
        {key: row[key] for key in ("archive_member", "source_path", "bytes", "sha256", "mode")}
        for row in sorted(members, key=lambda item: item["archive_member"])
    ]
    expanded = check_tar(archive, members, max_raw=MAX_RAW)
    need(expanded == raw_total == report["planned_raw_bytes"], "PACKAGE_EXPANDED_SIZE")
    archive_ref = {"path": "runtime99-source-delta-v6-candidate.tar.gz",
                   "bytes": len(archive), "sha256": sha(archive)}
    local_audit = {
        "schema": "runtime99-source-delta-v6-local-audit-v1",
        "status": "ALL_ARCHIVE_MEMBERS_HASHED_MODE_AND_TYPE_VERIFIED",
        "archive": archive_ref, "member_count": len(audit_members),
        "raw_bytes": raw_total, "members": audit_members,
    }
    audit_raw = (json.dumps(local_audit, sort_keys=True, indent=2) + "\n").encode()
    manifest_out = {
        "schema": "runtime99-source-delta-v6-manifest-v1",
        "status": "LOCAL_ONLY_UNPUBLISHED_CANDIDATE_NOT_ADMISSION",
        "campaign_id": "lambda-granular-v3-capture-r10", "schema_version": 6,
        "plan_status": report["status"],
        "input_manifest_ref": {"path": input_rel, "bytes": len(input_raw), "sha256": sha(input_raw)},
        "parent_v5_archive_ref": report["parent_v5_archive_ref"],
        "parent_v5_archive_occurrences": 1,
        "parent_v5_readback_sidecars": 5,
        "source_freeze_ref": manifest["source_freeze_ref"],
        "build_candidate_ref": manifest["build_candidate_ref"],
        "source_delta_paths": report["new_source_delta_paths"],
        "v3_graph_document_count": report["v3_graph_documents"],
        "v3_graph_document_provenance": report["v3_graph_document_provenance"],
        "v3_graph_beforeimage_count": report["v3_graph_beforeimages"],
        "failed_readiness_inner_receipt_ref": manifest["failed_readiness_inner_terminal_ref"],
        "failed_readiness_outer_receipt_ref": manifest["failed_readiness_receipt_ref"],
        "archive": archive_ref, "local_audit_sha256": sha(audit_raw),
        "member_count": len(audit_members), "raw_bytes": raw_total,
        "campaign_admission": False, "deployment_authorized": False,
        "full_qualification_claim": False, "query_invoked": False,
        "lambda_invoked": False, "reserve_access": False,
    }
    manifest_raw = (json.dumps(manifest_out, sort_keys=True, indent=2) + "\n").encode()
    descriptor = {
        "schema": "runtime99-source-delta-v6-descriptor-v1",
        "status": "LOCAL_ONLY_UNPUBLISHED_CANDIDATE_NOT_ADMISSION",
        "campaign_id": manifest_out["campaign_id"], "schema_version": 6,
        "archive": archive_ref,
        "manifest": {"path": "manifest-v6-candidate.json",
                     "bytes": len(manifest_raw), "sha256": sha(manifest_raw)},
        "local_audit": {"path": "local-audit-v6-candidate.json",
                        "bytes": len(audit_raw), "sha256": sha(audit_raw)},
        "campaign_admission": False, "deployment_authorized": False,
        "full_qualification_claim": False,
    }
    descriptor_raw = (json.dumps(descriptor, sort_keys=True, indent=2) + "\n").encode()

    need(not OUTPUT.exists() and not OUTPUT.is_symlink(), "OUTPUT_ALREADY_EXISTS")
    OUTPUT.mkdir(parents=True, exist_ok=False)
    files = (
        ("runtime99-source-delta-v6-candidate.tar.gz", archive),
        ("local-audit-v6-candidate.json", audit_raw),
        ("manifest-v6-candidate.json", manifest_raw),
        ("descriptor-v6-candidate.json", descriptor_raw),
    )
    for name, body in files:
        with (OUTPUT / name).open("xb") as stream:
            stream.write(body)
            stream.flush()
            os.fsync(stream.fileno())
    directory_fd = os.open(OUTPUT, os.O_RDONLY)
    try:
        os.fsync(directory_fd)
    finally:
        os.close(directory_fd)
    return {
        "status": local_audit["status"], "output": OUTPUT_REL,
        "archive": archive_ref, "member_count": len(audit_members),
        "raw_bytes": raw_total, "files_written": True,
        "campaign_admission": False, "deployment_authorized": False,
        "network_used": False,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--prepare", action="store_true")
    parser.add_argument("--input-manifest")
    parser.add_argument("--input-manifest-sha256")
    args = parser.parse_args()
    if not args.prepare:
        print("REFUSED: specify --prepare; no files written")
        return 2
    if not args.input_manifest or not args.input_manifest_sha256:
        print("REFUSED: exact root-reviewed future input manifest path and SHA required")
        return 2
    try:
        result = prepare(args.input_manifest, args.input_manifest_sha256)
    except (OSError, WriterError, ValueError, KeyError, TypeError, tarfile.TarError) as exc:
        print(json.dumps({"status": "REFUSED", "reason": str(exc),
                          "files_written": False, "network_used": False}, sort_keys=True))
        return 2
    print(json.dumps(result, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
