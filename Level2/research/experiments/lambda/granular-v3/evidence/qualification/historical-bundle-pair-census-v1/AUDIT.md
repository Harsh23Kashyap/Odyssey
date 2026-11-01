# Historical export source/destination metadata pair census

- Capture UTC: see `census.json`.
- Exact evidence scope: the 53 payload members listed by the canonical `evidence/historical-import/EXPORT-MANIFEST.json`, paired with their paths in canonical `evidence/historical/v2/`. The rewritten `index.json` and export manifest are excluded from payload pairs.
- Manifest path/size/SHA declarations match the recorded successful action output references for all 53 payload pairs. Every source and destination exists as a regular file with the declared size; no payload bytes were read or rehashed.
- Pair logical size sum: 1,085,982,193 bytes. `st_blocks*512` gauges are 1,086,091,264 bytes on each side (2,172,182,528 combined). This is an allocation gauge only, not an APFS clone savings or free-space estimate.
- Source and destination are on the same device (16777230), but all 53 pairs have distinct inodes, consistent with independent copies. Every destination has `nlink=1`; source `raw/confirmation.jsonl` has `nlink=10`, and the other 52 source files have `nlink=1`.
- Mode, uid, gid, file flags, xattr-name lists, and ACL entries match for all 53 pairs. Xattr values were not read or hashed. No ACL entry differences were observed.
- `mtime`, `ctime`, and birthtime differ for every pair. This is expected from the copied destination creation history, but means a future clone sourced from the canonical original would not automatically preserve the existing destination timestamps. `inode` and `ctime` are expected to change for a replacement clone; required metadata preservation needs an explicit reviewed rule.
- Fresh `statvfs` available-space sample at census time: 48,794,550,272 bytes. It is a time-sensitive gauge while preservation work is live.

The result identifies metadata to account for in any separately reviewed APFS clone plan. It does not authorize cloning, replacement, linking, deletion, or an inference about net free space. No mutation, clone, SDK call, lease, or lock occurred.
