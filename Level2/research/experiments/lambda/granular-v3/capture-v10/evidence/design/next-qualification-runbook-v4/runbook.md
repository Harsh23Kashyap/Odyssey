# Current qualified context and remaining phase runbook v4

Source-only handoff, prepared31October2026. No command below was executed by preparation of this document. The canonical human account remains granular-v3/ENGINEERING-JOURNAL.md; this is a versioned operational reference linked from it. Historical runbookv3 remains unchanged. A live root-owned batch must settle before a new baseline, source installation or phase transition; do not restart a slow process merely because it is still validating.

## Identity checkpoint

| Subject | SHA-256 |
|---|---|
| Raw campaign config | 68d26e8c6a005fe9054bf40c4bb4b0dccb923c082979c867f2401735563e43da |
| Current qualified controller freeze | 8bf792cf019c0f6ef69cb3b11340da30e84771b37acf43e1ab9683db86ec800c |
| Current controller build | f195a48fa694670d8a378cd3be5baa1434ffe7c38022dcc60c6f68f209b67463 |
| Canonical local qualification | 6225f3dd3f9066a927682b08216e500b807de5c880a4aeb44b3004e2d88b769d |
| Auditor binding | 057df2335ec98307ef470281dc6482d1c59e1f163b72d6ed2b993e1f569165c5 |
| Actually deployed native source generation | 8e9c080bdedb0feed15c9400cd94d2e94f19cda382f839e90c15acccd2489f4f |
| Actually deployed native build | 223b10ea12568c382b55c5ee08c471abd0ba25364c66916b037688c1d6cf90f8 |
| Main worker ZIP | 8c5f42192fa57cb3315b9f027ca2a239bd6ae3eaf01c09c0f9ad3b2a2f6a20ea |
| Shared telemetry layer ZIP | 613d82e995075e5712363269d3f56a577908a34fa0ee6edb7a8dbbe7faa29db7 |
| Admitted measurement-context32-cap9-v4 source inventory | 35dd5e47a78acdfcab29b6a1cac580e9bb2dc75c5b3aca74787b99685aba75d9 |
| V4 runtime index | 38260a555376b8d7812324b1bf655006b3a04ab9f91f9a9a409c0fe4e0921074 |
| Owner exact calibration cap9 decision | 830baab832aa70abf0b31aeef5ec09666b59f23b8e52d5b2d8782ffa271c4ab6 |

The source/build bridge preserves native binary identity; it never relabels the deployed worker as the newer controller source. V4's executed source-verification adapter is declared in baseline/review/ACK/action inputs/per-dispatch journal. It drops only unused intermediate hashing, retains full CURRENT+ARCHIVED byte checks on every call and has no result cache. V3 was rejected for the real budget-view seam and must not be used.

Last settled baseline checkpoint:144 calibration workers (143OUTCOME +1 excluded owner RESOLUTION),56 settled auditors, global986/shared-calibration394,26/48 completed calibration cells and78 warm observations. These are historical baseline numbers, NOT live counters for another launch. The first V4 apply is now live. Its reviewed baseline is6174a049f61133f7fc089c718eb469227441515f034a7ab3d5d05b527bf468b4; fresh pending/preflight receipts2cd3e874…/4e850adc… establish admission only, not completion. Always derive the next counters from settled native ledgers through the builder.

## Environment and boundaries

Run from capture-v10 with the pinned environment used by ordinary commands:

```sh
uv run --offline --python /opt/homebrew/opt/python@3.14/bin/python3.14 \
  --with numpy==2.4.4 --with boto3==1.43.103 --with 'botocore[crt]==1.43.103' \
  -- python python/campaign.py COMMAND ARGUMENTS
```

For an evidence supervisor/builder replace `python/campaign.py` with its exact reviewed path below. Use standard record_command.py for engineering commands; campaign commands write native receipts. AWS identity must be freshly verified using named profileedinburgh-shyam, account356764711652, regionus-west-1, approved role and exact owned resources. No presigned URL or credential values belong in receipts.

