# Staged operator-aware model foundation

Status: implementation foundation only, pending independent review and later source renewal. This package does not modify active Python, baseline A/B/C, campaign configuration, or measurement ledgers. It makes no model improvement claim.

The parent accepted the bounded C_W/C_R design for staged implementation. Its protocol is `../operator-aware-model-protocol-v1/protocol.proposed.json` (SHA-256 96a71ee14297ce2522480d452f616a04aed507415631b9633efce68504a13486); the explanatory proposal SHA-256 is 43933a197fb9dc30343626cd55d74e53e7c51d8b4bdb414cd357fed08008d775.

## Implemented contracts

`load_verified_static(root)` reads only the hash-pinned main pre-invocation catalog and static descriptor extraction: 160 cells, 2,984 nodes. It checks plan/cell/node identities, precision comparisons, availability, resources and graph structure. No observation or timing-target files are read. Generic `join_cell` deliberately requires caller-supplied provenance; a successful pure join is not proof of archived-byte identity.

The node vector contains the protocol's 16 values: query input rows/bytes, partition count, memory, target partitions, estimated node output rows/bytes, depth, child/parent counts, and three availability/quality indicators per estimate. EXACT zero remains zero. ABSENT/UNSUPPORTED remain null with distinct masks. Numeric mismatches refuse admission. WORKER_PRECOLLECTION becomes an allowed static feature only through the pinned metadata-only catalog provenance.

`component_weights` independently normalizes pooled or one-family training rows. With M main cells and A auxiliary cells, main cell mass is 1/(1+lambda), auxiliary cell mass is lambda*M/[A*(1+lambda)]. Divide cell mass equally among its eligible nodes. Total mass is M; the auxiliary/main ratio is lambda. If A=0 effective lambda is zero. Lambda is restricted to 0, .25, .5. Zero-mass auxiliary rows are excluded before features/targets/preprocessing. A family fit requires five main cells. Caller eligibility decisions must already reflect the frozen target contract; this helper does not derive eligibility from measurements.

`fit_preprocessor` uses training rows and positive weights only. Log1p occurs before imputation. Missing values use the weighted observed-training transformed mean; all-missing columns use zero and retain a flag. Means and population standard deviations are weighted after imputation; constant columns use scale one. Predictions reuse the frozen state. Boolean/nonfinite values, undeclared missingness and invalid weights refuse.

`fit_ridge` minimizes sum(w*(log1p(y)-intercept-Z*beta)^2)+alpha*||beta||^2, with an unpenalized weighted target-mean intercept and alpha>0. It does not divide the loss by total weight. Thus the protocol's alpha convention remains compatible with normalized total mass M. Component targets must be measured and positive; zero native component timers are not automatically valid measurements. Generic/main outer-stage targets may be zero. The regression parameter count is feature count plus intercept; it is not a full pipeline complexity receipt.

`query_summaries` produces the 28 declared columns, including family predicted work, maximum root-to-leaf work proxy and graph counts. Shared nodes are counted once in totals. The path is a structural work proxy, not additive wall time or measured critical path. If any node name lacks training support, path is null with availability zero. Supported-family totals remain explicit partial summaries. Support vocabulary and component predictions must come from the relevant training fold; this foundation does not learn or cross-fit that vocabulary.

`fit_main_wall` accepts one main-only row per cell with equal weight. Missing predicted path is imputed within that training fit. Auxiliary streaming wall targets are rejected.

## Validation

Run from capture-v10:

```text
PYTHONDONTWRITEBYTECODE=1 python3 -B -m unittest discover -s evidence/qualification/operator-aware-model-candidate-v1 -p 'test_*.py'
```

Twelve tests passed (action output f03420). The preceding ten-test checkpoint and frozen source bytes are retained under history/pre-nonfinite-guard. They include independent weighted normal equations, invariance to splitting a node's weight among identical copies, train-only missing-path behavior, actual static metadata closure, precision/missing-vs-zero cases, lambda-zero poison target/feature access, unsupported graph paths, cycles and invalid numeric inputs. Prediction validates feature-policy/vector shape, finite imputation/means/scales, strictly positive scales, coefficient shape and finite coefficients/intercept/standardized outputs/log-score before clipping. Synthetic NaN model state and overflow from finite inputs refuse rather than returning a manufactured zero. Intentional finite log-score clipping at [-20,700] remains. All fits use synthetic values only. The earlier eight-test checkpoint ac0f00 also passed; it is not substituted for the final ten-test run.

## Deliberately deferred

No observation ingestion, fold assignment/search, nested component cross-fitting, C_W/C_R candidate integration, alpha/lambda selection, auxiliary descriptor extraction, schema-4 manifest, model freezing, confirmation prediction, reserve access, or final report is implemented here. Positive auxiliary mass is a pure synthetic-tested facility; C_R real auxiliary use remains unavailable until a pinned T112 static descriptor closure exists. The caller must enforce feature availability, fold provenance, eligible native target identity, holdouts and prediction receipts. Existing A/B/C remains untouched. Path-name/alias guards are procedural only, not an OS sandbox or hardlink-identity detector.

The pure graph API accepts an acyclic graph with multiple roots. The pinned descriptor extractor/catalog has a narrower single-root plan contract; generic graph success does not certify extractor compatibility.
