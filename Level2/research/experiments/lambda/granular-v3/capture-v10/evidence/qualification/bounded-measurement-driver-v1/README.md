# Pending eight-attempt calibration / overhead supervisor

Status: evidence-only implementation candidate; **not admitted for cloud execution**. Both phase baseline manifests are `PENDING_ROOT_REVIEW`, with no reviewer, counters or file-pin map. Constructor validates this state before helper imports, campaign imports, ACK creation or network. No AWS calls, operational ACK writes, active source changes or gates were performed by this implementation.

## Scope and engineering rationale

The default reviewed batch invokes unchanged `campaign.py calibration --limit 8` or `campaign.py overhead --limit 8` once. Eight means worker attempts, including conditioning, excluded and failed runs. Production CellState determines frozen-order cell traversal and requires two conditioning plus three retained successes per cell, cap8. A batch can cross cells or retain no samples. Historical dispatches remain charged; generation-eligible IDs determine which outcomes satisfy conditioning. Real process/lifecycle observations govern resets. No native source, runtime, configuration or existing V8 file is edited.

The snapshot requires40 feasible-complete readiness cells, all current capture/deploy/readiness/platform/operator/stress gates, plus calibration/platform-calibration before overhead. It binds configuration, orders/storage guards, source/build/canonical and every package file to a future reviewed baseline. Shared allocations remain634 calibration and2,291 overhead inclusive of historical charges; actual remaining budgets determine a final reduced batch allowance. Global15,584 and auditor1,536 remain. One batch reserves conservative headroom for at mostone session dispatch per worker attempt and stops on any larger actual delta.

`measurement_adapter.py` is an exact source copy of reviewed V8 driver99bb82e4b27ed66e476536cf2f9792d7cf19d799eec33eb09c7e970fa11d62ae with only two documented changes in `adapter.diff`: exact campaign-operation recognition adds calibration/overhead, and standalone main refuses to run. Attribution otherwise validates exact child/wrapper stdout and immutable receipt bindings. Reviewed ACK methods are reused unchanged through an owner object; the legacy driver's readiness constructor/run loop are never called. Root V8 source bytes are hash-pinned independently. Adapter import is delayed until a reviewed baseline passes validation.

The owned phase ACK is bound to actual batch review and stop hash, created under locks and retired across success, interruption, failed CLI or pause. Existing core ACK validation does not enforce the extra phase/limit fields: exact single-supervisor argv, source pins, caps, ledger guards and cleanup provide that scope. This package does not claim a new core sandbox.

## Records, treatment and failure semantics

Non-target nonreserve ledgers preserve both existence and exact bytes. Target and analysis ledgers are append-only prefixes. New dispatch/terminal IDs are unique, paired and consumed sequentially through production CellState, including conditionings and exclusions. An independent full replay must yield the same process, conditioning, retained, pending, dispatch count and completion. A terminal already-complete/exhausted block returns a safe NOOP before creating a run directory/ACK/CLI.

Each new outcome must bind to its exact request hash and block/cell/attempt identities and retain an archive-index identity in the batch report. Resource failures remain archived exclusions with separate failure/platform identity. Their saved archive-completeness values are preserved rather than forced true. Recorder, correctness, cleanup/unknown or transport issues stop for recovery. Cache holds preserve actual dispatches and never automatically retry SQL. Every new session consumes the actual combined budget. No prior attempt is refunded or replaced.

Off treatment is an explicit exception to a full-trace requirement. The code recomputes frozen `qualification.qualify` for eligible outcomes: an overhead-off row can have `trace_complete=false` and a null collector-complete field when not required, while still being benchmark eligible. It does not modify those values. An identical on row with false trace fails. Calibration uses the actual `fetch_only` request mode rather than demanding query-plan work that was never run.

## Full-object proof seam and explicit limit

`audit_measurement_sessions.py` adapts the reviewed stress audit by an explicit configured phase restricted to calibration or overhead, actual target ledger/block checks and bounds1..8 queries/sessions. It uses the pinned generic fullGET verifier plus source/request/ledger supplemental checks; no synthetic block remapping or edited evidence. Each complete session preserves exact source/runtime/code identity, START/END request IDs, full-object lengths/hashes/order, actual phase manifests and local row hashes. Rotated complete sessions are audited by actual assignments, not one-session-per-query assumptions. Off/resource attempts can legitimately require no session.

**Partial or empty sessions are explicitly recovery-required, not accepted as successful-job evidence.** Their raw core terminal/registry evidence remains visible; this candidate stops before claiming a batch complete. The complete-session auditor requires positive job counts and must not be weakened to accept empty or partial evidence. A separate reviewed fullGET recovery validator for such states is still required before this candidate could automatically continue past them. This is a documented admission limitation, not a claim that those protocols were fully implemented or tested. Existing queries must be reconciled, never rerun to obtain a convenient session shape.

## Offline validation actually executed

-8 tests passed initial action529343f926c046eda72ad0ee3fdfd4dc.
-9 tests passed after phase-specific source/request/hash/role/terminal proof regression, actiona2f6741034ac4ae5bdd1014f5e302e02.
-9 tests passed after exact request/outcome identity and archive-reference hardening, action156b6178f9064a92a6659afe2572878f.

Coverage includes actual production off qualification with false trace/null collector; actual CellState five-success completion, process-reset rejection and attempt cap; exact adapted phase attribution versus disallowed discovery; phase auditor adverse source/request/block/hash/order/duplicate terminal; a synthetic full8-attempt slice spanning five off and three on observations with real CellState and ACK retirement; transport, recorder, correctness and cache pauses without a second invocation; absent protected ledgers; duplicate application prevention; pending manifests and terminal NOOP. FullGET network calls are mocked in the synthetic full batch. This is not a deployed campaign result.

Final13-test suite passed f6391723b10a4a99aaba993d52284914 after post-audit protected/source/baseline tamper checks and honest RESOURCE_FAILURE_RECORDED naming. Added actual audit_plan through pinned reconciler FakeS3 for both phases (two jobs,seven objects), valid/missing/tampered/wrong-phase cases, plus actual off no-session/no-network. Added owned ACK KeyboardInterrupt, cleanup-failure fallback preserving primary exception, and existing unowned ACK preservation. These are synthetic protocol objects; the audit result validator fixture supplies a stored validated payload, while all downloaded-byte, session/request/ledger/hash checks run through actual code.

Independent review found no blocking defect for the pending evidence package and reran13 tests; see independent-review.final.json. It is not operational admission.

## Admission work left

Independent review must inspect the package and frozen adapter diff. Add strict partial/empty session fullGET handling, or retain explicit recovery stops with an owner-approved bounded recovery workflow. Freeze source identities/test receipts and current40-readiness/platform/stress prerequisites, actual settled counters, stop hash and all required file pins in a fresh baseline manifest. Recheck source identity and budget/session bounds. Run default read-only preflight, then only root may explicitly invoke `--apply`. No new native qualification is implied by evidence-only supervisor changes, but no existing runtime gate is bypassed.

The CLI is `measurement_supervisor.py --root <capture-root> --baseline <reviewed-phase-json> --baseline-sha <actual-sha>`; omitting `--apply` is preflight. The supplied pending JSONs intentionally cannot execute. One reviewed batch is executed per admitted invocation; a fresh actual settled baseline is required for the next batch, not a new permission or reset of per-cell caps.
