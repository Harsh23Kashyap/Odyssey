#!/usr/bin/env python3
"""Regenerate the historical normalized metric stream from copied raw ledgers.

Reads only the schema-3 historical index and the six copied raw ledger files it
names. Writes a gzip stream and receipts in this directory; never reads the
historical original_path fields or any mutable v2 source tree.
"""

from __future__ import annotations

import gzip
import hashlib
import json
import os
from pathlib import Path
import shutil
import stat
import time


ROOT = Path(__file__).resolve().parents[2]
OUTDIR = Path(__file__).resolve().parent
INDEX_REL = Path("evidence/historical/v2/index.json")
EXPECTED_METRICS_SHA256 = "2f8c8f6acac027dc644d8426fd84fdd5d0e9f7623d0e5baacf9a7f33cc5f7965"
EXPECTED_METRICS = 1_251_536
MIN_FREE_BYTES = 51_539_607_552
CHUNK_BYTES = 1024 * 1024
LEDGERS = ("calibration", "confirmation", "coverage", "discovery", "readiness-coverage", "readiness")


def metric_unit(metric):
    """Faithful copy of historical.metric_unit; names alone do not infer units."""
    if metric.get("unit"):
        return metric["unit"], "ORIGINAL"
    name = metric.get("name", "")
    if name in ("start_timestamp", "end_timestamp"):
        return "unix_epoch_ns", "PINNED_DATAFUSION_TIMESTAMP"
    if name in ("elapsed_compute", "build_time", "join_time", "fetch_time", "send_time", "repartition_time",
                "time_elapsed_opening", "time_elapsed_processing", "time_elapsed_scanning_total",
                "time_elapsed_scanning_until_data", "metadata_load_time", "statistics_eval_time",
                "bloom_filter_eval_time", "page_index_eval_time", "pushdown_eval_time"):
        return "ns", "PINNED_DATAFUSION_TIME"
    if name in ("spill_bytes", "bytes_scanned", "peak_mem_used", "build_mem_used", "mem_used"):
        return "bytes", "PINNED_DATAFUSION_SIZE"
    if name in ("output_rows", "input_rows", "build_input_rows", "probe_input_rows", "spill_rows"):
        return "rows", "PINNED_DATAFUSION_COUNT"
    return "UNKNOWN", "NOT_INFERRED"


def write_exclusive(path: Path, data: bytes) -> None:
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0)
    fd = os.open(path, flags, 0o600)
    with os.fdopen(fd, "wb") as f:
        f.write(data)
        f.flush()
        os.fsync(f.fileno())


def write_json_exclusive(path: Path, value) -> None:
    write_exclusive(path, (json.dumps(value, sort_keys=True, separators=(",", ":")) + "\n").encode())


def ensure_space() -> int:
    free = shutil.disk_usage(OUTDIR).free
    if free < MIN_FREE_BYTES:
        raise RuntimeError(f"FREE_SPACE_BELOW_GUARD:{free}<{MIN_FREE_BYTES}")
    return free


def require_regular_nonsymlink(path: Path) -> os.stat_result:
    st = path.lstat()
    if not stat.S_ISREG(st.st_mode):
        raise RuntimeError(f"NOT_REGULAR_NONSYMLINK_FILE:{path}")
    return st


def read_regular(path: Path) -> bytes:
    require_regular_nonsymlink(path)
    fd = os.open(path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0))
    if not stat.S_ISREG(os.fstat(fd).st_mode):
        os.close(fd)
        raise RuntimeError(f"NOT_REGULAR_FILE:{path}")
    with os.fdopen(fd, "rb") as f:
        return f.read()


