# Final independent review: bounded fault driver V1

**Disposition:** GO for offline pending-package staging only. The prior conditional no-go is superseded by this review of the no-reserve-read correction. This is not operational admission, and the pending baseline remains pending.

**Scope:** Source review and pinned offline tests. No AWS calls or reserve-ledger content reads. No ACK creation, worker invocation, or active-source, gate, or ledger changes.

## Reserve-read correction

`budget_adapter.py` pins `python/controller.py` at SHA-256 `848ed0823887cc01799d8091b61b404d24ac5d997205b966bd12d3025a4af912`, verifies that the original `shared_budget_summary` contains exactly one expected reserve branch, and privately compiles a copy changing only that branch. For every related campaign root, an existing reserve path or symlink stops with `RESERVE_LEDGER_EXISTS_NO_READ_BUDGET_REVIEW_REQUIRED` before `assert_readable`, `_dispatch_count`, or the related-reserve access-audit append. An absent reserve path contributes zero. The remaining controller function, including non-reserve counts, analysis-session counts, and shared allocations, is reused unchanged. `fault_supervisor.py` calls this pinned adapter before and after the worker slice.

`test_fault_budget.py` uses a synthetic temporary reserve ledger. It patches `_dispatch_count`, `assert_readable`, and `append_jsonl` to fail if called; the existing-ledger fixture stops with no count call, while the absent-ledger fixture preserves the expected non-reserve and session totals. I did not inspect or probe any real reserve path.

## Ambiguous transport and no retry

The strengthened ambiguous fixture appends a charged fault `DISPATCH` before simulating a transport error and leaves the terminal missing. It verifies one `_invoke`, a pending dispatch with no outcome, no archive audit, and that a repeated `apply()` does not produce a second invocation. The production `snapshot()` separately refuses any unsettled dispatch (`FAULT_UNSETTLED_OR_DUPLICATE_TERMINAL`); a changed/new baseline also cannot accept mismatched dispatch/outcome counters. The fixture's second call uses the same supervisor object and is rejected by the existing run directory before reaching `snapshot()`, so the direct fresh-process recovery path is enforced by source but not isolated in that fixture.

## Other reviewed contracts

- The baseline is required to be root-reviewed and settled; the fixed one-attempt/cell limits and all readiness, platform-readiness, stress, platform-stress, calibration, platform-calibration, overhead, platform-overhead, deploy, and operator-mapping gate names are checked before production imports. Actual gate receipts are required during snapshot.
- The driver checks the frozen fault block definition against 16 cells, cap 1, zero conditioning, one retained result, and seed 3109; it checks the order against production `controller.cells`, chooses one unattempted cell, and invokes only `faults --limit 1` through a private, SHA-pinned V8 helper adaptation.
- Fault classification binds request, case, outcome, resource specification, original identities, and allowed qualification errors; the production fault validator remains authoritative. Outcomes remain ineligible and unreported as benchmark samples.
- Partial trace cases require expected recorder failure reasons, `trace_complete == false`, a fully byte-verified archive, the actual production archive result validator, incomplete trace status, and consistent PARTIAL terminal counts. Complete cases require complete trace proof and COMPLETED terminal status.
- Owned ACK cleanup covers success and the tested exception, timeout, interruption, ambiguous transport, post-create, and archive failure paths; an existing unowned ACK is preserved. The supervisor verifies charge/session/job deltas, protected non-fault ledgers, and baseline/source pins before and after archival.

## Offline tests and identity checks

Command run:

```text
uv run --offline --python /opt/homebrew/opt/python@3.14/bin/python3.14 --with numpy==2.4.4 --with boto3==1.43.103 --with 'botocore[crt]==1.43.103' -- python -m unittest discover -s evidence/qualification/bounded-fault-driver-v1 -p 'test_*.py'
```

Result: **17 tests passed**. All 22 files listed in the current `source-pins.json` matched their SHA-256 digests at review time. These are local fixtures and source checks; they do not validate AWS credentials, cloud permissions, deployed fault behavior, or operational gates.

Reviewed primary identities:

| File | SHA-256 |
| --- | --- |
| `budget_adapter.py` | `5b46860d7b3eae542f2c5d93b35cdc4a4cea38f81771de2d6588c704d1c2b4e1` |
| `fault_supervisor.py` | `b9d87db705f435f2d9fc896518f0fcffa5f908f3608024f055063173fcc8a1f4` |
| `test_fault_budget.py` | `80c48db3c3646bc24d7081df7ac7701a397276d9a0e6548278eb948ebc3c4ec5` |
| `test_fault_supervisor.py` | `f2925fe797e900a11945c22c4d11f377b84a3ce8f7c6f8dfb38ba1c1f566d669` |
| `source-pins.json` | `6c46b031802925be354ad108294c8f61efeef8959f65e1a49694d8f4f343a475` |

No pending baseline was promoted or applied. Operational use still requires all actual predecessor gates, exact reviewed pins/counters/error sets, and a root-approved frozen baseline.
