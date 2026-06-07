# Odyssey

Interactive learner and notes for the Odyssey serverless query processing paper (University of Edinburgh).

## Layout

```
docs/
├── source/     Paper PDF + extracted text
├── build/      Python build pipeline
├── output/     Generated HTML learner
└── archive/    Discarded exports (not used by build)
```

## Open the learner

`docs/output/ui-docs-odyssey-learner.html`

Includes a **DataFusion prep** section for meeting prep.

## Rebuild

```bash
cd docs/build && python3.13 build_odyssey_learner.py
```
