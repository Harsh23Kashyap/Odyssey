#!/usr/bin/env python3
"""Verify the existing historical v2 export and its exact-conservation audit.

This is a read-only verification of already-exported files. It does not rerun
normalization or recreate the missing plaintext metrics table.
"""
from __future__ import annotations

import hashlib
import json
import re
import sys
from pathlib import Path, PurePosixPath

CAP = Path(__file__).resolve().parents[2]
OUT = Path("Q/historical-v2-import-verification-v1/verification-v1.json")
EXPORT_MANIFEST = Path("evidence/historical-import/EXPORT-MANIFEST.json")
EXPORT_INDEX = Path("evidence/historical-import/v2/export-index.json")
SOURCE_INDEX = Path("evidence/historical-import/v2/source-index.json")
ORIGINAL_INDEX = Path("evidence/historical/v2/index.json")
AUDIT = Path("evidence/historical-import/phase3-2-operator-audit-v4/audit.json")
AUDIT_TOOL = Path("evidence/historical-import/phase3-2-operator-audit-v4/audit_historical_operator_import_v4.py")
README = Path("evidence/historical-import/README.md")
GZIP_PROOF = Path("evidence/qualification/historical-operator-metrics-compression-v1/transactions/metrics-1793670835164284000/PROOF.json")
RESTORE_MAP = Path("evidence/qualification/historical-operator-metrics-compression-v1/transactions/metrics-1793670835164284000/RESTORE-MAP.json")
METRIC_GZIP = Path("evidence/historical-import/v2/operator-metrics.jsonl.gz")
EXPECTED_COUNTS = {
    "calibration.jsonl": {"DISPATCH": 240, "OBSERVATION": 240},
    "confirmation.jsonl": {"CONTROLLER_FAILURE": 7, "DISPATCH": 1968, "OBSERVATION": 1968},
    "coverage.jsonl": {"UNKNOWN": 1447},
    "discovery.jsonl": {"CONTROLLER_FAILURE": 4, "DISPATCH": 1974, "OBSERVATION": 1974},
    "readiness-coverage.jsonl": {"UNKNOWN": 80},
    "readiness.jsonl": {"DISPATCH": 40, "OBSERVATION": 40},
}


def sha_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def read_json(path: Path) -> dict:
    return json.loads((CAP / path).read_text())


def file_ref(path: Path) -> dict:
    full = CAP / path
    if full.is_symlink() or not full.is_file():
        raise ValueError("EXPECTED_REGULAR_FILE:" + path.as_posix())
    return {"path": path.as_posix(), "bytes": full.stat().st_size, "sha256": sha_file(full)}


def verify_export_members(manifest: dict) -> list[dict]:
    members = manifest.get("members")
    if not isinstance(members, list) or len(members) != manifest.get("member_count"):
        raise ValueError("EXPORT_MEMBER_COUNT")
    checked = []
    seen = set()
    for row in members:
        rel = row.get("export_path")
        if not isinstance(rel, str) or rel in seen:
            raise ValueError("EXPORT_PATH_DUPLICATE_OR_TYPE")
        pure = PurePosixPath(rel)
        if pure.is_absolute() or pure.as_posix() != rel or any(p in ("", ".", "..") for p in pure.parts):
            raise ValueError("EXPORT_PATH_UNSAFE")
        seen.add(rel)
        actual = file_ref(Path(rel))
        if actual["bytes"] != row.get("bytes") or actual["sha256"] != row.get("sha256"):
            raise ValueError("EXPORT_MEMBER_IDENTITY_MISMATCH:" + rel)
        source_rel = row.get("source_path")
        if row.get("method") == "HARDLINK":
            source = CAP / source_rel
            exported = CAP / rel
            if source.is_symlink() or not source.is_file():
                raise ValueError("HARDLINK_SOURCE_UNAVAILABLE:" + str(source_rel))
            src_stat, dst_stat = source.stat(), exported.stat()
            if (src_stat.st_dev, src_stat.st_ino) != (dst_stat.st_dev, dst_stat.st_ino):
                raise ValueError("HARDLINK_SOURCE_IDENTITY_CHANGED:" + rel)
        checked.append(actual)
    return checked


