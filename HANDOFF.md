# Handoff
> Written: 2026-06-02 | Branch: main | Dir: /Users/harshkashyap/Projects/University of Edinburgh

## Goal

Build study materials for the Odyssey serverless query processing paper (University of Edinburgh / Professor Grot): an interactive HTML learner with plain-English explanations, diagrams, and glossary terms. Repo should stay organized under `docs/`, pushed to GitHub, with tooling to rebuild the learner from Python sources.

## Current state

- **Done:**
  - Full paper text extracted via PyMuPDF → `docs/odyssey-pymupdf-full.txt`
  - Interactive Docs-themed learner: `docs/ui-docs-odyssey-learner.html` (~1900 lines, ~169KB)
  - Content generator: `docs/odyssey_learner_parts.py` (12 sections, ELI5 boxes, hover terms, concrete examples)
  - SVG diagrams: `docs/odyssey_diagrams.py` (17 diagram functions)
  - Build script: `docs/build_odyssey_learner.py` (merges content + UI infra from `~/.claude/skills/ui/SKILL.md`)
  - Sections: Start, Building Blocks (Worker/Lambda/Thread), Landscape, Problem, Architecture, Planner, Cost Model, Execution, Pipeline, Evaluation, Comparisons, Glossary, Summary
  - Fixed footer bug: JS leaked as visible text because `EXTRA_JS` was injected at first `</body>` inside `downloadEdits()` string; fixed with `rfind` + `repair_download_edits()`
  - Files organized into `docs/` via file-organiser
  - Git repo initialized, pushed to `git@github.com:Harsh23Kashyap/Odyssey.git` (commit `93ff29c`)
  - `.cursor/rules/commit-messages.mdc`: never use "cloud" or "cursor" in commit messages
  - Email draft to Professor Grot humanized using formal voice profile (not sent from this session — user has copy in chat)

- **In progress:**
  - Untracked file in `docs/`: `Odyssey Learner ------� Serverless Query Processing Explained.pdf` (likely a bad browser/export artifact; not in git)

- **Blocked:**
  - None.

## Decisions made

| Decision | Why | Alternatives rejected |
|----------|-----|----------------------|
| All Odyssey assets under `docs/` | User asked to consolidate into one folder | Flat root (messy) |
| Python 3.13 for build/PyMuPDF | Python 3.14 pip broken on this machine | 3.14 |
| Content in `.py` + build script, not hand-edited HTML | Rebuildable, versionable sections | Edit HTML directly |
| `rfind('</body>')` for JS injection | First `</body>` is inside `downloadEdits()` string | Global `replace('</body>')` (broke page) |
| `.gitignore` excludes `.venv-reader/` | Local venv only for PDF extraction | Commit venv |
| Formal email voice: direct, specific, ends with question | Matches user's voice-profile formal mode | AI openers/closers, inflated adjectives |

## Open questions

- [ ] Unknown: Did user send the Professor Grot email? — matters for follow-up timing
- [ ] Hypothesis: Untracked PDF in `docs/` is disposable export — worth deleting or adding to `.gitignore` if user keeps re-exporting
- [ ] Hunch: Title encoding still shows `�` in some HTML meta/search strings — evidence: prior build noted corrupted chars; not fixed yet

## Blockers & dependencies

| What | Who/Where | Status |
|------|-----------|--------|
| Professor Grot reply | Professor Grot | waiting (user outreach) |
| GitHub repo access | github.com/Harsh23Kashyap/Odyssey | pushed, working |

## Environment

- **Branch:** main (tracks origin/main)
- **Uncommitted changes:** 1 untracked file in `docs/` (corrupted-name PDF export)
- **Recent commits:** `93ff29c first commit`
- **Build status:** passing (build script runs cleanly)
- **Test status:** not run (no test suite)
- **Active processes:** none known

## What worked