Only one root controller. No pending worker/auditor, unowned ACK or stale source/gate may be bypassed. Normal pre-dispatch disk floor remains48GiB; local32GiB compile/VM decisions do not authorize Lambda dispatch. Retained-bounded-cache/S3 durability checks and all cap/global accounting remain mandatory. No automatic next batch/phase follows exit0/PARTIAL.

## Bounds: ceilings are not fresh budgets

| Block | Cells | Conditioning / retained | Local cell cap | Shared allocation |
|---|---:|---|---|---:|
| Readiness | 40 | 0 /1 | Base2 plus prior exact cell amendments | 181 |
| Stress | 16 | 0 /1 | 2 | 51 |
| Transfer calibration | 48 | 2 /3 | 8; ONLYQ3-sf1-m3072-n1 has owner9 | 634 |
| Overhead | 320 treatment cells | 2 /3 | 8 | 2291 |
| Faults | 16 | typed expected outcome | 1 | 16 |
| Auxiliary | 124 | 2 /3 | 8 | 992 |
| Discovery | 160 | 2 /10 | 24 | 3840 |
| Current confirmation | 160 | 2 /10 | 24 | 3840 |

Global combined worker+auditor ceiling15584 and auditor-session ceiling1536 dominate. Job assignments are not Invokes; the native session supports64 jobs but full audit remains bounded8GiB. The measurement supervisor permits at most32 worker attempts and32 new auditors per batch and conservatively checks2B global capacity. It is not a per-cell cap increase. Earlier failures and the excluded transport-ambiguity RESOLUTION stay charged, with no invented timings or refund. Shared634/2291 come from documented delegated engineering reallocation075ee4fa…, not a claim of explicit numeric owner consent; cap9 comes from the exact later owner decision above. Sum of separate allocation ceilings is not added global authority.

## Concrete remaining sequence

1. Finish current V4 slice, archive/audit/retire owned ACK; classify actual settled results. Repeat only through a fresh pending baseline, separate root review, fresh preflight and one bounded apply. Do not reuse the prior snapshot.
2. When all48 calibration cells are complete with their required three retained warm observations each (144 retained total), run the ordinary `platform --block calibration` and require calibration/platform-calibration gates. Typed UNKNOWN cap exhaustion or missing archival evidence blocks advancement.
3. Use the same reviewed V4 measurement package with blockoverhead to prepare fresh manifests, then bounded on/off slices; complete all320 treatment cells and native160-cell paired feasibility accounting. Run ordinary platformoverhead. Preserve median/p95 overhead/feasibility transitions even if above design targets; never reduce trace detail to improve the number.
4. After the complete ordinary/platform readiness,stress,calibration and overhead predecessor chain required by the fault package is current, prepare each fault slice with `measurement-fault-context-v2/prepare_fault_baseline.py`. Review/source-pin its snapshot independently; ordinary fault supervisor permits exactly one never-before-dispatched fault cell per slice. Actual16 typed outcomes and full proof are required, then ordinary platformfaults. The context32 source adapter does not widen fault scope.
5. Run the current source-bound scenario finalizer using actual verify-local terminal receipts and retained fixture directories, plus `--include-faults`. Bind source identities and actualfault/platform evidence; publish evidence/validation/scenario-evidence.json only when every required scenario passes. Old local memory/readiness qualification is not this final certificate.
6. Run ordinary `qualification`; require its actual QUALIFIED_INSTRUMENTED_TIMINGS receipt and all current predecessor gates. This is the main scientific admission boundary, not the local6225… qualification filename.
7. At an explicitly settled source-renewal boundary, finish the reviewed T/W controller/source/role compatibility installation, ordinary verification/freeze/build-reuse/postfreeze/canonical/gate renewal and matching successor wrappers. No source candidate or helper may manually relabel a gate. Saved W metadata/local proofs already exist; do not redeploy/invoke a hidden test to replace the first ordinary conditioning observations. The output role's existing prequalification is local+metadata only.
8. Prepare a separately reviewed auxiliary phase baseline only after full qualification and strict real role/catalog/source loaders pass. Capture124 cells under ordinary caps, then platformauxiliary. Existing112T plans/28 refs and12W fixtures are intact; no SQL regeneration is implied. The postqualification-phase-driver-v1 is staged/pending and needs current source-context/role review, not automatic activation from this runbook.
9. Only after qualification/auxiliary gates, admit and capture discovery. Then freeze the scientific model from discovery only. A/B/C grouped/nested pipeline exists; schema4/richer candidates/model-production adapter remain staged and must first complete native proof-sidecar, protocol/source/native-input decision and campaign/CLI/report/replay integration. No calibration timings or current-confirmation results may select a model.
10. Persist exact frozen predictions before ordinary current-confirmation dispatch, evaluate once under the frozen protocol; do not reissue predictions or tune afterward. Future reserve capture remains separate integrity-only work under its dedicated reviewed contract; this document authorizes no reserve inspection or unseal.
11. Close the ordinary analysis archive, separately verify complete remote-raw durability and retained local analysis closure, run actual network-disabled real-data replay, publish final report/journal/real fitted prediction example and usage. Only then exact root-reviewed owned-resource cleanup, including output/auditor ownership inventory and layer consumers, preserving S3/input/evidence bytes.

