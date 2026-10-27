# Dedicated sealed reserve capture — staged, not admitted

This package is separate from all ordinary phase supervisors and transport wrappers. It must never be launched through generic record_command or the generic transport entrypoint: their parent action duration and command logs can disclose reserved workload timing even when the inner campaign action is sealed.

No actual reserve ledger, artifact, trace, timing or log was opened or created in developing/testing this package. Tests create only isolated synthetic temporary roots. No AWS calls or active-source/gate edits occurred. admission.pending.json is intentionally nonrunnable.

## Future reviewed interface

Direct invocation only: `python sealed_capture.py --root <capture> --admission <reviewed-final-admission> --admission-sha <actual-sha> [--apply]`. Default validates admission/source hashes only and labels that limited check; it is not a gate-complete campaign preflight. Apply imports the source-pinned ordinary campaign/controller after admission checks and validates all named current prerequisites, including frozen model, confirmation, confirmation platform and report. Root must independently review this candidate and actual final admission before any use.

The exact reserve policy is 160 configurations, two conditioning successes, ten retained warm successes and a 24-attempt cap per cell. One admission permits 1–8 new attempts and a finite reviewed auditor-session allowance; both query and session dispatches remain charged to the original shared 15,584 ceiling. The core controller and CellState retain all workload/retry/cohort/failure semantics. A pending worker or auditor session blocks further invocation. There is no invocation retry loop or automatic resume after a failed slice.

## Sealing boundary

All normal campaign stdout, stderr, OS file descriptors 1/2 (including preexisting logging handlers and inherited subprocess streams), DNS metadata, read-only Lambda metadata, traceback details, acknowledgement retirement bytes and log indexes go under a newly created `evidence/sealed-reserve/capture-control/<id>/` path. Original per-attempt controller timing files already use sealed attempt directories. The dedicated launcher does not call the generic wrapper or record its ordinary elapsed time. The original inner `campaign.main reserve` uses its existing sealed action receipt logic.

Public terminal output and the dedicated public result contain only PASS/FAIL, booleans, counts and cryptographic hashes. Original error text, duration, billing, target values, operator values and timing aggregates are never emitted. The raw log-index document remains sealed; its public SHA is opaque. No unseal receipt is generated and no reserve-consumption marker is written. This is a procedural workflow boundary, not cryptographic protection against the owner deliberately opening private files.

Machine integrity reads create nonconsuming access receipts containing mode, opaque path/proof/source hashes and counts/status only. The sealed auditor wrapper requires the core SessionClient's sealed mode, exact reserve namespace and INTEGRITY_ONLY mode. The original pinned SessionClient performs its actual schema, object-byte/full-GET and trace identity validation; its private proof is retained only through sealed logs/attempt evidence. Public audit summaries contain counts/hashes/flags. The capture does not export or fit any reserve observation.

A reviewed phase-only ACK is created only when the original stop request is present and its hash matches the admission. It is retired on success, exception or KeyboardInterrupt; changed/unowned ACKs are never deleted. The ordinary stop and gate controls are not weakened. Native paused/cache/recorder states are observed directly from the original dispatch result and cause a failed slice rather than a false success.

## Tests and limits

Eight synthetic tests passed action a91e4194966a4152969ccb3a0c95c3c6. Tests exercise private Python and raw descriptor output, sanitized public count/hash envelopes, owned/unowned ACK cleanup including KeyboardInterrupt, no blind retry, unresolved-worker refusal, exact auditor mode/namespace, native recorder pause refusal, pending admission before protected access, and actual production CellState conditioning2/retained10/cap24 behavior.

Campaign/SDK/session objects and gate receipts are mocked in supervisor tests; no Lambda, S3 full-GET or actual reserve namespace was used. Core SessionClient wire/full-GET validation remains delegated to its already qualified implementation; operational integration of this dedicated wrapper is not yet proven. The supervisor does not claim a new independent S3 root audit. Such qualification must use synthetic protocol objects first, then an explicitly reviewed final capture admission after the real confirmation report exists.

## Integration and final admission still required

1. Independent review of sealing, source pins, controls and synthetic coverage. Do not widen generic phase adapters for reserve.
2. Add immutable final admission pins for every relevant source/config/build/canonical/sidecar, all named gate files and their terminal receipts, frozen model bytes/hash, fixed reserve order, nonreserve ledgers and exact shared/current accounting. No real baseline was prepared here.
3. Qualify the dedicated integrity-only session/control path against synthetic full-GET protocol fixtures and failure/rotation cases, including public log leakage inspection. Strengthen any integration defect before admitting cloud work.
4. Verify one controller owns the campaign. Ordinary campaign locking remains active during each invocation slice. Root must ensure no other phase/controller is active while the scoped ACK exists.
5. Review each finite slice's actual admission and source/ledger/counter identities; capture only under this dedicated sealed launcher. On failure, reconcile the same original attempt through an equally sealed integrity-only recovery path—do not use an ordinary recovery tool that exposes timing values.
6. After reserve capture, collect platform evidence through a separately reviewed sealed platform-only command. The normal core collector already writes reserve indexes/raw data to sealed paths and issues a safe inner receipt; its outer launcher still needs this dedicated sealing policy. This package currently implements capture slices only, not that follow-up command or final closure.
7. Final completion must assess feasible/infeasible/missing counts and archive integrity without exposing any cell duration, error score or billing data. Keep the reserve unopened for future explicit frozen-candidate evaluation. No automatic unseal or model evaluation is included.
