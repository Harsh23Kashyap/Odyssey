# Cross-capture historical payload duplicate census

- Capture UTC and per-path pair inventory: `census.json`.
- Exact indexes checked: `capture-v3` through `capture-v10/evidence/historical/v2/index.json`. Only v10 has an index; v3–v9 exact paths are absent.
- Capture-v10 index names 42 raw-ledger, normalized-metric, and source-object paths. Those 42 were matched only against the parent phase's canonical `evidence/historical/v2` index and exact `EXPORT-MANIFEST.json` payload rows; indexes and the rewritten export index/manifest themselves are excluded from the payload pairs.
- For all 42 paths, the SHA declarations agree across canonical index, capture-v10 index, and export manifest; current source/export/capture logical sizes agree. The base export receipt's path/size/SHA rows join all 42 manifest rows. This does not freshly hash current payload bodies; capture-v10's current bytes remain unverified in this census.
- The normalized metrics payload appears at three scoped paths: base canonical source, base export destination, and capture-v10 source. Each is 764,802,755 logical bytes and 764,805,120 allocated-block gauge with the same declared SHA-256 `2f8c8f6acac027dc644d8426fd84fdd5d0e9f7623d0e5baacf9a7f33cc5f7965`. All three have distinct inodes and `nlink=1`.
- Across 126 scoped path instances, 126 distinct device/inode pairs account for a combined `st_blocks*512` gauge of 2,960,080,896 bytes. This does not show whether APFS already shares extents or predict freed space after cloning.
- Mode, uid, gid, file flags, xattr names, and ACL entries match across all three copies for every path. Xattr values were not read. `mtime` differs for all 42 groups. Base `raw/confirmation.jsonl` has `nlink=10`; other scoped paths have `nlink=1`.
- Available-space sample from statvfs: 48,758,915,072 bytes; this is a time-sensitive gauge during live preservation work.

This is a metadata-reference census only. No payload body hash/read, xattr-value read, clone, link, replacement, delete, SDK, lease, or lock occurred. It does not approve APFS COW consolidation or predict a net free-space change.
