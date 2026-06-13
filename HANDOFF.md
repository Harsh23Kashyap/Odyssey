# Handoff
> Written: 2026-06-14 02:23 | Branch: main | Dir: /Users/harshkashyap/Projects/University of Edinburgh

## Goal

Continue the Odyssey/DataFusion research-support repo. The current milestone has moved from local benchmark collection into a first explainable local runtime model for Odyssey planning: generated Parquet datasets, DataFusion benchmark runs, training dataset extraction, feature-importance analysis, ridge-regression coefficients, prediction diagnostics, and shareable dashboards/reports.

## Current state

- **Done:**
  - Odyssey learner exists at `docs/output/html/ui-docs-odyssey-learner.html`.
  - Learner build script now writes to `docs/output/html/` and repairs the title/search encoding issue.
  - DataFusion meeting-prep section exists in `docs/build/odyssey_datafusion_section.py`.
  - Meeting transcript and raw transcript are stored under `docs/source/meeting-notes/`.
  - DataFusion demo compiles/runs with `datafusion-demo/src/main.rs` and `datafusion-demo/data/employees.parquet`.
  - Synthetic benchmark data system exists: `datafusion-demo/benchmarks/datasets_manifest.yaml` and `datafusion-demo/scripts/generate_benchmark_data.py`.
  - Rust benchmark runner exists at `datafusion-demo/src/bin/benchmark_runner.rs`.
  - Executable query matrix exists at `datafusion-demo/benchmarks/benchmark_queries.json`.
  - Per-run analyzer exists at `datafusion-demo/scripts/analyze_benchmark_results.py`.
  - Combined analyzer/report generator exists at `datafusion-demo/scripts/combine_benchmark_analysis.py`.
  - Completed local benchmark runs are organized under `datafusion-demo/benchmarks/results/{smoke,small,medium,large,combined}/`.
  - Combined analysis covers 4 local runs and 704 successful query/dataset pairs with zero runtime failures/skips.
  - Supplemental all-small measurements and focused 10M measurements were added for aggregate, union, left-join, and scale-extension coverage.
  - Final report is `docs/output/reports/datafusion-local-benchmark-final-analysis.md`.
  - Completed-tasks explainer is expanded at `docs/output/html/odyssey-datafusion-completed-tasks-explainer.html`.
  - Final full benchmark dashboard exists at `docs/output/html/odyssey-datafusion-final-benchmark-dashboard.html`.
  - Focused six-panel dashboard exists at `docs/output/html/dashboard_v2.html`.
  - Model-ready training CSV exists at `docs/output/reports/cost_model_training_dataset.csv` with 888 successful benchmark rows and no missing target/features.
  - Feature-importance report exists at `docs/output/reports/feature_importance_report.md`; strongest predictor is `row_count`, sort is a tail-cost term, width and compression remain planner features.
  - First explainable ridge model exists at `docs/output/reports/planner_coefficients_v1.json`; report is `docs/output/reports/cost_model_report.md`.
  - Prediction evaluation exists at `docs/output/reports/prediction_accuracy_report.md`; predictions CSV and scatter SVGs are under `docs/output/reports/`.
  - Output folder is organized into `docs/output/html/` and `docs/output/reports/`, documented by `docs/output/README.md`.
  - Knowledge graph was refreshed on 2026-06-14 and now includes the benchmark, model, prediction, and dashboard v2 pipeline.

- **In progress:**
  - No active implementation task. Workspace has many uncommitted changes from the completed benchmark/reporting work.

- **Blocked:**
  - None for local reporting/modeling. MinIO/S3/Lambda work is intentionally future scope.

## Decisions made

| Decision | Why | Alternatives rejected |
|----------|-----|----------------------|
| Start with local disk DataFusion benchmarks | Isolates DataFusion processing/decode behavior before adding object-store and Lambda effects | Starting with S3/Lambda would mix network, cold-start, packaging, and execution costs |
| Use Parquet synthetic datasets first | Matches Odyssey-style analytical storage and exposes column count, compression, row group, and decode behavior | Arrow IPC deferred until it proves useful |
| Keep DataFusion as execution backend, not planner replacement | Odyssey's research value is planning/cost modeling; DataFusion measures execution cost | Starting with Ballista internals was too broad |
| Store benchmark query matrix in JSON | Lets the Rust runner execute the same human operator matrix repeatedly | Hand-running SQL queries |
| Separate incompatible exclusions from runtime failures | Query/dataset mismatch is expected metadata, not a failed benchmark | Treating every non-run pair as a skip/failure |
| Tier result folders by scale | Keeps `smoke/`, `small/`, `medium/`, `large/`, and `combined/` readable | Flat timestamp folders under `benchmarks/results/` |
| Split generated outputs into `html/` and `reports/` | Makes shareable artifacts easier to find | Mixed files directly under `docs/output/` |
| Fit only a first local runtime model | Current coefficients explain local DataFusion/Parquet behavior only | Overclaiming MinIO/S3/Lambda or Odyssey integration |
| Use ridge regression on `log1p(median_runtime_ms)` | Keeps model explainable while reducing domination by 10M/sort tail rows | Black-box model or raw-ms-only regression |
| Keep correlated planner features visible | Planner needs interpretable knobs for rows, bytes, width, operators, plan nodes, compression, and shape | Collapsing all signal into one opaque size coefficient |
| Build dashboard v2 as a focused six-panel page | User wanted only six sections and a fixed final line | Reusing the full detailed dashboard with too many sections |

