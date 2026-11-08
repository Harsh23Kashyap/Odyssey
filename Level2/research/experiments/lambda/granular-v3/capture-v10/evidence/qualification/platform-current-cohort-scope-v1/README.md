# Calibration platform-scope diagnosis (read-only)

This note reconstructs the recorded index at `evidence/platform/calibration/e24d9127dfd945d7b31ed1c550785f90/index.json` from its local telemetry/status objects and the frozen calibration ledger. It does not write or revise a gate, make a cloud request, access reserve, or issue admission. See `reconstruction-v1.json` for the exact SHA-256/byte refs and computed joins.

## Recorded cause

The captured index is `7c5d1891a0db0936fba0ba005d6cb4a17a4e85adb49078a8c91790322fe396fe` and binds ledger `4f8fd21a34545870d0076a4363ce3c523ab1e6a605d67692f7d7fb40ff95bcc4`. Its binding has no `calibration_epoch`, so `platform_logs.collect` uses the normal `platform_completeness_scope` fallback. That fallback computes report completeness across every join and environment completeness across every status row (`python/platform_logs.py:120-151`); the current report/runtime cohort does not restrict these two checks. The index therefore records `current_cohort_platform_complete=false` and `all_recorded_platform_complete=false`.

In this capture the historical unknown request `9a538fe3-9ff1-4a94-9c04-08c21a48120c` is still `REQUEST_ID_UNKNOWN`, and the typed pre-send row `3af82a01-85e5-4f77-bb33-972a9ce63214` is still `NOT_APPLICABLE_PROVEN_PRESEND`. Those classifications are retained and neither should be turned into a successful report. The failed extension environment `440e1fb8-788c-4f04-b339-dca4e3770187` maps to historical rows only: the exact attempt IDs are in the JSON result. None belongs to the current set.

The current cohort contains 261 attempts. Reconstructed current evidence has 261 runtimeDone-complete rows, current REPORT status counts `{"JOINED": 261, "NOT_APPLICABLE_PROVEN_PRESEND": 0, "REQUEST_ID_UNKNOWN": 0}`, 52 associated environments, and no current associated environment with a failed integrity status. `candidate_current_platform_complete` is only a diagnostic recomputation; it is not a gate result.

## Existing route and limits

`platform_logs.collect` selects the epoch-specific adapter only when `ledger_binding.calibration_epoch` is present (`python/platform_logs.py:411-427`). `controller.calibration_epoch_requested` currently returns false for campaign `lambda-granular-v3-capture-r10` (`python/controller.py:30-34`), so the presence of static epoch policy files does not activate that route. The runtime binding review is `BOUNDED_GO_FOR_PINNED_CALIBRATION_RUNTIME_NOT_CLOUD_ADMISSION` with `cloud_admission=False`; it is not itself permission to enable the epoch route. The strict loader also rechecks current source/build and normal gates (`python/calibration_epoch_runtime.py:32-58`, `python/calibration_epoch_admission.py:90-144`).

The principled source-candidate direction is to scope current REPORT, runtimeDone, and environment-integrity checks by the normal reviewed deployment cohort, using exact per-attempt environment attribution. Preserve the full index, `all_recorded_platform_complete=false`, the unknown attempt's charge and exclusion, and every historical incompleteness. Current missing reports/runtimeDone, logsDropped, missing/conflicting attribution, or an unhealthy current environment must still prevent current platform completeness. Do not add an ID-specific waiver. `platform_completeness_scope` is shared across blocks, so this current-vs-historical distinction should be evaluated for later main blocks too; actual current failures remain blocking.

## Source references

The `source_refs` array in the JSON pins controller, collector, epoch adapter/loader/binding, campaign config, ledger, and index bytes. Relevant code locations: `python/platform_logs.py:50-74`, `:120-151`, `:411-427`; `python/controller.py:30-40`, `:480-516`; `python/calibration_epoch_admission.py:90-144`; `python/calibration_epoch_runtime.py:32-58`.

**Evidence limit:** this artifact records source inspection and local reconstruction only. It is not a gate, scientific qualification, accepted model dataset, epoch admission, or permission to dispatch.
