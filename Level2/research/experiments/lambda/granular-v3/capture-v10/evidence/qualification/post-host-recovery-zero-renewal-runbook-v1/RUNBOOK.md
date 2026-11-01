# After host-cache preservation: zero-dispatch gate renewal sequence

Source-only command/dependency map; no campaign command, gate, SDK, lock, or data was executed/read for this runbook. Root remains executor. This does not create root approvals or assert admission.

## Entry condition

Wait for active preservation action `320d64309df042f198873228762ec6a9` to settle. Require its genuine successful native terminal and independently reviewed preservation proof before considering any distinct reclaim operation. Then measure available bytes on the capture filesystem and require the actual guard `>=51,539,607,552` bytes (48 GiB). The last journaled post-147-reclaim measurement, `49,957,240,832` bytes, was below that floor; it is historical and does not establish current space. Preservation completion alone is not a free-space measurement or source deletion authority. Never start campaign work while the preservation process remains live.

## Prerequisites to recheck after the space gate

Use current genuine gate receipts and source context; do not repeat a command just to mint a receipt if the existing receipt remains valid. The zero-renewal V5 preparer requires current `references`, `verify-local`, `freeze-source`, `build`, `inputs`, `input-heads`, `forecast`, `deploy`, `readiness`, `stress`, `platform-readiness`, `platform-stress`, and `operator-mapping`; it pins all these actual refs, the STOP, calibration ledger/order, source/runtime files, and the retained calibration RuntimeContext. If an upstream gate is stale, use its ordinary reviewed renewal first (prepare/references/verify-local/freeze/build-reuse; current forecast/input proofs; deploy). Do not assume free space makes stale source or runtime proofs current.

The deployment join must include the real retained calibration runtime index and current controller bridge. If the existing deploy output does not satisfy the zero-tool's `fresh_deploy_required`, stop for the reviewed calibration-runtime adoption route; do not substitute an old generic deploy receipt or create a replacement function/layer. The exact adoption candidate is `calibration-runtime-deploy-adoption-candidate-v3`; it requires its own independent source/subject review and exact root review.

## Zero-dispatch renewal order

Use the already prepared and root-reviewed V4 pins/review for readiness and stress, provided the bound V4 tool/pins/source/runtime refs are still byte-identical and the fresh offline inspection plus retained-calibration deploy join pass. V4's `prepare_pins()` binds split source/runtime context and direct Python modules but does not bind gate receipts, STOP, or the calibration ledger; therefore a successful readiness gate renewal does not stale the V4 subject needed for stress. The prior V4 apply failed with native state `PAUSED_LOCAL_ARCHIVE_CACHE` and zero new attempts, so it did not renew the gate. A later apply must run a fresh inspection and genuine native callback; the old failure is not a success receipt. The recorded V4 root review is scoped to readiness/stress and exact pins/tool, and its review says fresh successful offline inspection and the exact retained calibration deployment are required before execution.

Use V5 only for calibration. Its additive pin set binds the original STOP, calibration ledger/order and 13 prerequisite gate JSON/receipt pairs; V5 also validates the exact 47-complete/37-carried/one-exhausted epoch. Since its pins include gate receipts, any gate renewal after V5 preparation invalidates those pins. Prepare V5 pins only after readiness/stress, platform-readiness/platform-stress, operator mapping, and other listed prerequisites are at their intended current state. Both V4 and V5 retain query/Invoke/session-start/dispatch append guards, ordinary campaign lock and reserve metadata-only absence guard. Validation can still do bounded configuration/archive SDK reads; zero dispatch is not zero SDK.

For V4, use the existing actual reviewed pins/review (do not copy to V5 or mint substitute hashes). Re-run its read-only inspection after cache recovery; apply only if it reports the exact zero-work cohort and fresh retained calibration deployment. V4 pins are source/runtime-bound, not gate-bound, so they may be reused for stress after a successful readiness renewal as long as the V4 pin equality check still passes. If source/runtime refs changed, V4 refuses; stop and require a separately reviewed successor. For V5 calibration, save exact `--prepare-pins` JSON stdout under a new unique path in the V5 namespace, hash it, obtain an exact tool/pins review, and run preflight before apply. Commands are templates, not approvals:

