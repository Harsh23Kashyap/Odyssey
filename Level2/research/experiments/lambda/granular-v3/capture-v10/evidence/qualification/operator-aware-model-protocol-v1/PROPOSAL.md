# Proposed discovery protocol: weighted and richer operator-aware ridge variants

Status: DESIGN ONLY, pending root review and later source renewal. No code was installed, timing targets read, model fitted or measurement ledger opened. No confirmation/reserve data was accessed. This proposal applies the approved direction to use more coefficients when discovery evidence supports them; it does not claim improved error.

Brainstorming/data-scientist skills were used for approach comparison and experimental design. Existing approved scope and the instruction not to ask routine questions supply the decisions below. No implementation approval is inferred from this design document.

## 1. Chosen scope and alternatives

Keep A/B/C exactly as implemented and report them unchanged. Add C_W to isolate equal-cell component weighting, and C_R to add the verified static descriptors and graph summaries. Continue ridge rather than adding trees/neural models: interpretability and a bounded search matter on160 configured cells. A richer typed join/expression/footer descriptor model is a later alternative, since those fields are not in the verified v2 descriptor output; do not silently invent or parse them during this experiment.

| Variant | Component features / fitting | Query-wall features |
|---|---|---|
| A/B/C | Original source definitions, transformations, weighting and alpha selection retained as baselines. | Original definitions. |
| C_W | Original5 component features; explicit equal-main-cell weighted fit. | Original C summaries, fitted on main-cell out-of-fold component predictions. |
| C_R | C_W plus nullable output row/byte estimates, quality/availability masks and node graph counts. | Original C14 summaries +8 supported-family predicted-work sums +one path-work proxy and its availability mask +4 static graph counts =28 columns. |

A/B/C models must never be renamed or retroactively labeled as weighted/rich. C_W and C_R have explicit variant IDs and new implementation hashes.

## 2. Exact static source and admission

Bind descriptors.root-r1.json SHA fce29fed01482816a0d6fc56a474093bd690d59db6c541fa894c1357f7441c77, original main catalog SHA447ee53f35f3a9ce2c23cbdb1b26691c2000703fc5cb1d399b1466378d882ffd and parser SHA bfadd3664082a3838dd5f666006c41c5dda6200c975fe06fd0fbe47fc03f915e. The verified artifact has160 cells and2984 unique node records. Its static quality counts are2760 INEXACT/224 EXACT row estimates; byte estimates are1612 ABSENT/1164 INEXACT/208 EXACT. These are metadata counts, not performance results.

Join descriptors to the original preinvoke snapshot by exact cell ID, node ID/name/family, resource settings, plan fingerprint, SQL/data/catalog identities and parser/source hashes. Reject graph cycles, duplicate/foreign nodes, numeric MISMATCH and malformed identity. Preserve every raw precision string and parser result. Raw node availability WORKER_PRECOLLECTION is not alone proof of pre-invocation availability: its original catalog record must carry validated metadata-only, query_executed=false/PREINVOKE provenance and plan/input parity.

All rich numeric features are static. Realized input/output rows, decode/scan/spill/operator timings and resource observations remain targets/diagnostics only. A descriptor failure must not remove troublesome cells from a candidate's validation denominator: declare the variant unavailable or an explicit abstention under the common-population policy.

The present descriptor artifact covers main cells only. Positive auxiliary weight for C_R requires a separately hash-bound extraction of the112 T preinvoke catalogs with the same parser and no-execution/parity checks. That is offline metadata work, not a new Lambda query. W output fixtures remain excluded from operator training. Until T descriptors pass, only lambda=0 is eligible for C_R; C_W can use the already validated original auxiliary static feature contract. Do not fill absent T descriptors by guessing main descriptors.

## 3. Fixed component feature schema (16 columns)

Feature order is frozen in protocol.proposed.json:

- Original5: input_rows, input_bytes (known whole-query totals), partition_count (this node), memory_mb, target_partitions.
- Nullable node_est_output_rows and node_est_output_bytes. These are this node's output statistics, not measured inputs or guaranteed cardinalities.
- node_depth, node_child_count, node_parent_count from the verified graph extractor. Depth is the maximum root-to-node edge distance. Shared nodes are represented once.
- For each estimate, available, inexact and unsupported binary flags (6 total).

EXACT(value) gives available=1/inexact=0/unsupported=0. INEXACT(value) gives1/1/0. ABSENT gives0/0/0. A recognized unsupported precision representation gives0/0/1, retains its raw text and does not use an unverified numeric value. An identity mismatch or numeric disagreement is an admission error, not ordinary missingness. Unknown parser versions/states are rejected.