def main() -> int:
    OUTDIR.mkdir(parents=True, exist_ok=True)
    started_path = OUTDIR / "regeneration.started.json"
    failure_path = OUTDIR / "regeneration.failure.json"
    result_path = OUTDIR / "regeneration.result.json"
    temp_path = OUTDIR / "operator-metrics.jsonl.gz.tmp"
    final_path = OUTDIR / "operator-metrics.jsonl.gz"
    write_json_exclusive(started_path, {
        "status": "STARTED",
        "started_unix": int(time.time()),
        "index": str(INDEX_REL),
        "expected_uncompressed_sha256": EXPECTED_METRICS_SHA256,
        "expected_metric_rows": EXPECTED_METRICS,
        "minimum_free_bytes": MIN_FREE_BYTES,
    })
    try:
        free_before = ensure_space()
        index = json.loads(read_regular(ROOT / INDEX_REL))
        if index.get("schema_version") != 3:
            raise RuntimeError("HISTORICAL_INDEX_SCHEMA_MISMATCH")
        if index.get("operator_metrics", {}).get("sha256") != EXPECTED_METRICS_SHA256:
            raise RuntimeError("HISTORICAL_METRICS_EXPECTED_HASH_MISMATCH")
        ledger_rows = index.get("ledgers")
        if not isinstance(ledger_rows, list) or tuple(Path(x["path"]).stem for x in ledger_rows) != LEDGERS:
            raise RuntimeError("HISTORICAL_LEDGER_ORDER_MISMATCH")

        for rel in (Path("evidence"), Path("evidence/historical"), INDEX_REL.parent,
                    INDEX_REL.parent / "raw"):
            p = ROOT / rel
            if p.is_symlink() or not p.is_dir():
                raise RuntimeError(f"NON_ORDINARY_INPUT_DIRECTORY:{rel}")
        if temp_path.exists() or temp_path.is_symlink() or final_path.exists() or final_path.is_symlink():
            raise RuntimeError("OUTPUT_ALREADY_EXISTS")
        metrics_hash = hashlib.sha256()
        record_counts = {}
        observations_total = observations_success = observations_failed = 0
        outcome_counts = {}
        observations_with_nodes = total_nodes = total_metric_rows = 0
        metric_rows = normalized_bytes = 0
        raw_verification = []
        bytes_since_space_check = 0
        with temp_path.open("xb") as raw_out:
            with gzip.GzipFile(filename="", mode="wb", fileobj=raw_out, compresslevel=1, mtime=0) as metrics:
                for ledger in ledger_rows:
                    name = Path(ledger["path"]).stem
                    expected_rel = Path("evidence/historical/v2/raw") / f"{name}.jsonl"
                    if ledger.get("path") != expected_rel.as_posix():
                        raise RuntimeError(f"UNEXPECTED_COPIED_LEDGER_PATH:{name}")
                    source = ROOT / expected_rel
                    st = require_regular_nonsymlink(source)
                    if st.st_size != ledger.get("bytes"):
                        raise RuntimeError(f"RAW_LEDGER_SIZE_MISMATCH:{name}")
                    raw_sha = hashlib.sha256()
                    seen_bytes = rows = observations = 0
                    fd = os.open(source, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0))
                    if not stat.S_ISREG(os.fstat(fd).st_mode):
                        os.close(fd)
                        raise RuntimeError(f"NOT_REGULAR_FILE:{source}")
                    with os.fdopen(fd, "rb") as records:
                        for line_number, line in enumerate(records, 1):
                            raw_sha.update(line)
                            seen_bytes += len(line)
                            bytes_since_space_check += len(line)
                            record = json.loads(line)
                            rows += 1
                            kind = record.get("record_type", "UNKNOWN")
                            record_counts[kind] = record_counts.get(kind, 0) + 1
                            obs = record.get("observation")
                            if not isinstance(obs, dict):
                                if bytes_since_space_check >= 64 * 1024 * 1024:
                                    ensure_space()
                                    bytes_since_space_check = 0
                                continue
                            observations += 1
                            observations_total += 1
                            outcome = obs.get("outcome", "UNKNOWN")
                            outcome_counts[outcome] = outcome_counts.get(outcome, 0) + 1
                            if outcome == "SUCCESS":
                                observations_success += 1
                            elif outcome == "FAILURE":
                                observations_failed += 1
                            payload = obs.get("payload") or {}
                            nodes = payload.get("operator_metrics") or obs.get("operator_metrics") or []
                            if nodes:
                                observations_with_nodes += 1
                            total_nodes += len(nodes)
                            for node in nodes:
                                node_metrics = node.get("metrics", [])
                                total_metric_rows += len(node_metrics)
                                for metric in node_metrics:
                                    unit, evidence = metric_unit(metric)
                                    row = {
                                        "source_path": expected_rel.as_posix(), "source_sha256": ledger["sha256"],
                                        "line": line_number, "block": name,
                                        "attempt_id": obs.get("attempt_id", record.get("attempt_id")),
                                        "request_id": obs.get("request_id"), "node_id": node.get("node_id"),
                                        "parent_id": node.get("parent_id"), "operator_name": node.get("name"),
                                        "metric": metric, "unit": unit, "unit_basis": evidence,
                                        "semantics": "overlapping_operator_observation_not_disjoint_wall_time",
                                    }
                                    encoded = (json.dumps(row, separators=(",", ":")) + "\n").encode()
                                    metrics.write(encoded)
                                    metrics_hash.update(encoded)
                                    metric_rows += 1
                                    normalized_bytes += len(encoded)
                            if bytes_since_space_check >= 64 * 1024 * 1024:
                                ensure_space()
                                bytes_since_space_check = 0
                    if seen_bytes != ledger["bytes"] or rows != ledger["rows"] or observations != ledger["observations"]:
                        raise RuntimeError(f"RAW_LEDGER_COUNTS_MISMATCH:{name}")
                    if raw_sha.hexdigest() != ledger["sha256"]:
                        raise RuntimeError(f"RAW_LEDGER_SHA256_MISMATCH:{name}")
                    raw_verification.append({"path": expected_rel.as_posix(), "bytes": seen_bytes,
                                             "sha256": raw_sha.hexdigest(), "rows": rows,
                                             "observations": observations})
                    ensure_space()
                metrics.flush()
            raw_out.flush()
            os.fsync(raw_out.fileno())

        actual_metrics_sha = metrics_hash.hexdigest()
        indexed_counts = index.get("record_counts", {})
        if actual_metrics_sha != EXPECTED_METRICS_SHA256:
            raise RuntimeError(f"NORMALIZED_METRICS_SHA256_MISMATCH:{actual_metrics_sha}")
        if metric_rows != EXPECTED_METRICS or indexed_counts.get("METRICS") != metric_rows:
            raise RuntimeError(f"NORMALIZED_METRICS_COUNT_MISMATCH:{metric_rows}")
        for kind, count in record_counts.items():
            if indexed_counts.get(kind, 0) != count:
                raise RuntimeError(f"RAW_RECORD_COUNT_MISMATCH:{kind}:{count}")
        if observations_total != record_counts.get("OBSERVATION", 0):
            raise RuntimeError(f"OBSERVATION_COUNT_MISMATCH:{observations_total}")
        ensure_space()
        compressed_hash = hashlib.sha256()
        compressed_bytes = 0
        with temp_path.open("rb") as f:
            while True:
                chunk = f.read(CHUNK_BYTES)
                if not chunk:
                    break
                compressed_hash.update(chunk)
                compressed_bytes += len(chunk)
        os.link(temp_path, final_path)
        result = {
            "status": "EXPECTED_HISTORICAL_STREAM_REGENERATED_GZIP_READBACK_PENDING",
            "finished_unix": int(time.time()),
            "output": final_path.name,
            "compressed_bytes": compressed_bytes,
            "compressed_sha256": compressed_hash.hexdigest(),
            "uncompressed_sha256": actual_metrics_sha,
            "metric_rows": metric_rows,
            "uncompressed_bytes": normalized_bytes,
            "observations_total": observations_total,
            "observations_successful": observations_success,
            "observations_failed_outcome_FAILURE": observations_failed,
            "observation_outcome_counts": outcome_counts,
            "observations_with_nonempty_operator_payload": observations_with_nodes,
            "operator_node_rows": total_nodes,
            "operator_metric_rows": total_metric_rows,
            "record_counts": record_counts,
            "raw_ledgers": raw_verification,
            "free_bytes_before": free_before,
            "free_bytes_after": shutil.disk_usage(OUTDIR).free,
        }
        write_json_exclusive(result_path, result)
        temp_path.unlink()
        return 0
    except Exception as exc:
        failure = {
            "status": "FAILED",
            "error": f"{type(exc).__name__}:{exc}",
            "temporary_output": temp_path.name if temp_path.exists() else None,
            "temporary_output_bytes": temp_path.stat().st_size if temp_path.exists() else None,
        }
        try:
            write_json_exclusive(failure_path, failure)
        except FileExistsError:
            pass
        raise


if __name__ == "__main__":
    raise SystemExit(main())
