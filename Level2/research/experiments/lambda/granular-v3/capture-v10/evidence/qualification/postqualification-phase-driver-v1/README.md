# Pending postqualification phase driver

This is an evidence-only candidate for independent review. It has not admitted any phase, created an ACK, prepared a live baseline, invoked AWS, fitted real data, opened confirmation results or accessed reserve bytes. The frozen worker, active Python source, configuration, gates and V17 package are unchanged.

## Scope and scientific sequence

| Phase | Cells | Conditioning / retained | Per-cell cap | Shared allocation |
|---|---:|---:|---:|---:|
| auxiliary | 124 | 2 / 3 | 8 | 992 |
| discovery | 160 | 2 / 10 | 24 | 3840 |
| confirmation | 160 | 2 / 10 | 24 | 3840 |

`max_query_attempts=8` and `max_new_sessions=8` constrain one supervised batch. They do not reduce or reset the production per-cell caps. Actual controller `CellState` controls conditioning, process resets, retained observations and exhausted cells. Earlier attempts remain charged; unresolved worker or auditor dispatches block advancement.

All phases require the complete ordinary qualification predecessor chain, including stress/calibration/overhead/faults and their platform gates, operator mapping, and a successful `QUALIFIED_INSTRUMENTED_TIMINGS` receipt. Discovery additionally requires auxiliary/platform-auxiliary. Confirmation additionally requires discovery/platform-discovery and the ordinary freeze gate. Every catalog must contain exactly the selected 124/160 frozen order IDs.

The templates remain `PENDING_ROOT_REVIEW`, `reviewed_phase_admission=false`, `main_campaign_admitted=false`. The builder never changes these fields. After independently inspecting a freshly prepared manifest, the root must explicitly review a versioned copy with status `ROOT_REVIEWED_POSTQUALIFICATION_BASELINE`, a named reviewer, `reviewed_phase_admission=true`, and `main_campaign_admitted=true` only for discovery/confirmation (false for auxiliary). This describes a future reviewed phase admission; it does not claim main admission now.

Reserve is entirely excluded. Both known raw and sealed reserve ledger aliases in this root and configured related roots are checked for existence only. Their presence, including broken symlinks, stops the candidate before the original budget counter can read them. Auxiliary/discovery also reject raw/sealed confirmation-ledger aliases and prediction-ledger existence. Confirmation becomes readable only through its explicit selected phase after freeze validation. There is no reserve selector or unseal operation.

## Reused and changed controls

The starting point is reviewed `postresponse-transport-v17`: receipt attribution, named profile and account binding, finite metadata socket bounds, owned-session immutable JSON PUT retries, whole-object fullGET verification, ACK ownership and cleanup, source/runtime pins, strict session proof validators and original reconciliation semantics. `session_s3_proxy.py` and `lambda_metadata.py` are unchanged copies.

The scope/supervisor/auditor select only auxiliary/discovery/confirmation. The inherited adapter's standalone entry point is disabled; its unused readiness orchestration is not a second admission route. A private pinned budget view uses the reviewed absence-only reserve seam without changing active controller code. Process patches restore in `finally`; no Invoke retry or refund exists.

V17 rejects all confirmation keys. This candidate narrowly permits confirmation only for the explicitly selected confirmation phase, exact actual DISPATCH/request/saved response prefix and frozen model. The retry helper adds one keyword permit requiring `/confirmation/` in that exact prefix; reserve keys remain forbidden. It still calls the unchanged production full-object verifier on every attempt, max three calls, with SHA/length/conditional object identity and no range resume. It makes no hard wall-time guarantee: socket read timeouts and DNS/retry behavior are recorded honestly.

Confirmation preserves the original `prediction.json` and append-only prediction-ledger prefix. Each new original receipt must predate its dispatch, match DISPATCH/outcome hashes, use the exact frozen model and original preinvoke snapshot, and agree with the actual model receipt semantics. Recalculation is an integrity comparison; it never replaces/publishes predictions or examines accuracy. Production `models.py` bytes and module origin are pinned, and import paths are restored.

## Commands after review and predecessor completion

Run from the capture-v10 root. These are recipes, not actions already performed:

```sh
python3 evidence/qualification/postqualification-phase-driver-v1/prepare_pending_baseline.py --root "$PWD" --block auxiliary --output evidence/qualification/postqualification-phase-driver-v1/auxiliary-prepared-r1.json
```

The builder takes ordinary campaign/shared-budget locks, verifies source/runtime closure and actual production adapter code pins, requires current gates, and runs the real read-only supervisor snapshot. It emits a fresh pending file only; it cannot approve, ACK or invoke. Substitute discovery or confirmation only when their corresponding gates exist. A missing/stale scientific gate fails closed. A pending file is intentionally refused by the operational constructor.

After a separate root review of a fresh copy and exact SHA:

```sh
python3 evidence/qualification/postqualification-phase-driver-v1/phase_supervisor.py --root "$PWD" --baseline /absolute/path/to/reviewed-manifest.json --baseline-sha ACTUAL_SHA
# --apply is deliberately omitted from this preflight recipe.
```

The manifest must be inside this candidate package. Actual `--apply` would require a later root-reviewed admission; none occurred during preparation. Each batch needs a fresh counter/source-pinned reviewed manifest. Failed or partial sessions require dedicated existing recovery proof; they are not treated as successful complete audits, and this supervisor never blindly repeats SQL. The supervisor does not automatically start a next phase, freeze a model, consume confirmation twice, or access a reserve.

## Offline verification and limits

```sh
python3 -m unittest discover -s evidence/qualification/postqualification-phase-driver-v1 -p 'test*.py' -q
```

Tests exercise actual production CellState and qualification logic; full finite catalogs and snapshot checks; pending worker/auditor states; global/session headroom; unknown versus typed resource failures; ACK ownership/cleanup and ledger/source mutation; strict attributed action receipts; real whole-object hashing with transport errors; and real audit_plan/fullGET parsing against FakeS3 for all three phases. Worker result payload validation is an explicit fixture in protocol tests, while source/request/object hashes and session ordering are real parser checks. Synthetic model fitting uses 15 synthetic rows only; original frozen receipt/model/timestamp mutation checks use actual model functions. No real discovery, confirmation or reserve observations are fitted or read.

Builder wiring tests instantiate the actual inherited owner class with synthetic production modules and mock only its codepin check; a separate real-root test runs the actual codepin method against current read-only historical proof/source bytes. Gate/readiness fixtures are synthetic and do not claim live phase admission. No cloud performance, successful live auxiliary/confirmation capture, or final model accuracy is established by these tests. Independent review and a fresh current-gate preflight remain required.

`runtime-closure.json` pins the finite runtime files and templates; the builder pins that closure. The final source manifest also pins builder/tests/docs and the actual test receipt. Caches are excluded. Historical source packages remain immutable.
