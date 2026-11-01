# Exact historical APFS COW consolidation candidate

SOURCE ONLY. No actual pair payload was hashed, cloned or replaced during authoring. No SDK, source installation, gate change or operational approval is included.

The fixed BASE is capture-v10.parent. The first pinned census selects exactly 53 canonical historical payloads and their existing BASE export copies. Optional `--include-capture-duplicates` adds exactly 42 census-bound capture-v10 historical copies, for 95 destinations. Original export manifest, successful original export action, and both historical indexes supply exact path/SHA/length lineage. Rewritten indexes and export manifests are excluded. Metadata-only lineage inspection is saved separately; it is not payload verification.

The libc clonefile ABI uses flags 13 (NOFOLLOW | ACL | NOFOLLOW_ANY). Unsupported cloning fails without copy or hardlink fallback. Each source stays at its original path and inode, with its nlink unchanged, including a source with nlink 10. Source read atime may advance and is recorded; the tool never restores or writes source metadata. Full source identity otherwise remains checked. Destination inode, ctime, birthtime and allocation may change explicitly. Destination old atime and mtime are restored after the last stage hash, then checked without another body read. Mode, uid/gid, flags, xattr VALUE hashes and full ACL entries must match before cloning and remain preserved afterward.

Prepare and apply hash every selected source and destination against the declared originals, with before/after identity checks. Apply repeats all checks, uses unique exclusive same-parent clone stages, fsync, and atomic same-destination replacement. This is a checkpoint under explicit operator quiescence, not an atomic snapshot or compare-and-swap against arbitrary writers. lsof and compiler checks plus a separate resource flock do not prove universal writer absence. The campaign lock is not borrowed or acquired. Distinct root review must explicitly confirm no other writers. Partial failure retains progress and stages and requires manual reconciliation; no blind retry, rollback or resume exists.

Protected context schema is exactly `{"semantics":"BYTE_IDENTITY_ONLY","refs":[{"root":"capture","ref":{"path":"...","sha256":"...","bytes":0}}],"absent":[{"root":"capture","path":"evidence/control/stop-resumed.json"}]}`. Roots may be capture or base. Current config, source freeze and build manifest, current gate documents and their native terminal receipts, STOP identity or explicit absence, and ACK absence are required. Root must independently review complete relevant protection coverage; this tool does not infer every historical input/output. Selected destination payloads cannot also be protected-context refs because a final protected hash would change their restored atime. Their exact body protection is supplied by pair/stage proof. If a required authority overlaps a selected destination, preparation refuses; do not silently omit an authority to bypass this condition. No sealed reserve or confirmation data namespace is accepted. Existing historical confirmation copies are integrity-only payloads, never parsed for scientific observations.

## Future commands

Run from capture-v10 with an exact JSON byte-reference for a separately reviewed protected context:

```sh
python3 -B evidence/qualification/historical-apfs-cow-consolidation-candidate-v2/cow.py --capture-root "$PWD" --protected-context-ref '<EXACT_CONTEXT_REF_JSON>' --prepare-plan evidence/qualification/historical-cow-plans/NEW_ID/plan.json --include-capture-duplicates
```

Preparation is a genuine native engineering-command action with bounded metadata inputs and all payload hashing inside its callback after STARTED. Its plan is not apply authority. The new root review must contain exact `status: ROOT_APPROVED_EXACT_HISTORICAL_APFS_COW_REPLACEMENT`, `tool_ref`, `plan_ref`, `prepare_action_terminal_ref`, and `no_other_writers_confirmed: true`. Apply joins genuine preparation STARTED/terminal, argv, current inputs and plan output membership:

```sh
python3 -B evidence/qualification/historical-apfs-cow-consolidation-candidate-v2/cow.py --capture-root "$PWD" --plan-ref '<EXACT_PLAN_REF_JSON>' --review-ref '<EXACT_ROOT_REVIEW_REF_JSON>' --transaction-relative evidence/qualification/historical-cow-transactions/NEW_ID
```

No actual plan or root review is issued here. Free space is measured before and after; no net gain or 48 GiB dispatch-admission promise is made. Both original source and destination paths remain available and independently writable after cloning.

## Tests

`python3 -B -Werror -m unittest discover -s evidence/qualification/historical-apfs-cow-consolidation-candidate-v2 -p 'test_*.py'`

Ten tiny real macOS APFS tests cover clone flags, independent writes, distinct inode, nlink-10 source preservation, exact replacement metadata, xattr values, nonempty ACL, corruption, replacement failure preserving originals, symlink/path refusal and fixed lineage parsing. Tests do not open the actual selected payloads. Native prepare/apply action and actual full protected context integration remain unrun and require independent source review before operational use.

V2 narrow correction: roots validates the existing exact canonical directory and every ancestor directly. File safe() still rejects dot/empty paths. V1 and its failed actual preparation remain immutable. Added metadata-only actual root and real no-args CLI regression; no preparation callback or payload work occurs.
