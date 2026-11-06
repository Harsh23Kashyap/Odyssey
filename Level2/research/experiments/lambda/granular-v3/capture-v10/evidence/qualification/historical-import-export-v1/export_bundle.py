#!/usr/bin/env python3
"""Prepare an exact, provenance-linked export of the existing historical v2 bundle.

This is an excluded qualification helper. It does not edit ``python/historical.py``
or regenerate normalized rows. The large metrics table is represented by its
already full-decode-verified gzip sidecar because the original JSONL is currently
absent and restoring 765 MB would violate the active disk floor.
"""
from __future__ import annotations

import argparse
import datetime as _datetime
import gzip
import hashlib
import json
import os
from pathlib import Path
import shutil
import stat
import tempfile
from typing import Any


INDEX_PATH = "evidence/historical/v2/index.json"
AUDIT_PATH = "evidence/historical-import/phase3-2-operator-audit-v4/audit.json"
SIDECAR_PATH = "evidence/qualification/historical-operator-metrics-compression-v1/operator-metrics.jsonl.gz"
SIDECAR_PROOF_PATH = "evidence/qualification/historical-operator-metrics-compression-v1/transactions/metrics-1793670835164284000/PROOF.json"
RESTORE_MAP_PATH = "evidence/qualification/historical-operator-metrics-compression-v1/transactions/metrics-1793670835164284000/RESTORE-MAP.json"
ROOT_REVIEW_PATH = "evidence/qualification/historical-import-export-v1/root-review-v1.json"
HELPER_PATH = "evidence/qualification/historical-import-export-v1/export_bundle.py"

EXPECTED = {
    "index_sha256": "6ff5624a8685682c62fc6e3bd95fdd6b7ff143eb1dab168c921c565f50279344",
    "audit_sha256": "be76a6359fe9fd4144be52a2a66e6cca068e8bd6f4f60c7702c36ce80ed852b7",
    "plain_metrics_sha256": "2f8c8f6acac027dc644d8426fd84fdd5d0e9f7623d0e5baacf9a7f33cc5f7965",
    "plain_metrics_bytes": 764802755,
    "plain_metrics_rows": 1251536,
    "sidecar_sha256": "c6135c1096dfa598734dacf27e604b24b46da0511bb65542d3ab8239fd4678db",
    "sidecar_bytes": 18550479,
    "sidecar_proof_sha256": "ed1623203d80fa7345377a20ff9cf6638792a6dc278b67f6c316e2d026b29a3a",
    "restore_map_sha256": "4b71dedf50a290e2adbefabfdc4ddaa7763d1a42615b235d42c9e441634e2204",
    "source_freeze_copy_sha256": "233002e08a35e6a877c11ca1f38ac70e7515021b6195e626da47d4505c682ade",
}

EXPECTED_METADATA = {
    "FINAL-ARCHIVE-MANIFEST.json": (71322, "fd542dec4d8580519c859be8220d0cc8ea2dbcbd7ca080c3a3d046636591abae"),
    "confirmation-report.json": (114684, "5b0734228f4f618e63514ae42474a3cfbdd9e29a30e81a39ca135242e86c33d9"),
    "deployment.json": (18555, "bdbae1731db1dcebe5dc621c36c4d8099ea2d090c29968619af6065398c14bd3"),
    "frozen.json": (288714, "626311e4ebee4bb9b148470b50427457a70e6eba75dfde7459eec0b56b308c73"),
}

OUTPUT_DIR = "evidence/historical-import/v2"
STARTED_PATH = "evidence/historical-import/EXPORT-STARTED.json"
MANIFEST_PATH = "evidence/historical-import/EXPORT-MANIFEST.json"
EXPORT_INDEX_PATH = "evidence/historical-import/v2/export-index.json"
COPIED_SOURCE_INDEX_PATH = "evidence/historical-import/v2/source-index.json"
METRICS_GZIP_EXPORT_PATH = "evidence/historical-import/v2/operator-metrics.jsonl.gz"
MAX_SMALL_COPY = 2 * 1024 * 1024
HASH_CHUNK = 1024 * 1024


