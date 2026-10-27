# Bounded calibration and overhead continuation

Status: source-inspected design only. No implementation, admission, ACK, cloud call, new gate, or reserve access. The frozen worker, configuration and controller stay unchanged. The owner must review the proposed envelope before execution.

## Actual frozen behavior

| Block | Frozen cells | Per-cell conditioning / retained / cap | Meaning | Shared remaining supplied by owner |
|---|---:|---|---|---:|
| calibration | 48 | 2 / 3 / 8 | Q6/Q3/Q9 × SF1/2/5/10 × all four memories, N1; request mode `fetch_only` | 384 |
| overhead | 320 treatment cells / 160 base pairs | 2 / 3 / 8 for each on/off treatment | Existing five-query grid, explicit `trace_enabled=false` only for off; otherwise same worker/config | 1,943 |

Historical charges remain charged. Calibration’s mathematical local maximum is 384 new worker attempts; overhead’s is 2,560, which exceeds its remaining shared allocation. Therefore 1,943 is the operative remaining maximum, not a promise that all320 cells can reach cap. Normal uninterrupted warm completion needs 240 calibration and1,600 overhead worker attempts. Process replacements/failures can increase these counts. Auditor session dispatches additionally consume the global ceiling and auditor allocation; they are not hidden inside worker counts.

`run_block` iterates the existing frozen order, stays on a cell while actual `CellState.can_dispatch()` permits it, and stops after `limit` executed attempts, not after that many successful cells. A limit8 command may finish one cell and enter another; it may also finish no cell. It does not randomize a new order, skip conditioning or reset cell caps at each CLI boundary. The existing order already encodes treatment identities. Do not regenerate it to make pairs adjacent.

`CellState` retains every historical dispatch against cap, uses eligible current-generation IDs to determine which outcomes can satisfy conditioning/retained counts, resets conditioning on process replacement, ineligible observations and cold/reset/unknown lifecycle, and rejects retained results without sufficient conditioning and known process identity. A later command can continue the same process only if the actual returned identity/lifecycle establishes that fact. A new CLI does not itself guarantee either a warm or cold Lambda.

## Why eight attempts per reviewed batch

Use one unchanged `campaign.py <block> --limit 8` child per batch, with at most8 worker dispatches. This amortizes source validation, deployment checking and initial cache reconciliation across several query invocations. Normal completion would use1,840 one-attempt setups versus about230 eight-attempt setups, saving about1,610 setup cycles. It is not eight successes, eight new cells, or a refillable per-cell budget.

Before every batch, snapshot actual counters/ledger prefixes, current deployment-generation cohort, all CellStates and planned frozen-order cells that can receive work within8 attempts. Reconstruct an abstract schedule allowing each visited cell zero to its remaining cap, stopping at8 total; actual post-state must be reachable by consuming the actual ordered new records through production CellState. Do not assert a fixed list of two completed cells. Keep boundary cells and treatment identity explicit.

Prefer a reviewed bounded supervisor loop of batches rather than owner intervention for every normal partial result. Freeze overall block ceilings and a maximum batch count derived from remaining worker allocation (calibration48 batches at8 maximum; overhead242 batches at8 plus one final up-to7 batch given the supplied1,943 remaining). A partial final batch uses `min(8,remaining_shared_worker_allocation, remaining_local_dispatch_capacity)`, never an extra allocation. These bounds must be refreshed from actual settled counters at admission; they are not execution receipts.

## Admission and exact identity

Require current prepare/references/verify-local/source-freeze/build/forecast/input/fullHEAD/deploy/readiness gates; require platform-readiness and operator mapping as project-level prerequisites even though the core CLI directly requires only readiness for these blocks. Preserve stress and its platform gate as the planned sequencing dependency. Bind source/build/canonical/sidecar/native generation, config, both block order files, their storage guards, stop request, frozen helper and new supervisor/auditor code to exact hashes. One controller only. No concurrent query controller or deployment mutation.

An immutable batch-review receipt records block, allowance≤8, actual baseline counters, prefix hashes/existence, eligible generation IDs, reachable cell envelope, session/global headroom and exact CLI argv. Create an owned `CALIBRATION_ONLY` or `OVERHEAD_ONLY` ACK under campaign+shared-budget locks, bound to this review and stop-request hash. Retire it on success, typed pause, exception, interruption and cache hold using reviewed V6 ownership/fallback logic.

