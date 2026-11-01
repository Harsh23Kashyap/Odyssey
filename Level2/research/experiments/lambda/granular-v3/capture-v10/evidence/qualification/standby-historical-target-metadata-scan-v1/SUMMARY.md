# Standby compiler-intermediate metadata scan

- Capture UTC: 2026-11-01T21:17:08.488521+00:00 to 2026-11-01T21:17:10.363332+00:00
- Scope: `evidence/build/output-role-candidate/a796dff3405a03e1bb96571604716621f306135f97da89aa98d93b5a7c4b1482/attempt-1/cargo-target` only
- Target metadata population: 4816 regular files; 872,066,639 logical bytes; 886,378,496 allocated bytes.
- Eligible after path/inode/source/gate/protected exclusions: 1362
- Selected within 1 GiB allocated cap: 1362 files, 520,511,488 allocated bytes
- Candidate suffixes: `.rlib`, `.rmeta`, `.o`; regular, current-user-owned, non-executable, nlink=1, flags=0, 0<size<=256 MiB
- Excluded counts: `{"build_ref_text": 0, "linked_or_executable_or_flags": 0, "not_regular_or_not_owned": 0, "oversize_or_empty": 0, "path_or_inode_excluded": 0, "symlink_or_unsafe": 0, "wrong_suffix": 3454}`

Metadata-only standby list: [candidates.json](candidates.json). Selected payloads were not opened or hashed; no liveness check, SDK, lock, delete, preservation or approval occurred. Allocated bytes do not guarantee reclaimed space. Use only if a fresh post-main-reclaim free-space measurement still misses the guard, and only after fresh independent source/liveness/capacity review. This list is neither an archive closure nor reclaim authority.