Apply log1p to nonnegative row/byte numeric features; keep partition/resource/graph counts and masks as identity transforms. Exact0 is a real available value: log1p(0)=0. Missing values remain null in raw vectors. Impute each missing transformed numeric value with its weighted observed-training mean. If a column is all missing in that fit, use transformed0, record ALL_MISSING, and preserve its masks; its constant standardized training column has coefficient0 under ridge. Compute means/std only after that fit-specific imputation. Do not use held-out values to choose imputations or columns. Store fixed columns, including constants, to avoid fold-dependent schemas.

## 4. Equal-cell component objective

Construct one cell-mean component target per measured supported node using the existing validated native metric definition and repetition coverage. Unsupported/unmeasured timings stay unavailable; never create zero targets. Apply the following independently to the pooled component fit and every family fit; cell/node counts are recomputed inside every training fold.

Let M be the number of main training cells with at least one eligible node in this fit scope, A the analogous auxiliary count, and n_c the eligible node count in cell c. Before mixing, every main cell has total weight1, so each node weight is1/n_c. For a chosen lambda, every auxiliary cell has total weight lambda*M/A, divided across its n_c nodes. Divide all weights by1+lambda, so final total fit weight is M and auxiliary/main total mass ratio is lambda. If A=0, set effective lambda=0. If M=0, the fit is unavailable; auxiliary evidence cannot create an unsupported main-workload family.

Exclude zero-weight rows before preprocessing, supported-name vocabulary construction and family eligibility; lambda=0 must behave exactly like no auxiliary training data. Require at least5 distinct main cells for a family-specific fit; otherwise use the pooled fit. Do not count a large auxiliary suite as5 main cells. Main cells remain mutually equal even when one plan contains more operators. Archive exact cell totals, node counts, effective lambda and weight sums for every fit.

For transformed/imputed training x_i and log target y_i=ln(1+t_i):

mu_j = sum(w_i*x_ij)/sum(w_i)

sigma_j = sqrt(sum(w_i*(x_ij-mu_j)^2)/sum(w_i)); use1 for a constant column.

z_ij = (x_ij-mu_j)/sigma_j

y_bar = sum(w_i*y_i)/sum(w_i)

beta = solve(Z^T W Z + alpha I, Z^T W (y-y_bar))

intercept = y_bar; the intercept is not penalized. Prediction uses the existing nonnegative expm1(clipped log score) inverse. Weights multiply the ridge normal equations directly (equivalently scale each centered row by sqrt(w_i)); do not multiply target values alone. The declared objective is summed weighted squared error +alpha*||beta||^2 with total weight M. This fixes regularization mass across different node counts. Do not silently substitute a mean-loss alpha convention.

Query-wall and disjoint outer-stage regressions use one main cell mean row with weight1. Auxiliary streaming-sink wall time is never a main query wall target. The weighting correction applies only to C_W/C_R components; baseline C remains unchanged.

## 5. Query-wall summaries and overlap semantics

For C_R retain C's14 features. Add predicted_supported_<family>_work_ns for the8 fixed families scan/filter/projection/aggregate/join/sort/repartition/other. Each is a sum over supported predicted nodes, not an assertion of actual total family time; an empty supported set has mathematical sum0 and the static family/unsupported counts remain visible.

Add predicted_path_work_ns: maximum sum of predicted node work along a root-to-leaf graph path, computed by DAG dynamic programming. It is a structural work proxy, not a measured critical-path wall time. Native component work can include descheduling, multiple partitions and overlapping scopes. Never add this proxy directly to handler time. If the frozen component model lacks a supported name on the graph, the path value is null and path_proxy_available=0; impute it using only the query-wall training set and retain the mask. Do not manufacture a full path by assigning unknown nodes zero duration.

Add static plan_max_depth, plan_root_count, plan_leaf_count and plan_shared_node_count (parent_count>1). Use exact parent_ids edges from the hash-bound original catalog (the descriptor output alone does not contain edges), and recheck derived counts/depth against the descriptor artifact. Count each shared node once. Do not infer build/probe sides from node IDs or divide work by partitions and call it observed skew. This bounded variant uses only verified graph metrics; richer join semantics can be a separate later proposal.

The query-wall model learns from these predicted summaries. Handler prediction adds only the predicted disjoint outer stages. All overlapping component values remain summaries/targets, not an additive wall-time decomposition.

## 6. Frozen discovery search and validation

Candidate registry is A,B,C,C_W,C_R, in that tie order. Original A/B/C retain their source behavior and alpha grid0.01,0.1,1,10,100. C_W/C_R use the same alpha grid and auxiliary mass grid lambda in{0,0.25,0.5}. Lambda is chosen only from discovery validation, not confirmation. Absent eligible auxiliary data collapses duplicate lambda configurations to effective0.

