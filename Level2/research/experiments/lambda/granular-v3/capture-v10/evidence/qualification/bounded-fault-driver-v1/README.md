# Pending bounded fault supervisor

**Evidence-only, not operationally admitted.** `baseline.pending.json` rejects before production imports, helper construction, ACK creation or network. Root must review exact prerequisite gates, source/config/order/build/deployment identities, budgets/counters and case-specific qualification-error sets before any `--apply`.

Files:

- `fault_supervisor.py`: one worker attempt for one previously unattempted production fault cell; no automatic retry, phase advance, gate creation or main admission. Requires readiness/platform-readiness, stress/platform-stress, calibration/platform-calibration, overhead/platform-overhead, deploy and operator-mapping gates plus exact frozen pins. These predecessor gates are mandatory under the approved execution sequence.
- `helper_adapter.py`: verifies immutable V8 driver SHA `99bb82e4b27ed66e476536cf2f9792d7cf19d799eec33eb09c7e970fa11d62ae`. Loads a private module and recompiles only the exact reviewed attribution function with the sole operation tuple changed from readiness/stress/render-journal to faults. Adds an outer exact `campaign.py --root ROOT faults --limit 1` guard. V8 bytes are never changed. ACK/CLI methods remain the pinned original. This deliberate in-memory adaptation needs independent review before an operational baseline.
- `budget_adapter.py`: pins current controller source and privately reuses its exact combined-budget function with only the reserve-count branch replaced. A missing reserve ledger contributes exactly zero; an existing reserve ledger or symlink in any related campaign root stops before any reserve file or access-audit read/write. All non-reserve, analysis-session and shared-allocation accounting stays unchanged. This package cannot proceed once a reserve exists without a separately reviewed no-read budget design.
- `fault_contract.py`: production `validate_fault_outcome` remains authoritative. Ordinary flags are preserved. Expected early failures, query-success/correctness-failure, and recorder-incomplete outcomes are distinct. Original source identities must match the request; only the source-backed reference-hash fault may change the effective reference hash to zeroes. Exact allowed qualification errors are supplied by the reviewed baseline, never inferred from arbitrary observed failures.
- `fault_archive.py`: S3 GET-only verification of at most two newly charged, already terminal analysis sessions, with 16 MiB/object, 128 MiB total, 120 s cooperative deadline. START/END/CLOSE are conditionally fetched using original full-GET identities; every object is saved whole and hashed. Jobs/results are bound to original manifest hashes, requests, worker source identities and pinned production `validate_audit_result`. Expected trace faults must have fully verified durable bytes plus INCOMPLETE trace status; parser ERROR, NOT_RUN, incomplete byte proof, wrong block/source, count mismatch or unsettled session stops for recovery. No analysis ledger rows are appended.

## Exact intended workload

Eight frozen cases × N1/N2, Q6/SF1/10,240 MB, one dispatch per cell, global fault allocation 16. The production shuffled catalog and detailed semantics are in `../../design/fault-campaign-admission-v1/`. Input corruption is rejected by checksum verification before decoding; storage guard is not natural ENOSPC; sink failure is not proof of an AWS outage. Every verdict is `benchmark_sample=false`.

## Local evidence

The tests use actual production `controller.cells`, `validate_fault_outcome`, pinned V8 ACK methods and actual archive result validation. Mock full slices exercise correctness mismatch, trace cap, sink failure, wrong expected outcome and ambiguous transport. ACK fixtures cover exception, timeout, interruption, ambiguous failure, post-create failure, archive failure and unowned ACK preservation. Wire fixtures distinguish complete and byte-verified expected partial captures, reject wrong source/request/block/counts and refuse partial byte proof or parser error.

These are local fixtures, not cloud fault measurements. No real fault invocation, AWS call, operational baseline or ACK was produced during implementation.

## Future invocation, after independent review and root baseline freeze

```text
python fault_supervisor.py --root ABSOLUTE_CAPTURE_ROOT --baseline ROOT_REVIEWED_BASELINE --baseline-sha EXACT_SHA
python fault_supervisor.py --root ABSOLUTE_CAPTURE_ROOT --baseline ROOT_REVIEWED_BASELINE --baseline-sha EXACT_SHA --apply
```

The first command is local preflight. The second can dispatch exactly one fault attempt and requires a fresh reviewed baseline for any subsequent slice. A missing HTTP response, missing terminal, zero-progress cache hold, timeout or ambiguous transport stops; it never retries the worker. All attempts remain charged. The owned ACK is retired before archival checks and also across exceptions. Absent non-fault ledgers must stay absent.

## Review boundaries and remaining work

Root must independently review this package, record the local test receipt, and supply a real baseline after predecessor gates pass. The baseline needs exact per-case expected qualification-error sets; they are intentionally unset. Deliberately incomplete trace behavior must match actual frozen recorder failure reasons and the production server's partial-result schema. If a controlled failure prevents sufficient archived bytes or terminal evidence, preserve the failed/incomplete case and perform evidence-only recovery; do not manufacture a passing fault or exceed its one-attempt cap.

`source-pins.json` records this package and actual production-source identities. The baseline must include all Python files in this package and the required native/config/gate identity references. The pending package never opens reserve files, modifies source/config or creates gates.
