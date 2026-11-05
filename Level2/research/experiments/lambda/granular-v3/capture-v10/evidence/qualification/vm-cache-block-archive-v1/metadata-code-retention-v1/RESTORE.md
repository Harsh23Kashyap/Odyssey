# VM cache metadata/code retention package

This package preserves the source inventory and reconstruction receipt, pinned decoder and archive build/test sources, S3 archive and metadata preservation scripts, and successful full-readback proofs. It excludes the 1,106,058,838-byte VM archive, 4,144,103,424-byte decoded scratch block, and all 35 VM source files.

## Verify and restore

1. Verify archive SHA-256 and byte count using the descriptor. Accept only unique regular-file members listed by both manifest and audit; reject links, absolute paths, parent traversal, and reserve paths.
2. Verify each member's length, SHA-256, and mode. Restore the seven retained source evidence/code files to their original repository paths with exact bytes and recorded modes.
3. Keep VM source files in their original qcow2 format and paths from the inventory. The inventory records source hashes, sizes, modes, uid/gid, inode, device, mtime, link count, and allocation metadata. It does not map backing chains. Before any separate VM restore, resolve backing-file dependencies and restore backing images before dependent overlays. Do not flatten, convert, or blindly extract reconstructed VM content into the source tree.
4. A VM-byte restoration is a separate operation requiring per-file path, size, and SHA-256 verification against the verified reconstruction. This packet does not authorize source eviction, VM execution, campaign admission, or Lambda invocation.

Package creation requires the successful full remote reconstruction proof for the exact archive, all 35 streams, and 63,234 unique blocks.