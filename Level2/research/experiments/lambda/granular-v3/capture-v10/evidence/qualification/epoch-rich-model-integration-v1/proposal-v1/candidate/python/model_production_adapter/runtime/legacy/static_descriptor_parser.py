"""Strict extraction of archived static plan-node descriptors; no fitting."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import tempfile
from pathlib import Path

PARSER_VERSION = "operator-static-descriptors-v2"
PRECISION = re.compile(r"^(Exact|Inexact)\((0|[1-9][0-9]*)\)$")
EXPECTED_INPUT_SHA256 = "447ee53f35f3a9ce2c23cbdb1b26691c2000703fc5cb1d399b1466378d882ffd"
PACKAGE_DIR = Path(__file__).resolve().parent
REPO_ROOT = PACKAGE_DIR.parents[2]
EXPECTED_INPUT_PATH = (REPO_ROOT / "config/preinvoke-catalog.json").resolve()


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def parse_precision(raw):
    """Return value/status/raw; malformed and unknown values stay unavailable."""
    if raw == "Absent":
        return {"value": None, "status": "ABSENT", "raw": raw}
    if not isinstance(raw, str):
        return {"value": None, "status": "UNSUPPORTED", "raw": raw}
    match = PRECISION.fullmatch(raw)
    if not match:
        return {"value": None, "status": "UNSUPPORTED", "raw": raw}
    return {"value": int(match.group(2)),
            "status": "EXACT" if match.group(1) == "Exact" else "INEXACT",
            "raw": raw}


def _numeric(value):
    return type(value) is int and value >= 0


def graph_descriptors(nodes):
    if not isinstance(nodes, list) or not nodes:
        raise ValueError("NODE_GRAPH_EMPTY_OR_INVALID")
    by_id = {}
    for node in nodes:
        node_id = node.get("node_id")
        if type(node_id) is not int or node_id < 0 or node_id in by_id:
            raise ValueError("NODE_ID_INVALID_OR_DUPLICATE")
        by_id[node_id] = node
    parents, children = {}, {node_id: set() for node_id in by_id}
    for node_id, node in by_id.items():
        raw = node.get("parent_ids")
        if not isinstance(raw, list) or any(type(x) is not int for x in raw):
            raise ValueError("NODE_PARENT_IDS_INVALID")
        if len(raw) != len(set(raw)):
            raise ValueError("NODE_PARENT_IDS_DUPLICATE")
        for parent in raw:
            if parent not in by_id:
                raise ValueError("NODE_PARENT_REFERENCE_UNKNOWN")
            children[parent].add(node_id)
        parents[node_id] = list(raw)

    # parent_ids point toward the plan root; detect cycles in that direction.
    state, depths = {}, {}
    def depth(node_id):
        mark = state.get(node_id, 0)
        if mark == 1:
            raise ValueError("NODE_GRAPH_CYCLE")
        if mark == 2:
            return depths[node_id]
        state[node_id] = 1
        pids = parents[node_id]
        value = 0 if not pids else 1 + max(depth(parent) for parent in pids)
        state[node_id] = 2
        depths[node_id] = value
        return value
    for node_id in by_id:
        depth(node_id)
    roots = [node_id for node_id, pids in parents.items() if not pids]
    if len(roots) != 1:
        raise ValueError("NODE_GRAPH_FOREST_UNSUPPORTED")
    return {node_id: {"child_count": len(children[node_id]),
                      "parent_count": len(parents[node_id]),
                      "depth": depths[node_id]}
            for node_id in by_id}


def _comparison(parsed, static_value):
    if parsed["status"] not in ("EXACT", "INEXACT"):
        return "NOT_COMPARABLE"
    if not _numeric(static_value):
        return "STATIC_VALUE_UNAVAILABLE"
    return "MATCH" if parsed["value"] == static_value else "MISMATCH"


def describe_cell(cell_id, cell, source_path):
    nodes = cell.get("nodes")
    if not isinstance(nodes, list):
        raise ValueError("CELL_NODES_INVALID")
    graph = graph_descriptors(nodes)
    descriptions = []
    for node in nodes:
        node_id = node["node_id"]
        estimates = node.get("estimates")
        static = node.get("static_features")
        if not isinstance(estimates, dict) or not isinstance(static, dict):
            raise ValueError("NODE_ESTIMATE_OR_STATIC_FEATURES_INVALID")
        name, family = node.get("name"), node.get("family")
        if not isinstance(name, str) or not name.strip():
            raise ValueError("NODE_NAME_MISSING")
        if not isinstance(family, str) or not family.strip():
            raise ValueError("NODE_FAMILY_MISSING")
        partition_count = node.get("partition_count")
        static_partition_count = static.get("partition_count")
        if type(partition_count) is not int or partition_count <= 0:
            raise ValueError("NODE_PARTITION_COUNT_INVALID")
        if type(static_partition_count) is not int or static_partition_count <= 0:
            raise ValueError("STATIC_PARTITION_COUNT_INVALID")
        if partition_count != static_partition_count:
            raise ValueError("STATIC_PARTITION_COUNT_MISMATCH")
        rows = parse_precision(estimates.get("num_rows"))
        size = parse_precision(estimates.get("total_byte_size"))
        descriptions.append({
            "node_id": node_id,
            "name": name,
            "family": family,
            **graph[node_id],
            "partition_count": partition_count,
            "precision": {"estimated_rows": rows, "estimated_bytes": size},
            "static_features": {
                "estimated_rows": static.get("estimated_rows"),
                "estimated_bytes": static.get("estimated_bytes"),
                "partition_count": static.get("partition_count"),
            },
            "numeric_comparison": {
                "estimated_rows": _comparison(rows, static.get("estimated_rows")),
                "estimated_bytes": _comparison(size, static.get("estimated_bytes")),
            },
            "availability": {
                "estimated_rows": rows["status"],
                "estimated_bytes": size["status"],
                "static_feature_availability": node.get("static_feature_availability"),
            },
            "provenance": {
                "source": source_path,
                "source_record": "archived STATIC PREINVOKE node",
                "precision_fields": ["estimates.num_rows", "estimates.total_byte_size"],
                "static_fields": ["static_features.estimated_rows",
                                  "static_features.estimated_bytes",
                                  "static_features.partition_count"],
            },
        })
    identity = cell.get("identities")
    if not isinstance(identity, dict):
        raise ValueError("CELL_IDENTITIES_INVALID")
    return {"cell_id": cell_id, "identities": identity,
            "plan_fingerprint": cell.get("plan_fingerprint"),
            "plan_sha256": cell.get("plan_sha256"), "nodes": descriptions}


def build_catalog_from_bytes(raw_bytes, *, source_path, parser_path=None):
    source = json.loads(raw_bytes)
    cells = source.get("cells") if isinstance(source, dict) else None
    if not isinstance(cells, dict):
        raise ValueError("CATALOG_CELLS_INVALID")
    described = [describe_cell(cell_id, cells[cell_id], source_path)
                 for cell_id in sorted(cells)]
    return {"schema_version": 1, "parser_version": PARSER_VERSION,
            "source": {"path": source_path,
                       "sha256": sha256(raw_bytes),
                       "canonicalization_version": source.get("canonicalization_version")},
            "parser_sha256": sha256(Path(parser_path or __file__).read_bytes()),
            "scope": {"cells": len(described),
                      "cell_identities": "all source cell identities preserved",
                      "timing_outcomes_read": False},
            "cells": described}


def _contains_protected_name(path):
    return any("reserve" in part.casefold() or "sealed" in part.casefold()
               for part in path.parts)


def resolve_pinned_input(input_arg, *, repo_root=REPO_ROOT):
    """Validate the requested source path before reading any file contents."""
    lexical = Path(input_arg).expanduser()
    if _contains_protected_name(lexical):
        raise ValueError("PROTECTED_INPUT_NAME_REJECTED")
    resolved = lexical.resolve(strict=True)
    if _contains_protected_name(resolved):
        raise ValueError("PROTECTED_INPUT_TARGET_REJECTED")
    expected = (Path(repo_root).resolve() / "config/preinvoke-catalog.json").resolve()
    if resolved != expected:
        raise ValueError("INPUT_PATH_NOT_PINNED")
    if not resolved.is_file():
        raise ValueError("INPUT_NOT_REGULAR_FILE")
    return resolved


def load_pinned_input(input_arg, *, repo_root=REPO_ROOT):
    """Resolve first, then read only the approved file and verify pinned bytes."""
    input_path = resolve_pinned_input(input_arg, repo_root=repo_root)
    raw_bytes = input_path.read_bytes()
    if sha256(raw_bytes) != EXPECTED_INPUT_SHA256:
        raise ValueError("INPUT_CONTENT_SHA_MISMATCH")
    return input_path, raw_bytes


def write_fresh_output(output_arg, data, *, package_dir=PACKAGE_DIR):
    """Atomically publish fresh bytes inside the package without overwrite."""
    package = Path(package_dir).resolve(strict=True)
    lexical = Path(output_arg).expanduser()
    if _contains_protected_name(lexical):
        raise ValueError("PROTECTED_OUTPUT_NAME_REJECTED")
    candidate = lexical if lexical.is_absolute() else package / lexical
    # Reject symlinked existing ancestors before resolving the destination.
    current = candidate.parent
    while current != current.parent:
        if current.exists() and current.is_symlink():
            raise ValueError("OUTPUT_PARENT_SYMLINK_REJECTED")
        if current == package:
            break
        current = current.parent
    resolved_parent = candidate.parent.resolve(strict=True)
    if resolved_parent != package:
        raise ValueError("OUTPUT_OUTSIDE_PACKAGE")
    target = resolved_parent / candidate.name
    if target.is_symlink() or target.exists():
        raise ValueError("OUTPUT_ALREADY_EXISTS")
    fd, temporary_name = tempfile.mkstemp(prefix=".descriptor-", suffix=".tmp",
                                           dir=package)
    temporary = Path(temporary_name)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        try:
            os.link(temporary, target)
        except FileExistsError:
            raise ValueError("OUTPUT_ALREADY_EXISTS") from None
        dir_fd = os.open(package, os.O_RDONLY)
        try:
            os.fsync(dir_fd)
        finally:
            os.close(dir_fd)
    finally:
        temporary.unlink(missing_ok=True)
    return target


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", default=str(EXPECTED_INPUT_PATH))
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    input_path, raw_bytes = load_pinned_input(args.input)
    source_path = input_path.relative_to(REPO_ROOT).as_posix()
    catalog = build_catalog_from_bytes(raw_bytes, source_path=source_path)
    output_bytes = (json.dumps(catalog, sort_keys=True, indent=2) + "\n").encode()
    output_path = write_fresh_output(args.output, output_bytes)
    print(json.dumps({"output": output_path.name, "source_sha256": catalog["source"]["sha256"],
                      "parser_sha256": catalog["parser_sha256"],
                      "cells": catalog["scope"]["cells"],
                      "nodes": sum(len(cell["nodes"]) for cell in catalog["cells"])}))


if __name__ == "__main__":
    main()
