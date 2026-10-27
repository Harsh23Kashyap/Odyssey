# Bounded stress continuation supervisor — design only

No executable stress driver, ACK, gate mutation, AWS request or dispatch is produced by this design. It is a proposed evidence-only supervisor around the unchanged campaign CLI. Do not modify frozen controller/worker source for routine supervision.

## Admission baseline to freeze after readiness

Require terminal 40-cell readiness and current platform-readiness and operator-mapping in the intended runbook order. Re-read and pin actual V13 source/build/canonical/sidecar, required gate records and terminal receipts, published deployment bridge, complete settled worker/auditor ledgers, global/shared counts, stress order hash and cell definitions. The exact baseline is pending the live readiness completion; do not copy V5's 26/36/11/765/137 values as if they still applied. Pending fields must fail closed before any ACK or CLI call.

Use only the 16 frozen stress cells (Q1/Q6/Q9/Q18, SF1/SF10, N1/N2, memory1,769 MB), conditioning0, retained1, cap2. Shared stress allocation51 includes19 historical charges, leaving32 fresh capacity before local stress starts. Global remaining capacity must also cover auditor session invokes. The expected successful path is16 worker attempts;32 is a ceiling, not a target or permission to retry an unknown failure.

## Real ACK policy and scope enforcement

The actual controller stop_requested() checks campaign, stop operation/reason, and an acknowledgement with operation RESUME_AFTER_REVIEW and exact stop-request SHA. It does not itself enforce block, batch size, source/build hash or planned cells. Therefore the supervisor must enforce the stronger exact stress-only scope before/after the call; a generic ACK is not sufficient safety.

Create a unique review receipt per slice, binding current source/build/qualification/deploy/order/ledger hashes, exact next eligible cell, local/shared/global counts, positive attempt limit1 and explicit no-main/no-other-block scope. Write STARTED/review before ACK. ACK binds the review path/hash and existing stop SHA. Create it exclusively under campaign/shared locks, check controller accepts it, and own it only for that exact slice. Use V5's reviewed exception-safe cleanup: preserve exact ACK bytes in content-hash history and remove active permission on success, CLI error, KeyboardInterrupt, logging failure, or archive failure. Never overwrite another process's ACK. No controller callback may require the same lock while it is held by a blocking supervisor.

## One invocation per reviewed slice

Invoke the normal campaign.py stress --limit1 through the existing DNS-only adapter/command recorder. No HTTP/Invoke retry is added. The CLI remains the single dispatcher and all normal budget, storage, lifecycle and source checks remain authoritative. One-attempt slices make a low-memory error individually reviewable. A total of at most32 new stress dispatches is permitted by local caps, but actual remaining shared/global headroom may be lower. Stop at the first ambiguous/unsettled result or unexpected instrumentation failure; do not loop on process exit0.

After the call retires its ACK, prove original worker/auditor ledger byte prefixes are unchanged, exactly the expected new records were appended, no other block ledger changed, no duplicate/orphan outcome exists and every charged analysis session is terminal. A zero-attempt PAUSED_LOCAL_ARCHIVE_CACHE result with unchanged ledgers is an explicit storage hold, not a failed query and not automatic retry permission. Existing unresolved dispatches must be recovered from their original artifacts.

## Stress outcome branches

- Eligible query: require all eight qualification flags true, qualification_errors empty, correct query/result, current deployment/config/input/SQL/plan identities, complete direct traces and exact archive proofs. Mark that cell feasible; do not run it again.
- Explicit resource failure: preserve its exact category and original evidence. A single failure does not establish infeasibility. Review identity/failure_identity_complete and platform_join_complete before considering the cell's second and last allowed attempt. Use the original controller CellState and cell_terminal_states definitions; do not implement a competing looser feasibility classifier.
- Expected typed resource failure with no full trace is not silently relabeled a complete trace. A backend may have no assigned audit job in that path. Validate the actual session/job charge deltas, not an assumption of exactly one auditor session per worker.
- Trace/collector/cleanup/correctness/identity/transport failure: stop and recover/review. It is neither zero-time data nor resource infeasibility.
- Cap exhausted: only the production confirmed-resource-failure rule can produce CONFIRMED_INFEASIBLE_IN_CAPTURE; otherwise UNKNOWN blocks progression. No cap override is introduced by this supervisor.

The existing terminal rule needs at least two current-generation outcomes and every failure category in OOM/TIMEOUT/STORAGE_EXHAUSTED/LOCAL_STORAGE_EXHAUSTED/ENGINE_MEMORY_EXHAUSTED, with complete identity/failure-identity and platform joins. A correct full-trace success supersedes the need for a second attempt because the cell is already complete.

## Current auditor semantics

The promoted SessionClient rotates sessions against declared work/time/capacity estimates and automatically appends a terminal through the shared admission callback after END and Lambda-response validation. Do not call the old terminal reconciler to append a duplicate OUTCOME. Verify the new terminal sessions through full GET of original START/job/result/END/CLOSE objects and exact raw object hashes, using an explicitly stress-capable audit seam.

V5's auto-terminal integration/validators are readiness-specific; they must not be renamed or bypassed to accept stress. A reviewed stress seam must validate block=stress in each manifest, query dispatch, job assignment and outcome, while preserving nonreserve mode. Query-count and successful-job expectations must follow actual assignments. No worker is rerun to satisfy a proof. Session rotation may create more than one session for a slice; bound admitted sessions according to actual production policy and remaining global/session budgets, rather than inventing an uncharged replacement.

Controller.resolve_attempt's V13 finally closure handles settlement errors including cache holds. If closure fails, preserve both original outcome/exception and type-only close receipt, then reconcile that same remote session. Do not use recovery to append a second query outcome.

## Terminal and next command

The supervisor stops with a complete stress result only when all16cells are either feasible complete or confirmed infeasible under production rules, all ledgers are settled and campaign.py wrote its current stress gate. It then retires permission and returns; it does not auto-launch calibration. Root runs platform --block stress and requires platform_gate_eligible with stable full ledger before the next phase.

## Tests required before implementation/admission

1. Real stress order/caps and actual schema baseline checks, pending-pin refusal, no unintended block access.
2. Success consumes one cell and one worker charge; cannot rerun completed cell.
3. One resource failure remains incomplete; second known-resource failure can be confirmed only with exact identity/platform requirements. Missing/unknown categories fail closed.
4. Every failed/ambiguous/partial path retains charges and never re-invokes automatically; no false zero-time or trace-complete state.
5. Auditors auto-terminalize once; new seam accepts actual stress object identities and rejects readiness/reserve/wrong-block/missing assignment/mutated proof. Terminal counts follow actual session rotations.
6. ACK ownership and cleanup regression parity with V5; zero-dispatch cache hold; unchanged raw-ledger prefixes; pending worker/auditor closure prevents next slice.
7. No new caps/refunds and enough combined capacity for both query and analysis-session charges. Main phases never start.

This is preparatory design only. It does not require another full source qualification unless active frozen code is changed, and does not justify weakening current gates to move faster.
