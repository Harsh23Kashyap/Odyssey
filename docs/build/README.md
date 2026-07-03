# Build pipeline

Python generators for Odyssey and DataFusion deliverables. Run from repo root.

## Layout

```
docs/build/
├── cost_model/     Training CSV, ridge fit, evaluation, feature importance
├── dashboard/      dashboard_v2, exec brief, final benchmark dashboard
├── keynote/        17-slide deck + PDF export
├── learner/        Odyssey paper interactive learner
└── meeting_prep/   Zero-to-hero meeting prep HTML + shared chart data
```

## Outputs

| Folder | HTML / PDF |
|--------|------------|
| `docs/output/html/dashboards/` | `dashboard_v2.html`, `dashboard_exec.html` |
| `docs/output/html/decks/` | `ui-keynote-odyssey-datafusion-benchmark.html`, `ui-odyssey-datafusion-meeting-prep.html` |
| `docs/output/html/learners/` | `ui-docs-odyssey-learner.html` |
| `docs/output/html/archive/` | Retired explainers (not rebuilt by default) |
| `docs/output/pdf/` | Chrome-printed PDFs |
| `docs/output/reports/` | CSV, JSON, MD, SVG model artifacts |
| `tmp/pdfs/` | Regeneratable layout-review PNGs (gitignored) |

## Typical order

```bash
# Cost model (after benchmark results exist)
python3 docs/build/cost_model/build_cost_model_training_dataset.py
python3 docs/build/cost_model/fit_cost_model_v1.py
python3 docs/build/cost_model/evaluate_cost_model_predictions.py

# Dashboards
python3 docs/build/dashboard/build_dashboard_v2.py
python3 docs/build/dashboard/build_dashboard_exec.py

# Decks and learner
python3 docs/build/learner/build_odyssey_learner.py
python3 docs/build/meeting_prep/build_meeting_prep_learner.py
python3 docs/build/keynote/build_keynote_brief.py
python3 docs/build/keynote/export_keynote_pdf.py
```

## Notes

- Do not hand-edit files under `docs/output/` long term; change builders and regenerate.
- Visual QA PNGs belong in `tmp/`, never `docs/output/html/`.