class ExportError(ValueError):
    pass


def _sha256(path: Path) -> tuple[int, str]:
    digest = hashlib.sha256()
    size = 0
    with path.open("rb") as stream:
        while True:
            chunk = stream.read(HASH_CHUNK)
            if not chunk:
                break
            size += len(chunk)
            digest.update(chunk)
    return size, digest.hexdigest()


def _canonical_json(value: Any) -> bytes:
    return (json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False) + "\n").encode()


def _read_pinned_json(root: Path, relative: str, expected_sha: str, cap: int = MAX_SMALL_COPY) -> tuple[dict[str, Any], bytes]:
    path = _safe_path(root, relative)
    st = path.stat()
    if not stat.S_ISREG(st.st_mode) or st.st_size > cap:
        raise ExportError(f"JSON_SIZE_OR_TYPE:{relative}")
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != expected_sha:
        raise ExportError(f"JSON_SHA_MISMATCH:{relative}")
    try:
        value = json.loads(raw)
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ExportError(f"JSON_INVALID:{relative}") from exc
    if not isinstance(value, dict):
        raise ExportError(f"JSON_NOT_OBJECT:{relative}")
    return value, raw


def _safe_path(root: Path, relative: str) -> Path:
    rel = Path(relative)
    if rel.is_absolute() or ".." in rel.parts:
        raise ExportError(f"UNSAFE_RELATIVE_PATH:{relative}")
    cursor = root
    for part in rel.parts:
        cursor = cursor / part
        try:
            st = cursor.lstat()
        except FileNotFoundError as exc:
            raise ExportError(f"MISSING_PATH:{relative}") from exc
        if stat.S_ISLNK(st.st_mode):
            raise ExportError(f"SYMLINK_PATH:{relative}")
    try:
        cursor.resolve(strict=True).relative_to(root.resolve(strict=True))
    except (OSError, ValueError) as exc:
        raise ExportError(f"PATH_ESCAPE:{relative}") from exc
    return cursor


def payload_definitions(index: dict[str, Any], audit: dict[str, Any]) -> dict[str, Any]:
    """Validate and expose counts without collapsing observations into payloads."""
    counts = index.get("record_counts")
    source = audit.get("raw_source", {})
    payloads = audit.get("successful_operator_payloads", {})
    if not isinstance(counts, dict) or not isinstance(source, dict) or not isinstance(payloads, dict):
        raise ExportError("COUNT_SCHEMA_INVALID")
    expected_record_counts = {
        "DISPATCH": 4222, "OBSERVATION": 4222, "CONTROLLER_FAILURE": 11,
        "UNKNOWN": 1527, "METRICS": 1251536,
    }
    if counts != expected_record_counts:
        raise ExportError("INDEX_RAW_COUNT_MISMATCH")
    ledgers = source.get("record_type_counts")
    if not isinstance(ledgers, dict):
        raise ExportError("AUDIT_LEDGER_COUNTS_MISSING")
    summed: dict[str, int] = {}
    for ledger_counts in ledgers.values():
        if not isinstance(ledger_counts, dict):
            raise ExportError("AUDIT_LEDGER_COUNT_SHAPE")
        for kind, count in ledger_counts.items():
            if type(count) is not int or count < 0:
                raise ExportError("AUDIT_LEDGER_COUNT_TYPE")
            summed[kind] = summed.get(kind, 0) + count
    if {key: summed.get(key, 0) for key in ("DISPATCH", "OBSERVATION", "CONTROLLER_FAILURE", "UNKNOWN")} != {
        "DISPATCH": 4222, "OBSERVATION": 4222, "CONTROLLER_FAILURE": 11, "UNKNOWN": 1527
    }:
        raise ExportError("AUDIT_RAW_COUNT_MISMATCH")
    successful = payloads.get("successful_observations_by_ledger")
    nonempty = payloads.get("with_nonempty_operator_metrics_by_ledger")
    missing = payloads.get("successful_observations_without_operator_metrics_by_ledger")
    if successful != {"calibration": 240, "confirmation": 1915, "discovery": 1919, "readiness": 40}:
        raise ExportError("AUDIT_SUCCESS_COUNT_MISMATCH")
    if nonempty != {"confirmation": 1915, "discovery": 1919} or missing != {"calibration": 240, "readiness": 40}:
        raise ExportError("AUDIT_PAYLOAD_COUNT_MISMATCH")
    if payloads.get("successful_observations_in_discovery_confirmation_readiness") != 3874:
        raise ExportError("AUDIT_PLAN_COUNT_MISMATCH")
    if payloads.get("full_detail_payloads_in_discovery_confirmation") != 3834:
        raise ExportError("AUDIT_FULL_DETAIL_COUNT_MISMATCH")
    return {
        "raw_records": {"dispatch": 4222, "observation": 4222, "controller_failure": 11, "unknown": 1527},
        "successful_observations": {"all_ledgers": 4114, "discovery_confirmation_readiness": 3874,
                                    "calibration": 240},
        "nonempty_operator_metric_payloads": {"discovery": 1919, "confirmation": 1915, "total": 3834},
        "successful_observations_without_operator_metrics": {"readiness": 40, "calibration": 240},
        "normalized_metric_rows": 1251536,
        "plan_wording_discrepancy": "3874 is successful observations in discovery+confirmation+readiness, not full operator-metric payloads; 3834 nonempty payloads are evidenced.",
    }


