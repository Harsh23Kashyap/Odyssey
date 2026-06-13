from __future__ import annotations

import argparse
import json
import math
from pathlib import Path
from typing import Any

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq


REPO_ROOT = Path(__file__).resolve().parents[2]
MANIFEST = REPO_ROOT / "datafusion-demo" / "benchmarks" / "datasets_manifest.yaml"
DEFAULT_OUTPUT_DIR = REPO_ROOT / "datafusion-demo" / "data" / "generated"
MAX_CELLS_PER_BATCH = 2_000_000


def parse_size(value: str) -> int:
    units = {
        "b": 1,
        "kb": 1024,
        "mb": 1024**2,
        "gb": 1024**3,
        "tb": 1024**4,
    }
    value = value.strip().lower()
    for suffix, multiplier in sorted(units.items(), key=lambda item: -len(item[0])):
        if value.endswith(suffix):
            return int(float(value[: -len(suffix)]) * multiplier)
    return int(value)


def load_manifest(path: Path) -> dict[str, Any]:
    with path.open() as f:
        return json.load(f)


def compression_value(name: str | None) -> str | None:
    if not name or name == "none":
        return None
    return name


def estimate_uncompressed_bytes(spec: dict[str, Any]) -> int:
    rows = int(spec["rows"])
    columns = int(spec["columns"])
    shape = spec["shape"]
    bytes_per_cell = 16 if shape == "string_heavy" else 8
    # Parquet metadata and encodings can move this either way. This estimate is a guard, not a promise.
    return int(rows * columns * bytes_per_cell * 1.2)


def selected_specs(manifest: dict[str, Any], preset: str, only: list[str]) -> list[dict[str, Any]]:
    datasets = manifest["datasets"]
    if only:
        wanted = set(only)
        selected = [spec for spec in datasets if spec["name"] in wanted]
        missing = sorted(wanted - {spec["name"] for spec in selected})
        if missing:
            raise SystemExit(f"Unknown dataset name(s): {', '.join(missing)}")
        return selected
    if preset == "all":
        return datasets
    if preset == "all-small":
        return [spec for spec in datasets if spec["preset"] in {"smoke", "small"}]
    return [spec for spec in datasets if spec["preset"] == preset]


def metric_array(index: int, row_ids: np.ndarray) -> pa.Array:
    if index % 3 == 0:
        return pa.array((row_ids * (index + 3)) % 1_000_003, type=pa.int64())
    if index % 3 == 1:
        return pa.array(((row_ids % 10_000) / (index + 1)).astype("float64"), type=pa.float64())
    return pa.array((row_ids + index) % 2 == 0, type=pa.bool_())


def string_array(prefix: str, row_ids: np.ndarray, cardinality: int = 100) -> pa.Array:
    values = [f"{prefix}_{int(value % cardinality):04d}" for value in row_ids]
    return pa.array(values, type=pa.string())


