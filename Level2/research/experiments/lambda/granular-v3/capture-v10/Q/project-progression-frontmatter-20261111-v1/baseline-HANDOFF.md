# Handoff
> Written: 2026-10-11T05:12:02.931162+00:00 | Branch: implementation `codex/lambda-full-v1` | Dir: `/Users/harshkashyap/Projects/Research/University of Edinburgh/.implementation/lambda-full-v1/Level2/lambda-model-v2`

## Goal

Implement the approved limited Lambda cost-model revision, run matched fresh calibration/development/confirmation, preserve the original result, and deliver raw evidence, a frozen v2 model, complete validation tables and a clear six-page mentor brief. Testing authorization is established. Costs are recorded without a dollar ceiling.

## Current state

- **Done:** The limited A/B/C revision and matched fresh cloud campaign completed all 24 ordered gates. Frozen source, build, SQL, input, raw, model, prediction, analysis and report hashes verified before administrative cleanup.
- **Done:** Fresh calibration: 48 complete, 0 infeasible, 0 capped incomplete out of 48 terminal cells. Fresh development: 157 complete, 2 infeasible, 1 capped incomplete out of 160 terminal cells.
- **Done:** Untouched fresh confirmation: 158 complete, 2 infeasible, 0 capped incomplete, 160/160 terminal cells; 1580 retained warm query observations. Failed rows never enter timing means and all exclusions remain in the feasibility ledger.
- **Done:** Development selected B before confirmation. Fresh handler MAPE 7.9602%, signed bias 0.0640%; 138/158 cells below 15% APE (87.34%).
- **Done:** Original unchanged A on the same fresh observations: 29.6651% handler MAPE. The original campaign's 29.41% remains preserved. Saved-data B 7.64% and C 6.71% remain exploratory.
- **Done:** Fresh qualification outcome: **MISS: at least one research target missed; result preserved without retuning**. overall_mape_below_10=PASS; every_query_mean_ape_below_15=PASS; at_least_90_percent_cells_below_15=MISS.
- **Done:** Per-query fresh mean APE: Q1 8.4441%, Q18 11.2622%, Q3 7.6564%, Q6 4.5645%, Q9 8.0801%. Stage errors, dimension bias, absolute error, and fastest/cheapest resource-choice regret are preserved separately in the scored report.
- **Done:** Every retained development/confirmation prediction has a hash-bound pre-execution snapshot verified against the block's frozen model. Confirmation did not change coefficients or candidate selection.
- **Done:** The final six-page mentor brief passed PDF geometry/A4 validation and human-visible six-page visual QA. Historical, exploratory, fresh-development and fresh-confirmation evidence remain distinctly labeled; footer date removed.
- **Done:** Four intended `harsh-lambda-model-v2-m{1769,3072,6144,10240}` worker functions removed only after build/deployment/live-inventory evidence was archived. The scoped cleanup receipt verifies all four absent. The original shared S3 input/evidence bucket and v2 CloudWatch log groups remain for review.
- **Done:** Usage includes 4222 observed invocations and 0 missing platform records. Known measured gross cost estimate USD 10.036052; this excludes storage run rates, unresolved ingestion/retries, account discounts and actual-charge reconciliation.
- **Done:** Reproducible file/hash archive: `evidence/FINAL-ARCHIVE-MANIFEST.json`; pre-cleanup inventory archive: `evidence/admin/PRE-CLEANUP-ARCHIVE-MANIFEST.json`. External frozen source is retained in `evidence/admin/frozen-source-closure/`.
- **Done:** Final mandatory completion audit verified; no required campaign work remains.
- **Gaps:** Direct Parquet decode remains null/NOT_INSTRUMENTED. Cost Explorer actual-charge reconciliation is unavailable. S3 retries/partial transfers and CloudWatch ingestion are not fully measured. Unseen-query/SF/memory holdout performance is a separate development result, not the fresh five-query qualification claim.

Campaign completion status: COMPLETE

## Decisions made

| Decision | Reason |
|---|---|
| Separate revision package, preserve original 29.41% result | Maintains control and research provenance |
| Exactly A/B/C with ridge/log-size transforms | Limits model search and isolates the identified defect |
| Four sequential stages in C | Verification is independently measured; no overlapped fetch/query model |
| Equal cell weight; nested query/SF/memory holdouts | Prevents repeats and held-out preprocessing from inflating accuracy |
| C needs at least 0.5-point development improvement | Candidate choice is predetermined before fresh confirmation |
| Historical seed and fresh bundle use the same worker path | Avoids development/confirmation protocol mismatch |
| Fresh confirmation is untouched until model freeze | Prior confirmation was inspected and cannot qualify a revision |
| Gross usage-based estimates with gaps | Cost Explorer is denied; retries/failed S3 transfers and log ingestion are incompletely measured |

