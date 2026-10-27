# Bounded readiness V7

Evidence-only continuation candidate. V6 and its failed terminal are preserved unchanged. Two workers completed successfully; the V6 child failed later while closing auditor session ae812e30-e50a-489e-a9c7-8c71a257f80f because its HTTP invocation response was absent despite positive END evidence. Root recovered that already dispatched session using existing S3-only reconciliation, action ae9dc538ffc74a0fa2e6184f7b0e9049. No worker was repeated.

V7 expects actual settled baseline30 accepted,40 worker dispatch/outcomes,13 analysis dispatch/outcomes,771 combined attempts and141 shared readiness attempts. It permits at mostfive two-query batches for the10 remaining cells. Global15,584 and shared readiness181 ceilings are unchanged.

V7 pins the ORIGINAL root-reconciled terminal evidence SHA3a3a11de766ef150ad3a4a44af306a5082f7366f0b8563b46ad2caaae69c7de2. Every code/preflight check requires exactlyone matching analysis dispatch and outcome, their evidence path/hash, validate_terminal_proofs plus strict validate_nonreserve_session and exact coverage of worker IDs adace5ad-5727-4ffc-81ef-85443f0fe1e9 and b8731b38-cc9b-4662-9518-9b2c3f368d0c. It uses the root-reconciled schema without inventing HTTP200, ExecutedVersion or SessionClient auto-terminal fields. The pending version was preserved under review-originals; pending recovery SHA fails closed before imports, ACK or dispatch.

All V6 command attribution, ownership/ACK cleanup, ledger/cap/qualification, cache-pause and independent fullGET guards remain. Native worker/controller/gates remain unchanged. Actual preflight must validate the post-reconciliation counters before owner dispatch.

Using the project's pinned offline Python environment from capture-v10:

```text
python evidence/qualification/partial-audit-continuation-v1/bounded-readiness-driver-v7/run_bounded_readiness.py --root . --qualification-sha b182e10d3c58dca4109062d92820a5a7df91d9e2f7ff6061a6b67dbd242c0b79 --preflight
python evidence/qualification/partial-audit-continuation-v1/bounded-readiness-driver-v7/run_bounded_readiness.py --root . --qualification-sha b182e10d3c58dca4109062d92820a5a7df91d9e2f7ff6061a6b67dbd242c0b79 --apply
```

These are owner recipes, not execution receipts. Operational admission requires passing actual preflight, independent review, available disk/authentication and no pending query/session. This child performed no AWS/ACK/gate/dispatch action.
