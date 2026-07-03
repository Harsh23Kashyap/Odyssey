Generated artifacts live here.

- `html/dashboards/`: benchmark dashboards and 7-page exec brief
- `html/decks/`: keynote deck and meeting-prep learner
- `html/learners/`: Odyssey paper interactive learner
- `pdf/`: shareable PDF exports (Keynote, Cost Model Brief, Benchmark Analysis, Appendix)
- `reports/`: Markdown reports, CSV training data, JSON coefficients, SVG charts

Do not hand-edit generated files unless the change is temporary. Prefer updating the source scripts in `docs/build/` or `datafusion-demo/scripts/` and regenerating the output.

## Visual QA previews

PDF layout review PNGs belong in `tmp/` (gitignored), not under `html/`:

```bash
# Keynote PDF + page previews
python3 docs/build/keynote/build_keynote_brief.py
python3 docs/build/keynote/export_keynote_pdf.py
# → docs/output/pdf/Odyssey DataFusion Keynote.pdf
# → tmp/pdfs/keynote-review/page-*.png

# Exec brief PDF previews (manual)
pdftoppm -png -r 144 -f 1 -l 7 \
  "docs/output/pdf/Odyssey DataFusion Cost Model Brief.pdf" \
  "tmp/pdfs/exec-brief/page"
```

## Regenerate after data wipe

```bash
# 1. Parquet (smoke preset first)
python3.11 datafusion-demo/scripts/generate_benchmark_data.py --preset smoke --max-bytes 10GB

# 2. Rust benchmark (rebuilds target/)
cd datafusion-demo && cargo run --bin benchmark_runner -- --dataset-preset smoke --phase 1 --warmups 1 --iterations 3

# 3. Docs
python3 docs/build/keynote/build_keynote_brief.py
python3 docs/build/dashboard/build_dashboard_exec.py
```