## Open questions

- [ ] Unknown: Which exact TPC-H queries from the Odyssey paper should be modeled first after the local operator matrix?
- [ ] Unknown: What error threshold is acceptable for promoting the first fitted local model into planner logic?
- [ ] Unknown: Should Arrow IPC be added, or is Parquet enough for the first cost-model pass?
- [ ] Hunch: Full sort and wide scan/filter need separate model terms - evidence: full sort is still the largest prediction miss in `prediction_accuracy_report.md`.
- [ ] Hunch: MinIO should come before AWS/S3 - evidence: object-store fetch/write costs can be measured locally before spending lab/AWS budget.
- [ ] Optional: confirm whether the Professor Grot outreach email was sent.

## Blockers & dependencies

| What | Who/Where | Status |
|------|-----------|--------|
| Professor Grot reply | Professor Grot / user outreach | Unknown |
| AWS/Lambda/S3 experiments | Lab account or local credentials | Not started |
| MinIO backend decision | Local Docker/binary/script choice | Not decided |

## Environment

- **Branch:** main
- **Uncommitted changes:** large working tree with benchmark runner/scripts, generated results/data, docs/output organization, dashboards/reports, task docs, knowledge graph, handoff, and new cost-model builders.
- **Recent commits:** `3a662f7 Fix DataFusion error in main.rs and update explain logic`; `3637e31 Add handoff doc and codebase knowledge graph for future sessions.`; `93ff29c first commit`.
- **Build status:** docs learner build, combined report generator, final dashboard builder, training dataset builder, feature-importance analyzer, model fitter, prediction evaluator, and dashboard v2 builder were verified passing.
- **Test status:** no formal test suite. Recent checks included Python compile for all new builders, report/dashboard regeneration, HTML anchor/ID/SVG checks, model-output key checks, and lints with no reported errors.
- **Active processes:** terminal 5 has `opencode --continue` running in `/Users/harshkashyap`.

## What worked

- Reading the meeting transcript into a task checklist, then converting it into an executable benchmark plan.
- Using a manifest-driven generator to produce controlled Parquet shapes rather than hand-making files.
- Keeping benchmark queries in `benchmark_queries.json`, with selectors for compatible dataset shapes/columns.
- Running smoke first, then all-small, selected-medium, full-medium, and full-large.
- Separating incompatible pairs into `excluded_incompatible.jsonl` so failures/skips stay meaningful.
- Adding per-run summaries before combining runs.
- Combining all local runs into one report plus one filterable canvas for team discussion.
- Adding a top-level team brief and walkthrough to the final report.
- Expanding the completed-tasks explainer into a first-person implementation record with Q&A and done-vs-next boundaries.
- Organizing outputs into `docs/output/html/` and `docs/output/reports/`.
- Updating `.claude/knowledge_graph.md` so future sessions can answer from graph context first.

## What didn't work

- Injecting JS with a naive `replace('</body>')` broke the learner export script earlier; `rfind('</body>')` plus repair logic fixed it.
- Python 3.14 pip was unreliable for PyMuPDF; use Python 3.13 for learner/PDF tooling.
- Treating incompatible query/dataset pairs as “skips” confused interpretation; now they are exclusions.
- Flat benchmark result folders became hard to navigate; tiered result folders are the current convention.
- Broad generated output directly under `docs/output/` became messy; keep `html/` and `reports/` separate.
- Do not regenerate or edit the plan file `expand-completed-explainer_955cb3ef.plan.md`; the user explicitly asked not to edit it.

## Commands

