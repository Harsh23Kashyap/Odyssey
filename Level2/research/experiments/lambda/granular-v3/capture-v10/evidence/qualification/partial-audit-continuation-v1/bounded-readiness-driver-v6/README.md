# Bounded readiness continuation V6

Evidence-only successor to V5. No frozen worker/controller/source gate changes. This package does not dispatch unless its explicit `--apply` path is invoked by the owning engineer after review.

V5 run ea09523e-4515-4d83-8f09-76bb4e90c684 completed two correct fully qualified cells and closed its auditor. Its supervisor subsequently stopped because it attributed unrelated concurrent engineering receipts to the child command. V5 artifacts remain unchanged. V6 starts from 28 accepted cells, 38 worker dispatch/outcomes, 12 auditor dispatch/outcomes, 768 combined attempts and 139 shared readiness attempts. It permits at most six two-cell batches for the 12 remaining cells, within unchanged ceilings. The recovered batch's independent full-object S3 audit is hash-pinned; completed SQL is not repeated.

The command's complete stdout JSON stream identifies the fresh child and DNS wrapper. Exact operation, arguments, working directory, source input identity, action IDs, time boundaries, status/result and wrapper terminal envelope must agree with their immutable receipts. Render-journal explicitly has no child action, matching the current CLI early return. Concurrent global directory additions are retained as `concurrent_action_ids`; they do not determine child success. Missing/malformed/forged/replayed actual child evidence remains fatal. All original ledger, budget, gate, ACK ownership and full-object auditing checks remain.

Local verification is offline only. `test_action_attribution.py` includes an actual archived V5 stdout regression and synthetic adverse cases. The inherited suites exercise batch limits, ACK cleanup, cache holds, qualification and audit guards. No claim is made that this supervisor has run a new Lambda query.

Commands from the capture-v10 root, using the pinned offline environment:

```text
python evidence/qualification/partial-audit-continuation-v1/bounded-readiness-driver-v6/run_bounded_readiness.py --root . --qualification-sha b182e10d3c58dca4109062d92820a5a7df91d9e2f7ff6061a6b67dbd242c0b79 --preflight
python evidence/qualification/partial-audit-continuation-v1/bounded-readiness-driver-v6/run_bounded_readiness.py --root . --qualification-sha b182e10d3c58dca4109062d92820a5a7df91d9e2f7ff6061a6b67dbd242c0b79 --apply
```

The second command is a recipe, not an execution receipt. Operational DNS/authentication and local storage prerequisites remain mandatory; a zero-dispatch cache hold stops for recovery rather than silently retrying queries.
