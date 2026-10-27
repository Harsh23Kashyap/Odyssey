# Independent review: bounded fault driver V1

**Disposition:** Conditional no-go for the reviewed package under the stated strict no-reserve-read constraint. The fault-specific offline path is otherwise consistent with the one-attempt evidence-only scope reviewed here. This is not operational admission.

**Scope:** Source and test review only. I did not call AWS, inspect reserve data, create an ACK, invoke a worker, or change active source, gates, or ledgers.

## Blocking finding

`Supervisor.snapshot()` calls the pinned production `controller.shared_budget_summary(self.root, cfg)` at `fault_supervisor.py:60`; the same helper is called after the worker at `:81`. The pinned implementation scans every configured block in `controller.py:938-959`. If a reserve ledger exists, it performs an integrity-only access check and then calls `_dispatch_count(path)` on that reserve ledger. `_dispatch_count` scans ledger records (`controller.py:829-840`). This reads reserve-ledger data despite the package's no-reserve-access claim and the review's explicit no-reserve-reading requirement. I did not test whether the reserve file exists or open it.

This needs a narrow correction or an explicit policy change before this package can receive a clean offline-staging review. Preserve the global/shared budget guarantees while deriving counts without opening reserve records, for example from an already-authorized frozen count receipt if the current campaign protocol provides one. Do not substitute an unverified guessed count.

## Other reviewed contracts

- **Pre-import gate baseline:** `baseline()` validates the fixed one-attempt / 16-cell limits, requires reviewer status, requires all readiness, platform-readiness, stress, platform-stress, calibration, platform-calibration, overhead, platform-overhead, deploy, and operator-mapping gate names, and validates case-specific allowed-error lists before `Supervisor.__init__` imports campaign/controller/archive modules. `snapshot()` checks the actual gate receipts before preflight or apply.
- **Fault catalog and cap:** the driver compares the frozen fault block definition to cap 1, 16 cells, zero conditioning, one retained result, and seed 3109, then compares the frozen order to `controller.cells(cfg, "faults")`. It chooses one unattempted cell, sends only `faults --limit 1`, and requires exactly one new dispatch/outcome delta.
- **V8 helper adapter:** the adapter pins the V8 helper SHA, changes only the exact attribution operation tuple in a private in-memory module, and wraps the child invocation with an exact faults-only argv guard. V8 source bytes remain unchanged.
- **Fault classification:** ordinary fault outcomes are checked by production `validate_fault_outcome`; the supplemental classifier binds case, request, outcome, resource spec, original identities, and allowed qualification errors, and requires `benchmark_eligible`/`benchmark_sample` false. The reference-hash mismatch is the only case allowed to alter the effective reference identity.
- **Expected partial trace:** trace-cap and sink-failure cases require the corresponding production fault predicate, `trace_complete == false`, durable full-byte verification, an incomplete trace proof, and matching END job counts and PARTIAL terminal status. Non-recorder cases require complete trace proofs and COMPLETED terminal status. The production `archive_auditor_session.validate_audit_result` is called for each fetched job result.
- **ACK ownership and accounting:** the ACK path checks for pre-existing unowned ACK state, creates the scoped review record and ACK under locks, and retires an owned ACK on success and tested exception/timeout/interruption/ambiguous/archive exits. The supervisor enforces session and job-budget deltas, no duplicate outcome, exact new fault charge, and unchanged protected non-fault ledgers. Baseline and pinned source hashes are checked before and after the slice; the analysis and fault ledgers are compared around archival.

## Tests and identities

Pinned offline test command:

```text
uv run --offline --python /opt/homebrew/opt/python@3.14/bin/python3.14 --with numpy==2.4.4 --with boto3==1.43.103 --with 'botocore[crt]==1.43.103' -- python -m unittest discover -s evidence/qualification/bounded-fault-driver-v1 -p 'test_*.py'
```

Result: **16 tests passed**. The tests use synthetic records and mocked S3/ACK fixtures; they do not prove AWS permissions, deployed failure behavior, or operational readiness. All 17 entries in `source-pins.json` matched their listed SHA-256 digests at review time.

Reviewed source identities:

| File | SHA-256 |
| --- | --- |
| `source-pins.json` | `aad60abe97dcf5ae04636748f25fe6193864fb380ddd79ccf62758ab13061519` |
| `fault_supervisor.py` | `0e71c01d40322428aef8e583273c6442dd2394c5b5031a163cf6325586109e54` |
| `fault_contract.py` | `df1748ed512445a432ebb27399e9f991b4d61a93047706f9a5911901d4c15706` |
| `fault_archive.py` | `37507cce85f99db174be1ad180602fec9b97dd9af96d9cec1f8b5a1cc08076c7` |
| `helper_adapter.py` | `196ae413bc51e8c80d2c192a64dc34309313cd17beb59df1355410abb70f3478` |
| `python/controller.py` | `848ed0823887cc01799d8091b61b404d24ac5d997205b966bd12d3025a4af912` |
| `python/campaign.py` | `4c079b41567c239d14dfeee5f6ea6cfebd042d463622e20758d3664452321fe1` |
| `python/archive_auditor_session.py` | `ab38188d57cefe120e9b5a9b47fd3f8af6d33b8fe0bdb04d75d9f6aa9ea453ee` |