Important scope limit: current `controller.stop_requested` validates the stop hash and RESUME_AFTER_REVIEW operation, but does not itself enforce the ACK's scope or attempt-limit fields. Phase-only safety therefore comes from a single supervisor holding ownership, exact frozen child argv/limit, per-attempt core shared/local caps, pre/post ledger checks and prompt ACK retirement. Do not describe extra ACK fields as an independent hard controller sandbox. A hard per-session/per-batch admission callback would require a separately reviewed active-source change; it is not assumed here.

## Pre/post invariants

1. No pending worker attempt or auditor session; no duplicate/orphan outcomes; any durable completed query is reconciled rather than rerun.
2. Preserve every non-target nonreserve ledger's existence and bytes. A previously absent file appearing empty is a change. Do not open reserve outcomes or raw artifacts; use only existing core count-only budget summaries where required.
3. Target worker ledger and analysis/registry/budget ledgers must retain exact byte prefixes. New DISPATCH IDs are unique; new terminal IDs correspond exactly once to those dispatches or to explicitly reviewed recovery IDs, never to another block.
4. Every new dispatch is in the current frozen generation, matches a permissible ordered cell and its exact treatment, carries request/build/config/data/reference identities and consumes all applicable caps. Shared/global counters must equal the actual worker and session dispatch deltas; no refunds for failed CLI or query.
5. Feed new records sequentially into production CellState with the current-generation allowlist, then independently recompute full states from the new ledger. Require equivalent process/conditioning/retained/pending state. Preserve excluded and conditioning observations. A batch can be valid progress with0 additional retained rows.
6. Validate command success via V6 exact fresh stdout-linked child+DNS receipts, not global action-directory windows. Extend the accepted command enum only in a new evidence helper candidate; frozen V6 only knows readiness/stress/render-journal, so it cannot be reused unchanged for calibration/overhead. Keep concurrent engineering receipts separate.
7. Bind all raw artifacts, pre-execution snapshots, responses and platform records for every attempt, including conditioning and failures. Accepted on-treatment traces receive independent fullGET session scope validation; off-treatment follows its actual deliberate-no-trace contract below.

## Treatment-aware qualification

Do not require the readiness eight-True-flag conjunction for every overhead row. `qualification.qualify` expressly permits `trace_complete=false` when request.trace_enabled=false, provided query/correctness/identity/cleanup/archive/platform conditions otherwise pass and no qualification errors exist. Collector completeness may be null when its frozen request declares it not required. Preserve raw values and applicability; never rewrite off trace_complete to true.

Recompute eligibility with the frozen qualification semantics/request and validate saved benchmark_eligible/cohort through CellState. For on and calibration requests, trace is enabled and trace/collector requirements apply according to frozen request configuration. Calibration is `fetch_only`; do not demand a query execution operator payload or invent decoder work that the transfer-only request did not execute. Archive those omissions with the actual availability contract.

Overhead comparison is based on completed eligible retained observations, grouped by base cell and treatment; existing report uses median(on)/median(off)-1, then across-cell median/p95. Preserve physical-plan parity, CPU/memory/spill/storage and failures/feasibility transitions with their own scopes. Paired eligibility requires both treatment cells complete; one good treatment does not silently supply the other. Report off/on missingness and instrumentation-induced feasibility transitions.

## Session rotation and proof scope

Use the unchanged SessionClient rotation policy: existing session closure, max64 jobs, elapsed-budget prediction and fresh-session-fit checks. A batch of8 jobs is not guaranteed one session; slow large traces can rotate more often. Source inspection shows the ordinary audit call starts at most one new session before a job (a newly started session that cannot fit is closed and fails rather than charging a second fresh session); confirm this bound in focused tests before adopting an envelope of at most8 new sessions per8 worker attempts. Reserve at least16 global charges for a full8-worker batch, or reduce the batch allowance to fit both worker and session headroom. Never present this conservative headroom as expected cost.

