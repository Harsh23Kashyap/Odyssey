"""Pinned, T-only selector over the archived auxiliary static catalog."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import tempfile
from pathlib import Path

from frozen_parser import extract_descriptors as parser

AUX_SHA256 = "9d354cbd1cbb665194192941d2a8cb7a1d3da000354d19425c6c76d1dae774a3"
WORKLOADS_SHA256 = "74fb35a643f77f79411c88e1f2e81087713c872d80f426bc922e1d1da96a64fa"
EXPECTED_IDSET_SHA256 = "b99be9a14cba28c8bf98a12375c110ea5579a192ec36e09e13bd6adaaeba677d"
PARSER_SHA256 = "bfadd3664082a3838dd5f666006c41c5dda6200c975fe06fd0fbe47fc03f915e"
PACKAGE_DIR = Path(__file__).resolve().parent
REPO_ROOT = PACKAGE_DIR.parents[2]
AUX_PATH = (REPO_ROOT / "config/auxiliary-preinvoke-catalog.json").resolve()
WORKLOADS_PATH = (REPO_ROOT / "config/workloads.json").resolve()


def digest(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def expected_operator_cells():
    """Pinned 14 templates x scales x memory sizes x target partition settings."""
    return {
        f"T{template:02d}-sf{scale}-m{memory}-n{n_partitions}"
        for template in range(1, 15)
        for scale in (1, 10)
        for memory in (1769, 10240)
        for n_partitions in (1, 2)
    }


def protected_name(path: Path) -> bool:
    return any("reserve" in part.casefold() or "sealed" in part.casefold()
               for part in path.parts)


def resolve_exact_input(path_arg, expected_path, *, repo_root=REPO_ROOT):
    lexical = Path(path_arg).expanduser()
    if protected_name(lexical):
        raise ValueError("PROTECTED_INPUT_NAME_REJECTED")
    resolved = lexical.resolve(strict=True)
    if protected_name(resolved):
        raise ValueError("PROTECTED_INPUT_TARGET_REJECTED")
    expected = Path(expected_path).resolve()
    if resolved != expected:
        raise ValueError("INPUT_PATH_NOT_PINNED")
    if not resolved.is_file():
        raise ValueError("INPUT_NOT_REGULAR_FILE")
    return resolved


def read_pinned_bytes(path_arg, expected_path, expected_sha, *, repo_root=REPO_ROOT):
    """Do path/protected checks before open and hash bytes before parsing."""
    path = resolve_exact_input(path_arg, expected_path, repo_root=repo_root)
    raw = path.read_bytes()
    if digest(raw) != expected_sha:
        raise ValueError("INPUT_CONTENT_SHA_MISMATCH")
    return path, raw


def load_pinned_json(path_arg, expected_path, expected_sha, *, repo_root=REPO_ROOT):
    path, raw = read_pinned_bytes(path_arg, expected_path, expected_sha,
                                  repo_root=repo_root)
    return path, raw, json.loads(raw)


def validate_pins():
    actual = digest(Path(parser.__file__).read_bytes())
    if actual != PARSER_SHA256:
        raise ValueError("FROZEN_PARSER_SHA_MISMATCH")
    ids = expected_operator_cells()
    if len(ids) != 112 or digest(("\n".join(sorted(ids)) + "\n").encode()) != EXPECTED_IDSET_SHA256:
        raise ValueError("EXPECTED_OPERATOR_ID_SET_INVALID")
    return actual, ids


def validate_selection(source, workloads, expected_ids=None):
    expected_ids = expected_ids if expected_ids is not None else expected_operator_cells()
    workload_rows = workloads.get("operator_cells") if isinstance(workloads, dict) else None
    if not isinstance(workload_rows, list):
        raise ValueError("WORKLOAD_OPERATOR_CELLS_INVALID")
    workload_ids = [row.get("cell_id") for row in workload_rows if isinstance(row, dict)]
    if (len(workload_ids) != 112 or len(set(workload_ids)) != 112
            or set(workload_ids) != expected_ids):
        raise ValueError("WORKLOAD_OPERATOR_ID_SET_MISMATCH")
    cells = source.get("cells") if isinstance(source, dict) else None
    if not isinstance(cells, dict) or len(cells) != 124:
        raise ValueError("AUXILIARY_CELL_COUNT_MISMATCH")
    source_ids = set(cells)
    if not expected_ids.issubset(source_ids):
        raise ValueError("EXPECTED_T_CELL_MISSING")
    foreign = source_ids - expected_ids
    if any(cell_id.startswith("T") for cell_id in foreign):
        raise ValueError("FOREIGN_T_CELL_PRESENT")
    if len(foreign) != 12 or any(not cell_id.startswith("W") for cell_id in foreign):
        raise ValueError("AUXILIARY_FOREIGN_CELL_SET_MISMATCH")
    return sorted(expected_ids), sorted(foreign)


def build_selected_catalog(source, workloads, *, source_sha256, source_path,
                           workloads_sha256, workloads_path,
                           selection_code_sha256, expected_ids=None):
    parser_sha, pinned_ids = validate_pins()
    if expected_ids is not None and expected_ids != pinned_ids:
        raise ValueError("CALLER_OPERATOR_ID_SET_MISMATCH")
    expected_ids = pinned_ids
    selected_ids, excluded_ids = validate_selection(source, workloads, expected_ids)
    cells = source["cells"]
    descriptions = []
    # Select/validate the complete identity set before parsing any node descriptor.
    for cell_id in selected_ids:
        descriptions.append(parser.describe_cell(cell_id, cells[cell_id], source_path))
    return {
        "schema_version": 1,
        "artifact": "operator-auxiliary-static-descriptors-v1",
        "parser_version": parser.PARSER_VERSION,
        "source": {"path": source_path, "sha256": source_sha256,
                   "cell_count": 124, "serialization": "full original source bytes"},
        "selection": {
            "workloads_path": workloads_path,
            "workloads_sha256": workloads_sha256,
            "operator_cells_sha256": EXPECTED_IDSET_SHA256,
            "selected_cell_count": 112,
            "excluded_w_cell_count": 12,
            "selected_cell_ids": selected_ids,
            "excluded_cell_ids": excluded_ids,
            "selection_code_sha256": selection_code_sha256,
        },
        "parser_sha256": parser_sha,
        "scope": {"timing_outcomes_read": False,
                  "selected_operator_identities_preserved": True,
                  "selected_plan_fingerprints_preserved": True,
                  "excluded_w_cells_described": False},
        "cells": descriptions,
    }


def atomic_fresh_output(output_arg, data, *, package_dir=PACKAGE_DIR):
    package = Path(package_dir).resolve(strict=True)
    lexical = Path(output_arg).expanduser()
    if protected_name(lexical):
        raise ValueError("PROTECTED_OUTPUT_NAME_REJECTED")
    candidate = lexical if lexical.is_absolute() else package / lexical
    parent = candidate.parent.resolve(strict=True)
    if parent != package:
        raise ValueError("OUTPUT_OUTSIDE_PACKAGE")
    current = candidate.parent
    while current != current.parent:
        if current.is_symlink():
            raise ValueError("OUTPUT_PARENT_SYMLINK_REJECTED")
        if current == package:
            break
        current = current.parent
    target = parent / candidate.name
    if target.exists() or target.is_symlink():
        raise ValueError("OUTPUT_ALREADY_EXISTS")
    fd, name = tempfile.mkstemp(prefix=".aux-desc-", dir=package)
    temp = Path(name)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        try:
            os.link(temp, target)
        except FileExistsError:
            raise ValueError("OUTPUT_ALREADY_EXISTS") from None
        dir_fd = os.open(package, os.O_RDONLY)
        try:
            os.fsync(dir_fd)
        finally:
            os.close(dir_fd)
    finally:
        temp.unlink(missing_ok=True)
    return target


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--catalog", default=str(AUX_PATH))
    ap.add_argument("--workloads", default=str(WORKLOADS_PATH))
    ap.add_argument("--output", required=True)
    args = ap.parse_args()
    parser_sha, _ = validate_pins()
    catalog_path, catalog_bytes = read_pinned_bytes(
        args.catalog, AUX_PATH, AUX_SHA256)
    workload_path, workload_bytes = read_pinned_bytes(
        args.workloads, WORKLOADS_PATH, WORKLOADS_SHA256)
    source = json.loads(catalog_bytes)
    workloads = json.loads(workload_bytes)
    # Verify selection against the workload file before touching node descriptors.
    selected_ids, excluded_ids = validate_selection(source, workloads)
    selection_code_sha = digest(Path(__file__).read_bytes())
    output = build_selected_catalog(
        source, workloads, source_sha256=digest(catalog_bytes),
        source_path=catalog_path.relative_to(REPO_ROOT).as_posix(),
        workloads_sha256=digest(workload_bytes),
        workloads_path=workload_path.relative_to(REPO_ROOT).as_posix(),
        selection_code_sha256=selection_code_sha)
    payload = (json.dumps(output, sort_keys=True, indent=2) + "\n").encode()
    target = atomic_fresh_output(args.output, payload)
    print(json.dumps({"output": target.name, "full_source_sha256": digest(catalog_bytes),
                      "parser_sha256": parser_sha,
                      "selection_code_sha256": selection_code_sha,
                      "selected_cells": len(selected_ids),
                      "excluded_w_cells": len(excluded_ids),
                      "output_sha256": digest(payload)}))


if __name__ == "__main__":
    main()