## Open questions

- [ ] Can actual account charges later be reconciled? Current usage-based estimates remain qualified.
- [ ] What separate integration or model-generalization milestone should follow mentor review?
- [ ] Direct decode requires a separately validated timer before any decode-time claim.

## Blockers & dependencies

| Item | Status |
|---|---|
| Required campaign work | Complete |
| Model research targets | Missed target(s) reported; no retuning |
| Actual billing / decode | Explicit measurement gaps; do not invent values |

## Environment

- Root branch `main`, implementation branch `codex/lambda-full-v1`, HEAD `a777184`.
- Reviewed dirty TPCH changes remain in six Rust files; original and revision packages are untracked local research work. No PR/push requested.
- New package uses sibling original `.venv` through a symlink; run `.venv/bin/python`, not system Python, for control/analysis.
- Native Cargo uses `DEVELOPER_DIR=/Library/Developer/CommandLineTools` and sibling target cache. Cargo Lambda 1.9.2 and Zig 0.16.0 exist in the venv.
- Dependencies unchanged: DataFusion 50.3.0, Arrow/Parquet 56.2.1, Tokio 1.53.1.
- Active campaign/controller processes: none at administrative verification; all four v2 workers removed.

## What worked

- Console-backed login in Safari refreshed the intended named profile; fresh STS proved the account/principal.
- Reusing immutable checksummed inputs and correctness references preserved workload identity.
- Strict pure inference and all-cell Python/Rust golden parity reproduced legacy and revised predictions.
- Separate full nested-selection sidecars keep the runtime model below the 1 MiB worker limit.
- Exact-identity deployment recovery avoids changing already published functions.

## What didn't work

- The original raw-size log-duration model has poor scaling and 29.41% handler MAPE.
- Reusing the inspected confirmation as a new holdout would invalidate independent qualification.
- Cost Explorer remains denied. Console sign-in alone must not be treated as proof of current CLI credentials.
- Stale historical `discovery-audit-current.json` is incomplete; use the dated final original audit only for historical diagnostics.
- Old handoff claims about missing Lambda workers and initial permission blockers are superseded; the pre-v2 text is archived beside the baseline.

## Commands

```sh
cd '/Users/harshkashyap/Projects/Research/University of Edinburgh/.implementation/lambda-full-v1/Level2/lambda-model-v2'
# Local verification only; do not rerun the removed cloud workers.
.venv/bin/python evidence/admin/finalize_campaign.py check --visual-qa-wait-seconds 0
.venv/bin/python python/completion.py --evidence evidence --handoff HANDOFF.md --state IMPLEMENTATION-STATE.md --output evidence/completion-audit.json
```
The campaign is source-frozen. New fitting, worker changes or cloud runs require a separately identified experiment. `FINAL-ARCHIVE-MANIFEST.json` excludes itself and mutable completion/administrative receipts to avoid circular hashes.

## Key files

| File | Purpose |
|---|---|
| `/Users/harshkashyap/Projects/Research/University of Edinburgh/.implementation/lambda-full-v1/Level2/lambda-model-v2/README.md` | Scope, model definitions, sampling and commands |
| `/Users/harshkashyap/Projects/Research/University of Edinburgh/.implementation/lambda-full-v1/Level2/lambda-model-v2/python/campaign.py` | Ordered resumable gates |
| `/Users/harshkashyap/Projects/Research/University of Edinburgh/.implementation/lambda-full-v1/Level2/lambda-model-v2/python/models.py` | Nested selection and immutable fitting |
| `/Users/harshkashyap/Projects/Research/University of Edinburgh/.implementation/lambda-full-v1/Level2/lambda-model-v2/python/inference_contract.py` | Python inference contract |
| `/Users/harshkashyap/Projects/Research/University of Edinburgh/.implementation/lambda-full-v1/Level2/lambda-model-v2/src/inference.rs` | Rust v1/v2 inference |
| `/Users/harshkashyap/Projects/Research/University of Edinburgh/.implementation/lambda-full-v1/Level2/lambda-model-v2/src/bin/bootstrap.rs` | Matched worker protocol |
| `/Users/harshkashyap/Projects/Research/University of Edinburgh/.implementation/lambda-full-v1/Level2/lambda-model-v2/evidence/models/historical-seed.json` | Development seed, SHA f1782b4ecbee6bfc72010e93ee0163745f95ca66e1346bc87e966901ed7c4645 |
| `/Users/harshkashyap/Projects/Research/University of Edinburgh/.implementation/lambda-full-v1/Level2/lambda-model-v2/evidence/build/build-manifest.json` | Build/source/ABI/package evidence |
| `/Users/harshkashyap/Projects/Research/University of Edinburgh/.implementation/lambda-full-v1/Level2/lambda-model-v2/evidence/deployment.json` | Four new published workers |
| `/Users/harshkashyap/Projects/Research/University of Edinburgh/.implementation/lambda-full-v1/Level2/lambda-model-v2/evidence/source-freeze.json` | Immutable 101-artifact implementation/build freeze; no active-source edits |
| `/Users/harshkashyap/Projects/Research/University of Edinburgh/.implementation/lambda-full-v1/Level2/lambda-model-v2/evidence/gate-state.json` | Live completed gate commands and output hashes |
| `/Users/harshkashyap/Projects/Research/University of Edinburgh/.implementation/lambda-full-v1/Level2/lambda-model-v2/evidence/readiness-audit.json` | Verified 40/40 readiness admission ledger |
| `/Users/harshkashyap/Projects/Research/University of Edinburgh/.implementation/lambda-full-v1/Level2/lambda-model-v2/evidence/raw/` | New append-only observations and failures |
| `/Users/harshkashyap/Projects/Research/University of Edinburgh/.implementation/lambda-full-v1/Level2/lambda-model-v2/evidence/local/` | Historical diagnostics and local tests/parity |
| `/Users/harshkashyap/Projects/Research/University of Edinburgh/Level2/HANDOFF-REFERENCES/19-READING-EVIDENCE.md` | Preserved prior source-reading coverage |
| `/Users/harshkashyap/Projects/Research/University of Edinburgh/Level2/HANDOFF-REFERENCES/20-REFERENCE-RESOLUTION.md` | Historical reference-resolution evidence |

