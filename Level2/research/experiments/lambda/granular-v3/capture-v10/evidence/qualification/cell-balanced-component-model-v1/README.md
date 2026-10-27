# Evidence-only cell-balanced component ridge candidate

Status: staged offline analysis candidate; not integrated into the active capture source, not selected, and not fitted to campaign data.

The staged patch gives every represented cell total pooled operator weight one and every cell/family total family-fit weight one. It retains all physical nodes. Weighted means, population standard deviations, log-target intercepts and ridge normal equations use the same training-row weights. Because this changes objective scale from node count to cell count, alpha must be selected again through discovery-only nested validation.

## Actual synthetic validation

Final action `cb3e44828b224a0e80bc300755814ca5` passed all 10 tests using the pinned offline Python 3.14.7 / NumPy 2.4.4 environment. The five new tests exercise the actual select_alpha -> fit_candidate(C) -> component crossfit -> wall ridge -> held prediction pipeline, with synthetic main and auxiliary cells. Spies assert outer held cells never enter component training, each predicted component cell and its tuple-matched auxiliary cell are absent from that fit, auxiliary exclusions recur through nested calls, and returned predictions are finite. The suite also checks family activation at five cells, equal weight despite unequal physical-node counts, numerical equivalence against the untouched active ridge implementation for uniform weights, duplicate-cell rejection, and prediction independence from realized targets.

No campaign dataset, confirmation or reserve records were loaded. Synthetic fits establish implementation behavior, not research accuracy or generalization.

The first new-suite action `df5e2f8d71a94be4a4482f20e57ac05e` failed one test-only cardinality assertion: it counted auxiliary and main training IDs together when checking reduction in main cells. The original test is preserved under review-originals. The assertion was corrected to count main IDs only; action `0daef84a556a45a3b9e6b2a2372f3444` passed. The final action then added a direct tuple-matched auxiliary exclusion assertion and passed again. No model implementation change was required for this correction.

## Integration gate before selection

Keep this package staged during capture. Introduce a separately versioned offline analysis generation before discovery selection; preserve raw observations and the frozen capture source/build. Pin analysis source, weighting policy, training-cell IDs, folds, auxiliary exclusions, alpha grid/search, learned preprocessing and coefficients in its model manifest. Re-run actual frozen predictions and offline reproduction checks once qualified discovery data exists. Do not reuse old alpha/coefficients or inspect confirmation/reserve for tuning.

Current active python/models.py SHA256: d45d3316e49512686e73259291a577300cbc727c5680eb40b88217b0df9bdd83.
Staged model SHA256: 3cb17b81de96fa2697c605d8c01e8d0d1113a28c27326c1396eabf14461f5546.
New pipeline test SHA256: 20c35c78059597fe4932e905c5297d8d093f44aadfa0f398cf293513c58babcc.

The active-to-staged source diff and original tests are preserved in review-originals. Active Python sources were not edited.
