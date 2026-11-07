#!/usr/bin/env python3
"""Prepare a read-only, root-reviewable APFS clone plan for old action snapshots."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import re
import stat
import sys
import time
from collections import defaultdict

ROOT = Path(__file__).resolve().parents[2]
FLOOR_BYTES = 51_539_607_552
MAX_TARGETS = 128
MAX_TARGET_BYTES = 128 * 1024 * 1024
EXPLICIT_ACTIVE = {"69afcc7f07804f468a026034b726b195"}
OUTPUT = ROOT / "Q/action-snapshot-cow-pilot-v1/plan-v1.json"
CLONE_HELPER = ROOT / "Q/apfs-cow-clone-plan-v1/clone_plan.py"
sys.path.insert(0, str(CLONE_HELPER.parent))
from clone_plan import ensure_lexical_regular, sha256_file, stat_row  # noqa: E402


def canonical(value: object) -> bytes:
    return (json.dumps(value, sort_keys=True, indent=2) + "\n").encode()


def prior_applied_targets() -> tuple[set[str], int]:
    targets: set[str] = set()

    def visit(value: object) -> None:
        if isinstance(value, dict):
            if value.get("status") == "ONE_TARGET_REPLACED_IDENTICALLY" or value.get("apply_performed") is True:
                target = value.get("target") or value.get("target_rel")
                if isinstance(target, str):
                    targets.add(target)
            for nested in value.values():
                visit(nested)
        elif isinstance(value, list):
            for nested in value:
                visit(nested)

    scanned = 0
    for path in (ROOT / "Q").rglob("terminal.json"):
        if any(part.casefold() in {"reserve", "sealed-reserve", "sealed"} for part in path.parts):
            continue
        try:
            visit(json.loads(path.read_bytes()))
            scanned += 1
        except (OSError, json.JSONDecodeError):
            continue
    return targets, scanned


def stable_hash(path: Path) -> str:
    before = path.lstat()
    if not stat.S_ISREG(before.st_mode) or stat.S_ISLNK(before.st_mode) or before.st_nlink != 1:
        raise RuntimeError("SNAPSHOT_NOT_PRIVATE_REGULAR:" + str(path))
    digest = hashlib.sha256()
    size = 0
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
            size += len(block)
    after = path.lstat()
    fields = ("st_dev", "st_ino", "st_size", "st_mtime_ns", "st_mode", "st_uid", "st_gid", "st_nlink")
    if any(getattr(before, key) != getattr(after, key) for key in fields):
        raise RuntimeError("SNAPSHOT_CHANGED_DURING_HASH:" + str(path))
    if size != before.st_size or digest.hexdigest() != path.name:
        raise RuntimeError("SNAPSHOT_SHA_NAME_MISMATCH:" + str(path))
    return digest.hexdigest()


def main() -> None:
    now = time.time_ns()
    cutoff = now - 24 * 60 * 60 * 1_000_000_000
    prior, terminal_docs_scanned = prior_applied_targets()
    compatible: dict[tuple, list[dict]] = defaultdict(list)
    skipped: dict[str, int] = defaultdict(int)

    actions = ROOT / "evidence/actions"
    for action_id in os.listdir(actions):
        if action_id in EXPLICIT_ACTIVE:
            skipped["active_action"] += 1
            continue
        action = actions / action_id
        snapshots = action / "input-snapshots"
        if not snapshots.is_dir():
            continue
        try:
            started_raw = (action / "started.json").read_bytes()
            terminal_raw = (action / "terminal.json").read_bytes()
            index_raw = (action / "input-snapshots.json").read_bytes()
            started = json.loads(started_raw)
            terminal = json.loads(terminal_raw)
            rows = json.loads(index_raw)
        except (OSError, json.JSONDecodeError):
            skipped["missing_or_bad_action_receipt"] += 1
            continue
        if terminal.get("status") not in ("SUCCEEDED", "FAILED", "INTERRUPTED"):
            skipped["nonterminal_action"] += 1
            continue
        if not isinstance(started.get("started_utc_ns"), int) or started["started_utc_ns"] >= cutoff:
            skipped["recent_action"] += 1
            continue

        by_archived: dict[str, dict] = {}
        conflicted: set[str] = set()
        for row in rows if isinstance(rows, list) else []:
            if not isinstance(row, dict) or set(row) != {"path", "sha256", "archived_path"}:
                skipped["unexpected_snapshot_index_fields"] += 1
                continue
            rel = row["archived_path"]
            if not isinstance(rel, str) or not re.fullmatch(r"[0-9a-f]{64}", row["sha256"]):
                skipped["invalid_snapshot_index_row"] += 1
                continue
            if rel in by_archived and by_archived[rel]["sha256"] != row["sha256"]:
                conflicted.add(rel)
                continue
            entry = by_archived.setdefault(rel, {"sha256": row["sha256"], "source_input_paths": []})
            if row["path"] not in entry["source_input_paths"]:
                entry["source_input_paths"].append(row["path"])

        for rel, entry in by_archived.items():
            if rel in conflicted:
                skipped["conflicted_snapshot_metadata"] += 1
                continue
            snapshot = ROOT / rel
            try:
                path = ensure_lexical_regular(ROOT, rel)
                if path.parent != snapshots or path.name != entry["sha256"]:
                    raise RuntimeError("SNAPSHOT_ACTION_OR_HASH_PATH_MISMATCH")
                st = path.lstat()
                if st.st_nlink != 1:
                    skipped["not_private_nlink1"] += 1
                    continue
                if st.st_mtime_ns >= cutoff:
                    skipped["recent_snapshot"] += 1
                    continue
                if rel in prior:
                    skipped["prior_applied_target"] += 1
                    continue
                if any(
                    any(component.casefold() in {"reserve", "sealed-reserve", "confirmation"}
                        for component in Path(source_path).parts)
                    for source_path in entry["source_input_paths"]
                ):
                    skipped["protected_source_reference"] += 1
                    continue
                xattrs = stat_row(ROOT, path)["xattrs"]
                key = (
                    entry["sha256"], st.st_size, stat.S_IMODE(st.st_mode), st.st_uid, st.st_gid,
                    json.dumps(xattrs, sort_keys=True),
                )
                compatible[key].append({
                    "path": rel,
                    "entry": entry,
                    "stat": st,
                    "xattrs": xattrs,
                    "action_id": action_id,
                    "action_started_utc_ns": started["started_utc_ns"],
                    "action_status": terminal["status"],
                    "started_ref": {"path": str((action / "started.json").relative_to(ROOT)),
                                    "bytes": len(started_raw), "sha256": hashlib.sha256(started_raw).hexdigest()},
                    "terminal_ref": {"path": str((action / "terminal.json").relative_to(ROOT)),
                                     "bytes": len(terminal_raw), "sha256": hashlib.sha256(terminal_raw).hexdigest()},
                    "snapshot_index_ref": {"path": str((action / "input-snapshots.json").relative_to(ROOT)),
                                           "bytes": len(index_raw), "sha256": hashlib.sha256(index_raw).hexdigest()},
                })
            except (OSError, RuntimeError, ValueError):
                skipped["unsafe_or_unreadable_snapshot"] += 1

    candidate_rows = []
    for key, entries in compatible.items():
        if len(entries) < 2:
            continue
        entries.sort(key=lambda row: (row["action_started_utc_ns"], row["path"]))
        source, *targets = entries
        for target in targets:
            candidate_rows.append((key[1], key[0], key[2:], target, source))
    candidate_rows.sort(key=lambda row: (row[0], row[1], row[3]["path"]), reverse=True)

    selected = []
    selected_bytes = 0
    for size, sha, _compat, target, source in candidate_rows:
        if len(selected) >= MAX_TARGETS or selected_bytes + size > MAX_TARGET_BYTES:
            continue
        selected.append((size, sha, target, source))
        selected_bytes += size

    groups: dict[tuple[str, str], dict] = {}
    for size, sha, target, source in selected:
        key = (sha, source["path"])
        group = groups.setdefault(key, {"sha256": sha, "bytes_each": size, "source": None, "targets": []})
        if group["source"] is None:
            source_path = ensure_lexical_regular(ROOT, source["path"])
            if stable_hash(source_path) != sha:
                raise RuntimeError("SOURCE_SHA_MISMATCH:" + source["path"])
            group["source"] = {
                **stat_row(ROOT, source_path), "sha256": sha,
                "action_id": source["action_id"],
                "action_started_utc_ns": source["action_started_utc_ns"],
                "action_status": source["action_status"],
                "source_input_paths": source["entry"]["source_input_paths"],
                "started_ref": source["started_ref"], "terminal_ref": source["terminal_ref"],
                "snapshot_index_ref": source["snapshot_index_ref"],
            }
        target_path = ensure_lexical_regular(ROOT, target["path"])
        if stable_hash(target_path) != sha:
            raise RuntimeError("TARGET_SHA_MISMATCH:" + target["path"])
        group["targets"].append({
            **stat_row(ROOT, target_path), "sha256": sha,
            "action_id": target["action_id"],
            "action_started_utc_ns": target["action_started_utc_ns"],
            "action_status": target["action_status"],
            "source_input_paths": target["entry"]["source_input_paths"],
            "started_ref": target["started_ref"], "terminal_ref": target["terminal_ref"],
            "snapshot_index_ref": target["snapshot_index_ref"],
        })

    groups_out = []
    for group in groups.values():
        group["targets"].sort(key=lambda row: row["path"])
        group["logical_redundant_bytes"] = group["bytes_each"] * len(group["targets"])
        groups_out.append(group)
    groups_out.sort(key=lambda group: (group["sha256"], group["source"]["path"]))
    vfs = os.statvfs(ROOT)
    free = vfs.f_bavail * vfs.f_frsize
    plan = {
        "schema": "apfs-cow-clone-plan-v1",
        "status": "READ_ONLY_PLAN_ONLY_NOT_APPLIED",
        "project_root": str(ROOT),
        "scan_roots": ["evidence/actions/*/input-snapshots/<sha256>"],
        "selection_policy": {
            "max_targets": MAX_TARGETS,
            "max_logical_target_bytes": MAX_TARGET_BYTES,
            "minimum_action_age_hours": 24,
            "requires_terminal_action": True,
            "requires_private_regular_nlink1": True,
            "excludes_every_prior_applied_target": True,
            "excludes_active_action_ids": sorted(EXPLICIT_ACTIVE),
            "source_bytes_and_paths_unchanged": True,
            "snapshot_identity_binding": "CONTENT_SHA256_ONLY; no inode/stat fields found in action input snapshot index schema",
        },
        "prior_applied_terminal_docs_scanned": terminal_docs_scanned,
        "prior_applied_target_count": len(prior),
        "clonefile_available": True,
        "free_bytes_before": free,
        "minimum_free_bytes": FLOOR_BYTES,
        "floor_status": "ABOVE_FLOOR" if free >= FLOOR_BYTES else "BELOW_FLOOR_ROOT_REVIEW_REQUIRED",
        "groups": groups_out,
        "potential_logical_redundant_bytes": selected_bytes,
        "target_count": len(selected),
        "apply_performed": False,
        "root_review_required_before_any_apply": True,
        "execution_policy": "Use existing clone_plan.apply_one only. Recheck exact plan SHA, source/target stats and SHA, lsof, campaign lock, floor, and free-space delta immediately before each reviewed target. Clone to a temporary path on the same APFS volume, restore target mode/uid/gid/mtime, verify SHA and xattrs, fsync, atomic replace, verify final nlink1 and bytes. Never unlink or modify the source or original source/config paths.",
    }
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    with OUTPUT.open("xb") as stream:
        stream.write(canonical(plan))
        stream.flush()
        os.fsync(stream.fileno())
    directory_fd = os.open(OUTPUT.parent, os.O_RDONLY)
    os.fsync(directory_fd)
    os.close(directory_fd)
    print(json.dumps({
        "plan_path": str(OUTPUT.relative_to(ROOT)),
        "plan_sha256": hashlib.sha256(OUTPUT.read_bytes()).hexdigest(),
        "target_count": len(selected),
        "potential_logical_redundant_bytes": selected_bytes,
        "free_bytes_before": free,
        "minimum_free_bytes": FLOOR_BYTES,
        "status": plan["status"],
        "apply_performed": False,
    }, sort_keys=True))


if __name__ == "__main__":
    main()
