# Other host debug cache metadata audit

Metadata only. No candidate body reads/hashes, compression, deletion, lsof, SDK or lock. Current running five-scope plan was not changed.

| Other directory relative to Edinburgh root | Eligible files | Allocated bytes |
|---|---:|---:|
| Level2/research/experiments/lambda/granular-v3/capture-v3/crates/granular-trace/target/debug | 36 | 56,008,704 |
| Level2/research/experiments/lambda/granular-v3/capture-v9/crates/granular-trace/target/debug | 24 | 52,604,928 |
| Level2/research/experiments/lambda/granular-v3/cloudwatch-only-v1/crates/granular-trace/target/debug | 24 | 43,208,704 |
| Level2/research/experiments/lambda/granular-v3/cloudwatch-only-v1/target/debug | 194 | 1,392,504,832 |
| Level2/research/experiments/lambda/granular-v3/cloudwatch-only-v2/crates/granular-trace/target/debug | 26 | 63,201,280 |
| Level2/research/experiments/lambda/granular-v3/crates/granular-trace/target/debug | 78 | 143,704,064 |
| Level2/tpch-benchmark/target/debug | 234 | 4,425,072,640 |

Total 616 files / 6,176,305,152 allocated bytes. These are uncompressed regular owned nlink1 flags0 files256KiB..256MiB, not a prediction of recoverable space.

Current capture freeze live/archive path membership has zero overlap. That is a limited path-metadata check, not exhaustive historical proof/qualification/stat compatibility. Before extension, exact scopes require separate reviewed tool change, full-byte/stat/liveness plan and protected-context binding. Compression changes inode/ctime/flags even when every logical byte/path is preserved. No release directories were scanned or admitted. No direct target/debug directories found beneath .implementation with the stated pruning; architecture-specific nested target layouts are not covered.

- No file bodies hashed/read; current freeze JSON read only as path metadata.
- No lsof/compiler checks/fullbody stability proof; not an apply plan.
- Excluded currentfive compression scopes, release, symlinks and protected-named namespaces.
- Historical proof/build/qualification references not exhaustively scanned; inode/flags/stat seals may change despite same bytes.
- Directory discovery does not descend target/cargo-target bodies except direct debug subtree; architecture-specific nested targets not included.
- .implementation walked with same pruning; no direct target/debug found there.