## Exact builder/supervisor command shapes

These are FUTURE recipes. `next-rN` and ACTUAL_SHA are placeholders; choose new output names and actual reviewed hashes. The builder cannot approve its own output.

```sh
python3 -B evidence/qualification/measurement-context32-cap9-v4/prepare_measurement_baseline.py \
  --root . --block calibration \
  --output evidence/qualification/measurement-context32-cap9-v4/calibration-next-rN.pending.json
# Root inspects all identities/counters/declarations and creates a distinct reviewed copy.
python3 -B evidence/qualification/measurement-context32-cap9-v4/measurement_supervisor.py \
  --root . --baseline evidence/qualification/measurement-context32-cap9-v4/calibration-next-rN.root-reviewed.json \
  --baseline-sha ACTUAL_SHA
# Only after that preflight and root readiness checks, same arguments plus --apply.
```

Use the pinneduv environment above for operational execution; plainpython command shapes show only arguments. Substitute overhead for both block and output names only when its gates pass. Native phase completion/zero-dispatch gate publication must use its reviewed ordinary CLI path, never an extra limit1 query without a permanent dispatch-denial guard.

Fault builder/supervisor (pending package admission and prerequisites):

```sh
python3 -B evidence/qualification/measurement-fault-context-v2/prepare_fault_baseline.py \
  --root . --output evidence/qualification/measurement-fault-context-v2/fault-next-rN.pending.json
python3 -B evidence/qualification/measurement-fault-context-v2/fault_supervisor.py \
  --root . --baseline evidence/qualification/measurement-fault-context-v2/fault-next-rN.root-reviewed.json \
  --baseline-sha ACTUAL_SHA
```

Ordinary source-bound scenario finalizer shape (actual paths must be selected from current receipts, never guessed):

```sh
python3 -B python/scenario_evidence.py --root . \
  --receipt ACTUAL_VERIFY_LOCAL_TERMINAL --fixture-dir ACTUAL_RETAINED_FIXTURE_DIR \
  --source-identities ACTUAL_CURRENT_SOURCE_IDENTITIES --include-faults
```

## Recovery holds

On pending transport, no replacement Invoke. Bind the original saved request/response/metadata/timing and exact original auditor session. Reconcile its real fullGET terminal first, preserving HTTP_NOT_CAPTURED if the client response was lost. Native FINAL_INVOKE_RESPONSE recovery may audit that same result with a separately charged auditor, not replay the worker. A durable worker OUTCOME remains settled even if later auditor closure fails; repeat native recovery must refuse. One-off previous recovery executors have exactattempt/source/review pins and are NOT generic recipes for a later pending attempt.

Recorder loss, archive cache holds, missing objects, scope/hash mismatch and UNKNOWN failures retain their own evidence and stop rules. Root controls connectivity/authentication recovery; do not modify TLS verification, credentials, worker settings or scientific caps to make a check pass.
