# Versioned offline model analysis generation

**Decision:** keep the cell-balanced component model as a separate, versioned offline analysis generation. Do not edit active `python/`, `config/`, controller, worker, build, or capture gates to conduct discovery analysis. The existing capture source and build stay the prediction runtime; the new generation owns model fitting, its source closure, and reproducibility evidence.

**Scope:** compare candidates A, B, and C on qualified discovery cells. Candidate C uses the staged cell-balanced operator fit and its existing nested component crossfit. Re-select alpha inside the nested discovery protocol because component weighting changes the objective scale. Freeze one model bundle and its model hash from discovery before confirmation is opened. Do not re-fit, retune, or change the weighting policy after confirmation begins. This is a design only: no campaign data were loaded, no model was fitted, and no confirmation or reserve records were read.

## Current source contracts

1. `campaign.py freeze` requires successful `discovery`, `platform-discovery`, `operator-mapping`, `auxiliary`, and `platform-auxiliary` gates. It exports discovery and auxiliary records and writes the model to the single canonical path `evidence/models/frozen.json`. `campaign.py report` is later gated by `confirmation`, `freeze`, and `platform-confirmation`, then evaluates that canonical bundle against confirmation receipts. See `python/campaign.py:1090-1130`.

2. The source freeze includes all files under `python/` and `config/`. Editing active `python/models.py` therefore changes the frozen source identity and crosses the capture/build qualification boundary. See `python/archive.py:279-288,350-367` and `python/campaign.py:316-322`.

3. Confirmation predictions already have a usable unchanged integration seam. `controller.execute_attempt` creates the request and preinvoke snapshot, imports active `models.receipt`, loads `evidence/models/frozen.json`, writes the prediction receipt, and appends it before writing the worker `DISPATCH`. The attempt ID is created by the controller at this point, so offline analysis should not fabricate entries in `evidence/predictions/confirmation.jsonl`. See `python/controller.py:2139-2162`.

4. Active `models.validate_bundle` accepts schema 3, verifies the bundle checksum and A/B/C candidate structures, and validates ridge feature arrays and C's operator structures. It does not reject additional top-level protocol metadata or additional ridge metadata. In the staged candidate, `sample_weighting`, `training_cell_ids`, and `protocol.operator_component_weighting` are additional descriptive fields; the coefficient/mean/std/features structures consumed by `ridge_predict` remain present. `models.receipt` computes from the selected bundle and preinvoke features. Thus the staged bundle appears compatible with unchanged active prediction/report code. This is a source-contract conclusion; no fitted weighted bundle was available for end-to-end acceptance. See `python/models.py:726-815,816-869` and the stage source diff.

5. The staged model's CLI cannot be invoked in place as a drop-in freeze command. Its `__main__` freeze branch sets its campaign root to `Path(__file__).resolve().parents[1]`, loads `config/campaign.json`, and passes that root to the historical-transfer and billing-contract loaders. In the current stage directory, that root is the qualification package and it does not contain the required campaign tree. `freeze()` also hashes source files relative to the same `__file__`-derived root. A dedicated analysis-generation tree or a versioned explicit-root wrapper is required; invoking the staged CLI against the capture checkout does not override this root. See stage `models.py:649-722,1144-1158` and `python/historical_transfer.py:19-23`, `python/reporting.py:226-240`.

6. Current `offline_replay.replay` is a final confirmation replay. It requires the retained frozen model, confirmation report, and confirmation prediction ledger, then recomputes confirmation receipts and the report. It also verifies the supplied archive manifest, whose closure may include sealed reserve bytes. It is not an analysis-time discovery refit/replay entry point and should not be invoked for this design's no-reserve-read workflow. See `python/offline_replay.py:26-49,84-120`.

## Proposed evidence layout and admission gate

Create a new immutable generation directory per analysis, for example:

```text
evidence/analysis-generations/offline-component-v1/
  admission.json
  generation-manifest.json
  inputs/discovery.jsonl
  inputs/discovery.cells.json
  inputs/discovery.provenance.json
  inputs/auxiliary.jsonl
  inputs/auxiliary.cells.json
  inputs/auxiliary.provenance.json
  source/python/...
  source/config/model-protocol.json
  model/frozen.json
  validation/discovery-validation.json
  validation/fold-and-auxiliary-exclusions.json
  validation/preinvoke-predictions.jsonl
  replay/reproduction.json
```

The package is an analysis artifact, not a campaign gate or permission to dispatch. Its admission record should bind only the current `freeze-source`, `build`, `operator-mapping`, `discovery`, `platform-discovery`, `auxiliary`, and `platform-auxiliary` gate receipt hashes; campaign config/source-freeze/build hashes; and the exact discovery/auxiliary derivation input and sidecar hashes. Verify only those named gates and paths. Reject a stale gate, changed input, mixed campaign/build/config/data identity, missing required discovery evidence, duplicate IDs, or a preexisting output generation. Never enumerate or open the reserve ledger, reserve archive, reserve gate, or reserve prediction/report paths. Do not call generic `offline_replay.replay` for this admission or generation replay.

Build a self-contained **analysis-only source root** below the generation. Copy the staged weighted `models.py` into `source/python/models.py`; include the exact pinned support sources and `config/model-protocol.json` that its freeze metadata hashes. Keep the capture-root copies of historical-transfer and billing contracts read-only inputs and record their hashes and the captured source/build/config identities. Resolve that root-layout issue inside the versioned analysis driver or generation tree, not by changing the active capture code. Record both identities separately:

