# Codebase Knowledge Graph
> Last updated: 2026-06-26 | Entries: 52 | Modules: 8

Study repo for **Odyssey** (Edinburgh serverless SQL paper, arXiv 2510.24307v2). Combines an interactive HTML learner, Python build pipeline, paper PDF/text, a Rust DataFusion demo, and project docs. User (Harsh) may contribute to the research project with Professor Boris Grot.

## Table of Contents
- [Module: root](#module-root) (4 files)
- [Module: docs — build pipeline](#module-docs--build-pipeline) (10 files)
- [Module: docs — generated outputs](#module-docs--generated-outputs) (13 files)
- [Module: docs — source materials](#module-docs--source-materials) (4 files)
- [Module: docs — task tracking](#module-docs--task-tracking) (2 files)
- [Module: datafusion-demo](#module-datafusion-demo) (11 files)
- [Module: domain — Odyssey system](#module-domain--odyssey-system) (concept map)
- [Module: config & rules](#module-config--rules) (2 files)

## Cross-Module Relationships

| From | To | Relationship |
|------|-----|-------------|
| docs/build/odyssey_learner_parts.py | docs/build/odyssey_diagrams.py | imports SVG functions into section HTML |
| docs/build/build_odyssey_learner.py | docs/build/odyssey_learner_parts.py | calls all_sections() for article body |
| docs/build/build_odyssey_learner.py | docs/build/odyssey_diagrams.py | injects all_diagram_css() into head |
| docs/build/build_odyssey_learner.py | docs/output/html/ui-docs-odyssey-learner.html | read_template() preserves head/tail; overwrites article |
| docs/build/build_odyssey_learner.py | ~/.claude/skills/ui/SKILL.md | extract_infra() pulls WYSIWYG edit bar + toolbar |
| docs/build/odyssey_learner_parts.py | docs/build/odyssey_datafusion_section.py | lazy-imports section_datafusion_prep() inside all_sections() |
| docs/build/odyssey_datafusion_section.py | docs/build/odyssey_diagrams.py | imports DataFusion, Parquet, Arrow, S3/ObjectStore diagrams |
| datafusion-demo/src/main.rs | datafusion-demo/data/employees.parquet | registers local Parquet table and runs SQL/explain |
| datafusion-demo/scripts/create_parquet.py | datafusion-demo/data/employees.parquet | creates tiny Parquet file with pandas/pyarrow |
| datafusion-demo/Cargo.toml | datafusion-demo/src/main.rs | pulls DataFusion 50 and Tokio runtime for Rust demo |
| docs/output/html/ui-docs-odyssey-learner.html | docs/build/odyssey_learner_parts.py | generated output; do not hand-edit article long-term |
| docs/source/odyssey-pymupdf-full.txt | docs/source/Odyssey Serverless Query Processing.pdf | PyMuPDF extraction of paper text |
| docs/source/meeting-notes/2026-06-12-odyssey-datafusion-raw-transcript.md | docs/source/meeting-notes/2026-06-12-odyssey-datafusion-transcript.md | raw source preserved for cleaned analysis |
| docs/source/meeting-notes/2026-06-12-odyssey-datafusion-transcript.md | datafusion-demo/ | motivates the benchmark harness and DataFusion cost-model direction |
| docs/source/meeting-notes/2026-06-12-odyssey-datafusion-transcript.md | docs/build/odyssey_datafusion_section.py | expands Professor prep into concrete research implementation plan |
| docs/tasks/odyssey-datafusion-cost-model-tasks.md | docs/source/meeting-notes/2026-06-12-odyssey-datafusion-transcript.md | converts meeting analysis into executable checklist |
| docs/tasks/odyssey-datafusion-cost-model-tasks.md | datafusion-demo/ | next work targets benchmark harness and operator timing |
| docs/tasks/datafusion-operator-benchmark-matrix.md | datafusion-demo/benchmarks/benchmark_queries.json | human operator matrix translated into executable query specs |
| datafusion-demo/benchmarks/datasets_manifest.yaml | datafusion-demo/scripts/generate_benchmark_data.py | manifest drives synthetic Parquet generation |
| datafusion-demo/scripts/generate_benchmark_data.py | datafusion-demo/data/generated/ | writes generated Parquet datasets and metadata |
| datafusion-demo/benchmarks/benchmark_queries.json | datafusion-demo/src/bin/benchmark_runner.rs | query specs drive runner compatibility and SQL execution |
| datafusion-demo/src/bin/benchmark_runner.rs | datafusion-demo/benchmarks/results/ | writes tiered benchmark results, explain plans, summaries |
| datafusion-demo/scripts/analyze_benchmark_results.py | datafusion-demo/benchmarks/results/*/ | converts one run into summaries and granular matrix reports |
| datafusion-demo/scripts/combine_benchmark_analysis.py | docs/output/reports/datafusion-local-benchmark-final-analysis.md | merges completed runs into final team report |
| datafusion-demo/scripts/combine_benchmark_analysis.py | datafusion-demo/benchmarks/results/combined/local-scale-analysis/ | writes combined CSV/JSON analysis package |
| docs/output/html/odyssey-datafusion-completed-tasks-explainer.html | docs/output/reports/datafusion-local-benchmark-final-analysis.md | shareable implementation record draws from final benchmark analysis |
| docs/build/build_cost_model_training_dataset.py | docs/output/reports/cost_model_training_dataset.csv | extracts model-ready target/features from successful benchmark rows |
| docs/build/build_cost_model_training_dataset.py | docs/output/reports/cost_model_dataset_report.md | writes schema, summary stats, and data-quality checks |
| docs/build/analyze_cost_model_feature_importance.py | docs/output/reports/feature_importance_report.md | ranks feature predictive power using univariate R2 and ridge permutation importance |
| docs/build/fit_cost_model_v1.py | docs/output/reports/planner_coefficients_v1.json | fits explainable ridge coefficients for local runtime prediction |
| docs/build/fit_cost_model_v1.py | docs/output/reports/cost_model_report.md | reports accuracy, runtime multipliers, and coefficient interpretation |
| docs/build/evaluate_cost_model_predictions.py | docs/output/reports/cost_model_predictions.csv | predicts every benchmark row from saved planner coefficients |
| docs/build/evaluate_cost_model_predictions.py | docs/output/reports/prediction_accuracy_report.md | reports MAE/RMSE/R2 and largest prediction misses |
| docs/build/evaluate_cost_model_predictions.py | docs/output/reports/prediction_scatter_*.svg | writes predicted-vs-actual scatter plots |
| docs/build/build_dashboard_v2.py | docs/output/html/dashboard_v2.html | creates dashboard v2 baseline; current HTML has direct final-report edits |
| docs/output/html/dashboard_v2.html | docs/build/build_dashboard_exec.py | upstream HTML input for exec brief section extraction |
| docs/build/build_dashboard_exec.py | docs/output/html/dashboard_exec.html | slices v2 by section, applies 12-col grid layouts and print CSS |
| docs/output/html/dashboard_exec.html | docs/output/pdf/Odyssey DataFusion Cost Model Brief.pdf | 7-page CTO brief printed with Chrome headless |
| docs/output/html/dashboard_v2.html | docs/output/pdf/Odyssey DataFusion Benchmark Analysis.pdf | printed with Chrome headless for final shareable PDF |
| HANDOFF.md | all modules | session continuation; open questions and gotchas |
| .cursor/rules/commit-messages.mdc | git commits | agent rule: no "cloud" or "cursor" in messages |

## Key Flows

**Rebuild learner:** `odyssey_learner_parts.py` + `odyssey_diagrams.py` → `build_odyssey_learner.py` → `ui-docs-odyssey-learner.html`

**Edit content (correct way):** change Python in `odyssey_learner_parts.py` or `odyssey_diagrams.py`, run build. Avoid editing generated HTML sections directly (WYSIWYG in browser is ok for one-offs but not versioned).

**Paper lookup:** search `odyssey-pymupdf-full.txt` or read PDF in `docs/`.

**Local DataFusion demo:** `datafusion-demo/scripts/create_parquet.py` → `datafusion-demo/data/employees.parquet` → `cargo run` in `datafusion-demo/` → explain plan + Arrow RecordBatch output.

**DataFusion cost-model direction:** transcript note → benchmark local DataFusion operators over Parquet/Arrow → fit T0/T1/T2/T3 constants → plug calibrated model into Odyssey planner.

**Local benchmark pipeline:** `datasets_manifest.yaml` → `generate_benchmark_data.py` → generated Parquet → `benchmark_queries.json` → `benchmark_runner.rs` → per-run outputs → `analyze_benchmark_results.py` → `combine_benchmark_analysis.py` → final report + review artifact.

**Local cost-model pipeline:** benchmark `results.csv` + explain plans → `build_cost_model_training_dataset.py` → `cost_model_training_dataset.csv` → `analyze_cost_model_feature_importance.py` + `fit_cost_model_v1.py` → coefficients/reports → `evaluate_cost_model_predictions.py` → prediction diagnostics → `build_dashboard_v2.py`.

**Executive brief pipeline:** `dashboard_v2.html` → `build_dashboard_exec.py` → `dashboard_exec.html` → Chrome headless → `Odyssey DataFusion Cost Model Brief.pdf` (7 pages). Builder owns layout, narrative bridges, executive summary page, and unified typography via `#ui-content` CSS tokens. Do not hand-edit exec HTML long-term.

**Task tracking:** use `docs/tasks/odyssey-datafusion-cost-model-tasks.md` as the tickable checklist for this research thread.

**Exec brief section order (story arc):** coverage → scale → data-profile → operator → shape-storage + stability (half-width) → cost-model → predictions → execution-diagnostics → prediction-deep-dive → evidence-appendix → executive-summary (page 7, always page-break before).

**Exec brief typography tokens** (in `extract_style()` `:root`, mirrored in `@media print`):
`--type-hero`, `--type-section`, `--type-subtitle`, `--type-eyebrow`, `--type-body`, `--type-body-sm`, `--type-kpi-value`, `--type-chart-title`, `--type-chart-axis`, `--type-chart-value`, `--type-caption`. All applied via `#ui-content` selectors for eyebrows, section titles, KPIs, tables, charts (SVG text), narratives, waterfalls, exec summary.

---

## Module: root

### README.md
**Language:** markdown  
**Purpose:** Repo entry point; how to open learner and rebuild.  
**Key Elements:** open HTML path, build command  
**Dependencies:** imports from: none | used by: GitHub visitors  
**Core Logic:** Points to `docs/output/html/ui-docs-odyssey-learner.html` and `python3.13 build_odyssey_learner.py`.  
**Patterns:** procedural  
**Importance:** MEDIUM  
**Indexed:** 2026-06-02

### HANDOFF.md
**Language:** markdown  
**Purpose:** Forward-looking session handoff: goal, state, decisions, blockers, commands, next steps.  
**Key Elements:** exec brief pipeline, typography system, git state, uncommitted work, build/print commands  
**Dependencies:** imports from: none | used by: future agent sessions  
**Core Logic:** Captures Odyssey/DataFusion benchmark deliverables, builder as source of truth, session decisions (grid, narrative, typography), and open items (commit, Professor Grot send).  
**Patterns:** procedural  
**Importance:** HIGH  
**Indexed:** 2026-06-26

### .gitignore
**Language:** config  
**Purpose:** Excludes local venv, pycache, macOS junk from git.  
**Key Elements:** .venv-reader/, __pycache__/, *.pyc, .DS_Store  
**Dependencies:** imports from: none | used by: git  
**Core Logic:** `.venv-reader/` holds PyMuPDF for PDF extraction only; not committed.  
**Importance:** LOW  
**Indexed:** 2026-06-02

### .venv-reader/ (local only, not in git)
**Language:** other  
**Purpose:** Python 3.13 venv with pymupdf for extracting paper text.  
**Key Elements:** pymupdf CLI, python3.13  
**Dependencies:** imports from: none | used by: manual PDF re-extraction  
**Core Logic:** Created because system Python 3.14 pip was broken. Use `.venv-reader/bin/python3` for pymupdf.  
**Importance:** MEDIUM  
**Indexed:** 2026-06-02

---

## Module: docs — build pipeline

### docs/build/build_odyssey_learner.py
**Language:** python  
**Purpose:** Entry point that merges Python-generated article content with HTML shell, CSS, JS, and UI-skill WYSIWYG infrastructure.  
**Key Elements:** main, read_template, extract_infra, repair_download_edits, EXTRA_CSS, EXTRA_JS  
**Dependencies:** imports from: odyssey_learner_parts, odyssey_diagrams, ~/.claude/skills/ui/SKILL.md, existing HTML | used by: rebuild workflow  
**Core Logic:** Parses existing HTML at `docs/output/html/ui-docs-odyssey-learner.html` `<article>` boundaries. Writes rebuilt HTML to `docs/output/html/`. Replaces inner sections via all_sections(). Injects learner CSS, diagram CSS, mobile tooltip JS (via rfind on last `</body>`), and edit toolbar from UI skill.  
**Patterns:** procedural  
**Importance:** HIGH  
**Indexed:** 2026-06-02

#### main()
**Purpose:** Orchestrate full HTML rebuild and write OUT file.  
**Params:** none  
**Returns:** writes ui-docs-odyssey-learner.html, prints byte count  
**Calls:** read_template, extract_infra, all_sections, repair_download_edits  
**Called by:** `python3.13 build_odyssey_learner.py`

#### read_template()
**Purpose:** Split existing HTML into head (through article open) and tail (from `</article>` onward).  
**Params:** none  
**Returns:** tuple (head, tail)  
**Calls:** repair_download_edits on tail; merges EXTRA_CSS + all_diagram_css if missing  
**Called by:** main

#### repair_download_edits(html)
**Purpose:** Fix bug where EXTRA_JS was injected inside downloadEdits() string literal, breaking script tag and leaking JS on page.  
**Params:** html string  
**Returns:** repaired html  
**Calls:** re.sub with DOTALL  
**Called by:** read_template, main

#### extract_infra(skill_text)
**Purpose:** Pull mandatory WYSIWYG HTML block from UI skill markdown.  
**Params:** full SKILL.md text  
**Returns:** HTML string (edit bar, modal, toolbar, scripts)  
**Calls:** string index between known markers  
**Called by:** main

---

### docs/build/odyssey_learner_parts.py
**Language:** python  
**Purpose:** All learner section content: HTML fragments, hover glossary terms, ELI5 boxes, example boxes, section functions.  
**Key Elements:** t, eli5, exbox, all_sections, section_* , ~25 term constants (PARETO, WORKER, LAMBDA, etc.)  
**Dependencies:** imports from: odyssey_diagrams | used by: build_odyssey_learner.py  
**Core Logic:** f-string HTML templates. Term helper `t()` emits `.term` spans with hover tips. Sections map 1:1 to sidebar anchors. all_sections() concatenates 13 sections in fixed order.  
**Patterns:** procedural, template strings  
**Importance:** HIGH  
**Indexed:** 2026-06-02

#### t(label, means, example)
**Purpose:** Generate hover-tooltip term markup.  
**Params:** display label, definition, concrete example  
**Returns:** HTML span.term block  
**Called by:** all section functions via constants like PARETO, WORKER

#### eli5(text) / exbox(title, html)
**Purpose:** Yellow ELI5 box and green concrete-example box wrappers.  
**Returns:** HTML div with standard classes  
**Called by:** every major section

#### all_sections()
**Purpose:** Concatenate all section_* functions in navigation order.  
**Returns:** single HTML string for `<article>` body  
**Calls:** section_start through section_summary  
**Called by:** build main()

**Section map (id → function → topic):**

| Section id | Function | Content focus |
|------------|----------|---------------|
| start | section_start | Hero stats, Pareto intro diagram |
| foundations | section_foundations | Worker vs Lambda vs Thread |
| landscape | section_landscape | VM vs QaaS vs FaaS table |
| problem | section_problem | Search space, variability, cold start/S3 |
| architecture | section_architecture | SL planner + engine + Q4 stages |
| planner | section_planner | IPE, H1–H5, incremental search |
| cost-model | section_cost_model | Time/cost tabs, worker time diagram |
| execution | section_execution | Hybrid JIT, operators flow |
| pipeline | section_pipeline | End-to-end steps diagram |
| evaluation | section_evaluation | TPC-H results vs Athena |
| comparisons | section_comparisons | Feature matrix |
| glossary | section_glossary | dl glossary |
| summary | section_summary | Check-your-understanding quiz |

---

### docs/build/odyssey_diagrams.py
**Language:** python  
**Purpose:** SVG diagram functions and shared diagram CSS for the learner.  
**Key Elements:** fig, svg_* (18 diagrams), all_diagram_css  
**Dependencies:** imports from: none | used by: odyssey_learner_parts.py, build_odyssey_learner.py  
**Core Logic:** Each svg_* returns fig(caption, svg_string). fig wraps in figure.diagram-wrap. Diagrams are inline SVG (no external assets). CSS supports .diagram-grid for side-by-side layout.  
**Patterns:** procedural  
**Importance:** HIGH  
**Indexed:** 2026-06-02

#### fig(caption, svg)
**Purpose:** Standard wrapper with accessible caption.  
**Returns:** figure.diagram-wrap HTML

#### all_diagram_css()
**Purpose:** Returns CSS block for diagram-wrap, diagram-grid, responsive grid.  
**Called by:** build read_template head injection

**Diagram inventory:**

| Function | Used in section | Illustrates |
|----------|-----------------|-------------|
| svg_pareto_intro | start | Cost vs latency frontier + knee |
| svg_worker_lambda_thread | foundations | Worker/Lambda/thread hierarchy |
| svg_landscape_three | landscape | VM / QaaS / serverless columns |
| svg_exponential_search | problem | Plan space explosion |
| svg_serverless_shuffle | problem | S3 shuffle between stages |
| svg_cold_start_s3 | problem | Cold start + throttling |
| svg_q4_stages | architecture | TPC-H Q4 stage breakdown |
| svg_neighbor_confined | planner | Local plan dependencies |
| svg_h5_alignment | planner | Partition = next stage workers |
| svg_incremental_search | planner | Stage-by-stage Pareto search |
| svg_pareto_frontier_detail | planner | Dominated vs frontier points |
| svg_search_space_bars | planner | Exhaustive vs incremental scale |
| svg_worker_time | cost-model | invoke/fetch/process/write |
| svg_operators_flow | execution | Scan/join/agg operators |
| svg_hybrid_timeline | execution | Interpreted then compiled overlap |
| svg_pipeline_flow | pipeline | SQL → plan → Lambda |
| svg_eval_bars | evaluation | vs Athena bars |
| svg_comparison_matrix | comparisons | Odyssey/Athena/Ditto/Starling |

---

### docs/build/odyssey_datafusion_section.py
**Language:** python  
**Purpose:** Self-contained DataFusion prep curriculum aligned to Professor Grot's pointers: architecture, object-store push/pull, Parquet/Arrow structure, and SQL over S3 Parquet.  
**Key Elements:** section_datafusion_prep, DataFusion vocabulary terms, S3 exercise scripts, meeting script, quiz answers  
**Dependencies:** imports from: odyssey_diagrams, odyssey_learner_parts helpers/terms | used by: odyssey_learner_parts.all_sections  
**Core Logic:** Builds one long HTML section with zero-prerequisite explanations. It connects DataFusion's SessionContext → plans → TableProvider → object_store flow to Odyssey's Lambda stages and S3 shuffle model.  
**Patterns:** procedural, template strings  
**Importance:** HIGH  
**Indexed:** 2026-06-12

#### section_datafusion_prep()
**Purpose:** Return the complete HTML section for Apache DataFusion and Arrow meeting prep.  
**Params:** none  
**Returns:** HTML string for the learner article  
**Calls:** t, eli5, exbox, recap, answerbox, DataFusion diagram functions  
**Called by:** odyssey_learner_parts.all_sections()

---

### docs/build/build_cost_model_training_dataset.py
**Language:** python  
**Purpose:** Builds the model-ready training CSV from successful DataFusion benchmark rows.  
**Key Elements:** build_training_rows, collect_successful_rows, plan_node_count, write_report  
**Dependencies:** imports from: benchmark results, benchmark_queries.json, explain plans | used by: feature importance, model fitting, dashboard v2  
**Core Logic:** Deduplicates copied result rows, extracts `median_runtime_ms` target plus row/input/operator/plan features, resolves tiered explain-plan paths, and writes a data-quality report.  
**Patterns:** procedural ETL, CSV analysis  
**Importance:** HIGH  
**Indexed:** 2026-06-14

### docs/build/analyze_cost_model_feature_importance.py
**Language:** python  
**Purpose:** Ranks cost-model features by predictive power over log runtime.  
**Key Elements:** rank_univariate, permutation_importance, ridge_fit, write_report  
**Dependencies:** imports from: cost_model_training_dataset.csv | used by: feature_importance_report.md, dashboard_v2.html  
**Core Logic:** Computes univariate R2, fits a small ridge model, measures permutation R2 drop for every feature, and answers planner-coefficient questions.  
**Patterns:** procedural statistics, deterministic analysis  
**Importance:** HIGH  
**Indexed:** 2026-06-14

### docs/build/fit_cost_model_v1.py
**Language:** python  
**Purpose:** Fits the first explainable local runtime model for Odyssey planner coefficients.  
**Key Elements:** split_rows, encode_rows, ridge_fit, coefficient_json, write_report  
**Dependencies:** imports from: cost_model_training_dataset.csv | used by: planner_coefficients_v1.json, cost_model_report.md, prediction evaluator  
**Core Logic:** Uses deterministic hash train/test split, transforms target as `log1p(median_runtime_ms)`, standardizes numeric features, one-hot encodes compression/shape, and writes coefficients plus accuracy.  
**Patterns:** deterministic modeling, ridge regression  
**Importance:** HIGH  
**Indexed:** 2026-06-14

### docs/build/evaluate_cost_model_predictions.py
**Language:** python  
**Purpose:** Applies saved planner coefficients to every benchmark row and reports prediction accuracy.  
**Key Elements:** predict_log, prediction_rows, metrics, svg_scatter, write_report  
**Dependencies:** imports from: cost_model_training_dataset.csv, planner_coefficients_v1.json | used by: cost_model_predictions.csv, prediction_accuracy_report.md, dashboard_v2.html  
**Core Logic:** Reconstructs standardized feature encoding from JSON, predicts runtimes, computes MAE/RMSE/R2, highlights largest misses, and writes scatter SVGs.  
**Patterns:** deterministic evaluation, SVG generation  
**Importance:** HIGH  
**Indexed:** 2026-06-14

### docs/build/build_dashboard_v2.py
**Language:** python  
**Purpose:** Generates the focused six-panel dashboard requested for planner review.  
**Key Elements:** svg_line_runtime_rows, svg_scatter, svg_feature_bars, top_slowest, build  
**Dependencies:** imports from: cost_model_training_dataset.csv, cost_model_predictions.csv, feature_importance_report.md, ui-docs HTML infra | used by: dashboard_v2.html, build_dashboard_exec.py (via v2 HTML)  
**Core Logic:** Builds only runtime-vs-rows, runtime-vs-input, feature ranking, predicted-vs-actual, top slowest, and planner recommendations. Ends with the required final line.  
**Patterns:** static HTML builder, inline SVG dashboard  
**Importance:** HIGH  
**Indexed:** 2026-06-14

### docs/build/build_dashboard_exec.py
**Language:** python  
**Purpose:** Builds the executive Cost Model Brief by slicing `dashboard_v2.html` into sectioned panels with 12-column grid, narrative flow, typography system, and print-tuned CSS.  
**Key Elements:** SECTION_GROUPS, SECTION_BRIDGES, EXECUTIVE_SUMMARY_PAGE, HERO_SCOPE, dash_grid_row, render_viz_group, render_section_bridge, extract_style, patch_print_css, apply_viz_groups, build_brief  
**Dependencies:** imports from: docs/output/html/dashboard_v2.html | used by: dashboard_exec.html, Cost Model Brief PDF  
**Core Logic:** Extracts sections by id, strips prose and viz captions, maps charts/tables to layout keys (pair, pair-table-pair, waterfall-chart-table, evidence-stack), injects KPI decks and 3-column narrative strips with engineering recommendations, appends executive summary as final page. `extract_style()` patches v2 CSS and appends grid/chart-height tokens plus `#ui-content` typography (`--type-hero` through `--type-caption`) with print `:root` overrides. Section bridges injected after headers via `SECTION_BRIDGES`.  
**Patterns:** static HTML transformer, layout compiler, design-token CSS injection  
**Importance:** HIGH  
**Indexed:** 2026-06-26

#### extract_style()
**Purpose:** Pull v2 `<style>`, patch print rules, append exec grid/typography/print CSS.  
**Returns:** Full CSS string with `__PRINT_SECTION_BREAKS__` placeholder filled  
**Called by:** build_brief

#### render_section_bridge()
**Purpose:** Emit `.section-bridge` paragraph when `SECTION_BRIDGES` has text for section_id.  
**Called by:** apply_viz_groups (after section header block)

#### dash_grid_row()
**Purpose:** Emit a `.dash-grid` row with explicit 12-column spans per child.  
**Params:** items list, spans list, optional extra_classes  
**Returns:** HTML div with col-N children  
**Called by:** build_charts_markup, render_viz_group

#### render_viz_group()
**Purpose:** Assemble one viz panel from SECTION_GROUPS spec (charts, narrative, tables).  
**Params:** labels, blocks dict, purpose, insight strings, layout key, section_id  
**Returns:** HTML for one `.viz-group` panel  
**Called by:** apply_viz_groups

---

## Module: docs — generated outputs

### docs/output/html/ui-docs-odyssey-learner.html
**Language:** other (HTML/CSS/JS)  
**Purpose:** Shippable interactive Docs-themed learner; open directly in browser.  
**Key Elements:** #article sections, .sidebar-link nav, #search, #progress, #ui-toolbar, #ui-edit-bar, WYSIWYG scripts  
**Dependencies:** imports from: generated by build | used by: user study, GitHub  
**Core Logic:** ~1900 lines. Sticky header, left sidebar TOC, right-rail heading links, section search (/ shortcut), scroll progress bar. Includes full WYSIWYG edit infrastructure from UI skill (Ctrl+E edit, download, source editor). Article body regenerated on each build.  
**Patterns:** static site, client-side JS  
**Importance:** HIGH  
**Indexed:** 2026-06-02

**Known issues:**
- Sidebar links are in HTML head template portion — adding a section requires updating sidebar manually in existing HTML OR extending build to regenerate nav.
- downloadEdits() builds export HTML; must not inject scripts via naive `replace('</body>')` — use rfind only.

**Client JS features (in tail, not regenerated):** tab panels, IntersectionObserver for active nav, search filter, copyCode, right-rail link builder, term float tooltip (EXTRA_JS), font-scale toolbar.

### docs/output/reports/datafusion-local-benchmark-final-analysis.md
**Language:** markdown  
**Purpose:** Team-shareable final analysis of local DataFusion benchmark results across all-small, selected-medium, full-medium, and full-large runs.  
**Key Elements:** executive summary, team walkthrough, scale trends, primitive analysis, isolated baselines, pair/triplet/four-plus chains, slowest rows, caveats  
**Dependencies:** imports from: datafusion-demo/benchmarks/results/combined/local-scale-analysis, combine_benchmark_analysis.py | used by: team discussion, completed-tasks explainer  
**Core Logic:** Documents 704 successful query/dataset pairs, zero runtime failures/skips, 13.28x median growth, 19.65x P95 growth, and full-sort 112.01x growth. Explains cost-model implications and next experiments.  
**Patterns:** report, analysis narrative  
**Importance:** HIGH  
**Indexed:** 2026-06-13

### docs/output/html/odyssey-datafusion-completed-tasks-explainer.html
**Language:** other (HTML/CSS/JS)  
**Purpose:** Shareable implementation record written from the user's perspective, explaining what was implemented and what remains.  
**Key Elements:** hero, What I implemented, timeline, technical record, completed runs, analysis layer, final artifacts, Q&A, done-vs-next  
**Dependencies:** imports from: cost-model tasks, benchmark matrix, runbook, final benchmark report | used by: presentation prep and ownership explanation  
**Core Logic:** Converts the completed DataFusion work into a presentable page that can answer team/professor questions without overclaiming MinIO/S3, Lambda, fitted constants, or Odyssey integration.  
**Patterns:** static HTML, presentation document  
**Importance:** HIGH  
**Indexed:** 2026-06-13

### docs/output/html/dashboard_v2.html
**Language:** html/css  
**Purpose:** Final direct-edited HTML source for the Odyssey DataFusion benchmark review PDF.  
**Key Elements:** local benchmark summary, glossary/context, methodology, coverage, runtime scaling, operator evidence, driver analysis, cost breakdown, predictions, appendix tables, print CSS  
**Dependencies:** imports from: build_dashboard_v2.py baseline and combined benchmark outputs | used by: Benchmark Analysis PDF, build_dashboard_exec.py  
**Core Logic:** Static report with inline SVG charts and tables. The final version was humanized directly in HTML, stripped of web/editor/source artifacts, and given print CSS that avoids forced page jumps while keeping appendix tables visible. Also the upstream input for the executive brief builder.  
**Patterns:** static report, inline SVG, print stylesheet  
**Importance:** HIGH  
**Indexed:** 2026-06-18

### docs/output/html/dashboard_exec.html
**Language:** html/css  
**Purpose:** Generated executive Cost Model Brief HTML (CTO-facing, 7 print pages).  
**Key Elements:** hero KPI deck, section bridges, 12-col dash-grid panels, narrative strips (insights/engineering/recommendation), cost-model waterfalls, predictions tables, evidence appendix, executive summary page  
**Dependencies:** imports from: build_dashboard_exec.py, dashboard_v2.html | used by: Cost Model Brief PDF  
**Core Logic:** Regenerated by `python3 docs/build/build_dashboard_exec.py`. Typography unified under `#ui-content` design tokens; visual simplification (no nested card borders); taller chart heights via `--chart-h-*`. Do not hand-edit; change the builder instead.  
**Patterns:** static report, generated layout, design-system CSS  
**Importance:** HIGH  
**Indexed:** 2026-06-26

### docs/output/pdf/Odyssey DataFusion Cost Model Brief.pdf
**Language:** other (PDF)  
**Purpose:** Shareable 7-page A4 executive brief printed from dashboard_exec.html.  
**Key Elements:** planner cost model summary, fitted weights, held-out error, diagnostics appendix  
**Dependencies:** imports from: dashboard_exec.html via Chrome headless | used by: external sharing  
**Core Logic:** Print with `--no-pdf-header-footer`. Validate with pdfinfo (7 pages) and pdftoppm visual pass.  
**Patterns:** print artifact  
**Importance:** HIGH  
**Indexed:** 2026-06-26

### docs/output/reports/cost_model_training_dataset.csv
**Language:** csv  
**Purpose:** Model-ready table with one successful benchmark row per query/dataset/run.  
**Key Elements:** median_runtime_ms target, row_count, parquet_size_bytes, column_count, compression_type, row_group_count, operator counts, plan_node_count, dataset_shape  
**Dependencies:** imports from: benchmark results and explain plans | used by: feature ranking, model fitting, prediction evaluation  
**Core Logic:** 888 rows across 1K, 10K, 100K, 1M, and 10M scales. Includes trace metadata and no missing target/features after validation.  
**Patterns:** training dataset  
**Importance:** HIGH  
**Indexed:** 2026-06-14

### docs/output/reports/cost_model_dataset_report.md
**Language:** markdown  
**Purpose:** Data-quality and summary-statistics report for the training dataset.  
**Key Elements:** schema, numeric summary, categorical coverage, quality checks  
**Dependencies:** imports from: build_cost_model_training_dataset.py | used by: audit before model fitting  
**Core Logic:** Verifies successful rows only, unique keys, positive runtime/size, no missing features, and nonzero plan-node extraction.  
**Patterns:** QA report  
**Importance:** MEDIUM  
**Indexed:** 2026-06-14

### docs/output/reports/feature_importance_report.md
**Language:** markdown  
**Purpose:** Explains which training features most influence local runtime.  
**Key Elements:** direct answers, permutation R2 ranking, univariate ranking, sort/compression/shape checks, planner coefficient recommendations  
**Dependencies:** imports from: analyze_cost_model_feature_importance.py | used by: planner coefficient selection and dashboard_v2  
**Core Logic:** Ranks row_count strongest; keeps sort as a tail-cost feature; treats width, compression, shape, and operator features as planner coefficients.  
**Patterns:** statistical report  
**Importance:** HIGH  
**Indexed:** 2026-06-14

### docs/output/reports/planner_coefficients_v1.json
**Language:** json  
**Purpose:** Machine-readable first-pass local runtime coefficients for the Odyssey planner.  
**Key Elements:** row_cost, column_cost, sort_cost, filter_cost, aggregation_cost, join_cost, compression_costs, dataset_shape_costs, accuracy  
**Dependencies:** imports from: fit_cost_model_v1.py | used by: evaluate_cost_model_predictions.py and future planner integration  
**Core Logic:** Ridge model over `log1p(median_runtime_ms)` with deterministic train/test split. Includes transforms, standardization stats, runtime multipliers, and test metrics.  
**Patterns:** model artifact  
**Importance:** HIGH  
**Indexed:** 2026-06-14

### docs/output/reports/cost_model_report.md
**Language:** markdown  
**Purpose:** Human-readable report for planner_coefficients_v1.  
**Key Elements:** model summary, train/test accuracy, coefficients, runtime multipliers, compression/shape adjustments  
**Dependencies:** imports from: fit_cost_model_v1.py and planner_coefficients_v1.json | used by: model interpretation  
**Core Logic:** Explains coefficients as log-runtime effects and warns about correlated features causing non-intuitive signs.  
**Patterns:** model report  
**Importance:** HIGH  
**Indexed:** 2026-06-14

### docs/output/reports/cost_model_predictions.csv
**Language:** csv  
**Purpose:** Per-row prediction output for every benchmark in the training dataset.  
**Key Elements:** split, actual_runtime_ms, predicted_runtime_ms, abs_error_ms, signed_error_ms, factor_error  
**Dependencies:** imports from: evaluate_cost_model_predictions.py and planner_coefficients_v1.json | used by: prediction_accuracy_report.md and dashboard_v2.html  
**Core Logic:** Applies the saved coefficient JSON exactly as the planner evaluator does, preserving benchmark/dataset trace fields.  
**Patterns:** prediction table  
**Importance:** HIGH  
**Indexed:** 2026-06-14

### docs/output/reports/prediction_accuracy_report.md
**Language:** markdown  
**Purpose:** Evaluates predicted versus actual runtime for all benchmark rows.  
**Key Elements:** MAE, RMSE, R2, scatter plot links, largest over/under predictions  
**Dependencies:** imports from: evaluate_cost_model_predictions.py, cost_model_predictions.csv, prediction scatter SVGs | used by: model error review  
**Core Logic:** Shows log-runtime R2 is better than raw-ms R2; largest misses are dominated by 10M sort/scan/filter tail cases.  
**Patterns:** evaluation report  
**Importance:** HIGH  
**Indexed:** 2026-06-14

### docs/output/reports/prediction_scatter_log.svg and prediction_scatter_linear.svg
**Language:** other (SVG)  
**Purpose:** Visual predicted-vs-actual runtime diagnostics.  
**Key Elements:** scatter points, perfect-prediction diagonal, largest-error highlights  
**Dependencies:** imports from: evaluate_cost_model_predictions.py | used by: prediction_accuracy_report.md  
**Core Logic:** Log-scale view is the fairer model diagnostic; linear view makes large 10M misses obvious.  
**Patterns:** generated SVG figures  
**Importance:** MEDIUM  
**Indexed:** 2026-06-14

---

## Module: docs — source materials

### docs/source/Odyssey Serverless Query Processing.pdf
**Language:** other  
**Purpose:** Source paper PDF (15 pages). Authors: Zhu, Jesalpura, Shaikhha, Barbalace, Grot (Edinburgh).  
**Dependencies:** imports from: none | used by: odyssey-pymupdf-full.txt, learner content accuracy  
**Importance:** HIGH  
**Indexed:** 2026-06-02

### docs/source/odyssey-pymupdf-full.txt
**Language:** markdown/text  
**Purpose:** Full PyMuPDF text extraction (~1550 lines). Searchable reference for paper quotes and section lookup.  
**Key Elements:** 15 page markers, abstract, sections 1–8+  
**Dependencies:** imports from: PDF | used by: agents answering paper questions  
**Core Logic:** Plain text with `--- Page N ---` headers. Some hyphenation artifacts from PDF columns.  
**Importance:** HIGH  
**Indexed:** 2026-06-02

### docs/source/meeting-notes/2026-06-12-odyssey-datafusion-transcript.md
**Language:** markdown  
**Purpose:** Cleaned meeting transcript and implementation logic for replacing Odyssey's custom execution engine with Apache DataFusion experiments.  
**Key Elements:** SQL planner explanation, T0/T1/T2/T3 cost model, DataFusion replacement logic, benchmarking plan, TPC-H operator focus  
**Dependencies:** imports from: ODYSSEY.m4a transcript and user corrections | used by: DataFusion benchmark planning, future docs updates  
**Core Logic:** Captures that DataFusion should be benchmarked as a fast execution backend, not treated as Odyssey's planner. Start local with one worker/core, vary data size and operators, fit simple runtime constants, then extend to cores and AWS/Lambda.  
**Patterns:** research notes, procedural plan  
**Importance:** HIGH  
**Indexed:** 2026-06-12

### docs/source/meeting-notes/2026-06-12-odyssey-datafusion-raw-transcript.md
**Language:** markdown  
**Purpose:** Preserved reader output for `ODYSSEY.m4a`, including media metadata, full audio-derived transcript, and timestamped segments.  
**Key Elements:** file metadata, raw transcript, timestamp segments  
**Dependencies:** imports from: `/Users/harshkashyap/Downloads/ODYSSEY.m4a` via reader conversion | used by: cleaned transcript, task extraction audits  
**Core Logic:** Keeps the original transcription artifact in the repo so future edits can check the cleaned analysis against the source rather than relying on a temporary file.  
**Patterns:** source archive  
**Importance:** MEDIUM  
**Indexed:** 2026-06-12

---

## Module: docs — task tracking

### docs/tasks/odyssey-datafusion-cost-model-tasks.md
**Language:** markdown  
**Purpose:** Tickable project checklist for turning the meeting into DataFusion cost-model work.  
**Key Elements:** understanding checklist, local baseline, DataFusion mechanics, dataset generation, benchmark harness, timing schema, model fitting, core-count tests, TPC-H mapping, Lambda follow-up  
**Dependencies:** imports from: cleaned and raw meeting transcripts | used by: user project execution  
**Core Logic:** Breaks the research direction into phased tasks: understand the architecture, keep the demo working, benchmark operators over increasing data sizes, capture metrics, fit simple cost formulas, then extend to cores and AWS only after local results are stable.  
**Patterns:** project checklist  
**Importance:** HIGH  
**Indexed:** 2026-06-12

### docs/tasks/datafusion-operator-benchmark-matrix.md
**Language:** markdown  
**Purpose:** Human-readable SQL/operator benchmark matrix for one-, two-, three-, and four-operator workloads.  
**Key Elements:** operation glossary, benchmark IDs, query shapes, phases, executable matrix notes, completed run summaries  
**Dependencies:** imports from: meeting direction and DataFusion cost-model task list | used by: benchmark_queries.json, benchmark runner design, final report  
**Core Logic:** Defines the benchmark coverage target and explains why scan, projection, filter, group by, sort, join, limit, and distinct combinations matter for the cost model. Tracks completed local runs and combined outputs.  
**Patterns:** specification, research checklist  
**Importance:** HIGH  
**Indexed:** 2026-06-13

---

## Module: datafusion-demo

### datafusion-demo/Cargo.toml
**Language:** config  
**Purpose:** Rust crate metadata for the local DataFusion walkthrough.  
**Key Elements:** package datafusion-demo, edition 2021, datafusion 50, tokio full  
**Dependencies:** imports from: crates.io | used by: cargo check/run  
**Core Logic:** Pins the demo to Apache DataFusion 50 and Tokio async runtime so `main.rs` can register Parquet, run SQL, collect Arrow batches, and print explain output.  
**Patterns:** declarative config  
**Importance:** MEDIUM  
**Indexed:** 2026-06-12

### datafusion-demo/src/main.rs
**Language:** rust  
**Purpose:** Minimal executable showing Apache DataFusion querying a local Parquet file and printing the logical/physical plan plus Arrow batch results.  
**Key Elements:** main, SessionContext, register_parquet, ctx.sql, df.explain(false,false), collect, print_batches  
**Dependencies:** imports from: datafusion::prelude | used by: cargo run  
**Core Logic:** Registers `data/employees.parquet` as table `employees`, runs `SELECT *`, prints explain output from a cloned DataFrame, then collects and prints the actual results and batch dimensions.  
**Patterns:** async, procedural  
**Importance:** HIGH  
**Indexed:** 2026-06-12

#### main()
**Purpose:** Run the end-to-end local DataFusion demo.  
**Params:** none  
**Returns:** datafusion Result; prints plan/results  
**Calls:** SessionContext::new, register_parquet, sql, explain, collect, print_batches  
**Called by:** cargo run

### datafusion-demo/scripts/create_parquet.py
**Language:** python  
**Purpose:** Generates the tiny Parquet input file used by the Rust DataFusion demo.  
**Key Elements:** DATA_DIR, pandas DataFrame, to_parquet  
**Dependencies:** imports from: pathlib, pandas, pyarrow engine at runtime | used by: local demo setup  
**Core Logic:** Creates `datafusion-demo/data/` if needed and writes `employees.parquet` with four rows: id, name, salary. Path is relative to the script location, not the shell cwd.  
**Patterns:** procedural  
**Importance:** MEDIUM  
**Indexed:** 2026-06-12

### datafusion-demo/data/employees.parquet
**Language:** other  
**Purpose:** Small Parquet fixture for local DataFusion and Arrow practice.  
**Key Elements:** columns id, name, salary; 4 rows  
**Dependencies:** imports from: generated by create_parquet.py | used by: datafusion-demo/src/main.rs  
**Core Logic:** Columnar file read by DataFusion's Parquet reader and decoded into Arrow RecordBatches during `cargo run`. Safe to regenerate from the script.  
**Patterns:** binary data fixture  
**Importance:** LOW  
**Indexed:** 2026-06-12

### datafusion-demo/benchmarks/datasets_manifest.yaml
**Language:** yaml  
**Purpose:** Defines synthetic benchmark dataset specs across smoke, small, medium, large, and stress presets.  
**Key Elements:** output_dir, datasets, rows, columns, shape, compression, row_group_size, operator  
**Dependencies:** imports from: none | used by: generate_benchmark_data.py, benchmark_runner.rs  
**Core Logic:** Encodes dataset shape and scale combinations for scan, projection, filter, group by, join, sort, mixed, row-group, compression, and schema-stress experiments.  
**Patterns:** declarative config  
**Importance:** HIGH  
**Indexed:** 2026-06-13

### datafusion-demo/benchmarks/benchmark_queries.json
**Language:** json  
**Purpose:** Executable query matrix derived from the human operator benchmark matrix.  
**Key Elements:** benchmark_id, phase, operator_chain, dataset_selector, required_columns, requires_dimension, sql_template  
**Dependencies:** imports from: docs/tasks/datafusion-operator-benchmark-matrix.md | used by: benchmark_runner.rs  
**Core Logic:** Maps one-, two-, three-, and four-operator benchmark IDs to SQL templates and compatibility selectors so the runner only executes valid query/dataset pairs.  
**Patterns:** declarative query specification  
**Importance:** HIGH  
**Indexed:** 2026-06-13

### datafusion-demo/benchmarks/RUNBOOK.md
**Language:** markdown  
**Purpose:** Operational guide for generating data, running DataFusion benchmarks, analyzing runs, and combining completed local results.  
**Key Elements:** generate commands, benchmark runner commands, analyzer outputs, combined output paths, completed local runs  
**Dependencies:** imports from: benchmark scripts and run results | used by: user/operator reproducing the benchmark campaign  
**Core Logic:** Documents the tiered results layout and completed smoke, small, medium, and large local runs, including exclusions versus failures.  
**Patterns:** runbook  
**Importance:** HIGH  
**Indexed:** 2026-06-13

### datafusion-demo/src/bin/benchmark_runner.rs
**Language:** rust  
**Purpose:** CLI benchmark runner that executes DataFusion query specs over generated Parquet datasets and records repeatable timing outputs.  
**Key Elements:** Args, QuerySpec, DatasetSpec, AggregateRecord, IterationRecord, RunSummary, main  
**Dependencies:** imports from: DataFusion, benchmark_queries.json, datasets_manifest.yaml, generated Parquet | used by: local benchmark campaign  
**Core Logic:** Filters compatible query/dataset pairs, registers Parquet tables, runs warmups and measured iterations, computes runtime stats, writes CSV/JSONL outputs, saves EXPLAIN plans, and separates incompatible exclusions from runtime failures.  
**Patterns:** async CLI, procedural benchmarking  
**Importance:** HIGH  
**Indexed:** 2026-06-13

#### main()
**Purpose:** Parse CLI args, build run output folder, execute eligible pairs, and write summary artifacts.  
**Params:** CLI flags for preset, phases, warmups, iterations, filters, output, explain.  
**Returns:** anyhow Result; writes result files.  
**Calls:** DataFusion SessionContext, compatibility checks, stat helpers, CSV/JSONL writers.  
**Called by:** `cargo run --bin benchmark_runner`

### datafusion-demo/scripts/generate_benchmark_data.py
**Language:** python  
**Purpose:** Generate synthetic Parquet datasets from the manifest with budget guards and metadata.  
**Key Elements:** parse_size, selected_specs, build_batch, write_parquet, write_join_dimension, main  
**Dependencies:** imports from: numpy, pyarrow, datasets_manifest.yaml | used by: benchmark setup  
**Core Logic:** Selects specs by preset or explicit name, builds deterministic Arrow tables for different shapes, writes Parquet and join dimension files, records metadata.jsonl, and supports dry-run/overwrite/max-bytes controls.  
**Patterns:** procedural data generation  
**Importance:** HIGH  
**Indexed:** 2026-06-13

#### main()
**Purpose:** Parse generation options, select specs, enforce byte budget, and write selected datasets/metadata.  
**Params:** manifest, output-dir, preset, only, max-bytes, overwrite, dry-run.  
**Returns:** none; writes Parquet and JSONL metadata.  
**Calls:** load_manifest, selected_specs, estimate_uncompressed_bytes, write_parquet.  
**Called by:** runbook generation commands.

### datafusion-demo/scripts/analyze_benchmark_results.py
**Language:** python  
**Purpose:** Summarize one benchmark result folder for plotting, granular matrix review, and cost-model feature discovery.  
**Key Elements:** summarize_group, summarize_primitives, summarize_isolated_baselines, summarize_pair_triplet_benchmarks, matrix coverage helpers  
**Dependencies:** imports from: results.csv, datafusion-operator-benchmark-matrix.md | used by: per-run analysis and combined analysis inputs  
**Core Logic:** Produces phase/operator/benchmark/dataset summaries, primitive presence, isolated baselines, pair/triplet totals, top slowest rows, analysis_summary.json, and granular_matrix_analysis.json.  
**Patterns:** procedural CSV analysis  
**Importance:** HIGH  
**Indexed:** 2026-06-13

#### summarize_pair_triplet_benchmarks()
**Purpose:** Aggregate phase-2 and phase-3 query chains by benchmark ID.  
**Params:** result rows from results.csv.  
**Returns:** sorted pair/triplet summary rows.  
**Calls:** iteration_total_ms, median, percentile.  
**Called by:** analyzer main flow.

### datafusion-demo/scripts/combine_benchmark_analysis.py
**Language:** python  
**Purpose:** Merge completed local benchmark runs into one combined analysis package and final shareable report.  
**Key Elements:** RUNS, run_scale_rows, merge_named_csv, comparable_benchmark_rows, four_operator_summary, write_report, main  
**Dependencies:** imports from: per-run analysis outputs and run summaries | used by: final report, combined CSV/JSON outputs, canvas data  
**Core Logic:** Normalizes run metadata, handles legacy skip fields as exclusions, computes cross-scale ratios, combines CSV summaries, extracts slowest rows and four-plus chains, writes combined outputs and the Markdown report.  
**Patterns:** procedural reporting pipeline  
**Importance:** HIGH  
**Indexed:** 2026-06-13

#### write_report()
**Purpose:** Render the final Markdown report with readable benchmark/dataset labels and team-share sections.  
**Params:** output path and combined summary dictionary.  
**Returns:** none; writes report markdown.  
**Calls:** label helpers, markdown_table, four_operator_summary.  
**Called by:** main().

---

## Module: config & rules

### .cursor/rules/commit-messages.mdc
**Language:** markdown  
**Purpose:** Cursor agent rule (alwaysApply): never put "cloud" or "cursor" in git commit messages.  
**Dependencies:** imports from: none | used by: agent commits  
**Importance:** MEDIUM  
**Indexed:** 2026-06-02

---

## Module: domain — Odyssey system

Concept map for the **research system** (not just this repo). Use when extending learner content or contributing to the Odyssey codebase.

### Odyssey (research system)
**Purpose:** End-to-end serverless-native SQL pipeline: planner + query-agnostic cost model + hybrid execution engine on AWS Lambda + S3.  
**Importance:** HIGH (domain)

**Three components (paper):**
1. **SL Planner (IPE)** — Incremental Pareto Boundary Search with heuristics H1–H5. Finds cost/latency Pareto-optimal plans per stage (workers, memory, partitions, S3 storage class).
2. **Cost model** — Query-agnostic; models Lambda invoke time, S3 bandwidth/throttling, cold starts, operator processing. Predicts before execution.
3. **SL Execution Engine** — Hybrid interpreted + JIT compiled operators (scan, join, aggregation) on Lambda; S3 shuffle between stages.

**Core problems Odyssey solves:**
- Exponential plan space (millions+ plans for TPC-H Q4 @ 1TB).
- Arbitrary SQL without per-query profiling (vs Ditto).
- Runtime variability: cold starts (>35% error if ignored), S3 throttling (>40% error).

**Paper summary for quick recall:**
- Existing serverless analytics engines often assume a good physical plan exists; Odyssey's contribution is generating and evaluating those plans automatically.
- A serverless plan chooses per-stage workers, Lambda memory/cores, partitions, storage class, and operator implementation.
- Odyssey combines serverless-specific pruning, a query-agnostic cost model, and a hybrid interpreted/JIT engine to produce Pareto cost-latency choices quickly.

**DataFusion/Arrow bridge for Professor prep:**
- DataFusion is an embeddable Rust SQL engine over Apache Arrow. Its flow is SessionContext → SQL parser → LogicalPlan → optimized plan → ExecutionPlan → Arrow RecordBatches.
- Parquet is the on-disk/S3 columnar format: row groups, column chunks, pages, footer metadata. Arrow is the in-memory columnar format operators process.
- Object-store reads use LIST to discover files, ranged GET to pull Parquet footers/column chunks, and PUT to write results. This mirrors Odyssey's S3 shuffle at larger scale.

**Meeting-derived implementation logic (2026-06-12):**
- Treat DataFusion as the execution engine, not the Odyssey planner. Ballista exists but is too large to start with.
- Build a DataFusion-specific cost model by benchmarking core operators: scan, filter, group by, join, partition, sort.
- Per-worker runtime can be reasoned as T0 spawn + T1 fetch + T2 process + T3 write. T1/T3 mostly depend on bytes; T2 depends on bytes and operator type.
- Start local with one worker/core and Parquet or Arrow files. Vary data size first, then operator type, then cores. AWS/S3 can come after local processing/decode behaviour is understood.

**Meeting understanding checklist (2026-06-12):**
- SQL is declarative: it says what result is needed, while the planner decides how operators should run.
- Valid operator reordering can change runtime. Filtering blue cars before grouping by model is often cheaper than grouping all cars first.
- The cost model lets the planner compare candidate physical plans along time and money dimensions.
- The execution engine follows a chosen physical plan and should not be expected to reason about global optimality.
- Odyssey's research value is automatic serverless planning and cost modelling, not merely using serverless workers.
- DataFusion can replace the custom execution backend only after its operator costs are measured and represented in Odyssey's model.
- The first useful deliverables are benchmark data, plots, and calibrated constants; the full distributed integration comes later.

**Key algorithms & heuristics:**
- **Incremental Pareto search:** prune after each stage → ~1000 configs vs billions exhaustive.
- **H1:** cardinality-based worker bounds.
- **H2:** exponential worker sampling (10, 20, 40…).
- **H3:** integral Lambda cores (~1770 MB/core).
- **H4:** core-aligned partition counts.
- **H5:** partitions out of stage i = workers in stage i+1.

**Plan properties (paper):**
- **Neighbor-confined:** worker count/storage in stage i affects stages i±1.
- **Stage-confined:** worker memory in stage i does not change worker *count* in stage i+1.

**Evaluation highlights (TPC-H, Lambda + S3 us-west-2 vs Athena):**
- Q4 @ 1TB: 1M+ plans, 50× latency spread, 1000× cost spread; planner <713ms max.
- Often beats Athena on latency/cost at scale; Athena can look cheaper on complex queries (Q9) due to scan-based pricing hiding shuffle costs.
- 10TB: Athena failed on some queries; Odyssey up to 7× faster on Q14.

**Comparisons (learner matrix):**
- **Starling / Lambada:** good engines, hand-tuned plans.
- **Ditto:** planner but needs per-query profiling + user-supplied total worker count W.
- **Athena:** managed QaaS, opaque pricing.
- **Odyssey:** automatic per-stage sizing + Pareto curve for user choice (knee point).

**Terminology (learner glossary):**
- **Worker:** parallel unit per stage; usually 1 Lambda per partition.
- **Lambda:** AWS FaaS container; billed GB-seconds; stateless.
- **Thread:** in-process parallelism inside one Lambda on CPU cores.
- **Pareto-optimal:** no plan is both cheaper and faster.
- **Knee point:** balanced plan on Pareto frontier.

---

## Gotchas & environment

| Issue | Detail | Fix |
|-------|--------|-----|
| Python version | Use 3.13 for build and pymupdf | `/opt/homebrew/bin/python3.13` |
| Python 3.14 | pip broken on this machine | don't use for venv |
| Footer JS leak | `replace('</body>')` hits downloadEdits string | use `rfind('</body>')` + repair_download_edits |
| HTML template dependency | build needs existing HTML file | first-time needs ui-docs-odyssey-learner.html present |
| UI skill path | hardcoded `~/.claude/skills/ui/SKILL.md` | must exist for infra extraction |
| Archive artifact | old PDF export kept under docs/archive/ with ASCII filename | not used by build |
| Git remote | git@github.com:Harsh23Kashyap/Odyssey.git | main branch, commit 93ff29c baseline |
| Rust env | use rustup Cargo/Rust path | `. "$HOME/.cargo/env"` before cargo commands |
| Rust formatting | rustfmt may be missing | `rustup component add rustfmt` if cargo fmt is needed |
| DataFusion explain API | DataFusion 50 requires booleans | `df.clone().explain(false, false)?.collect().await?` before consuming df |

## Commands (verified)

```bash
cd "/Users/harshkashyap/Projects/University of Edinburgh/docs/build"
/opt/homebrew/bin/python3.13 build_odyssey_learner.py

open "/Users/harshkashyap/Projects/University of Edinburgh/docs/output/html/ui-docs-odyssey-learner.html"

cd "/Users/harshkashyap/Projects/University of Edinburgh"
python3.11 datafusion-demo/scripts/create_parquet.py

cd "/Users/harshkashyap/Projects/University of Edinburgh/datafusion-demo"
. "$HOME/.cargo/env"
cargo check
cargo run

# Benchmark pipeline
python3.11 scripts/generate_benchmark_data.py --preset all-small --max-bytes 10GB
cargo run --bin benchmark_runner -- --dataset-preset all-small --phase 1,2,3,4 --warmups 3 --iterations 10
python3.11 scripts/analyze_benchmark_results.py benchmarks/results/small/20260612T221725Z-all-small-local
python3.11 scripts/combine_benchmark_analysis.py
```

## Future work (from HANDOFF)

1. Optional diagrams for Glossary/Summary sections.
2. Commit HANDOFF.md and knowledge graph when ready (respect commit-messages rule).
