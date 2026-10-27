# Fault campaign: evidence-only admission and bounded-runner design

Status: **DESIGN ONLY — NOT OPERATIONALLY ADMITTED**. No worker invocation, AWS call, ACK, active-source/gate mutation or reserve read was performed for this design. Cases below come from the actual frozen controller and worker; no new fault cases are proposed.

## Purpose and the two independent outcomes

A fault test passes when the deliberately injected condition is detected and its evidence remains traceable. That is separate from query success and benchmark eligibility. For example, the incorrect-reference test should execute SQL successfully and reject the result; the trace-cap test should expose an incomplete trace. Neither belongs in timing-model training, even when `fault_validation.passed=true`.

Keep the original observation/qualification booleans and failure category unchanged. Store a separate expected-fault verdict with the case, matched predicate, evidence references and `benchmark_sample=false`. Do not change a false trace/correctness flag to true to make a fault pass. Never convert a failed run into zero time.

## Exact workload and caps

`controller.FAULT_CASES` contains eight cases. `controller.cells(config,'faults')` expands each at target partitions **1 and 2**, always **Q6/SF1/10,240 MB**, then applies the frozen seed **3109** shuffle. The actual configuration is `cells=16`, `cap=1`, `conditioning=0`, `retained=1`. These are **16 controlled case/partition cells**, not 16 different fault mechanisms.

`case-mapping.json` preserves the exact production-generated shuffled order, each cell specification, source-backed injection, existing predicate and expected evidence. A future runner must compare the order-file bytes and canonical cell list, not regenerate a different order or invent retries.

| Frozen mechanism | N1 cell | N2 cell | Expected result |
|---|---|---|---|
| checksum_mismatch | FAULT-checksum_mismatch-n1 | FAULT-checksum_mismatch-n2 | Input verification rejects declared checksum |
| input_corruption | FAULT-input_corruption-n1 | FAULT-input_corruption-n2 | Input verification rejects changed local bytes |
| storage_guard | FAULT-storage_guard-n1 | FAULT-storage_guard-n2 | Controlled storage guard rejects insufficient headroom |
| trace_cap | FAULT-trace_cap-n1 | FAULT-trace_cap-n2 | Trace explicitly incomplete with CAP/BUDGET reason |
| collector_sink_failure | FAULT-collector_sink_failure-n1 | FAULT-collector_sink_failure-n2 | Trace explicitly incomplete with SINK reason |
| incorrect_reference | FAULT-incorrect_reference-n1 | FAULT-incorrect_reference-n2 | SQL succeeds, correctness comparison fails |
| missing_object | FAULT-missing_object-n1 | FAULT-missing_object-n2 | S3 transfer rejects deliberately missing key |
| reference_hash_mismatch | FAULT-reference_hash_mismatch-n1 | FAULT-reference_hash_mismatch-n2 | Reference loader rejects hash identity |

## Actual injection and exact existing pass conditions

1. **checksum_mismatch:** `bootstrap.rs:712` substitutes 64 zeroes for the first input's expected SHA. Existing predicate requires query failure, stage `input_verify`, and “checksum” in the failure message. `failure_category` classifies checksum/size mismatch as `INPUT_CHECKSUM_MISMATCH`. Save original/effective manifest and verification expected/actual values.
2. **input_corruption:** `bootstrap.rs:820` writes `BAD!` to the start of the first downloaded local file before verification. Existing predicate requires query failure at `input_verify`. Save transfer/verification evidence and actual category/message. The checksum-mismatch category follows the source only if the actual verification error contains that signal. This is **not a decoder-corrupt-page test** because verification rejects the input first.
3. **storage_guard:** `bootstrap.rs:816` sets required storage to current free bytes plus one, triggering `STORAGE_EXHAUSTED`. Existing predicate requires query failure and “storage” in the message. Source category is `LOCAL_STORAGE_EXHAUSTED`. Save headroom contract and free/required values. This does not fill the filesystem and does not prove natural ENOSPC behavior.
4. **trace_cap:** the worker emits **50,000 synthetic events**; the helper changes its total trace cap to `CHUNK_BYTES + 1024`. Existing predicate requires `trace_complete is False` and a failure reason containing `CAP` or `BUDGET`. Save exact cap/configuration, failure reasons, event accounting, prefix chunks and helper finalization evidence. Query success is not fixed by this predicate; preserve what actually happened. Never infer a codec or SQL failure from this trace verdict.
5. **collector_sink_failure:** helper `UploadSink.persist` returns `FAULT_INJECTED_COLLECTOR_SINK_FAILURE`; the worker emits a marker. Existing predicate requires `trace_complete is False` and a failure reason containing `SINK`. Save error, durable prefix and helper receipt. This is a controlled collector sink error, not an AWS S3 outage experiment.
6. **incorrect_reference:** the worker changes one in-memory reference field to `FAULT_INJECTED_WRONG_RESULT` and clears tie groups. Existing predicate requires `query_success is True` and `correctness_success is False`. Save plan/result digest, detailed comparison, original reference bytes/hash and injected case. `CORRECTNESS_MISMATCH` is a diagnostic classification here, not necessarily a worker `failure.category` field.
7. **missing_object:** `bootstrap.rs:715` changes the first key to `artifact_prefix/deliberately-absent-input`. Existing predicate requires query failure at `s3_transfer`; source category is `INPUT_TRANSFER_FAILURE`. Save SDK/key/status/retry/partial-byte information. Do not replace the original S3 input object or change shared input contents.
8. **reference_hash_mismatch:** `bootstrap.rs:718` changes expected reference identity to 64 zeroes. Existing predicate requires query failure at `reference_load` and “hash” in the message; source category is `REFERENCE_IDENTITY_MISMATCH`. Save original/effective identity and actual reference-loader error.

