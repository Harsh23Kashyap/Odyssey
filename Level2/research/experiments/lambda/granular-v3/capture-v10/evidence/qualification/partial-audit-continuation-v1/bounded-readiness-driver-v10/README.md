# Pending V10 final readiness continuation

This separately versioned evidence driver preserves V9 and all failed/recovered attempts. It is not admitted. Every START counter is None and the new continuation review path/hash are PENDING_ROOT_REVIEW. Constructor refuses before campaign imports, network, ACK or dispatch. No final counters are inferred from a still-pending recovery.

The planned envelope is the final two cells, at mostone two-query batch. The existing global15,584/shared-readiness181/per-cell caps, frozen source/build/qualification, named-profile V2 audit tool, strict command attribution, prefix/delta/qualification checks, ACK cleanup and fullGET seam remain. If actual settled counts do not show38 accepted cells with exactlytwo left, this pending envelope cannot be finalized as-is.

## Root dependencies before any final pins

1. Finish recovery of existing worker777b21a0-ee55-475d-8f53-07f8cb675e5f without another worker Invoke. It must have exactlyone durable fully eligible OUTCOME, all eight flags true, no qualification errors and query/correctness success. Preserve earlier failed transport actions and all charges.
2. Settle every auditor dispatch. Empty session9e642acd-690d-4fa0-87b8-e2546e200e53 already has a closed zero-job terminal. Its original START fullGET field is null; do not invent it. Independent fresh START evidence is required alongside END/CLOSE fullGET verification.
3. Produce the recovered-worker machine audit with the unchanged named-profile V2 auto-terminal tool: original AUTO_TERMINAL_SESSIONS_AUDITED audit-terminal.json, including its saved per-session proofs/compatibility material. V10 runs original validate_nonreserve_session over actual dispatch/terminal/local fullGET bytes, validates CLOSE and current charged job assignments, exact query coverage and no side effects. A status-only JSON blob cannot satisfy this contract. The audit may cover1..2 qualified worker IDs including the recovered ID, across1..2 actual sessions.
4. Produce a ZERO_JOB_SESSION_FULLGET_AUDITED proof for the fixed empty session. The collector below downloads only START, END and CLOSE. Validation checks whole-object lengths/SHA/bucket/key/role coverage, source/code/runtime identity, START/END audit request agreement, all zero counts, zero registry assignments and END/CLOSE equality with original core fullGET metadata. START absence is explicitly recorded rather than filled into the old terminal.
5. Derive actual worker/session/shared/global/accepted counts after all recovery and cache registration have settled. Supply exact canonical recovered OUTCOME and empty-session terminal row hashes (SHA256 of the sorted compact JSON plus newline).
6. Create a new immutable root review based on continuation-review.pending.json, setting status ROOT_REVIEWED_V10_READINESS_BASELINE, exact START counters/context identities and the two original machine-proof paths/hashes. Pin that review in the versioned V10 source, preserving this pending source. Re-run tests, narrow independent review and actual preflight before dispatch. No active source/native/gate mutation is needed by this evidence-only successor.

## Empty-session collector recipe

The fixed S3-only collector uses V2's hash-pinned explicit configured-profile Session and STS account guard, never an ambient default client. It has no Lambda Invoke or ledger-write code path. Default operation is offline preflight. It permits a fresh START GET when original start_full_get=null, while retaining that original absence in the report. END/CLOSE use original VersionId or ETag conditions. It requires complete HTTP200 full-object responses,64KiB/object, and stores actual bytes plus the exact validator source bytes used.

From capture-v10, in the pinned offline Python environment:

```text
python evidence/qualification/partial-audit-continuation-v1/bounded-readiness-driver-v10/collect_empty_session.py --root . --output evidence/qualification/session-response-recovery-v1/zero-job-9e642acd-v1
python evidence/qualification/partial-audit-continuation-v1/bounded-readiness-driver-v10/collect_empty_session.py --root . --output evidence/qualification/session-response-recovery-v1/zero-job-9e642acd-v1 --apply
```

The second line is root's authorized read-only S3 recovery recipe, not a child execution claim. Existing output directories are not overwritten. Preserve failed partial collection directories and use a new unique destination for another collection. Collection does not depend on or unblock the still-pending worker by itself.

## Test evidence and limits

46 offline tests passeda5d25c8c42b846b59dec9ce2fa0fd49b. They preserve the41 V9 guards, require pending counters/proof before imports, exercise a genuine local V2 fullGET audit over saved nonreserve protocol bytes via FakeS3 and original strict scope, reject synthetic status blobs/client/session/query/hash/registry tampering, and test zero-job three-object collection with missing original START and bad/missing/nonzero/partial/assigned-job cases. Earlier shallow-proof acceptance was identified by independent review, removed, and retained as a negative regression.

Unit arithmetic uses explicitly documented historical/synthetic counts, never proposed live V10 counts. No child AWS call, ACK, gate mutation or dispatch occurred. Root's actual recovery/collection action receipts remain separate evidence and determine whether this candidate can be finalized.