def build_report() -> dict:
    export_manifest = read_json(EXPORT_MANIFEST)
    export_index = read_json(EXPORT_INDEX)
    source_index = read_json(SOURCE_INDEX)
    original_index = read_json(ORIGINAL_INDEX)
    audit = read_json(AUDIT)
    proof = read_json(GZIP_PROOF)
    restore = read_json(RESTORE_MAP)

    checked_members = verify_export_members(export_manifest)
    if export_manifest.get("member_count") != 48:
        raise ValueError("EXPORT_EXPECTED_48_MEMBERS")
    if export_manifest.get("export_index_ref") != file_ref(EXPORT_INDEX):
        raise ValueError("EXPORT_INDEX_REF_MISMATCH")
    if export_manifest.get("importer_ref") != file_ref(Path("python/historical.py")):
        raise ValueError("IMPORTER_REF_MISMATCH")
    if export_index.get("source_index_ref") != file_ref(ORIGINAL_INDEX):
        raise ValueError("ORIGINAL_INDEX_REF_MISMATCH")
    if file_ref(SOURCE_INDEX)["sha256"] != file_ref(ORIGINAL_INDEX)["sha256"]:
        raise ValueError("SOURCE_INDEX_COPY_MISMATCH")
    if export_index.get("source_audit_ref") != file_ref(AUDIT):
        raise ValueError("AUDIT_REF_MISMATCH")
    if export_index.get("operator_metrics", {}).get("stored_sha256") != file_ref(METRIC_GZIP)["sha256"]:
        raise ValueError("METRIC_GZIP_HASH_MISMATCH")

    # Match every copied raw-ledger row to both the imported source index and
    # the preexisting full conservation audit.
    source_ledgers = {Path(row["path"]).name: row for row in source_index.get("ledgers", [])}
    audit_ledgers = {row["name"]: row for row in audit["raw_source"]["ledgers"]}
    exported_raw = {Path(row["export_path"]).name: row for row in export_manifest["members"]
                    if row.get("export_path", "").startswith("evidence/historical-import/v2/raw/")}
    if set(source_ledgers) != set(EXPECTED_COUNTS) or set(audit_ledgers) != set(EXPECTED_COUNTS) or set(exported_raw) != set(EXPECTED_COUNTS):
        raise ValueError("RAW_LEDGER_SET_MISMATCH")
    for name, expected_counts in EXPECTED_COUNTS.items():
        source = source_ledgers[name]
        audited = audit_ledgers[name]
        exported = exported_raw[name]
        imported_path = Path("evidence/historical-import/v2/raw") / name
        original_path = CAP / source["path"]
        actual = file_ref(imported_path)
        source_total = sum(expected_counts.values())
        if source.get("rows") != source_total or audited.get("record_counts") != expected_counts:
            raise ValueError("RAW_LEDGER_COUNTS_MISMATCH:" + name)
        if actual["sha256"] != source.get("sha256") or actual["sha256"] != audited.get("sha256"):
            raise ValueError("RAW_LEDGER_SHA_MISMATCH:" + name)
        if actual["bytes"] != source.get("bytes") or actual["bytes"] != audited.get("bytes"):
            raise ValueError("RAW_LEDGER_SIZE_MISMATCH:" + name)
        if exported.get("sha256") != actual["sha256"] or exported.get("bytes") != actual["bytes"]:
            raise ValueError("RAW_EXPORT_MEMBER_MISMATCH:" + name)
        if original_path.is_symlink() or not original_path.is_file():
            raise ValueError("ORIGINAL_SOURCE_LEDGER_MISSING:" + name)
        if (original_path.stat().st_dev, original_path.stat().st_ino) != ((CAP / imported_path).stat().st_dev, (CAP / imported_path).stat().st_ino):
            raise ValueError("ORIGINAL_SOURCE_HARDLINK_MISMATCH:" + name)

    hist = audit["historical_import"]
    success = audit["successful_operator_payloads"]
    counts = export_index["count_definitions"]
    if audit.get("status") != "AUDITED_WITH_SCOPE_GAP_RECORDED":
        raise ValueError("AUDIT_STATUS")
    if audit["raw_source"].get("observations") != 4222 or audit["raw_source"].get("dispatches") != 4222:
        raise ValueError("OBSERVATION_OR_DISPATCH_TOTAL")
    if audit["raw_source"].get("outcome_counts") != {"FAILURE": 108, "SUCCESS": 4114}:
        raise ValueError("OUTCOME_TOTAL")
    if hist.get("normalized_metric_rows") != 1251536 or not hist.get("raw_operator_metrics_conserved_exactly"):
        raise ValueError("NORMALIZED_METRIC_CONSERVATION")
    if hist.get("node_and_metric_required_field_gaps") or audit["sql_and_input_provenance"].get("operator_payload_provenance_gaps"):
        raise ValueError("AUDITED_PROVENANCE_GAPS")
    if success.get("successful_observations_in_discovery_confirmation_readiness") != 3874:
        raise ValueError("SUCCESSFUL_OBSERVATION_TOTAL")
    if success.get("full_detail_payloads_in_discovery_confirmation") != 3834:
        raise ValueError("NONEMPTY_OPERATOR_PAYLOAD_TOTAL")
    if success.get("successful_observations_without_operator_metrics_by_ledger") != {"calibration": 240, "readiness": 40}:
        raise ValueError("MISSING_METRIC_SCOPE_COUNTS")
    if counts["successful_observations"]["discovery_confirmation_readiness"] != 3874:
        raise ValueError("EXPORT_SUCCESS_COUNT_DEFINITION")
    if counts["nonempty_operator_metric_payloads"]["total"] != 3834:
        raise ValueError("EXPORT_PAYLOAD_COUNT_DEFINITION")

    metric_ref = file_ref(METRIC_GZIP)
    if (proof.get("status") != "SIDECAR_FULL_DECODE_SHA_VERIFIED_SOURCE_RETAINED"
            or proof.get("sidecar_sha256") != metric_ref["sha256"]
            or proof.get("decoded_sha256") != export_index["operator_metrics"].get("decoded_sha256")
            or proof.get("decoded_bytes") != export_index["operator_metrics"].get("decoded_bytes")
            or proof.get("decoded_sha256") != "2f8c8f6acac027dc644d8426fd84fdd5d0e9f7623d0e5baacf9a7f33cc5f7965"):
        raise ValueError("GZIP_DECODE_PROOF_CHAIN")
    if restore.get("status") != "RESTORE_MAP_READY_SOURCE_STILL_PRESENT" or restore.get("archive_sha256") != metric_ref["sha256"]:
        raise ValueError("METRIC_RESTORE_MAP")
    if (CAP / "evidence/historical/v2/operator-metrics.jsonl").exists():
        raise ValueError("UNEXPECTED_PLAINTEXT_METRIC_RESTORE")

    readme = (CAP / README).read_text()
    if "The plan's number 3,874 refers to successful observations" not in readme or "The number of successful observations with nonempty operator metrics is 3,834" not in readme:
        raise ValueError("README_SCOPE_CLARIFICATION_MISSING")
    journal = CAP.parent / "ENGINEERING-JOURNAL.md"
    correction = "The export contains 4,222 historical observation records. The audited successful nonempty operator payload count is 3,834; the older 3,874 wording includes 40 readiness successes without operator payloads."
    journal_line = None
    with journal.open() as stream:
        for line_number, line in enumerate(stream, 1):
            if correction in line:
                journal_line = line_number
                break
    if journal_line is None:
        raise ValueError("CANONICAL_JOURNAL_COUNT_CORRECTION_MISSING")

    current_plan = CAP.parent / "SHYAM-NEXT-PHASE-PLAN.md"
    plan_text = current_plan.read_text()
    has_section_2_2 = bool(re.search(r"(?m)^#{1,6}\s+2\.2(?:\s|$)", plan_text))
    key_files = [EXPORT_MANIFEST, EXPORT_INDEX, SOURCE_INDEX, ORIGINAL_INDEX, AUDIT, AUDIT_TOOL,
                 README, GZIP_PROOF, RESTORE_MAP, METRIC_GZIP, Path("python/historical.py")]
    pinned_refs = [file_ref(path) for path in key_files]
    return {
        "schema": "historical-v2-import-verification-v1",
        "status": "EXISTING_IMPORT_VERIFIED_WITH_COUNT_SCOPE_CLARIFICATION",
        "normalization_rebuilt": False,
        "source_data_modified": False,
        "export_members_checked": len(checked_members),
        "export_manifest_ref": file_ref(EXPORT_MANIFEST),
        "export_manifest_sha256": sha_bytes((CAP / EXPORT_MANIFEST).read_bytes()),
        "phase3_2_audit_ref": file_ref(AUDIT),
        "phase3_2_audit_tool_ref": file_ref(AUDIT_TOOL),
        "raw_ledgers": {
            "dispatches": 4222,
            "observations": 4222,
            "successful_all_ledgers": 4114,
            "failed_all_ledgers": 108,
            "successful_observations_discovery_confirmation_readiness": 3874,
            "successful_observations_with_nonempty_operator_metrics_discovery_confirmation": 3834,
            "successful_readiness_without_operator_metrics": 40,
            "successful_calibration_without_operator_metrics": 240,
        },
        "normalized_operator_table": {
            "normalized_rows": 1251536,
            "raw_to_normalized_exact_conservation": True,
            "unknown_metric_rows_retained": 504520,
            "stored_encoding": "gzip",
            "stored_ref": metric_ref,
            "decoded_bytes": 764802755,
            "decoded_sha256": proof["decoded_sha256"],
            "plaintext_copy_currently_present": False,
            "historical_full_decode_proof_ref": file_ref(GZIP_PROOF),
            "restore_map_ref": file_ref(RESTORE_MAP),
        },
        "meaning_and_provenance": {
            "normalized_row_keys": ["source_path", "source_sha256", "line", "block", "attempt_id", "request_id", "node_id", "parent_id", "operator_name", "metric"],
            "sql_and_input_provenance_gaps": audit["sql_and_input_provenance"]["operator_payload_provenance_gaps"],
            "unknown_metric_names_retained": True,
            "unknown_units_remain_unknown": True,
            "direct_parquet_decode_instrumented": False,
            "operator_timings_are_disjoint_wall_time": False,
            "historical_campaign_id_asserted": False,
        },
        "count_correction_references": {
            "import_readme_ref": file_ref(README),
            "engineering_journal_ref": {"path": "../ENGINEERING-JOURNAL.md", "bytes": journal.stat().st_size, "line": journal_line},
            "current_plan_ref": {"path": "../SHYAM-NEXT-PHASE-PLAN.md", "bytes": current_plan.stat().st_size, "section_2_2_heading_present": has_section_2_2},
            "interpretation": "3,874 is a successful-observation count. Only 3,834 successful discovery/confirmation observations carry nonempty operator_metrics; 40 readiness successes and 240 calibration successes have no operator metrics in the preserved source.",
        },
        "key_file_refs": pinned_refs,
    }