`validate_fault_outcome` returns `classification=INJECTED_CONTRACT_VALIDATION`, `benchmark_sample=false`. The predicate alone is intentionally narrow. A future evidence supervisor must also prove the requested case, resource/build/input identities, actual dispatch and platform request; an unrelated failure with similar text is not sufficient.

## Shared evidence contract, with expected differences

For every cell retain one unique DISPATCH and one unique terminal OUTCOME, original request bytes/hash, actual resource settings, attempt/cell/campaign/block/request identity, actual code/build/config/SQL/data/reference identities, full response/FunctionError/transport state, platform joins, cleanup state and all available raw artifacts.

- Expected early failures need no fabricated physical plan or query duration. Preserve absent fields as unavailable, not zero.
- Intentional trace-cap/sink failures require an honest partial capture: failure reasons, exact chunk/index hashes, last durable sequences, unfinished spans and available helper/platform receipts. A complete-trace verifier designed only for successful traces must not turn an expected partial capture into a false “invalid SQL” or generic campaign failure.
- Correctness mismatch must remain ineligible even if the query and trace complete. Identity mismatch must remain visible even when the fault was deliberate.
- Do not require all eight ordinary qualification flags to be true. Instead define a case-specific expected deviation plus mandatory request/build/platform/archival provenance checks. Do not blanket-ignore every qualification error for block `faults`: unexpected transport, source drift, cleanup contamination or missing request/platform evidence stops the supervisor.
- Preserve every actual qualification error. The first-case review must enumerate the exact error set caused by that deliberate injection. A later runner can allow only source-backed case-specific errors; no substring allowlist that admits arbitrary provenance errors.
- Failures must be archived according to their actual completeness. If full trace audit is impossible because the recorder was deliberately stopped, verify the durable prefix and diagnostic evidence without claiming `trace_complete=true`. Do not automatically reinvoke Lambda to obtain a complete trace.

## Production behavior already present

`controller.py:1808` stores `fault_validation` beside ordinary qualification. Lines 1831 and 2229 deliberately exempt the fault block from the ordinary global stop triggered by expected correctness/recorder failures. This exemption makes an external case-specific supervisor important: the existing fault block can otherwise continue after an unrelated unexpected error.

The block closes successfully only if all cells are terminal/capped and **16 OUTCOME records have `fault_validation.passed=true`** (`controller.py:2433`). Each cell consumes its single attempt regardless of result. A generic `CellState.complete=false` is expected for many injected failures; cap exhaustion alone is not proof a fault passed.

`campaign.py` requires deployed/readiness gates before the fault command. `scenario_evidence.add_fault_claims` independently recomputes every case predicate, rejects missing/duplicate/unexpected cells, requires the 16-cell set, and binds the fault ledger to a successful action receipt plus `faults` and `platform-faults` gates. It maps only three broader scenarios: checksum failure, storage guard pressure and collector sink failure. Other required scenarios, including true decoder corrupt-page behavior, come from their own fixture evidence; these fault cases do not replace them.

## Safe bounded runner requirements for future implementation