def verify_gzip_payload(path: Path, expected_bytes: int, expected_sha: str) -> dict[str, Any]:
    digest = hashlib.sha256()
    size = 0
    rows = 0
    last_byte = None
    try:
        with gzip.open(path, "rb") as stream:
            while True:
                chunk = stream.read(HASH_CHUNK)
                if not chunk:
                    break
                size += len(chunk)
                digest.update(chunk)
                rows += chunk.count(b"\n")
                last_byte = chunk[-1]
    except (OSError, EOFError) as exc:
        raise ExportError("METRICS_GZIP_INVALID") from exc
    actual_sha = digest.hexdigest()
    if size != expected_bytes or actual_sha != expected_sha or (size and last_byte != 10):
        raise ExportError("METRICS_DECODED_IDENTITY_MISMATCH")
    if rows != EXPECTED["plain_metrics_rows"]:
        raise ExportError("METRICS_DECODED_ROW_COUNT_MISMATCH")
    return {"decoded_bytes": size, "decoded_sha256": actual_sha, "decoded_rows": rows,
            "full_stream_verified": True}


def _indexed_file_rows(root: Path, index: dict[str, Any]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    seen: set[str] = set()
    for ledger in index.get("ledgers", []):
        if not isinstance(ledger, dict):
            raise ExportError("INDEX_LEDGER_ROW_INVALID")
        rel = ledger.get("path")
        if not isinstance(rel, str) or rel in seen:
            raise ExportError("INDEX_LEDGER_PATH_INVALID")
        seen.add(rel)
        path = _safe_path(root, rel)
        size, digest = _sha256(path)
        if size != ledger.get("bytes") or digest != ledger.get("sha256"):
            raise ExportError(f"LEDGER_IDENTITY_MISMATCH:{rel}")
        rows.append({"source_path": rel, "export_path": OUTPUT_DIR + "/raw/" + Path(rel).name,
                     "bytes": size, "sha256": digest, "method": "HARDLINK"})
    for row in index.get("source_recovery", []):
        rel = row.get("current_preserved_path") if isinstance(row, dict) else None
        if not rel:
            continue
        if rel in seen:
            continue
        seen.add(rel)
        path = _safe_path(root, rel)
        size, digest = _sha256(path)
        if digest != row.get("current_sha256"):
            raise ExportError(f"SOURCE_OBJECT_IDENTITY_MISMATCH:{rel}")
        rows.append({"source_path": rel, "export_path": OUTPUT_DIR + "/source-objects/" + Path(rel).name,
                     "bytes": size, "sha256": digest, "method": "HARDLINK"})
    freeze = "evidence/historical/v2/source-freeze-original.json"
    freeze_path = _safe_path(root, freeze)
    size, digest = _sha256(freeze_path)
    if size != 16863 or digest != EXPECTED["source_freeze_copy_sha256"]:
        raise ExportError("SOURCE_FREEZE_COPY_IDENTITY_MISMATCH")
    rows.append({"source_path": freeze, "export_path": OUTPUT_DIR + "/source-freeze-original.json",
                 "bytes": size, "sha256": digest, "method": "HARDLINK"})
    metadata_dir = _safe_path(root, "evidence/historical/v2/metadata")
    metadata_names = {path.name for path in metadata_dir.iterdir()}
    if metadata_names != set(EXPECTED_METADATA):
        raise ExportError("METADATA_MEMBER_SET_MISMATCH")
    for name in sorted(EXPECTED_METADATA):
        path = metadata_dir / name
        rel = path.relative_to(root).as_posix()
        if path.is_symlink() or not path.is_file():
            raise ExportError(f"METADATA_TYPE_INVALID:{rel}")
        size, digest = _sha256(path)
        if (size, digest) != EXPECTED_METADATA[name]:
            raise ExportError(f"METADATA_IDENTITY_MISMATCH:{rel}")
        rows.append({"source_path": rel, "export_path": OUTPUT_DIR + "/metadata/" + path.name,
                     "bytes": size, "sha256": digest, "method": "HARDLINK"})
    if len(seen) != 40:  # six raw ledgers plus 34 source-recovery rows
        raise ExportError("INDEX_MEMBER_COVERAGE_MISMATCH")
    return rows


def verify_root_review(root: Path) -> dict[str, Any]:
    review_path = root / ROOT_REVIEW_PATH
    if not review_path.exists() or review_path.is_symlink():
        raise ExportError("ROOT_REVIEW_REQUIRED")
    helper = _safe_path(root, HELPER_PATH)
    helper_size, helper_sha = _sha256(helper)
    before = review_path.stat()
    if not stat.S_ISREG(before.st_mode) or before.st_size > 64 * 1024:
        raise ExportError("ROOT_REVIEW_SIZE_OR_TYPE")
    raw = review_path.read_bytes()
    after = review_path.stat()
    if (before.st_ino, before.st_size, before.st_mtime_ns) != (after.st_ino, after.st_size, after.st_mtime_ns):
        raise ExportError("ROOT_REVIEW_CHANGED_DURING_READ")
    try:
        review = json.loads(raw)
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ExportError("ROOT_REVIEW_INVALID_JSON") from exc
    if not isinstance(review, dict):
        raise ExportError("ROOT_REVIEW_NOT_OBJECT")
    helper_ref = {"path": HELPER_PATH, "bytes": helper_size, "sha256": helper_sha}
    if (review.get("schema") != "historical-v2-export-root-review-v1"
            or review.get("status") != "ROOT_REVIEWED_HISTORICAL_V2_EXACT_CONTENT_EXPORT"
            or review.get("helper_ref") != helper_ref
            or review.get("source_index_ref") != {"path": INDEX_PATH, "bytes": 23215, "sha256": EXPECTED["index_sha256"]}
            or review.get("sidecar_ref") != {"path": SIDECAR_PATH, "bytes": EXPECTED["sidecar_bytes"], "sha256": EXPECTED["sidecar_sha256"]}
            or review.get("output_manifest_path") != MANIFEST_PATH
            or review.get("output_root") != OUTPUT_DIR
            or review.get("no_plaintext_restore") is not True
            or review.get("no_s3_calls") is not True
            or review.get("materialize_authorized") is not True):
        raise ExportError("ROOT_REVIEW_BINDING_MISMATCH")
    return {"path": ROOT_REVIEW_PATH, "bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest()}


def create_plan(root: Path) -> dict[str, Any]:
    root = root.resolve(strict=True)
    index, index_raw = _read_pinned_json(root, INDEX_PATH, EXPECTED["index_sha256"])
    audit, audit_raw = _read_pinned_json(root, AUDIT_PATH, EXPECTED["audit_sha256"], cap=4 * 1024 * 1024)
    proof, proof_raw = _read_pinned_json(root, SIDECAR_PROOF_PATH, EXPECTED["sidecar_proof_sha256"])
    restore, restore_raw = _read_pinned_json(root, RESTORE_MAP_PATH, EXPECTED["restore_map_sha256"])
    if index.get("operator_metrics") != {"path": "evidence/historical/v2/operator-metrics.jsonl", "sha256": EXPECTED["plain_metrics_sha256"]}:
        raise ExportError("INDEX_METRICS_LOCATOR_CHANGED")
    imported = audit.get("historical_import", {})
    if (imported.get("index_path") != INDEX_PATH or imported.get("index_sha256") != EXPECTED["index_sha256"]
            or imported.get("normalized_path") != index["operator_metrics"]["path"]
            or imported.get("normalized_sha256") != EXPECTED["plain_metrics_sha256"]
            or imported.get("normalized_metric_rows") != EXPECTED["plain_metrics_rows"]
            or imported.get("raw_operator_metrics_conserved_exactly") is not True
            or imported.get("unknown_metrics_retained") is not True):
        raise ExportError("AUDIT_NORMALIZATION_BINDING_MISMATCH")
    plain_path = root / index["operator_metrics"]["path"]
    if plain_path.exists() or plain_path.is_symlink():
        raise ExportError("PLAIN_METRICS_PATH_REAPPEARED_REVIEW_REQUIRED")
    sidecar = _safe_path(root, SIDECAR_PATH)
    size, digest = _sha256(sidecar)
    if size != EXPECTED["sidecar_bytes"] or digest != EXPECTED["sidecar_sha256"]:
        raise ExportError("SIDECAR_IDENTITY_MISMATCH")
    if (proof.get("status") != "SIDECAR_FULL_DECODE_SHA_VERIFIED_SOURCE_RETAINED"
            or proof.get("decoded_bytes") != EXPECTED["plain_metrics_bytes"]
            or proof.get("decoded_sha256") != EXPECTED["plain_metrics_sha256"]
            or proof.get("sidecar_bytes") != size or proof.get("sidecar_sha256") != digest):
        raise ExportError("SIDECAR_PROOF_BINDING_MISMATCH")
    if (restore.get("status") != "RESTORE_MAP_READY_SOURCE_STILL_PRESENT"
            or restore.get("restore_sha256") != EXPECTED["plain_metrics_sha256"]
            or restore.get("restore_bytes") != EXPECTED["plain_metrics_bytes"]
            or restore.get("archive_sha256") != digest):
        raise ExportError("RESTORE_MAP_BINDING_MISMATCH")
    decoded = verify_gzip_payload(sidecar, EXPECTED["plain_metrics_bytes"], EXPECTED["plain_metrics_sha256"])
    counts = payload_definitions(index, audit)
    source_rows = _indexed_file_rows(root, index)
    # The original JSONL is missing; the gzip sidecar is an exact, verified encoding of it.
    rows = source_rows + [{
        "source_path": INDEX_PATH, "export_path": COPIED_SOURCE_INDEX_PATH,
        "bytes": len(index_raw), "sha256": EXPECTED["index_sha256"], "method": "COPY_EXACT",
    }, {
        "source_path": SIDECAR_PATH, "export_path": METRICS_GZIP_EXPORT_PATH,
        "bytes": size, "sha256": digest, "method": "HARDLINK_GZIP_EXACT_CONTENT",
        "stored_encoding": "gzip", "decoded_source_path": "evidence/historical/v2/operator-metrics.jsonl",
        "decoded_bytes": decoded["decoded_bytes"], "decoded_sha256": decoded["decoded_sha256"],
        "decoded_rows": decoded["decoded_rows"],
        "decode_proof_ref": {"path": SIDECAR_PROOF_PATH, "bytes": len(proof_raw),
                              "sha256": EXPECTED["sidecar_proof_sha256"]},
        "restore_map_ref": {"path": RESTORE_MAP_PATH, "bytes": len(restore_raw),
                            "sha256": EXPECTED["restore_map_sha256"]},
    }]
    export_index = {
        "schema": "historical-v2-export-index-v1",
        "status": "EXACT_CONTENTS_AVAILABLE_WITH_GZIP_ENCODED_OPERATOR_TABLE",
        "source_index_ref": {"path": INDEX_PATH, "bytes": len(index_raw), "sha256": EXPECTED["index_sha256"]},
        "source_audit_ref": {"path": AUDIT_PATH, "bytes": len(audit_raw), "sha256": EXPECTED["audit_sha256"]},
        "files": rows,
        "operator_metrics": {
            "original_locator": "evidence/historical/v2/operator-metrics.jsonl",
            "original_plaintext_present": False,
            "export_locator": METRICS_GZIP_EXPORT_PATH,
            "stored_encoding": "gzip",
            "stored_bytes": size, "stored_sha256": digest,
            "decoded_bytes": decoded["decoded_bytes"], "decoded_sha256": decoded["decoded_sha256"],
            "decoded_rows": decoded["decoded_rows"],
            "historical_restore_map_original_status": restore.get("status"),
            "current_plaintext_path_present": False,
            "interpretation": "Byte-exact decompression of the previously normalized JSONL; no rows were regenerated.",
        },
        "count_definitions": counts,
    }
    manifest = {
        "schema": "historical-v2-export-manifest-v1",
        "status": "EXACT_CONTENTS_AVAILABLE_WITH_GZIP_ENCODED_OPERATOR_TABLE",
        "source_index_ref": export_index["source_index_ref"],
        "export_index_ref": {"path": EXPORT_INDEX_PATH, "bytes": len(_canonical_json(export_index)),
                             "sha256": hashlib.sha256(_canonical_json(export_index)).hexdigest()},
        "operator_plaintext_locator_status": "MISSING_LOCAL",
        "payload_definitions": counts,
        "member_count": len(rows) + 1,  # export-index itself
        "members": rows + [{"source_path": None, "export_path": EXPORT_INDEX_PATH,
                             "bytes": len(_canonical_json(export_index)),
                             "sha256": hashlib.sha256(_canonical_json(export_index)).hexdigest(),
                             "method": "GENERATED_SMALL_INDEX"}],
        "source_audit_ref": export_index["source_audit_ref"],
        "importer_ref": {"path": "python/historical.py", "bytes": 8355,
                         "sha256": "2469c3b0f16c0702c677a522e09c3e983cb156578fc50ee233a6e7a3d3fc00fa"},
        "raw_tables_rewritten": False,
    }
    return {"source_index_raw": index_raw, "export_index": export_index, "manifest": manifest,
            "members": rows, "sidecar_path": sidecar, "sidecar_sha256": digest,
            "source_root": root}


def _atomic_create(path: Path, data: bytes) -> None:
    if path.exists() or path.is_symlink():
        raise ExportError(f"OUTPUT_EXISTS:{path}")
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(prefix="." + path.name + ".", dir=path.parent)
    temp = Path(name)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        os.link(temp, path)
        dirfd = os.open(path.parent, os.O_RDONLY)
        try:
            os.fsync(dirfd)
        finally:
            os.close(dirfd)
    finally:
        temp.unlink(missing_ok=True)


def _materialize_member(root: Path, row: dict[str, Any]) -> None:
    source = _safe_path(root, row["source_path"])
    target_rel = row["export_path"]
    target = root / target_rel
    try:
        target.relative_to(root)
    except ValueError as exc:
        raise ExportError("OUTPUT_ESCAPE") from exc
    if target.exists() or target.is_symlink():
        raise ExportError(f"OUTPUT_EXISTS:{target_rel}")
    target.parent.mkdir(parents=True, exist_ok=True)
    if row["method"] in ("HARDLINK", "HARDLINK_GZIP_EXACT_CONTENT"):
        if source.stat().st_dev != target.parent.stat().st_dev:
            raise ExportError("HARDLINK_CROSS_DEVICE")
        os.link(source, target)
        if source.stat().st_ino != target.stat().st_ino:
            raise ExportError("HARDLINK_IDENTITY_MISMATCH")
    elif row["method"] == "COPY_EXACT":
        size, digest = _sha256(source)
        if size != row["bytes"] or digest != row["sha256"] or size > MAX_SMALL_COPY:
            raise ExportError("SMALL_COPY_IDENTITY_OR_BOUND")
        _atomic_create(target, source.read_bytes())
    else:
        raise ExportError("UNKNOWN_MATERIALIZATION_METHOD")
    size, digest = _sha256(target)
    if size != row["bytes"] or digest != row["sha256"]:
        raise ExportError("EXPORTED_MEMBER_IDENTITY_MISMATCH")


def materialize(root: Path) -> dict[str, Any]:
    plan = create_plan(root)
    root = plan["source_root"]
    review_ref = verify_root_review(root)
    output = root / OUTPUT_DIR
    if output.exists() or output.is_symlink():
        raise ExportError("EXPORT_OUTPUT_ALREADY_EXISTS")
    if (root / MANIFEST_PATH).exists() or (root / MANIFEST_PATH).is_symlink():
        raise ExportError("EXPORT_MANIFEST_ALREADY_EXISTS")
    # This durable receipt must predate every bundle member.
    started = {"schema": "historical-v2-export-started-v1", "status": "STARTED_NOT_COMPLETE",
               "started_utc": _datetime.datetime.now(_datetime.timezone.utc).isoformat(),
               "source_index_ref": plan["manifest"]["source_index_ref"],
               "root_review_ref": review_ref,
               "planned_manifest_sha256": hashlib.sha256(_canonical_json(plan["manifest"])).hexdigest(),
               "no_s3_calls": True, "no_plaintext_restore": True}
    _atomic_create(root / STARTED_PATH, _canonical_json(started))
    output.mkdir(parents=True, exist_ok=False)
    try:
        for row in plan["members"]:
            _materialize_member(root, row)
        _atomic_create(root / EXPORT_INDEX_PATH, _canonical_json(plan["export_index"]))
        manifest_bytes = _canonical_json(plan["manifest"])
        _atomic_create(root / MANIFEST_PATH, manifest_bytes)
        return {"status": "EXPORTED_EXACT_CONTENTS_GZIP_ENCODED", "manifest_sha256": hashlib.sha256(manifest_bytes).hexdigest(),
                "manifest_path": MANIFEST_PATH, "started_path": STARTED_PATH}
    except Exception:
        # Keep STARTED and partial links visible; never claim completion on error.
        raise


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[3])
    parser.add_argument("--preflight", action="store_true", help="verify inputs and print a plan without writing output")
    parser.add_argument("--materialize", action="store_true", help="write the reviewed historical-import export")
    args = parser.parse_args()
    if args.preflight == args.materialize:
        parser.error("select exactly one of --preflight or --materialize")
    result = create_plan(args.root) if args.preflight else materialize(args.root)
    if args.preflight:
        printable = {k: v for k, v in result.items() if k not in ("source_index_raw", "source_root", "sidecar_path")}
        print(json.dumps(printable, sort_keys=True, indent=2))
    else:
        print(json.dumps(result, sort_keys=True, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