At exit all newly dispatched sessions must have terminal evidence. Distinguish complete sessions, empty normally closed sessions, and partial/failed sessions. Complete proofs must have exact source/code/runtime binding, START/END audit request agreement, close counts, numbered jobs, ANALYSIS mode, exact target block and attempt identity, request/result and ledger row hashes, full-object bytes/SHA/order, no reserve markers and no ledger mutations during external audit. Extend the stress-specific supplemental validator through explicit allowed block parameter in a new candidate, not textual remapping of evidence.

Do not assume one successful session per worker: off may create none; failures can create none/partial sessions; sessions may contain several conditioning+retained jobs. Audit by actual session/job assignments and require exact coverage of trace-enabled attempts that actually received jobs. Preserve fullGET proof for partial failures and empty rotated sessions with a separately reviewed validator instead of feeding them through successful-job invariants or deleting them.

## Typed exits and resumption

| Exit | Required behavior |
|---|---|
| Normal PARTIAL, fewer than8 attempts because no more dispatchable cells | Settle/audit all deltas; recompute state and stop if complete/exhausted. No fabricated failure. |
| Typed OOM/timeout/storage/memory failure | Preserve platform/source identity and excluded attempt; production CellState determines cap/exhaustion. Frozen core may attempt the same cell again within its existing cap during the8-attempt command. This is authorized bounded core behavior, not supervisor retry. At batch boundary report counts; confirmed infeasibility needs actual production criteria. |
| Trace/recorder/identity/correctness/cleanup problem | Honor core pause/exception. Retire ACK; preserve successful query separately from incomplete audit. No automatic next batch or deployment. |
| Transport ambiguity or pending session | Stop all dispatch; reconcile existing UUID/response/artifacts, then rebaseline. No blind Invoke retry. |
| Cache hold before any dispatch | Prove0 worker/terminal/session deltas and new_attempts0/retry_allowedfalse; retire ACK and recover storage. No automatic query retry. |
| Cache hold after durable outcome | Keep actual charged outcome; reconcile cache/session closure without another SQL invocation. |
| CAPTURE_COMPLETE | Recompute cells; core uses complete-or-cap-exhausted, so distinguish feasible complete, confirmed infeasible, unknown exhausted and incomplete capture. Do not equate this string to universal qualification pass. |

A resource failure can be archived correctly while the model measurement is ineligible. Missing/cold/trace/correctness failures never become zero durations or evidence of resource infeasibility. Existing historical generation failures remain charged but cannot satisfy the new cohort.

## Meaningful offline tests before implementation admission

- Exact frozen48/320 grids, treatment identities/order, fetch_only vs capture_only request generation.
- Two conditioning plus three retained in one process; replacement and ineligible/cold/reset/unknown resets; CLI boundary does not reset state; illegal retained row rejected.
- Eight-attempt traversal spanning cells; zero retained but valid conditioning progress; final partial allowance; all local/shared/global/session caps and historical charges.
- Off eligible with false trace and optional null collector; on identical false trace ineligible; no synthetic allTrue conversion.
- Prefix/existence checks including current absent future ledgers, duplicate dispatch/outcome, wrong block/treatment/generation and unknown query IDs.
- Exact command attribution for calibration/overhead plus unrelated failed and started-only engineering actions; replay/forged/missing child rejected.
- Owned ACK cleanup on every exit, pre-existing/racing ACK untouched; zero and post-settlement cache hold.
- Session reuse/rotation, max-jobs/time-fit boundary, failed fresh fit with no second fresh charge, off no-session, partial/empty session proof paths and exact whole-batch coverage.
- Type-preserving archive and typed resource/trace/transport outcomes; existing query reconciliation without duplicate worker dispatch.
- Report pair weighting/medians, incomplete pair, feasible transition and historical generation exclusion.

## Source-reading ledger

Read selected exact implementation ranges, not entire repository: controller.py CellState and deployment_generation_cohort; cells/request construction; stop_requested; run_block; settlement qualification/cohort and cell_terminal_states. campaign.py CLI prerequisites, qualification cohort handling and overhead retained extraction. qualification.py eligibility including deliberate off treatment, overhead paired report and all-attempt diagnostic report. archive_auditor_session.py session initialization/rotation/ensure_session/audit_trace admission. Configuration block definitions. No campaign measurement values or reserve files were read for this design.