| `evidence/admin/recovery_pending.py` and `PENDING-RECOVERY.md` | Positive-evidence pending reconciliation; no blind retry or blocker override |
| `evidence/admin/recovery_gate_cleanup.py` and `RECOVERY-GATE-CLEANUP.md` | Explicit validated gate adoption and truthful partial cleanup reconciliation |
| `evidence/admin/continuation-qualification.json` | Actual 63-test administrative suite and reviewed source/log hashes |

## External links

- [AWS Lambda quotas](https://docs.aws.amazon.com/lambda/latest/dg/gettingstarted-limits.html)
- [Grouped cross-validation guidance](https://scikit-learn.org/stable/modules/cross_validation.html)
- [MAPE regression paper](https://arxiv.org/abs/1605.02541)

## Memory snapshot

Project guidance: use the named profile and pinned venv, distinguish local tests from cloud qualification, and preserve original/synthetic evidence boundaries. Current files and fresh checks are authoritative.

## Persistent context

The approved plan is implemented in the revision README/EXECUTION-PLAN. Historical numbered reading notes remain available in HANDOFF-REFERENCES. No durable Codex memory files were modified.

## Next steps

1. Review `evidence/report/SHYAM-V2-MENTOR-BRIEF.pdf` with the mentor; the user sends email/Slack manually. Verify its hash in the adjacent manifest and visual QA receipt.
2. Use `evidence/report/confirmation-report.json` and cell CSVs for fresh scores, bias, coverage, stage error and resource regret. Preserve any missed target; a further model revision requires a new experiment and untouched confirmation.
3. Preserve retained S3 inputs/results and CloudWatch logs for review. Their continuing storage costs are recorded as qualified monthly run rates. Reconcile actual charges only if separate billing access becomes available.
4. Estimate Ballista/Odyssey integration separately after review. Do not rerun the finished cloud controller: its workers were removed.

## Verified continuation checkpoint — 9 October 2026

Checked UTC: 2026-10-08T19:43:23.866824+00:00. The campaign is stopped: no controller/finalizer was found. Development has 49/160 complete cells and 506 retained observations. One unresolved Q1-sf1-m10240-n2 dispatch remains, attempt 4bba392b-df7f-42b7-b66c-a9b937f1a91c. AWS proof capture failed before identity verification because the refresh token expired. A fresh named-profile login is waiting in unified session 85573. Source-freeze verification passed. Do not repeat the pending invocation; after login, capture and validate authoritative evidence, commit only a verified recovery, then resume with one controller/finalizer/monitor. Confirmation and closure remain pending. Earlier PID/session and progress entries above are historical. See evidence/admin/authentication-checkpoint-20261009.json.

### Authentication and recovery resolved

At 2026-10-08T19:45:34.075489+00:00, named-profile login completed and campaign preflight passed. Pending attempt 4bba392b-df7f-42b7-b66c-a9b937f1a91c was recovered once using FINAL_WORKER evidence; the receipt reports LOCAL_READY_FOR_PREFLIGHT. The unchanged campaign resumed under PID20549/session99570, with finalizer session6568 and render monitor session71210. All handles must be freshly verified before relying on them. Source/config/build remain frozen. See evidence/admin/resume-checkpoint-20261009.json.