def build_batch(spec: dict[str, Any], start: int, count: int) -> pa.Table:
    rows = int(spec["rows"])
    columns = int(spec["columns"])
    shape = spec["shape"]
    row_ids = np.arange(start, start + count, dtype=np.int64)
    rng = np.random.default_rng(abs(hash((spec["name"], start))) % (2**32))

    arrays: dict[str, pa.Array] = {"id": pa.array(row_ids, type=pa.int64())}

    if shape == "groupby_skew":
        groups = np.minimum(rng.zipf(1.7, size=count), 100).astype(np.int32)
        arrays["group_key"] = pa.array(groups, type=pa.int32())
    elif shape == "mixed":
        arrays["group_key"] = string_array("category", row_ids, cardinality=max(10, min(rows // 100, 1000)))
        arrays["flag"] = pa.array(row_ids % 2 == 0, type=pa.bool_())
    elif shape == "string_heavy":
        arrays["group_key"] = string_array("category", row_ids, cardinality=1000)
    elif shape == "sort_random":
        arrays["sort_key"] = pa.array(rng.integers(0, max(rows * 10, 1), size=count), type=pa.int64())
    elif shape == "sort_ordered":
        arrays["sort_key"] = pa.array(row_ids, type=pa.int64())
    elif shape == "join_fact":
        dim_size = max(100, min(rows // 10 if rows >= 1000 else rows, 100_000))
        arrays["join_key"] = pa.array(row_ids % dim_size, type=pa.int64())
        arrays["group_key"] = string_array("segment", row_ids, cardinality=100)

    while len(arrays) < columns:
        index = len(arrays)
        if shape == "string_heavy" and index % 2 == 0:
            arrays[f"str_{index:04d}"] = string_array(f"s{index:04d}", row_ids, cardinality=1000)
        else:
            arrays[f"metric_{index:04d}"] = metric_array(index, row_ids)

    return pa.table(arrays)


def write_parquet(spec: dict[str, Any], output_dir: Path, overwrite: bool) -> dict[str, Any]:
    rows = int(spec["rows"])
    columns = int(spec["columns"])
    row_group_size = int(spec["row_group_size"])
    batch_rows = max(1, min(row_group_size, MAX_CELLS_PER_BATCH // max(columns, 1)))
    output_path = output_dir / f"{spec['name']}.parquet"

    if output_path.exists() and not overwrite:
        return {
            "name": spec["name"],
            "status": "skipped_existing",
            "path": str(output_path.relative_to(REPO_ROOT)),
            "bytes": output_path.stat().st_size,
        }

    writer: pq.ParquetWriter | None = None
    try:
        for start in range(0, rows, batch_rows):
            count = min(batch_rows, rows - start)
            table = build_batch(spec, start, count)
            if writer is None:
                writer = pq.ParquetWriter(
                    output_path,
                    table.schema,
                    compression=compression_value(spec["compression"]),
                    version="2.6",
                )
            writer.write_table(table, row_group_size=row_group_size)
    finally:
        if writer is not None:
            writer.close()

    result = {
        "name": spec["name"],
        "status": "generated",
        "path": str(output_path.relative_to(REPO_ROOT)),
        "bytes": output_path.stat().st_size,
        "rows": rows,
        "columns": columns,
        "shape": spec["shape"],
        "compression": spec["compression"],
        "row_group_size": row_group_size,
        "operator": spec["operator"],
        "preset": spec["preset"],
    }

    if spec["shape"] == "join_fact":
        result["join_dimension"] = write_join_dimension(spec, output_dir, overwrite)

    return result


def write_join_dimension(spec: dict[str, Any], output_dir: Path, overwrite: bool) -> str:
    fact_rows = int(spec["rows"])
    dim_rows = max(100, min(fact_rows // 10 if fact_rows >= 1000 else fact_rows, 100_000))
    output_path = output_dir / f"{spec['name']}_dimension.parquet"
    if output_path.exists() and not overwrite:
        return str(output_path.relative_to(REPO_ROOT))

    ids = np.arange(dim_rows, dtype=np.int64)
    table = pa.table(
        {
            "join_key": pa.array(ids, type=pa.int64()),
            "dim_category": string_array("dim", ids, cardinality=1000),
            "dim_weight": pa.array((ids % 1000).astype("float64") / 1000.0, type=pa.float64()),
        }
    )
    pq.write_table(table, output_path, compression=compression_value(spec["compression"]))
    return str(output_path.relative_to(REPO_ROOT))


def write_metadata(output_dir: Path, records: list[dict[str, Any]]) -> None:
    metadata_path = output_dir / "metadata.jsonl"
    with metadata_path.open("w") as f:
        for record in records:
            f.write(json.dumps(record, sort_keys=True) + "\n")


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate synthetic Parquet datasets for DataFusion benchmarks.")
    parser.add_argument("--manifest", type=Path, default=MANIFEST)
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUTPUT_DIR)
    parser.add_argument("--preset", default="smoke", choices=["smoke", "small", "medium", "large", "scale10m", "stress", "all-small", "all"])
    parser.add_argument("--only", action="append", default=[], help="Generate a specific dataset name. Can be passed multiple times.")
    parser.add_argument("--max-bytes", default="10GB", help="Total estimated dataset budget for this run.")
    parser.add_argument("--overwrite", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    manifest = load_manifest(args.manifest)
    specs = selected_specs(manifest, args.preset, args.only)
    budget = parse_size(args.max_bytes)
    args.output_dir.mkdir(parents=True, exist_ok=True)

    estimated_total = 0
    generated_records: list[dict[str, Any]] = []

    for spec in specs:
        estimate = estimate_uncompressed_bytes(spec)
        if estimated_total + estimate > budget:
            generated_records.append({
                "name": spec["name"],
                "status": "skipped_budget",
                "estimated_bytes": estimate,
                "budget_bytes": budget,
            })
            continue
        estimated_total += estimate
        if args.dry_run:
            generated_records.append({
                "name": spec["name"],
                "status": "dry_run",
                "estimated_bytes": estimate,
                "rows": spec["rows"],
                "columns": spec["columns"],
            })
            continue
        generated_records.append(write_parquet(spec, args.output_dir, args.overwrite))

    if not args.dry_run:
        write_metadata(args.output_dir, generated_records)

    generated = sum(1 for record in generated_records if record["status"] == "generated")
    skipped = len(generated_records) - generated
    print(f"Selected: {len(specs)}")
    print(f"Generated: {generated}")
    print(f"Skipped: {skipped}")
    if args.dry_run:
        print("Metadata: not written for dry run")
    else:
        print(f"Metadata: {args.output_dir / 'metadata.jsonl'}")


if __name__ == "__main__":
    main()