Use the current deterministic5-fold cell assignment. All repetitions, nodes and partitions of a cell remain together. Outer folds estimate each candidate's error. Within each outer-training set, use fresh5-fold grouped inner validation jointly to choose alpha/lambda. Inside every candidate training fit, build fresh5-fold operator out-of-fold predictions for the main query-wall training rows. Fit imputations/weighted means/std/component models separately inside each such component training partition. Never reuse globally produced operator OOF features across outer/inner boundaries. Auxiliary filtering excludes held-out resource tuples at every layer, and excludes the held-out query/scale/memory dimension in its separate stress diagnostic as already declared.

Primary score is equal-main-cell handler MAPE on the same eligible discovery population. If a variant cannot predict a validation cell, report it and do not give that variant a smaller-denominator winning score. Exact inner-score ties choose larger alpha, then smaller lambda. Fit the chosen configuration on all eligible discovery cells only after its outer score is recorded.

Final primary selection keeps the existing rule: among variants within1 absolute MAPE percentage point of the best outer score, choose the smallest regression parameter count; use the registry order only for remaining ties. Independently repeat objective-specific tuning/architecture selection for the secondary query model. Freeze both; confirmation never switches the primary model. Report bias, MAE, RMSE, median/p90/p95 error, coverage and per-query/resource breakdowns as already planned. No improvement threshold is guaranteed.

## 7. Complexity, model and prediction receipts

Keep the comparable selection count as number of stored regression coefficients plus intercepts across outer stages, pooled component and actually fitted family models. Count fixed zero columns too, matching existing model_complexity semantics. Record preprocessing-state count separately; imputation/means/std are derived training state, not extra supervised regression coefficients. C_R has16 component columns and28 query-wall columns; count actual family models, never hypothetical fallbacks. Do not compare C_R feature count alone against C's complete parameter count.

Introduce model bundle schema4/prediction receipt schema4 with a versioned loader; preserve schema3 A/B/C reading/inference unchanged. Add variant_id, candidate_family, exact protocol/descriptor/parser/catalog/source hashes, fixed feature order/transforms/mask definitions, target mapping/units/overlap semantics, selected alpha/lambda, weight normalization, training identities, fitted imputation/mean/std/coefficient/intercept arrays, supported-name/family fallback policy, graph summary rules and fold/crossfit audit IDs. Keep regression_parameter_count and preprocessing_state_count separate.

Persist a compact crossfit manifest containing cell-level train/held sets, auxiliary exclusions, fit weight totals, imputation states and hashes of generated component summaries. It must prove that no held-cell target or preprocessing input entered its producer fit. Bind it in the frozen bundle and archive full fold receipts separately.

Every original before-invocation prediction receipt binds variant/model SHA, descriptor lookup/cell/node vector checksum, source plan/SQL/data/resource identities, selected objectives, predicted stages, timestamp and DISPATCH checksum anchor. It must use the original catalog/snapshot, never realized rows/work. Prediction cannot look up descriptor values by observed runtime node counts. Confirmation validates the same frozen descriptor source; structural mismatch is an abstention, with existing denominator rules retained. Do not retrofit schema4 receipts onto already dispatched observations.

## 8. Implementation and tests for later source renewal

1. Add immutable feature/weight protocol loader and schema4 validators; leave active functions unchanged until reviewed promotion.
2. Implement descriptor join, masks and weighted preprocessor as pure functions, with no ledger or network dependencies.
3. Add C_W/C_R dispatch and weighted ridge; preserve baseline outputs on fixed synthetic fixtures.
4. Extend nested search/audit manifests and static query summaries; enforce source/availability allowlists.
5. Extend coefficient explanation and receipt generation, then update normal freeze/report/replay integration under a fresh source closure.

Required synthetic checks: EXACT0 differs from ABSENT; unsupported masks remain explicit; weighted imputation/means/std use training rows only; duplicated identical node rows within one cell leave its aggregate influence unchanged; family weights each sum to the declared cell mass; alpha0 analytic weighted least-squares fixture (test only) and positive-alpha normal equations agree; no family trained from auxiliary-only cells; no target read by prediction; modifying held targets cannot change producer summaries; inner/outer/crossfit cell disjointness; lambda filtered fold-by-fold; graph cycles/shared nodes/path missingness; main/aux wall target separation; full candidate complexity ties; schema3 backward inference; descriptor/receipt/source tamper and protected-path rejection before open.

Only after source tests and root review should discovery measurements be read for fitting. Archive every experiment and rationale in the canonical engineering journal, including unavailable variants and failed fits. The specification/protocol here are proposal artifacts only; no coefficients or performance results are supplied. No new Lambda measurements are required for these already captured static fields.

Toy weight check (not measured data): with two main cells containing1 and3 eligible nodes, two auxiliary cells and lambda=.25, normalization gives each main cell total.8 and each auxiliary cell total.2. Main node weights are.8 versus.8/3, so the three-node cell does not receive triple influence; total weight remains2 and auxiliary/main mass ratio is.25.
