#!/usr/bin/env python3
"""Prepare a new output source tree from immutable archived-r3 plus one reviewed patch.

Default mode is read-only preflight. --prepare performs an APFS clone into a
new path and changes only src/auxiliary.rs plus its source manifest. It does
not build, run tests, create a package, access AWS, or touch the main tree.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

HERE = Path(__file__).resolve().parent
CAPTURE = HERE.parents[3]
SOURCE = CAPTURE / "evidence/qualification/output-only-deployment-v2/source-candidates/archived-r3"
BASE_MANIFEST_SHA256 = "4e7b92ec8dc816613008daf1974e3e6b4888e90fc1b78fc3e18af58a789da35c"
BASE_AUX_SHA256 = "95e1ecf5a3c50344f7ce639fe7f0b9705c43e364ec2761a496ea69c106860b46"
CANDIDATE_AUX = HERE / "candidate/auxiliary.rs"
CANDIDATE_AUX_SHA256 = "66c88393e4bc4e4ec7d3e667544fd7a49da559a907ef7cf701178d5907892af6"
PATCH = HERE / "auxiliary-windowing.diff"
PATCH_SHA256 = "abf19cea838907ca6d081fc3599f618166f9efffa3933f44c4f5c94a2df0afef"
BASE_RUNTIME_IDENTITIES = SOURCE / "provenance/source/runtime-candidate-identities.json"
BASE_RUNTIME_IDENTITIES_SHA256 = "fed1315030eac6d1f4ecdf0b122a4c66228ad0aac16769246060a232a0977031"
SOURCE_REVIEW = HERE / "source-review.json"
SOURCE_REVIEW_SHA256 = "e3502c935335cfdb7dcc1b243d1bbafdbb4da261ae4c51ed8ffda669ad2fd7e9"
RUNTIME_IDENTITIES_REL = "provenance/source/runtime-candidate-identities.json"
REL = "src/auxiliary.rs"
MIN_FREE_BYTES = 49 * 1024**3
DEFAULT_DESTINATION = (CAPTURE / "evidence/qualification/output-only-deployment-v2/"
                       "source-candidates/output-digest-windowed-r1")


class Refusal(ValueError):
    pass


def sha_bytes(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def sha_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def canonical(value: object) -> bytes:
    return (json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False,
                       allow_nan=False) + "\n").encode()


def safe_file(path: Path) -> Path:
    absolute = path.absolute()
    if ".." in absolute.parts:
        raise Refusal("PATH_TRAVERSAL")
    cursor = Path(absolute.anchor)
    for part in absolute.parts[1:]:
        cursor /= part
        if cursor.is_symlink():
            raise Refusal("SYMLINK_PATH:" + str(path))
    if not absolute.is_file():
        raise Refusal("FILE_REQUIRED:" + str(path))
    return absolute


def verified_manifest() -> tuple[dict, dict[str, dict]]:
    manifest_path = safe_file(SOURCE / "SOURCE-CANDIDATE-MANIFEST.json")
    if sha_file(manifest_path) != BASE_MANIFEST_SHA256:
        raise Refusal("ARCHIVED_R3_MANIFEST_PIN_MISMATCH")
    manifest = json.loads(manifest_path.read_bytes())
    rows = manifest.get("files")
    if not isinstance(rows, list) or not rows:
        raise Refusal("ARCHIVED_R3_FILE_ROWS_MISSING")
    if sha_bytes(canonical(rows)) != manifest.get("files_manifest_sha256"):
        raise Refusal("ARCHIVED_R3_FILES_MANIFEST_HASH_MISMATCH")
    by_path: dict[str, dict] = {}
    for row in rows:
        rel = row.get("path")
        if (not isinstance(rel, str) or not rel or Path(rel).is_absolute()
                or ".." in Path(rel).parts or rel in by_path):
            raise Refusal("ARCHIVED_R3_FILE_ROW_INVALID")
        path = safe_file(SOURCE / rel)
        raw = path.read_bytes()
        if len(raw) != row.get("bytes") or sha_bytes(raw) != row.get("sha256"):
            raise Refusal("ARCHIVED_R3_SOURCE_MISMATCH:" + rel)
        by_path[rel] = row
    actual = set()
    for path in SOURCE.rglob("*"):
        if path.is_symlink():
            raise Refusal("ARCHIVED_R3_SYMLINK_PRESENT")
        if path.is_file() and path.relative_to(SOURCE).as_posix() != "SOURCE-CANDIDATE-MANIFEST.json":
            actual.add(path.relative_to(SOURCE).as_posix())
    if actual != set(by_path):
        raise Refusal("ARCHIVED_R3_SOURCE_FILESET_MISMATCH")
    if sha_file(SOURCE / REL) != BASE_AUX_SHA256:
        raise Refusal("ARCHIVED_R3_AUXILIARY_PIN_MISMATCH")
    if sha_file(BASE_RUNTIME_IDENTITIES) != BASE_RUNTIME_IDENTITIES_SHA256:
        raise Refusal("ARCHIVED_R3_RUNTIME_IDENTITIES_PIN_MISMATCH")
    if sha_file(SOURCE_REVIEW) != SOURCE_REVIEW_SHA256:
        raise Refusal("SOURCE_REVIEW_RECEIPT_PIN_MISMATCH")
    review = json.loads(SOURCE_REVIEW.read_bytes())
    if (review.get("status") != "SOURCE_TEST_DESIGN_GO_ONLY_NOT_COMPILED_OR_QUALIFIED"
            or review.get("candidate_auxiliary_sha256") != CANDIDATE_AUX_SHA256
            or review.get("base_auxiliary_sha256") != BASE_AUX_SHA256):
        raise Refusal("SOURCE_REVIEW_SUBJECT_MISMATCH")
    return manifest, by_path


def runtime_identity_bytes() -> bytes:
    identity = json.loads(BASE_RUNTIME_IDENTITIES.read_bytes())
    source_rows = [dict(row) for row in identity["source_files"]]
    source_row = next((row for row in source_rows if row.get("path") == REL), None)
    if source_row is None:
        raise Refusal("BASE_RUNTIME_IDENTITY_AUXILIARY_ROW_MISSING")
    aux_raw = CANDIDATE_AUX.read_bytes()
    source_row.update({"candidate_exists": True, "candidate_sha256": sha_bytes(aux_raw),
                       "candidate_bytes": len(aux_raw), "same_bytes": False})
    identity.update({
        "status": "CANDIDATE_SOURCE_IDENTITY_ONLY_NOT_EXECUTION_PROOF",
        "candidate_diff_path": str(PATCH.relative_to(HERE)),
        "candidate_diff_sha256": PATCH_SHA256,
        "source_files": source_rows,
        "native_test_filters": [
            "digest_window_boundaries_preserve_logical_hash_fields",
            "archived_fixture_only_path",
        ],
        "native_test_status": "NOT_RUN_FOR_THIS_CANDIDATE_REVISION",
        "latest_root_copy_status": "NOT_COPIED",
        "source_review_path": str(SOURCE_REVIEW.relative_to(CAPTURE)),
        "source_review_sha256": SOURCE_REVIEW_SHA256,
        "root_execution_proofs_excluded": True,
        "active_source_changed": False,
        "aws_calls": 0,
        "operational_qualification_status": "NOT_QUALIFIED",
    })
    return canonical(identity)


def focused_native_test_commands(cargo: str = "cargo") -> list[list[str]]:
    return [
        [cargo, "test", "--offline", "--locked", "--features", "lambda", "--lib", "-j", "4",
         "digest_window_boundaries_preserve_logical_hash_fields", "--", "--test-threads=1"],
        [cargo, "test", "--offline", "--locked", "--features", "lambda", "--lib", "-j", "4",
         "archived_fixture_only_path", "--", "--test-threads=1"],
    ]


def verify_unchanged_source_files(source: Path, destination: Path,
                                  base_rows: dict[str, dict], changed_paths: set[str]) -> None:
    for rel in sorted(set(base_rows) - changed_paths):
        expected_row = base_rows[rel]
        source_path = safe_file(source / rel)
        copied_path = safe_file(destination / rel)
        if (source_path.stat().st_size != expected_row["bytes"]
                or sha_file(source_path) != expected_row["sha256"]
                or copied_path.stat().st_size != expected_row["bytes"]
                or sha_file(copied_path) != expected_row["sha256"]):
            raise Refusal("UNEXPECTED_SOURCE_DIFF:" + rel)


def check_candidate() -> bytes:
    candidate = safe_file(CANDIDATE_AUX)
    patch = safe_file(PATCH)
    if sha_file(candidate) != CANDIDATE_AUX_SHA256:
        raise Refusal("WINDOWED_AUXILIARY_CANDIDATE_PIN_MISMATCH")
    if sha_file(patch) != PATCH_SHA256:
        raise Refusal("WINDOWED_AUXILIARY_DIFF_PIN_MISMATCH")
    return candidate.read_bytes()


def preflight(destination: Path) -> dict:
    manifest, rows = verified_manifest()
    candidate_raw = check_candidate()
    destination = destination.absolute()
    parent = SOURCE.parent.absolute()
    if destination.parent != parent or destination.exists() or destination.is_symlink() or ".." in destination.parts:
        raise Refusal("DESTINATION_MUST_BE_NEW_SIBLING_CANDIDATE")
    cursor = Path(destination.anchor)
    for part in destination.parts[1:]:
        cursor /= part
        if cursor.is_symlink():
            raise Refusal("DESTINATION_PARENT_SYMLINK")
    free = shutil.disk_usage(SOURCE).free
    if free < MIN_FREE_BYTES:
        raise Refusal("FREE_SPACE_BELOW_49_GIB")
    identity_raw = runtime_identity_bytes()
    new_rows = [dict(row) for row in rows.values()]
    changed = next(row for row in new_rows if row["path"] == REL)
    changed.update({"bytes": len(candidate_raw), "sha256": sha_bytes(candidate_raw)})
    identity_row = next(row for row in new_rows if row["path"] == RUNTIME_IDENTITIES_REL)
    identity_row.update({"bytes": len(identity_raw), "sha256": sha_bytes(identity_raw)})
    new_rows.sort(key=lambda row: row["path"])
    return {
        "status": "READY_FOR_ROOT_EXECUTED_COW_SOURCE_PREPARATION_ONLY",
        "source_root": str(SOURCE),
        "source_manifest_sha256": BASE_MANIFEST_SHA256,
        "source_file_count": len(rows),
        "source_files_manifest_sha256": manifest.get("files_manifest_sha256"),
        "candidate_source_path": str(CANDIDATE_AUX),
        "candidate_source_sha256": sha_bytes(candidate_raw),
        "candidate_diff_path": str(PATCH),
        "candidate_diff_sha256": PATCH_SHA256,
        "source_review_path": str(SOURCE_REVIEW.relative_to(CAPTURE)),
        "source_review_sha256": SOURCE_REVIEW_SHA256,
        "runtime_identities_sha256": sha_bytes(identity_raw),
        "only_source_change": REL,
        "new_source_row_count": len(new_rows),
        "new_source_rows_sha256": sha_bytes(canonical(new_rows)),
        "destination": str(destination),
        "minimum_free_bytes": MIN_FREE_BYTES,
        "free_bytes_at_preflight": free,
        "source_manifest_bytes_change": "regenerated from verified archived-r3 rows; file list differs only for src/auxiliary.rs",
        "build": "NOT_RUN",
        "tests": "NOT_RUN",
        "package": "NOT_CREATED",
        "aws_calls": 0,
        "main_tree_mutation": False,
    }


def prepare(destination: Path) -> dict:
    plan = preflight(destination)
    preparer_sha = sha_file(Path(__file__))
    base_manifest, base_rows = verified_manifest()
    if sha_file(SOURCE / "SOURCE-CANDIDATE-MANIFEST.json") != BASE_MANIFEST_SHA256:
        raise Refusal("ARCHIVED_R3_MANIFEST_CHANGED_AFTER_PREFLIGHT")
    if len(base_rows) != plan["source_file_count"]:
        raise Refusal("ARCHIVED_R3_FILESET_CHANGED_AFTER_PREFLIGHT")
    for rel, row in base_rows.items():
        path = safe_file(SOURCE / rel)
        if path.stat().st_size != row["bytes"] or sha_file(path) != row["sha256"]:
            raise Refusal("ARCHIVED_R3_SOURCE_CHANGED_AFTER_PREFLIGHT:" + rel)
    destination = Path(plan["destination"])
    proc = subprocess.run(["/bin/cp", "-cR", str(SOURCE), str(destination)],
                          check=False, capture_output=True, text=True)
    if proc.returncode != 0:
        raise Refusal("APFS_COW_COPY_FAILED:" + proc.stderr[-1000:])
    # Refuse an unexpected cp layout; never guess whether to descend one level.
    if not (destination / "SOURCE-CANDIDATE-MANIFEST.json").is_file():
        raise Refusal("APFS_COW_COPY_LAYOUT_UNEXPECTED")
    candidate_raw = check_candidate()
    aux_target = destination / REL
    temp = aux_target.with_name(aux_target.name + ".window-candidate.tmp")
    if temp.exists():
        raise Refusal("TEMPORARY_REPLACEMENT_ALREADY_EXISTS")
    with temp.open("xb") as stream:
        stream.write(candidate_raw)
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(temp, aux_target)
    dirfd = os.open(aux_target.parent, os.O_RDONLY)
    try:
        os.fsync(dirfd)
    finally:
        os.close(dirfd)
    cloned_manifest_path = destination / "SOURCE-CANDIDATE-MANIFEST.json"
    if sha_file(cloned_manifest_path) != BASE_MANIFEST_SHA256:
        raise Refusal("CLONED_BASE_MANIFEST_MISMATCH")
    old_manifest = json.loads(cloned_manifest_path.read_bytes())
    rows = [dict(row) for row in base_manifest["files"]]
    changed = next(row for row in rows if row["path"] == REL)
    changed.update({"bytes": len(candidate_raw), "sha256": sha_bytes(candidate_raw)})
    identity_raw = runtime_identity_bytes()
    identity_target = destination / RUNTIME_IDENTITIES_REL
    identity_tmp = identity_target.with_name(identity_target.name + ".window-candidate.tmp")
    if identity_tmp.exists():
        raise Refusal("RUNTIME_IDENTITY_TEMPORARY_ALREADY_EXISTS")
    with identity_tmp.open("xb") as stream:
        stream.write(identity_raw)
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(identity_tmp, identity_target)
    changed_identity = next(row for row in rows if row["path"] == RUNTIME_IDENTITIES_REL)
    changed_identity.update({"bytes": len(identity_raw), "sha256": sha_bytes(identity_raw)})
    rows = sorted(rows, key=lambda row: row["path"])
    if sha_bytes(canonical(rows)) != plan["new_source_rows_sha256"]:
        raise Refusal("PREPARED_ROWS_DIFFER_FROM_READONLY_PREFLIGHT")
    old_manifest.update({
        "source_root": str(destination),
        "status": "OUTPUT_ROLE_SOURCE_CANDIDATE_ONLY_NOT_BUILD_OR_ADMISSION",
        "files": rows,
        "files_manifest_sha256": sha_bytes(canonical(rows)),
        "combined_source_review_path": str(SOURCE_REVIEW.relative_to(CAPTURE)),
        "combined_source_review_sha256": SOURCE_REVIEW_SHA256,
        "runtime_source_identities_path": RUNTIME_IDENTITIES_REL,
        "runtime_source_identities_sha256": sha_bytes(identity_raw),
        "source_derivation": {
            "base_source_manifest_sha256": BASE_MANIFEST_SHA256,
            "base_auxiliary_sha256": BASE_AUX_SHA256,
            "candidate_auxiliary_sha256": CANDIDATE_AUX_SHA256,
            "candidate_diff_sha256": PATCH_SHA256,
            "changed_paths": [REL],
            "independent_source_review_status": "SOURCE_TEST_DESIGN_GO_NOT_COMPILED_OR_QUALIFIED",
            "build_status": "NOT_BUILT",
            "linux_qualification_status": "NOT_QUALIFIED",
            "deployment_status": "NOT_DEPLOYED",
        },
    })
    manifest_raw = canonical(old_manifest)
    manifest_path = destination / "SOURCE-CANDIDATE-MANIFEST.json"
    manifest_tmp = manifest_path.with_name(manifest_path.name + ".window-candidate.tmp")
    with manifest_tmp.open("xb") as stream:
        stream.write(manifest_raw)
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(manifest_tmp, manifest_path)
    fd = os.open(destination, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)
    # Full file-set/SHA proof. The manifest itself is intentionally the only
    # non-source member and binds the newly captured rows.
    expected = {row["path"]: row for row in rows}
    actual = set()
    for path in destination.rglob("*"):
        if path.is_symlink():
            raise Refusal("CANDIDATE_SYMLINK_PRESENT")
        if path.is_file() and path.name != "SOURCE-CANDIDATE-MANIFEST.json":
            rel = path.relative_to(destination).as_posix()
            actual.add(rel)
            row = expected.get(rel)
            if (row is None or path.stat().st_size != row["bytes"]
                    or sha_file(path) != row["sha256"]):
                raise Refusal("CANDIDATE_FILE_IDENTITY_MISMATCH:" + rel)
    if actual != set(expected):
        raise Refusal("CANDIDATE_FILESET_MISMATCH")
    base_paths = {row["path"] for row in json.loads((SOURCE / "SOURCE-CANDIDATE-MANIFEST.json").read_bytes())["files"]}
    if base_paths != actual:
        raise Refusal("CANDIDATE_PATH_SET_DIFFERS_FROM_ARCHIVED_R3")
    verify_unchanged_source_files(SOURCE, destination, base_rows,
                                  {REL, RUNTIME_IDENTITIES_REL})
    if sha_file(SOURCE / "SOURCE-CANDIDATE-MANIFEST.json") != BASE_MANIFEST_SHA256:
        raise Refusal("ARCHIVED_R3_MANIFEST_CHANGED_DURING_COPY")
    if sha_file(SOURCE_REVIEW) != SOURCE_REVIEW_SHA256:
        raise Refusal("SOURCE_REVIEW_CHANGED_DURING_COPY")
    if sha_file(destination / REL) != CANDIDATE_AUX_SHA256:
        raise Refusal("CANDIDATE_AUXILIARY_SHA_MISMATCH")
    if (sha_file(destination / RUNTIME_IDENTITIES_REL) != sha_bytes(identity_raw)
            or sha_bytes(identity_raw) != plan["runtime_identities_sha256"]):
        raise Refusal("CANDIDATE_RUNTIME_IDENTITIES_SHA_MISMATCH")
    if sha_file(Path(__file__)) != preparer_sha:
        raise Refusal("PREPARER_CHANGED_DURING_COPY")
    return {
        "status": "OUTPUT_ROLE_SOURCE_CANDIDATE_PREPARED_ONLY",
        "candidate_source_root": str(destination),
        "source_candidate_manifest_sha256": sha_file(manifest_path),
        "files_manifest_sha256": old_manifest["files_manifest_sha256"],
        "file_count": len(actual),
        "changed_paths": [REL],
        "candidate_auxiliary_sha256": CANDIDATE_AUX_SHA256,
        "runtime_source_identities_sha256": sha_bytes(identity_raw),
        "source_review_sha256": SOURCE_REVIEW_SHA256,
        "base_source_manifest_sha256": BASE_MANIFEST_SHA256,
        "preparer_sha256": preparer_sha,
        "build_status": "NOT_BUILT",
        "linux_qualification_status": "NOT_QUALIFIED",
        "deployment_status": "NOT_DEPLOYED",
        "aws_calls": 0,
        "main_tree_mutation": False,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--destination", type=Path, default=DEFAULT_DESTINATION)
    parser.add_argument("--prepare", action="store_true", help="root-executed APFS COW clone and patch")
    args = parser.parse_args()
    result = prepare(args.destination) if args.prepare else preflight(args.destination)
    print(json.dumps(result, sort_keys=True, indent=2))
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Refusal as exc:
        print(json.dumps({"status": "REFUSED", "reason": str(exc), "aws_calls": 0,
                          "main_tree_mutation": False}, sort_keys=True), file=sys.stderr)
        raise SystemExit(2)
