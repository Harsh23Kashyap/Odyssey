#!/usr/bin/env python3
"""Create a versioned v3.1 source manifest without interpreter cache files."""
from __future__ import annotations
import argparse, hashlib, json, os, stat
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
OLD_DIR = ROOT / "evidence/qualification/bounded-async-chunk-commit-v1/helper-qualification-v3-runner-v1"
OLD_MANIFEST = OLD_DIR / "source-manifest.json"
OLD_CANDIDATE = OLD_DIR / "candidate.json"
OUT_DIR = ROOT / "evidence/qualification/bounded-async-chunk-commit-v1/helper-qualification-v3-manifest-revision-v1"
MANIFEST_PATH = OUT_DIR / "source-manifest.json"
CANDIDATE_PATH = OUT_DIR / "candidate.json"

def sha256(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()

def excluded_cache_path(rel: str) -> bool:
    parts = Path(rel).parts
    return any(part == "__pycache__" for part in parts) or rel.endswith(".pyc")

def build_documents(root: Path) -> tuple[dict, dict]:
    root = root.resolve(strict=True)
    old_doc = json.loads(OLD_MANIFEST.read_text())
    old_raw = OLD_CANDIDATE.read_bytes()
    candidate = json.loads(old_raw)
    if old_doc.get("schema") != "phase-b-source-snapshot-manifest-v3":
        raise ValueError("unexpected predecessor manifest schema")
    if len(old_doc.get("files", [])) != 26:
        raise ValueError("unexpected predecessor row count")
    rows, seen = [], set()
    for old_row in old_doc["files"]:
        rel = old_row["path"]
        if excluded_cache_path(rel):
            continue
        if rel in seen or Path(rel).is_absolute() or ".." in Path(rel).parts:
            raise ValueError("duplicate or unsafe source path")
        seen.add(rel)
        path = root / rel
        info = path.lstat()
        if not stat.S_ISREG(info.st_mode) or path.is_symlink():
            raise ValueError("source row is not a regular non-symlink file")
        body = path.read_bytes()
        if len(body) != old_row["bytes"] or sha256(body) != old_row["sha256"]:
            raise ValueError("predecessor source bytes changed: " + rel)
        rows.append({"bytes": len(body), "mode": stat.S_IMODE(info.st_mode),
                     "path": rel, "sha256": sha256(body)})
    if len(rows) != 25 or any(excluded_cache_path(row['path']) for row in rows):
        raise ValueError("clean v3.1 source row set required")
    manifest = {
        "schema": "phase-b-source-snapshot-manifest-v3",
        "status": "SOURCE_SNAPSHOT_HASHES_VERIFIED_V3",
        "scope": "v3.1 fixed predecessor rows; all __pycache__ directories and .pyc files excluded",
        "file_count": len(rows),
        "source_bytes": sum(row["bytes"] for row in rows),
        "files": rows,
    }
    manifest_raw = (json.dumps(manifest, sort_keys=True, separators=(",", ":")) + "\n").encode()
    candidate["source_manifest_file_count"] = len(rows)
    candidate["source_manifest_bytes"] = len(manifest_raw)
    candidate["source_manifest_sha256"] = sha256(manifest_raw)
    candidate["candidate_revision"] = "v3.1-no-python-bytecode"
    candidate["predecessor_candidate_path"] = "evidence/qualification/bounded-async-chunk-commit-v1/helper-qualification-v3-runner-v1/candidate.json"
    candidate["predecessor_candidate_sha256"] = sha256(old_raw)
    candidate["source_manifest_path"] = "evidence/qualification/bounded-async-chunk-commit-v1/helper-qualification-v3-manifest-revision-v1/source-manifest.json"
    candidate_raw = (json.dumps(candidate, sort_keys=True, indent=2) + "\n").encode()
    return manifest, {"manifest_raw": manifest_raw, "candidate": candidate, "candidate_raw": candidate_raw}

def write_exclusive(path: Path, raw: bytes) -> None:
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o444)
    with os.fdopen(fd, "wb") as stream:
        stream.write(raw)
        stream.flush()
        os.fsync(stream.fileno())

def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--write", action="store_true")
    args = parser.parse_args()
    manifest, details = build_documents(ROOT)
    print(json.dumps({"status": "DRAFT_V3_1_MANIFEST_READY_NOT_ROOT_REVIEWED", "file_count": manifest["file_count"], "source_bytes": manifest["source_bytes"], "manifest_sha256": sha256(details["manifest_raw"]), "candidate_sha256": sha256(details["candidate_raw"]), "excluded_cache_rows": 1, "execution_allowed": False}, sort_keys=True))
    if args.write:
        OUT_DIR.mkdir(parents=True, exist_ok=True)
        write_exclusive(MANIFEST_PATH, details['manifest_raw'])
        write_exclusive(CANDIDATE_PATH, details['candidate_raw'])
    return 0
if __name__ == '__main__':
    raise SystemExit(main())
