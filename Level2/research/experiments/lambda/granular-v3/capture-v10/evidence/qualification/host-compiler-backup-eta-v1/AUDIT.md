# Host compiler gzip backup ETA analysis

Captured UTC: 2026-11-01T18:41:35.149779+00:00. Scope is the active main host compiler gzip backup only.

- DONE receipts parsed: 311; valid timing and encoded-byte proofs: 311; invalid/missing fields: 0.
- Verified completion bytes: 80,130,611; aggregate encode/PUT/GET-decode durations: 3.3s / 224.2s / 354.3s.
- Benchmark identity matches keyed by source path (encoded bytes and SHA256): 314.
- Adjacent STARTED mtime cycles eligible: 310; missing pair: 1; excluded nonpositive UTC wall intervals: 0.
- Remaining based on approved benchmark population: 1,332 objects, 1,440,977,446 encoded bytes.
- Fit choice: both; estimated remaining 5549.2s (92.5m) conditional on the cycle model.
- Cycle observed min/median/p90/max: 1.12/1.73/3.96/12.35s.

This is a coarse conditional estimate, not a guarantee. Filesystem UTC mtimes are not monotonic clocks and per-object durations omit queueing/scheduling differences. Benchmark is local gzip evidence, not network throughput. No assertion of overall archive completion or original-file deletion. No full-research ETA.
