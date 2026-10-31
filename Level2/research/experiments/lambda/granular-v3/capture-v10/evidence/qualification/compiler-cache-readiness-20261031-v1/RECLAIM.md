# Exact incremental-cache reclamation transaction

The original `inventory.json` remains unchanged at SHA-256
`269ca4c5ead216e31fcd3d07be8456e08d64ca35d1a78c1acc18ddb3ab0c040d`.
`reclaim.py` defaults to read-only verification of its exact 339 selected compiler
cache files. This package has not been applied by its author.

The production CLI fixes the inventory hash, expected project-owned target,
selection count and three permitted `.bin` basenames. It verifies the referenced
source freeze and rejects any selected source path. It rejects symlinks at every
ancestor, extra links, changed inode/device/size/mtime/ctime/hash, duplicate paths
or inodes, and any live compiler/linker process. All lock files, directories,
executables, libraries, build archives and scientific evidence stay untouched.

Root apply requires a separate actual bounded review with:

```json
{
  "status": "BOUNDED_GO_FOR_EXACT_COMPILER_INCREMENTAL_CACHE_RECLAMATION",
  "inventory_ref": {"path": "ABSOLUTE_INVENTORY_PATH", "bytes": 0, "sha256": "ACTUAL_SHA"},
  "tool_ref": {"path": "ABSOLUTE_RECLAIM_PY_PATH", "bytes": 0, "sha256": "ACTUAL_SHA"},
  "apply_authorized": true,
  "cloud_admission": false
}
```

The example is a schema, not an approval. Review paths, lengths and hashes must
be the real values produced by the independent review. Root runs:

```text
python3 -B reclaim.py
python3 -B reclaim.py --apply --review /absolute/actual-review.json --review-sha256 ACTUAL_REVIEW_SHA256
```

The apply path takes an exclusive nonblocking transaction lock. It fsyncs a
hash-bound global intent before unlinking anything, then a per-file started
record before each removal. Directory descriptors are opened component by
component with `O_NOFOLLOW`. Each file is opened without following a symlink,
hashed and identity checked. Immediately before unlink, the tool checks live
processes again, validates both the open descriptor and the directory entry, and
unlinks through that parent descriptor. It fsyncs the parent before writing the
per-file completion record. Only the exact named `.bin` files are removed.

Resume uses the same inventory/tool/review identities and durable intents.
A missing file is accepted only when its exact global and per-file intent exist.
A crash after unlink but before completion is reported as absence after intent,
not falsely reported as an independently observed unlink. Reappearing files,
tampered progress or changed identities fail closed. Failures/interruption leave
separate records. No old intent or failed state is overwritten.

The final receipt saves before/after free space and checks the unchanged 48.5 GiB
build guard. It does not guarantee APFS will reclaim every allocated block. A
repeat of a completed transaction preserves the original receipt and reports
current free space separately. A dry-run writes no transaction state.

Twelve isolated temporary-directory tests cover dry-run, exact removal with
unselected lock/binary retention, crash/resume, missing paths without intent,
invalid review, changed data/source, path links, compiler arrival immediately
before unlink, tampered progress and reappearing paths. The actual production
339-file dry-run also passed with zero unlinks before this final source revision;
root should rerun the final revision through the action recorder before apply.
