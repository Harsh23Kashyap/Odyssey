# Deliverables

Mentor-facing milestone artifacts—one subfolder per roadmap phase. **Deep working copies** also live under [`../research/`](../research/) (dual-path policy; see `.cursor/rules/level2-research-structure.mdc`).

```
deliverables/
├── phase0/   ✅ Literature: OREC summary, representative queries, TPC-H notes, architecture notes
├── phase1/   ✅ TPC-H dataset catalog
├── phase2/   ✅ Instrumentation design
├── phase3/   ✅ Instrumented build + changelog
├── phase4/   ✅ Master benchmark dataset
├── phase5/   ✅ EDA + 10 observations + Q9 SF20 deep-dive + 13-feature Phase-6 design
├── study-kit/ ✅ End-of-roadmap consolidated review (98 files: see README.md)
├── phase6/   ✅ Cost model (A_3term_mentor; LOOQ log-R² = 0.989, MAPE 9.9 %; 20 deliverables)
├── phase7/   ⏳ Validation (Q1 + Q9 holdout, sample-weighted, mixed-effects)  — NEXT
├── phase8/   ⏳ Holdout evaluation vs Level 1 ridge
├── phase9/   ⏳ Optimization (ZSTD / GZIP)
└── phase10/  ⏳ Final research report
```

| Phase 0 item | Deliverable path | Research archive |
|--------------|------------------|------------------|
| Representative queries | `phase0/representative-queries.md` (pointer) | `research/tpch/representative_queries/representative-queries.md` |

**For end-of-roadmap review of Phases 0–6 in one folder, see [`study-kit/`](study-kit/README.md)** — 98 + 20 Phase-6 mirror = 118 files, 1-page distillation in `key_knowledge_summary.md`, every chart, table, and report mirrored.

Track completion in [`../tracker/progress-tracker.md`](../tracker/progress-tracker.md) and [`../research/logs/overall_progress.md`](../research/logs/overall_progress.md).