- PyMuPDF via `.venv-reader` with Python 3.13 for full paper extraction
- Split architecture: `odyssey_learner_parts.py` + `odyssey_diagrams.py` + `build_odyssey_learner.py`
- Hover terms via `.term` / `.term-tip` + mobile floating tooltip JS
- `repair_download_edits()` regex prevents recurrence of footer JS leak
- Voice-profile formal mode for professor email (direct opener, specific paper refs, question closer)

## What didn't work

- Injecting `EXTRA_JS` with `replace('</body>')` — broke `downloadEdits()`, leaked JS at page bottom
- Python 3.14 pip for pymupdf install
- Task/subagent delegation hit usage limits early in session — work done directly instead
- First humanizer pass without voice profile read — user flagged as AI-sounding; redo with `~/.claude/skills/humanizer/voice-profile.md`

## Commands

```bash
# Open learner
open "/Users/harshkashyap/Projects/University of Edinburgh/docs/ui-docs-odyssey-learner.html"

# Rebuild learner (use 3.13, not 3.14)
cd "/Users/harshkashyap/Projects/University of Edinburgh/docs"
/opt/homebrew/bin/python3.13 build_odyssey_learner.py

# Re-extract PDF text (if paper updated)
cd "/Users/harshkashyap/Projects/University of Edinburgh"
.venv-reader/bin/python3 -c "
import pymupdf
doc = pymupdf.open('docs/Odyssey Serverless Query Processing.pdf')
open('docs/odyssey-pymupdf-full.txt','w').write(chr(10).join(p.get_text() for p in doc))
"

# Git status
cd "/Users/harshkashyap/Projects/University of Edinburgh"
git status
git log -3 --oneline
```

## Key files

| File | Why It Matters |
|------|---------------|
| `docs/ui-docs-odyssey-learner.html` | Shippable interactive learner (open in browser) |
| `docs/odyssey_learner_parts.py` | All section content, ELI5, hover terms, examples |
| `docs/odyssey_diagrams.py` | SVG diagram functions + diagram CSS |
| `docs/build_odyssey_learner.py` | Rebuilds HTML from parts + UI skill infra |
| `docs/odyssey-pymupdf-full.txt` | Full paper text (~1550 lines) for reference/search |
| `docs/Odyssey Serverless Query Processing.pdf` | Source paper (arXiv 2510.24307v2) |
| `README.md` | Repo entry point |
| `.cursor/rules/commit-messages.mdc` | Commit message wording rule |
| `.gitignore` | Excludes `.venv-reader/`, `__pycache__/` |
| `HANDOFF.md` | This file |

## External links

- GitHub: https://github.com/Harsh23Kashyap/Odyssey — pushed `main`, first commit
- Paper: Odyssey: An End-to-End System for Pareto-Optimal Serverless Query Processing (Zhu et al., Edinburgh)

## Memory snapshot

- Voice profile: `~/.claude/skills/humanizer/voice-profile.md` — formal emails = direct, no AI openers, end with specific question
- UI skill infra: `~/.claude/skills/ui/SKILL.md` — WYSIWYG edit bar, toolbar, source editor (required in HTML)

## Persistent context

- Knowledge graph: None.
- Approach notes: None.
- Design specs: None.
- Memory index: None.

## Next steps

1. Delete or ignore the untracked `docs/Odyssey Learner ------� ...pdf` artifact — verify: `git status` shows clean tree
2. Fix HTML title/search encoding (`�` chars) in `build_odyssey_learner.py` head repair — verify: browser tab title reads correctly
3. Send Professor Grot email (humanized version in chat) if not sent yet — verify: user confirmation
4. Optional: add Glossary concept-map or Summary cheat-sheet SVG (user asked for more diagrams earlier; two sections still light) — verify: diagrams render in rebuilt HTML
5. Commit any new changes with messages that avoid "cloud" and "cursor" per project rule — verify: `.cursor/rules/commit-messages.mdc`