def main() -> int:
    sys.path.insert(0, str(CAP / "python"))
    from actions import atomic_create_json, run_action

    def verify(_action_dir: Path) -> dict:
        output = CAP / OUT
        if output.exists() or output.is_symlink():
            raise ValueError("VERIFICATION_OUTPUT_ALREADY_EXISTS")
        report = build_report()
        atomic_create_json(output, report)
        return {"status": report["status"], "observations": 4222,
                "successful_observations": 3874, "successful_nonempty_operator_payloads": 3834,
                "normalized_metric_rows": 1251536, "export_members_checked": report["export_members_checked"],
                "artifact_paths": [output]}

    inputs = [Path(__file__).resolve(), EXPORT_MANIFEST, EXPORT_INDEX, SOURCE_INDEX, ORIGINAL_INDEX,
              AUDIT, AUDIT_TOOL, README, GZIP_PROOF, RESTORE_MAP, METRIC_GZIP, Path("python/historical.py")]
    result = run_action(CAP, "verify-existing-historical-v2-import", sys.argv, verify,
                        inputs=inputs,
                        why="Verify the existing historical v2 export hashes and exact-conservation audit, recording the 3,874 versus 3,834 count distinction without re-exporting data.")
    print(json.dumps({"action_id": result["action_id"], "status": result["status"], "result": result.get("result")}, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
