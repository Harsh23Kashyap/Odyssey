# Inactive overhead platform correction and exact accounting proposal

The active collector is unchanged. No file in this directory issues an admission
gate, invokes Lambda, modifies attempt charges, or accesses reserve evidence.

## Evidence

- Failed capture: `41c89d92a1314603a329039600dbc380`.
- Terminal action: `21ee53ec0d3348ba978208d28952f293`, FAILED.
- All 19,777 global listed objects and 5,128 grouped telemetry objects downloaded.
- Local replay verified the SHA256 filenames of all 24,905 object files.
- Two requests have runtime events in one extension-process UUID and a late OOM
  REPORT in another. Extension startup generates a new UUID on every process start.
- Current cohort: 1,704 attempts; all 948 retained measurements have runtime
  completion coverage and passing recorded qualification fields.
- Ten excluded terminal failures lack complete runtime evidence: five OOMs and
  five extension crashes. They remain excluded, charged, and platform-incomplete.
- Four retained rows from historical generations have only ledger qualification
  flags checked by this audit; no historical platform-completion claim is made.

`retained-cohort-and-exact-failure-accounting-v2.json` clarifies the current versus
historical scope of the preserved v1 audit. Use v2 for review.

## Validation

From the capture root, using the qualified controller Python:

```sh
PYTHONPATH=python:tests:Q/platform-extension-process-attribution-v1 python -m unittest test_process_attribution test_failure_accounting -v
```

The candidate's 38-test platform regression result is preserved separately in
`platform-regression-validation-v1.json`. That run aliases `platform_logs` to the
inactive candidate within the test process only. It does not change active files.
The exact failure-accounting validator rejects changed populations, row mutations,
retained-cohort promotion, duplicate rows, and missing rows.

## Pending decision and continuation

The exact amendment is `exact-overhead-failure-accounting-amendment-proposal-v1.json`.
Recovery and unavailable-cell approvals do not alone authorize a new platform
admission rule. The owner's answer is pending; elapsed time is not approval.

If approved, preserve the exact answer and proposal hash, then complete source
integration, review, ordinary source/build qualification, affected gate rebinding,
and the normal collector/qualification workflow. Preserve raw platform completeness
as false for the ten failures. Require full evidence for all other current attempts.
Any new gap must block; the proposal grants no future exceptions.

If declined, retain the current gate requirement and investigate admissible
evidence recovery. Do not rerun failed benchmark attempts merely to replace gaps.

The full project remains incomplete: auxiliary measurement, discovery, fitting and
freeze, confirmation, reserve integrity capture without inspection, archive closure,
offline model replay, reporting, and cleanup remain in the approved plan.
