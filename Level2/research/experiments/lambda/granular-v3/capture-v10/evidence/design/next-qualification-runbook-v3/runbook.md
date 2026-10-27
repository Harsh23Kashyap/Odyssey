# Next qualification runbook v3

Status: READ_ONLY_SOURCE_AND_CONFIG_REVIEW. No command in this runbook was dispatched by its preparation. The live readiness driver remains root-owned. Historical runbook v2 is preserved.

## Current immutable context

| Identity | SHA-256 |
|---|---|
| Campaign configuration | 68d26e8c6a005fe9054bf40c4bb4b0dccb923c082979c867f2401735563e43da |
| V13 controller source freeze | bf7c78815a37e115bbedc0e4fcdcd6f24dbbe5765788024dce50cfa57202d1c3 |
| V13 identical-worker build | 8477bc91b3273d51cb53e59d1f54ce8ea4ea0fda4eddc2064b85773f846db283 |
| Issued local qualification | b182e10d3c58dca4109062d92820a5a7df91d9e2f7ff6061a6b67dbd242c0b79 |
| Auditor binding | 7a77b389f8dce2522ba6285fe997ba22d0cb12cfc272e7404fd0da2f6c2147ff |
| Native deployed source generation | 8e9c080bdedb0feed15c9400cd94d2e94f19cda382f839e90c15acccd2489f4f |
| Native deployed build | 223b10ea12568c382b55c5ee08c471abd0ba25364c66916b037688c1d6cf90f8 |

The native generation is reused through the reviewed identical-runtime controller bridge. Local qualification is not main-campaign admission. No running PID is frozen into this document: check the actual process handle before acting.

## Execution environment

Work from the capture-v10 root. Use the pinned environment already used for campaign commands:

```sh
uv run --offline --python /opt/homebrew/opt/python@3.14/bin/python3.14 \
  --with numpy==2.4.4 --with boto3==1.43.103 --with 'botocore[crt]==1.43.103' \
  -- python python/campaign.py <command and arguments>
```

Campaign commands create their own durable action receipts. Supervisor scripts should use record_command.py. Do not chain capture phases on process exit alone. Before any new bounded capture, settle all worker/auditor dispatches, verify current gate/source/budget identities, verify the disk/cache guard, and create a fresh exact-scope reviewed ACK through the root-owned supervisor. Retire that ACK on every exit. An ACK from V5 readiness is not next-block approval.

## Sequential commands after terminal readiness

| Step | Arguments after campaign.py | Required state |
|---:|---|---|
| 1 | `platform --block readiness` | All 40 readiness cells complete, no pending charges, stable terminal readiness ledger and current readiness gate |
| 2 | `operator-mapping` | Current readiness gate; execute after platform-readiness for this sequence; source-pinned native mapping inputs |
| 3 | `stress --limit 1` | Current deploy/launch gates and readiness gate; fresh stress-only bounded supervisor/ACK |
| 4 | `platform --block stress` | Stress terminal with no unknown cap-exhausted cell or unresolved dispatch |
| 5 | `calibration --limit 2` | Current deploy/launch/readiness gates; fresh bounded calibration scope |
| 6 | `platform --block calibration` | Calibration terminal and stable ledger |
| 7 | `overhead --limit 2` | Current deploy/launch/readiness gates; fresh bounded overhead scope |
| 8 | `platform --block overhead` | All 320 treatment cells terminal with complete feasibility accounting |
| 9 | `faults --limit 2` | Current deploy/launch/readiness gates; fresh bounded controlled-fault scope |
| 10 | `platform --block faults` | All 16 cases have required controlled-failure validation; stable ledger |
| 11 | `qualification` | Current readiness/stress/calibration/overhead/faults and all five platform gates, plus operator-mapping |
| 12 | `auxiliary --limit 2` | Qualification gate and normal current launch/deploy gates; separate bounded scope |
| 13 | `platform --block auxiliary` | Auxiliary terminal and stable ledger |

The one-attempt stress slice is an engineering supervision choice within the unchanged caps, allowing review of low-memory failures before another attempt; the CLI also supports positive integer limits. It is not a new resource/attempt allowance. Repeat capture slices only after inspecting their typed results and confirming settlement. PARTIAL permits another reviewed slice; STOP_REQUESTED, PAUSED_LOCAL_ARCHIVE_CACHE, recorder/auditor failures or transport ambiguity require their specific recovery. No blind retries. Platform collection writes a gate only when platform_gate_eligible is true, the ledger stayed stable, and the full block is terminal.

## Attempt accounting — local controls differ from shared ceilings

| Block | Cells | Local per-cell cap | Local mathematical maximum | Shared allocation | Historical charges at R10 adoption | Fresh capacity before new local block |
|---|---:|---:|---:|---:|---:|---:|
| Readiness | 40 | 2, with existing cell-specific approvals 6/4/4 | Base 80; overrides do not override shared/global caps | 181 | 101 | 80 |
| Stress | 16 | 2 | 32 | 51 | 19 | 32 |
| Calibration | 48 | 8 | 384 | 634 | 250 | 384 |
| Overhead | 320 | 8 | 2,560 | 2,291 | 348 | 1,943 |
| Faults | 16 | 1 | 16 | 16 | 0 | 16 |
| Auxiliary | 124 | 8 | 992 | 992 | 0 | 992 |

The live shared budget, not this historical-adoption column, determines remaining capacity. Readiness is already in progress. The four later qualification block ledgers had zero local dispatches/outcomes at this review; do not assume that remains true later.

The approved engineering reallocation is pinned by evidence/decisions/r10-within-global-reallocation-proposed.json (075ee4fa0727bb19540b8e02f809181829dfedc629cba3384afa58b8712aaa41). It preserves all charges and the global 15,584 combined dispatch ceiling, moves 269 allocation slots from overhead to calibration/stress, and leaves 1,943 fresh overhead attempts after 348 historical charges. Allocation totals are subordinate ceilings, not additional spending authorization. Auditor session invokes also consume the same global ceiling and have a separate 1,536-session cap; job assignments are separate from invokes. No failures are refunded.

## Qualification and failure semantics

Stress may establish FEASIBLE_COMPLETE with an eligible success or CONFIRMED_INFEASIBLE_IN_CAPTURE only under the existing terminal-state rule: cap exhausted with at least two current-generation terminal outcomes, all explicit resource-failure categories, identity/failure-identity and platform joins complete. Missing trace, cleanup failure, correctness mismatch or ambiguity is not proof of SQL infeasibility. Unknown exhausted cells block stress qualification.

Qualification additionally validates current trace/resource identities, zero denied worker fixed-heap allocations, exact declared direct Parquet instrumentation boundaries, readiness preinvoke-plan parity and complete overhead feasibility accounting. Preferred instrumentation-overhead median/p95 targets remain reportable goals, not automatic rejection gates. A successful local receipt does not imply this broader gate passed.

Discovery/model selection remain separate later work. Auxiliary platform evidence must precede model freeze. Reserve commands, data and timing inspection are outside this runbook.