- `analysis_fit_source_sha256`: staged weighted trainer and its pinned support sources;
- `capture_prediction_runtime_sha256`: active `python/models.py`, `python/controller.py`, model-protocol/config and the exact source-freeze/build identities that will interpret the bundle.

The trainer's generated `implementation.source_sha256` must describe the actual analysis-generation copies, not claim that the changed trainer was part of the frozen capture source. Add a top-level `analysis_generation` object (before recomputing `model_sha256`) that binds the generation ID, weighting policy ID/hash, discovery and auxiliary source/derived hashes, campaign/build identity, sorted training cell IDs, fold membership, per-fold auxiliary exclusions, both objective-specific alpha searches, selected A/B/C candidates, and the runtime-source identity. Recompute the schema-3 bundle hash after adding this metadata. Keep `model/frozen.json` at the generation path; do not overwrite the canonical campaign model during analysis.

## Fitting and prediction protocol

- Reuse the production derivation semantics for discovery and auxiliary exports and retain their `.cells.json` and `.provenance.json` sidecars. The fitting population is complete, retained, qualified, plan-parity-matched discovery cells only. Apply the frozen mapping to operator rows as the existing freeze path does. The existing `cell_means` refuses reserve records and enforces one campaign identity, cell-level repetitions, preinvoke feature consistency, and target-boundary consistency (`python/models.py:288-345`). Auxiliary rows remain separate from wall-time targets and pass through the existing tuple/query exclusion rules.
- Evaluate A, B, and C using the staged implementation's five-fold cell-grouped outer and inner selection. Keep the existing candidate-complexity/tie rule and the independently nested `query_collect_ns` secondary objective. For C, assign pooled operator rows weight `1 / supported-node-count-in-cell`; within each eligible family model assign `1 / supported-node-count-in-cell-family`. Preserve every supported physical node. Apply those weights in every nested alpha fit and every operator crossfit, including tuple-matched auxiliary exclusions; refit C's final operator component on all eligible discovery plus eligible auxiliary rows only after alpha selection. Do not reuse alpha values or coefficients from the unweighted bundle. Source is stage `models.py:442-474,481-530,567-620,649-722`; stage README records this protocol and its synthetic test boundary.
- Write a discovery validation report with all outer fold train/test IDs, inner alpha scores, complexity, C crossfit training/held IDs and auxiliary exclusions, candidate errors, and the selected candidate. The test report must label itself discovery-only; it is not confirmation accuracy or Lambda execution evidence.
- After freezing, create analysis-only preinvoke prediction rows from the frozen bundle and captured preinvoke cell snapshots, clearly identified as generation predictions rather than controller receipts. For actual confirmation attempts, leave receipt generation to the unchanged controller seam: it binds the actual attempt/request identity before `DISPATCH` and appends the standard receipt. Never prepopulate or merge generated catalog rows into the confirmation receipt ledger.

## Replay seam and later runtime handoff

The generation-specific verifier/replayer should be a separate offline script under the generation (or a separately versioned `evidence/analysis-tools/` package), with a strict allowlist of that generation's manifest, discovery/auxiliary inputs, source copies, frozen model, and prediction outputs. Deny sockets, `getaddrinfo`, subprocesses, and shell execution as `offline_replay` does; additionally do not load a closure-wide archive manifest, access S3/rehydration, or inspect reserve paths. It should:

1. Verify every input/source/output hash and gate binding from the generation manifest.
2. Load only the named discovery and auxiliary inputs; rerun the pinned weighted A/B/C fits and compare the regenerated model and validation outputs by hash.
3. Validate `model/frozen.json` with the unchanged active `models.validate_bundle`; recompute preinvoke catalog predictions with active `models.receipt` or pure prediction functions and compare deterministic prediction fields.
4. Report `OFFLINE_DISCOVERY_MODEL_REPRODUCED` only for these derivations and predictions. Do not claim post-confirmation replay or model accuracy.

When the discovery generation is selected for a later confirmation phase, handoff is a separately reviewed artifact-copy step from this immutable generation to the active `evidence/models/frozen.json` canonical path. Recheck the capture freeze/build identity and the active validator on the copied bundle before opening confirmation. The controller then issues actual preinvoke receipts under the new model hash; the existing report consumes those receipts. After confirmation has completed, the existing final replay can reproduce the frozen model, original receipts, and report, but that later replay is a different evidence stage and its archive-integrity scope must be stated. Never tune from that report or from reserve results.

## Concrete compatibility result

No active formatter incompatibility was found in the inspected schema-3 validator: the stage additions are metadata around unchanged inference arrays and candidate structures, so the active `receipt` and `evaluate` surfaces are designed to consume the weighted coefficients. The concrete integration issue is the staged CLI's `__file__`-relative campaign root and source-hash root. The recommended resolution is a separately versioned analysis generation with explicit, hash-bound analysis source copies and capture-root contract inputs. No active-source qualification or rebuild is indicated by this design alone because inference remains in the current frozen runtime source; a source/contract change discovered during implementation would require a new review before use.

## Sources

All inspected source hashes are recorded in [SOURCE-HASHES.json](SOURCE-HASHES.json). The line references above describe the inspected checkout at those hashes. The stage package README reports 10 passing synthetic pipeline tests for the staged candidate; those tests establish synthetic implementation behavior only, not research accuracy or campaign-data generalization.