```sh
# Readiness zero-work renewal
python -B evidence/qualification/calibration-epoch-zero-dispatch-renewal-v4/renew_zero.py --block readiness --pins evidence/qualification/calibration-zero-renewal-subjects-v4/actual-seven-op-1/pins.json --pins-sha 0c72ba7e2f2093a35f400061e13f49fa4d89137eff45dc7a72b5e7d50906dd38
python -B evidence/qualification/calibration-epoch-zero-dispatch-renewal-v4/renew_zero.py --block readiness --pins evidence/qualification/calibration-zero-renewal-subjects-v4/actual-seven-op-1/pins.json --pins-sha 0c72ba7e2f2093a35f400061e13f49fa4d89137eff45dc7a72b5e7d50906dd38 --apply --review evidence/qualification/calibration-zero-renewal-subjects-v4/actual-seven-op-1/root-review.json

# After readiness gate succeeds: collect actual readiness platform evidence,
# then renew operator mapping from the current readiness export.
python -B python/campaign.py platform --root . --block readiness
python -B python/campaign.py operator-mapping --root .

# Refresh pins/review after readiness/platform/operator receipts changed.
python -B evidence/qualification/calibration-epoch-zero-dispatch-renewal-v4/renew_zero.py --block stress --pins evidence/qualification/calibration-zero-renewal-subjects-v4/actual-seven-op-1/pins.json --pins-sha 0c72ba7e2f2093a35f400061e13f49fa4d89137eff45dc7a72b5e7d50906dd38
python -B evidence/qualification/calibration-epoch-zero-dispatch-renewal-v4/renew_zero.py --block stress --pins evidence/qualification/calibration-zero-renewal-subjects-v4/actual-seven-op-1/pins.json --pins-sha 0c72ba7e2f2093a35f400061e13f49fa4d89137eff45dc7a72b5e7d50906dd38 --apply --review evidence/qualification/calibration-zero-renewal-subjects-v4/actual-seven-op-1/root-review.json
python -B python/campaign.py platform --root . --block stress

# Prepare fresh V5 calibration pins only after all 13 prerequisite gates are current.
python -B evidence/qualification/calibration-epoch-zero-dispatch-renewal-v5/renew_zero.py --prepare-pins
python -B evidence/qualification/calibration-epoch-zero-dispatch-renewal-v5/renew_zero.py --block calibration --pins ACTUAL_PINS --pins-sha ACTUAL_SHA
python -B evidence/qualification/calibration-epoch-zero-dispatch-renewal-v5/renew_zero.py --block calibration --pins ACTUAL_PINS --pins-sha ACTUAL_SHA --apply --review ACTUAL_REVIEW
python -B python/campaign.py platform --root . --block calibration
```

For real operations, use the already qualified pinned `uv run --offline` Python 3.14 / NumPy 2.4.4 / boto3+botocore 1.43.103 environment and the approved action recorder. V4 can retain the same actual reviewed pins only while its source/runtime equality check passes; its review is limited to readiness/stress. V5 calibration pins include gate receipts and must be newly prepared/reviewed after readiness, stress, platform, or operator gate changes. If V5 preparation rejects a required gate as stale, stop and renew that upstream gate through its ordinary reviewed route first.

V5 calibration zero-work criteria are exact for the retained epoch: 48 cells, 47 complete, 37 carried, one exhausted Q6-sf1-m3072-n1 cell at cap 8 with two retained observations, calibration ledger 265 DISPATCH / 263 OUTCOME / 2 RESOLUTION, and CLOSED auditor closure. It persists the actual native result before checking eligibility. Any new attempt, pending work, unknown failure, changed carry/count/STOP/ACK, cache pause, nonclosed audit, or ledger delta fails and must not create a gate. `CAPTURE_COMPLETE` here is an operational stop, not 48 scientifically complete cells.

## Qualification boundary and pilot ambiguity

After readiness, stress, and calibration renewals, `qualification` is still blocked until overhead and faults are captured and each has its ordinary platform gate. Existing `overhead-fault-bounded-resume-candidate-v3/RUNBOOK.md` is a separately reviewed, bounded-query path for those blocks; its exact subject, limit, STOP/ACK transaction, and root review must be current before any measured attempt. Do not run an arbitrary `--limit 1` as a guessed pilot.

Installed `python/campaign.py qualification` is a non-dispatch analysis gate, not a qualification-pilot command. It requires current block+platform gates for readiness, stress, calibration, overhead, faults, plus operator-mapping; it validates trace identity, telemetry memory/heap, parity, overhead/feasibility and admission supplements. There is no separate reviewed “qualification pilot” CLI in the inspected runbooks. If pilot means a bounded overhead/fault measurement, use only a separately prepared and reviewed bounded-resume subject. The first qualification command is only after all required gates are genuine:

```sh
python -B python/campaign.py qualification --root .
```

No successful gate, pilot, admission, or scientific qualification is implied by these instructions.

## Evidence anchors

- Canonical `../ENGINEERING-JOURNAL.md`: last recorded V4 preservation action 320d started; 48-GiB threshold and preservation/reclaim separation.
- `minimal-v6-postinstall-renewal-runbook-v1/RUNBOOK.md`: pinned interpreter, existing prerequisite gate sequence, V4 zero-readiness/stress sequence and later qualification boundary; use V5 where calibration renewal is required.
- `calibration-epoch-zero-dispatch-renewal-v4/renew_zero.py` plus `calibration-zero-renewal-subjects-v4/actual-seven-op-1/root-review.json`: actual readiness/stress scope, source/runtime-only pins, failed cache-paused readiness apply (no gate success), and reuse conditions.
- `calibration-epoch-zero-dispatch-renewal-v5/README.md` and `renew_zero.py`: calibration-only delta, exact 13 prerequisite gates, STOP/calibration ledger binding, root-reviewed pins, epoch counters and required post-calibration platform gate.
- `calibration-runtime-deploy-adoption-candidate-v3/README.md`: exact retained calibration index/current bridge deploy readback route if the current deploy receipt fails the V5 join.
- `post-seven-op-renewal-runbook-audit-v1/RUNBOOK.md`: platform/readiness/stress/operator dependency and overhead/fault/qualification gates.

Unresolved at execution time: current V4 preservation terminal and review; fresh measured free-space value; current gate/source/runtime receipt validity; actual deploy bridge/index join; actual V5 pins and separate reviews; ordinary platform outputs; reviewed overhead/fault scope; all future native results.
