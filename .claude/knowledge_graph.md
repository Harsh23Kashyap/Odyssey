# Codebase Knowledge Graph
> Last updated: 2026-06-02 | Entries: 18 | Modules: 5

Study repo for **Odyssey** (Edinburgh serverless SQL paper, arXiv 2510.24307v2). Combines an interactive HTML learner, Python build pipeline, paper PDF/text, and project docs. User (Harsh) may contribute to the research project with Professor Boris Grot.

## Table of Contents
- [Module: root](#module-root) (4 files)
- [Module: docs — build pipeline](#module-docs--build-pipeline) (3 files)
- [Module: docs — learner output](#module-docs--learner-output) (1 file)
- [Module: docs — source materials](#module-docs--source-materials) (2 files)
- [Module: domain — Odyssey system](#module-domain--odyssey-system) (concept map)
- [Module: config & rules](#module-config--rules) (2 files)

## Cross-Module Relationships

| From | To | Relationship |
|------|-----|-------------|
| docs/build/odyssey_learner_parts.py | docs/build/odyssey_diagrams.py | imports SVG functions into section HTML |
| docs/build/build_odyssey_learner.py | docs/build/odyssey_learner_parts.py | calls all_sections() for article body |
| docs/build/build_odyssey_learner.py | docs/build/odyssey_diagrams.py | injects all_diagram_css() into head |
| docs/build/build_odyssey_learner.py | docs/output/ui-docs-odyssey-learner.html | read_template() preserves head/tail; overwrites article |
| docs/build/build_odyssey_learner.py | ~/.claude/skills/ui/SKILL.md | extract_infra() pulls WYSIWYG edit bar + toolbar |
| docs/output/ui-docs-odyssey-learner.html | docs/build/odyssey_learner_parts.py | generated output; do not hand-edit article long-term |
| docs/source/odyssey-pymupdf-full.txt | docs/source/Odyssey Serverless Query Processing.pdf | PyMuPDF extraction of paper text |
| HANDOFF.md | all modules | session continuation; open questions and gotchas |
| .cursor/rules/commit-messages.mdc | git commits | agent rule: no "cloud" or "cursor" in messages |

## Key Flows

**Rebuild learner:** `odyssey_learner_parts.py` + `odyssey_diagrams.py` → `build_odyssey_learner.py` → `ui-docs-odyssey-learner.html`

**Edit content (correct way):** change Python in `odyssey_learner_parts.py` or `odyssey_diagrams.py`, run build. Avoid editing generated HTML sections directly (WYSIWYG in browser is ok for one-offs but not versioned).

**Paper lookup:** search `odyssey-pymupdf-full.txt` or read PDF in `docs/`.

---

## Module: root

### README.md
**Language:** markdown  
**Purpose:** Repo entry point; how to open learner and rebuild.  
**Key Elements:** open HTML path, build command  
**Dependencies:** imports from: none | used by: GitHub visitors  
**Core Logic:** Points to `docs/output/ui-docs-odyssey-learner.html` and `python3.13 build_odyssey_learner.py`.  
**Patterns:** procedural  
**Importance:** MEDIUM  
**Indexed:** 2026-06-02

### HANDOFF.md
**Language:** markdown  
**Purpose:** Forward-looking session handoff: goal, state, decisions, blockers, commands, next steps.  
**Key Elements:** git state, known bugs, Professor Grot outreach, build commands  
**Dependencies:** imports from: none | used by: future agent sessions  
**Core Logic:** Captures what is done, what failed before (footer JS leak, Python 3.14), and open items (encoding fix, untracked PDF artifact).  
**Patterns:** procedural  
**Importance:** HIGH  
**Indexed:** 2026-06-02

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
**Core Logic:** Parses existing HTML at `docs/output/ui-docs-odyssey-learner.html` `<article>` boundaries. Writes rebuilt HTML to `docs/output/`. Replaces inner sections via all_sections(). Injects learner CSS, diagram CSS, mobile tooltip JS (via rfind on last `</body>`), and edit toolbar from UI skill.  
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

## Module: docs — learner output

### docs/output/ui-docs-odyssey-learner.html
**Language:** other (HTML/CSS/JS)  
**Purpose:** Shippable interactive Docs-themed learner; open directly in browser.  
**Key Elements:** #article sections, .sidebar-link nav, #search, #progress, #ui-toolbar, #ui-edit-bar, WYSIWYG scripts  
**Dependencies:** imports from: generated by build | used by: user study, GitHub  
**Core Logic:** ~1900 lines. Sticky header, left sidebar TOC, right-rail heading links, section search (/ shortcut), scroll progress bar. Includes full WYSIWYG edit infrastructure from UI skill (Ctrl+E edit, download, source editor). Article body regenerated on each build.  
**Patterns:** static site, client-side JS  
**Importance:** HIGH  
**Indexed:** 2026-06-02

**Known issues:**
- Title may show `�` encoding corruption in `<title>` and search placeholder (not fully fixed in build script).
- Sidebar links are in HTML head template portion — adding a section requires updating sidebar manually in existing HTML OR extending build to regenerate nav.
- downloadEdits() builds export HTML; must not inject scripts via naive `replace('</body>')` — use rfind only.

**Client JS features (in tail, not regenerated):** tab panels, IntersectionObserver for active nav, search filter, copyCode, right-rail link builder, term float tooltip (EXTRA_JS), font-scale toolbar.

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
| Untracked artifact | bad PDF export in docs/ with garbled filename | delete or gitignore |
| Git remote | git@github.com:Harsh23Kashyap/Odyssey.git | main branch, commit 93ff29c baseline |

## Commands (verified)

```bash
cd "/Users/harshkashyap/Projects/University of Edinburgh/docs/build"
/opt/homebrew/bin/python3.13 build_odyssey_learner.py

open "/Users/harshkashyap/Projects/University of Edinburgh/docs/output/ui-docs-odyssey-learner.html"
```

## Future work (from HANDOFF)

1. Fix HTML title/search encoding (`�` chars).
2. Optional diagrams for Glossary/Summary sections.
3. Optional: delete `docs/archive/` bad PDF export.
4. Commit HANDOFF.md and knowledge graph when ready (respect commit-messages rule).
