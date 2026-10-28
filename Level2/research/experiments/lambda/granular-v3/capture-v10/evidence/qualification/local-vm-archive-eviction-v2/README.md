# Mixed service-proof cache eviction v2

Pending root and peer review. Old v1 remains unchanged. Default command:

```sh
PYTHONDONTWRITEBYTECODE=1 python3 evidence/qualification/local-vm-archive-eviction-v2/evict_archives.py
```

Root reviews the complete actual plan after all first-three whole-object and last-two chunk/index service receipts exist; only then add `--apply`. No network operation is performed. All five archive bytes/identities and old restore pointers are checked. Chunk metadata includes exact remote index and ordered part refs; actual local slices are rehashed against each part, then original whole archive hash remains mandatory. Per-part request IDs are validated in their durable receipts, not the stable reconstruction index.

Fresh durable remote restoration pointers retain the full index/proofs before the fixed local compressed caches are unlinked. All original local pointers and receipts remain. Restore requires verifying downloaded part/index/compressed hashes and original decompressed image hashes. Service checksums are never represented as independent GET or whole-archive HEAD proof for chunked storage.

Synthetic tests only; no actual preflight, eviction or AWS was run by the author.

Actual root outcome: the full local/remote representation preflight d83b37aa6c7b4140ab66b60a6f635ac9 and fixed-five eviction fbb6ca764c8b4dcc9407cd75b7642743 both succeeded. Durable terminal evidence is evidence/build/inactive-vm-local-archives-r1/remote-cache-eviction-v2-result.json. Do not rerun --apply against already-evicted caches; retained restoration pointers are the current authority.