1. **Immutable reviewed baseline:** pin the future runner, actual controller/campaign/qualification/scenario/worker/helper source closure, config, fault/readiness order, deployed build, canonical qualification, platform profile, existing prerequisite gates, stop request, source identities and exact worker/analysis counters. Refuse a pending baseline before imports with operational side effects, ACK creation or network.
2. **One case per owned slice:** one `campaign.py faults --limit 1` call through the reviewed V6 DNS/receipt attribution helper, with exact `faults` operation added by a separately reviewed evidence-only adaptation. Current V6 attribution recognizes readiness/stress/render-journal only; do not run faults through it unchanged or weaken expected-operation binding.
3. **Limits:** cap one worker attempt per cell and 16 total fault dispatches in the shared allocation; maintain the 15,584 combined ceiling and actual analysis-session charge limits. Forecast possible auditor sessions from the actual failure path before admission; do not assume faults consume zero analysis dispatches. No automatic retries or cap increases.
4. **No overlap:** acquire the campaign and shared-budget locks. Require every prior dispatch/session settled, no other controller, and complete prior archive recovery. Preserve non-fault ledger existence and bytes; never open reserve. Snapshot append-only fault/analysis prefixes and source/gate hashes.
5. **Scoped ACK:** exact owned review/stop hash, scope FAULTS_ONLY, query limit one. Reuse reviewed ownership-aware retirement on success, error, interruption and cleanup failure. Never delete or retire another owner's ACK. Stop between slices for evidence checks.
6. **Exact attribution:** success/failure from the real child and wrapper receipts, stdout/result/operation/argv/source/hash binding. Preserve unrelated engineering actions as concurrent; never gate this fault on an unrelated test action.
7. **Terminal accounting:** prove exactly one new fault DISPATCH/OUTCOME matching the preselected cell and request; no duplicate terminal, refund or replacement. Transport ambiguity blocks further dispatch until reconciled from saved evidence. Zero-progress archive-cache pause consumes no invented invocation and requires unchanged ledgers/session charges.
8. **Case review:** recompute production `validate_fault_outcome`, match actual injection/request and typed observed outcome, and prove mandatory provenance. If the expected fault does not occur, mark the test failed and stop without a second query. Never mark a successful normal query as a successful checksum/storage/missing-object fault.
9. **Archive review:** use full GET/whole SHA/length/ETag or version for retained objects; verify ANALYSIS manifests explicitly use block `faults`, not readiness/stress/reserve. For deliberate incomplete traces use the actual partial-evidence validation path and classify its audit status precisely. No duplicate analysis OUTCOME append; retain client-authored terminal evidence.
10. **Close each slice:** retire ACK, reconcile all sessions, preserve ledger prefixes/protected files, recheck frozen files/gates and store an immutable case verdict with actual outcome and proof hashes. Operational failure leaves its receipt visible.
11. **Campaign close:** verify unique coverage of all exact 16 case IDs, all one-attempt caps, all verdicts, archive closure and platform joins; then create the normal fault gate through the approved campaign entrypoint. Run the platform-faults join and scenario-evidence refresh through their source-backed commands. Do not handwrite a gate or admit the main campaign from a test-pass count.

## Required local tests before admission

- Production-generated exact 16 cells and one-attempt caps; no invented fault types.
- Every case predicate passes its intended synthetic observation and rejects the wrong stage/signal/result.
- Failed ordinary qualification is retained separately from fault-test pass.
- Wrong case/block/resource/source identity, absent platform join, wrong request hash or generic transport error cannot pass from a matching message.
- Intentional trace incompleteness versus parser-invalid durable prefix versus archive-audit-not-run remain distinct.
- Correctness-fault SQL success and comparison failure; no sample inclusion.
- Missing/duplicate terminal, wrong cell, unauthorized retry and unexplained analysis-session delta fail closed.
- Expected partial capture and successful full capture use appropriate scope validators; no call to readiness/stress-specific hardcoded validators.
- Owned ACK cleanup on every exit, unowned ACK preservation, absent future-ledger existence preservation, concurrent unrelated action isolation.
- Zero-dispatch cache hold does not charge/reinvoke; resume preserves previously consumed cap.

## Provenance and limitations

`source-identities.json` records absolute paths, byte lengths and SHA-256 for every actual source used. `case-mapping.json` is derived by importing current production `controller.cells` and reading the frozen campaign config. Source inspection covered the catalog, injection sites, worker failure classifier, helper cap/sink hooks, ordinary qualification, fault outcome persistence/stop exceptions/completion rule, campaign gate behavior and scenario fault ingestion.

This design claims no fault invocation has run or passed. No main admission, AWS access, real OOM/timeout, natural disk-full condition, S3 outage, decoder corrupt-page test or completed model result is implied. Future implementation must resolve the deliberate-partial-trace audit path and exact case-specific expected qualification differences from saved evidence before full 16-case execution.