```bash
# Open final shareable artifacts
open "/Users/harshkashyap/Projects/University of Edinburgh/docs/output/reports/datafusion-local-benchmark-final-analysis.md"
open "/Users/harshkashyap/Projects/University of Edinburgh/docs/output/html/odyssey-datafusion-completed-tasks-explainer.html"
open "/Users/harshkashyap/Projects/University of Edinburgh/docs/output/html/ui-docs-odyssey-learner.html"

# Rebuild Odyssey learner HTML
cd "/Users/harshkashyap/Projects/University of Edinburgh/docs/build"
/opt/homebrew/bin/python3.13 build_odyssey_learner.py

# Generate benchmark data
cd "/Users/harshkashyap/Projects/University of Edinburgh/datafusion-demo"
python3.11 scripts/generate_benchmark_data.py --preset smoke --max-bytes 200MB
python3.11 scripts/generate_benchmark_data.py --preset all-small --dry-run

# Run benchmark runner
cd "/Users/harshkashyap/Projects/University of Edinburgh/datafusion-demo"
cargo check --bin benchmark_runner
cargo run --bin benchmark_runner -- --dataset-preset smoke --phase 1,2,3,4 --warmups 1 --iterations 3

# Analyze one run
cd "/Users/harshkashyap/Projects/University of Edinburgh/datafusion-demo"
python3.11 scripts/analyze_benchmark_results.py benchmarks/results/small/20260612T221725Z-all-small-local

# Regenerate combined local analysis and report
cd "/Users/harshkashyap/Projects/University of Edinburgh/datafusion-demo"
python3.11 -m py_compile scripts/combine_benchmark_analysis.py
python3.11 scripts/combine_benchmark_analysis.py

# Rebuild the full final benchmark dashboard
cd "/Users/harshkashyap/Projects/University of Edinburgh"
python3.11 docs/build/build_datafusion_final_dashboard.py

# Rebuild cost-model training data and reports
cd "/Users/harshkashyap/Projects/University of Edinburgh"
python3.11 docs/build/build_cost_model_training_dataset.py
python3.11 docs/build/analyze_cost_model_feature_importance.py
python3.11 docs/build/fit_cost_model_v1.py
python3.11 docs/build/evaluate_cost_model_predictions.py
python3.11 docs/build/build_dashboard_v2.py

# Open the focused planner dashboard and model reports
open "/Users/harshkashyap/Projects/University of Edinburgh/docs/output/html/dashboard_v2.html"
open "/Users/harshkashyap/Projects/University of Edinburgh/docs/output/reports/cost_model_report.md"
open "/Users/harshkashyap/Projects/University of Edinburgh/docs/output/reports/prediction_accuracy_report.md"

# Validate HTML anchors in completed-tasks explainer
cd "/Users/harshkashyap/Projects/University of Edinburgh"
python3.11 - <<'PY'
from html.parser import HTMLParser
from pathlib import Path
path = Path('docs/output/html/odyssey-datafusion-completed-tasks-explainer.html')
class P(HTMLParser):
    def __init__(self):
        super().__init__(); self.sections=[]; self.hrefs=[]
    def handle_starttag(self, tag, attrs):
        attrs=dict(attrs)
        if tag == 'section' and 'id' in attrs: self.sections.append(attrs['id'])
        if tag == 'a' and attrs.get('href','').startswith('#'): self.hrefs.append(attrs['href'][1:])
p=P(); p.feed(path.read_text())
print('sections=', len(p.sections))
print('missing=', [h for h in p.hrefs if h and h not in p.sections])
PY

# Git status
cd "/Users/harshkashyap/Projects/University of Edinburgh"
git status --short
git diff --stat
```

## Key files

