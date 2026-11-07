#!/usr/bin/env python3
"""Append a verified storage-release checkpoint to the canonical journal once."""
from __future__ import annotations

import hashlib
import json
import os
from datetime import datetime, timezone
from pathlib import Path

CAP = Path(__file__).resolve().parents[2]
REL = "Q/readiness-input-cache-release-v1"
RUN = CAP / REL / "run-v1"
NOTE_ID = "### Six-file recoverable cache release and V8 archive status, 2026-11-08"
JOURNAL = CAP.parent / "ENGINEERING-JOURNAL.md"
RECEIPT = CAP / REL / "journal-checkpoint-v1.json"


def digest(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def contains_marker(path: Path, marker: bytes) -> bool:
    overlap = b""
    with path.open("rb") as f:
        while True:
            block = f.read(1024 * 1024)
            if not block:
                return False
            data = overlap + block
            if marker in data:
                return True
            overlap = data[-(len(marker) - 1):]


def main() -> None:
    review_raw = (CAP / REL / "root-release-review-v1.json").read_bytes()
    review = json.loads(review_raw)
    started = json.loads((RUN / "STARTED.json").read_bytes())
    terminal = json.loads((RUN / "terminal.json").read_bytes())
    ops = [json.loads(line) for line in (RUN / "operations.jsonl").read_text().splitlines() if line]
    cancel = json.loads((CAP / REL / "fresh-full-get-v1/root-cancellation-intent.json").read_bytes())
    package_progress = json.loads((CAP / "Q/runtime99-source-delta-v1/package-v8-preservation-candidate/s3-preservation-proof-v8-candidate.json").read_bytes())
    package_review = json.loads((CAP / "Q/runtime99-source-delta-v1/package-v8-preservation-candidate/root-s3-preservation-review-v8.json").read_bytes())
    package_tar = CAP / "Q/runtime99-source-delta-v1/package-v8-candidate/runtime99-source-delta-v8-candidate.tar.gz"

    if terminal.get("status") != "ALL_SIX_RELEASED_FROM_VERIFIED_REMOTE_OBJECTS" or terminal.get("member_count") != 6 or terminal.get("logical_bytes") != 686312638:
        raise SystemExit("RELEASE_TERMINAL_MISMATCH")
    if started.get("root_review_sha256") != digest(review_raw) or review.get("status") != "ROOT_REVIEWED_READINESS_INPUT_CACHE_LOCAL_RELEASE_V1":
        raise SystemExit("ROOT_REVIEW_JOIN")
    if review.get("preservation_basis") != "PRIOR_FULL_GET_RECEIPTS_AND_T7_RAW_AUDIT" or review.get("fresh_full_get_ref") is not None:
        raise SystemExit("PRESERVATION_BASIS_MISMATCH")
    complete = [x for x in ops if x.get("status") == "UNLINK_COMPLETED"]
    intents = [x for x in ops if x.get("status") == "UNLINK_STARTED"]
    if len(complete) != 6 or len(intents) != 6:
        raise SystemExit("UNLINK_JOURNAL_COUNT")
    if cancel.get("status") != "ROOT_CANCELLED_OPTIONAL_REDUNDANT_REFRESH_INCOMPLETE_NOT_REUSABLE" or cancel.get("completed_object_count") != 0 or cancel.get("body_bytes_verified") is not None:
        raise SystemExit("OPTIONAL_REFRESH_CANCELLATION_MISMATCH")
    if package_progress.get("status") != "STARTED" or package_review.get("status") != "ROOT_APPROVED_RUNTIME99_V8_SOURCE_PACKAGE_S3_PRESERVATION_ONLY" or not package_tar.is_file():
        raise SystemExit("V8_PACKAGE_NOT_IN_PROGRESS")
    if package_progress.get("status") in ("SUCCEEDED", "ALL_OBJECTS_FULL_GET_VERIFIED", "PRESERVATION_COMPLETE"):
        raise SystemExit("V8_PACKAGE_ALREADY_COMPLETE_RECHECK")
    if any(review.get(k) is not False for k in ("campaign_admission", "deployment_authorized", "dispatch_authorized", "query_invoked")):
        raise SystemExit("RELEASE_SCOPE_FLAGS")

    free = terminal["free_bytes_after"]
    floor = terminal["floor_bytes"]
    note = f"""

{NOTE_ID}

Root-reviewed release action `7a9fb00bed0b4ac99859ef3baa6f6786` removed only the six cache copies in the pinned inventory (686,312,638 logical bytes) after rechecking current strict/native/source guards, each local hash/stat, existing full-GET receipts, and open handles. Root review `9a5c45f09c9043acbb7758f4ee513bea` and no-unlink preflight `da717580e1f64248a41c12b9ea34d71d` are recorded with the release sidecars and per-file intents under `{REL}/run-v1/`. The terminal reports {free:,} bytes free against the unchanged {floor:,}-byte floor; the floor is satisfied. Current native artifacts and protected source/toolchain/W paths were not released.

Preservation used the prior complete full-GET receipts plus the T7 raw-audit join. The optional refresh action `9c1c613c53904c0bafc5c09280085507` was cancelled with SIGTERM before any object completed: zero full objects and no verified body bytes. It is not presented as a fresh full-GET result; the incomplete attempt is retained under `{REL}/fresh-full-get-v1/`.

The V8 source package archive is materialized locally (105,896,037 bytes, SHA-256 `f9b1a2614e57a2375648fdfceb603a872dceaa4d49162e4885d03da24aa235a0`), but its S3 preservation progress remains `STARTED`; no upload/full-readback success is claimed in this checkpoint. No query was invoked, no deployment was authorized, and no reserve access occurred.
"""
    marker = NOTE_ID.encode()
    if contains_marker(JOURNAL, marker):
        raise SystemExit("JOURNAL_CHECKPOINT_ALREADY_PRESENT")
    with JOURNAL.open("a", encoding="utf-8") as f:
        f.write(note)
        f.flush()
        os.fsync(f.fileno())
    dfd = os.open(JOURNAL.parent, os.O_RDONLY)
    try:
        os.fsync(dfd)
    finally:
        os.close(dfd)
    receipt = {"schema": "readiness-input-cache-journal-checkpoint-v1", "status": "CANONICAL_JOURNAL_APPEND_SUCCEEDED",
               "journal_path": str(JOURNAL), "note_id": NOTE_ID, "note_sha256": digest(note.encode()),
               "release_terminal_sha256": digest((RUN / "terminal.json").read_bytes()),
               "root_review_sha256": digest(review_raw), "optional_refresh_status": cancel["status"],
               "v8_package_preservation_status": package_progress["status"], "campaign_admission": False,
               "deployment_authorized": False, "dispatch_authorized": False, "query_invoked": False}
    raw = (json.dumps(receipt, sort_keys=True, indent=2) + "\n").encode()
    fd = os.open(RECEIPT, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        view = memoryview(raw)
        while view:
            n = os.write(fd, view)
            if n <= 0:
                raise OSError("SHORT_WRITE")
            view = view[n:]
        os.fsync(fd)
    finally:
        os.close(fd)
    print(json.dumps({"status": receipt["status"], "receipt": str(RECEIPT), "note_sha256": receipt["note_sha256"]}, sort_keys=True))


if __name__ == "__main__":
    main()
