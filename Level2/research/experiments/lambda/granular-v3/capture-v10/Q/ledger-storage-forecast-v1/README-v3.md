# Ledger and control-metadata storage snapshot

Captured 2026-11-08T04:36:06.682448+00:00 from the local capture-v10 tree. This is a bounded read-only snapshot, not an archive, cleanup, or compression operation.

## Observed bytes

The four raw JSONL ledgers total **181,669,108 logical bytes** and **182,042,624 allocated bytes** across 4 files. `overhead.jsonl` is 19,249,476 logical / 19,619,840 allocated bytes, with 36 outcomes and 36 dispatches in this snapshot. The orders directory has 13 files (183,693 logical / 208,896 allocated bytes); config has 18 files (11,215,112 / 11,264,000). The captured calibration platform bundle has 7,838 files (17,280,399 logical / 40,480,768 allocated bytes), including raw/status evidence as well as its index. Exact per-file inventories and hashes for raw ledgers, orders, and config are in `storage-observation-v3.json`.

## Closed-ledger forecast

At the observed mean serialized DISPATCH plus OUTCOME sizes, 1,600 paired rows would be about **855,532,267 bytes (0.856 GB decimal)**. This is an estimate from one current overhead snapshot, not a measured final ledger size; it excludes resolution rows, action receipts, other ledgers, and unusually large outcomes.

## Compression capability

The Data volume reports APFS. `ditto --hfsCompression` is documented for APFS/HFS+ destinations that support filesystem compression. The sampled ledgers have no `com.apple.decmpfs` extended attribute, and their allocated byte counts are close to logical size. This establishes that no such compression is currently visible on the samples; it does not establish that a compressed replacement will save a particular amount. No compression/copy test was run and no files were changed. Any later trial should use a separate temporary copy and compare full SHA, mode, timestamps, xattrs, and allocation before a reviewed same-path replacement.

**Limits:** ledger sizes are an observed snapshot, not a guarantee that writers have stopped. No cleanup, compression, gate change, or scientific-data change was performed.