| File | Why It Matters |
|------|---------------|
| `docs/output/reports/datafusion-local-benchmark-final-analysis.md` | Final team-share benchmark report; start here for results. |
| `docs/output/html/odyssey-datafusion-completed-tasks-explainer.html` | First-person implementation record and Q&A defense artifact. |
| `docs/output/html/odyssey-datafusion-final-benchmark-dashboard.html` | Polished full benchmark dashboard with trend analysis and MLOps gates. |
| `docs/output/html/dashboard_v2.html` | Focused six-panel planner dashboard requested after model evaluation. |
| `docs/output/html/ui-docs-odyssey-learner.html` | Interactive Odyssey/DataFusion learner. |
| `docs/output/README.md` | Explains generated output folder structure. |
| `docs/tasks/odyssey-datafusion-cost-model-tasks.md` | Main checklist with completed and future cost-model work. |
| `docs/tasks/datafusion-operator-benchmark-matrix.md` | Human benchmark matrix and completed-run notes. |
| `docs/build/build_datafusion_final_dashboard.py` | Builds the full final benchmark dashboard from combined analysis CSVs. |
| `docs/build/build_cost_model_training_dataset.py` | Extracts model-ready target/features from benchmark result CSVs and explain plans. |
| `docs/build/analyze_cost_model_feature_importance.py` | Ranks predictive features using univariate R2 and ridge permutation importance. |
| `docs/build/fit_cost_model_v1.py` | Fits explainable ridge model and writes planner coefficients. |
| `docs/build/evaluate_cost_model_predictions.py` | Applies saved coefficients to every benchmark and writes diagnostics/scatter plots. |
| `docs/build/build_dashboard_v2.py` | Builds the focused planner dashboard. |
| `docs/output/reports/cost_model_training_dataset.csv` | Model training dataset with runtime target and planner-oriented features. |
| `docs/output/reports/feature_importance_report.md` | Answers which features most strongly influence runtime. |
| `docs/output/reports/planner_coefficients_v1.json` | First planner coefficient artifact for local DataFusion runtime prediction. |
| `docs/output/reports/cost_model_report.md` | Accuracy and coefficient interpretation for model v1. |
| `docs/output/reports/cost_model_predictions.csv` | Actual-vs-predicted runtime for each benchmark row. |
| `docs/output/reports/prediction_accuracy_report.md` | Prediction metrics and largest model misses. |
| `docs/output/reports/prediction_scatter_log.svg` | Log-scale predicted-vs-actual scatter plot. |
| `docs/output/reports/prediction_scatter_linear.svg` | Linear-scale predicted-vs-actual scatter plot. |
| `datafusion-demo/benchmarks/RUNBOOK.md` | Commands and run locations for reproducing the benchmark work. |
| `datafusion-demo/benchmarks/benchmark_queries.json` | Executable query matrix for the runner. |
| `datafusion-demo/benchmarks/datasets_manifest.yaml` | Dataset specs for synthetic Parquet generation. |
| `datafusion-demo/src/bin/benchmark_runner.rs` | Core Rust benchmark runner. |
| `datafusion-demo/scripts/generate_benchmark_data.py` | Synthetic Parquet dataset generator. |
| `datafusion-demo/scripts/analyze_benchmark_results.py` | Per-run analyzer. |
| `datafusion-demo/scripts/combine_benchmark_analysis.py` | Combined local analysis/report generator. |
| `.claude/knowledge_graph.md` | Updated persistent codebase understanding. |
| `.cursor/rules/commit-messages.mdc` | Commit message rule: avoid the forbidden terms listed there. |

## External links

- GitHub: https://github.com/Harsh23Kashyap/Odyssey - repository remote from prior session.
- Paper: Odyssey: An End-to-End System for Pareto-Optimal Serverless Query Processing (Zhu et al., Edinburgh).

## Memory snapshot

- Knowledge skill: `.claude/knowledge_graph.md` now includes the DataFusion benchmark pipeline, cost-model dataset, model fit, prediction diagnostics, and dashboard v2 artifacts.
- UI skill infra: `~/.claude/skills/ui/SKILL.md` is used by the learner build script for WYSIWYG edit toolbar/source editor.
- Handoff skill: this file should be the first file read by the next session.

## Persistent context

- Knowledge graph: `.claude/knowledge_graph.md`
- Approach notes: None found.
- Design specs: plan file exists at `/Users/harshkashyap/.cursor/plans/expand-completed-explainer_955cb3ef.plan.md`; do not edit unless user asks.
- Memory index: no project `.claude/**/MEMORY.md` found.

## Next steps

1. Review `docs/output/html/dashboard_v2.html` visually in a browser - verify: it contains only the six requested sections and ends with “Recommended planner coefficients and next steps.”
2. Review `docs/output/reports/cost_model_report.md` and `docs/output/reports/prediction_accuracy_report.md` with the user - verify: decide whether current MAE/RMSE/R2 are acceptable for a first local planner coefficient artifact.
3. Decide whether to commit the current work - verify: run `git status --short` and stage only intended source/docs artifacts; generated benchmark data is large and should be included only if the user explicitly wants it versioned.
4. If committing, follow `.cursor/rules/commit-messages.mdc`; avoid the forbidden words listed there in the commit subject/body.
5. Improve model v2 only after review - verify: add separate terms or transformations for full sort and 10M-tail cases, then compare against `prediction_accuracy_report.md`.
6. Plan MinIO object-store experiments after local constants - verify: choose Docker Compose, local binary, or scripted setup and add reproducible commands to `datafusion-demo/benchmarks/RUNBOOK.md`.
