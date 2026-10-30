# Executable discovery core, staged only

This is the first executable integration slice, not an admitted schema-4 model pipeline. No active files, observations, coefficients, campaigns or reserve records were changed or read. Tests fit synthetic targets only. The real 160-cell static metadata is inspected without measured outcomes.

## Exact reuse and implemented path

`legacy(root)` verifies adapter-pins.json against all current python/*.py bytes and the separately staged pre-open guard candidate af55f7bc9cc9c9d5ff7e9a265dc98f2c637a02a50639023e64ba1e898b08db30, then imports that candidate. Its A/B/C scientific fit/predict functions are reused unchanged. Regression tests compare exact fitted dictionaries and predictions. Schema-3 loading/freezing is not intercepted. The copied foundation is checked against fd4292bcd58e347766d6c0d08c3645bb61c375da23a9c18eef90bd5596765229 before import.

`verified_main_store` verifies pinned original static catalog/descriptors via the foundation, retaining per-cell plan/content identities and full original preinvoke features. Every prediction first looks up the original cell and verifies its identities, plan SHA and features. C_W/C_R predictions use this static node graph, not observed node records. The generic StaticStore permits hash-bound synthetic fixtures; this is not an independently reviewed production auxiliary catalog issuer.

`fit` preserves A/B/C. C_W retains legacy five node features and 14 query summary features with weighted component fits. C_R uses the 16/28 foundation feature sets. Both use the original B outer-stage fitter to preserve disjoint-stage checks and the original outer feature equations. Query wall fitting uses equal main-cell rows and fresh out-of-fold component predictions; auxiliary streaming wall targets are never fitted. Component family support requires five main cells. Supported-name vocabulary is conservatively main-training-only. All λ=0 paths exclude auxiliary data before component preprocessing and target access. Positive auxiliary λ requires qualified auxiliary rows, an externally hash-bound static store containing those cells, and the approved auxiliary provenance contract; this slice does not issue that contract. C_R rejects every positive λ until its independent T112 descriptor review.

`tune` evaluates the fixed alpha grid .01/.1/1/10/100 and C_W lambda grid 0/.25/.5. Other variants have λ0; legacy C retains its existing auxiliary science. Every inner candidate fit makes fresh component crossfits. Auxiliary exclusions reuse the original filter_auxiliary at outer, inner and component-crossfit boundaries. Tie-breaking within a variant is lower MAPE, larger alpha, then smaller lambda. `discover` performs five outer folds, independent handler and query searches, and common cell denominators. Handler selection chooses lowest complexity within one absolute MAPE point, then A/B/C/C_W/C_R. Secondary query selection independently minimizes query MAPE, complexity, then that order. Complexity counts actual stored regression coefficients plus intercepts across outer/query/pooled/family models. Audits retain outer, inner and component training/held cell identities. Foundation weighting preserves summed-loss alpha convention.

The executable output is labeled STAGED_EXECUTABLE_DISCOVERY_CORE_V1 and not_deployable=true. It is intentionally not schema_version=4 or FROZEN_FROM_DISCOVERY.

## Validation and boundaries

The synthetic fixture has 15 distinct cells, sufficient for outer→inner→component five-fold splits. Tests exercise both objectives, every rich inner alpha, C_W's 15 alpha/lambda choices, nested audit disjointness, common population IDs, target-poisoned held prediction, mutated static store/identity/feature refusal, original A/B/C exact fit/predict compatibility, fixed candidate ties, protected training blocks and the actual static-only catalog closure. Foundation's 12 tests separately validate weighted math/nonfinite/missing-path behavior.

No claims are made that schema-4 validators, pre-dispatch receipts, evaluate/explanation/replay, production qualified-row ingestion, target mapping receipt validation, auxiliary static issuer, holdout diagnostic reports, or journal rendering are implemented. These are the remaining end-to-end integration slice. In particular, this code must not issue a real dispatch receipt or evaluate confirmation. A later wrapper must bind source/protocol/eligibility receipts, validate complete model feature/shape state and all nested audit manifests, issue original-snapshot predictions durably before dispatch, enforce common feasibility denominators/plan parity and actual request joins, and provide separate schema3/schema4 loader/replay routes. No source promotion should occur until those tests and the existing campaign gates pass.

The legacy ridge predictor is reused for outer stages and baseline compatibility; complete schema4 tamper/nonfinite validation for those models is a remaining loader requirement. The core rejects nonfinite final stage values, but does not claim this detects every finite result manufactured by corrupted legacy model internals. Weighted query/component math has the foundation's stronger fail-closed checks.

## Reproduction

From capture-v10:

```text
PYTHONDONTWRITEBYTECODE=1 OPENBLAS_NUM_THREADS=1 python3 -B -m unittest discover -s evidence/qualification/operator-aware-model-integration-v2 -p 'test_*.py'
```

No network is required. Exact source pins are local. These tests do not dispatch Lambda or read measurement files.

## V2 resource, grid and lookup correction

V1 remains unchanged in its original package. V2 checks both top-level resource aliases against the hash-bound original preinvoke feature values before prediction, including baseline dispatch through the adapter. Per-lookup integrity hashes only the requested cell against the digest bound at construction; it does not cache verification. Full-store closure is verified at construction, snapshot/export, and start/end of each fit. Mutating an unrelated cell therefore does not burden an unrelated lookup, but snapshot or fit admission refuses it. Used-cell mutation, foreign IDs, current feature mutation and resource-alias mutation refuse immediately.

C_W tuning collapses its lambda grid to effective zero when there are no potentially eligible auxiliary component rows. A qualified auxiliary block with a validated supported component retains the original 15 combinations; fold exclusions can still make a particular training fold auxiliary-empty, whose weight receipt explicitly records effective zero. All candidate alpha choices remain. This avoids redundant no-auxiliary fits without changing the regression objective.

Nine synthetic tests cover the complete nested rich pipeline, the nonempty-auxiliary 15-grid path, source-store mutation scopes and exact C_W/C_R model/prediction equality against frozen V1 at the same alpha/lambda. The run is approximately 3.5 seconds for this small synthetic suite versus V1's approximately 6.3 seconds for six tests. This is a local test observation, not a projected full-campaign speedup: redundant empty-auxiliary grid fits and whole-store per-node digests were removed, while model equations remain identical. No measurement performance claim is made.
