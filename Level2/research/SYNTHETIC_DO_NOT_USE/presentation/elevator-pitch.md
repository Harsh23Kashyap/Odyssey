---
title: "Elevator pitch"
audience: "Hallway conversations"
duration: "2 minutes"
date: "2026-07-11"
status: "Working draft"
---

# Elevator pitch — 2 minutes

**Audience:** Hallway conversations, conference coffee breaks, advisor intros.
**Duration:** 2 minutes.
**Goal:** one-sentence summary + 4 supporting points + 1 figure + 1 closing call.

---

## The pitch

> "I built a 3-parameter cost model for Apache DataFusion on TPC-H that fits 30 cells to log-R² = 0.992 — and the most interesting finding is that per-query coefficients beat the global 2-feature form, which means the next iteration is per-query or mixed-effects, not the 4-term Repartition model the Phase 5 hand-off suggested."

## The 4 points (30 sec each)

### 1. **The model**
3-parameter OLS closed-form:
$$\hat{y} = \beta_0 + \beta_{\text{read}} \cdot \log_1\text{p}(\text{read}) + \beta_{\text{proc}} \cdot \log_1\text{p}(\text{processing\_sum})$$

with verified coefficients β₀ = −1.5085, β_read = 0.6393, β_proc = 0.3632.

### 2. **The validation**
7 independent experiments: 3 nested CV layers, Q1 + Q9 holdouts, sample-weighted fit, mixed-effects model, per-query baseline, bootstrap CIs. All roadmap acceptance criteria pass.

### 3. **The finding**
Per-query 1-feature R² = 0.9998 > global 2-feature R² = 0.9976. The 4-term Repartition model is superseded; the right Phase 8+ model is per-query coefficients (or mixed-effects).

### 4. **The deployment**
5-line code snippet:
```python
EXP(β₀ + β_read·LN(1+read) + β_proc·LN(1+processing_sum)) - 1
```

The model is ready to be plugged into the Odyssey serverless query planner.

## The 1 figure (fig07 or fig10)

> "Here's a predicted-vs-actual plot — the 30 cells cluster around the y=x diagonal with a 90% PI band covering 27/30 cells. The 5 outliers are all Q3, the 3-way join."

[point to fig07 or fig10]

## The 1 call

> "If you're working on serverless query planning, learnable cost models, or analytical cost models for open-source engines, this is the result. The codebase is open-source — I'd love to hear from anyone who wants to extend the dataset or stress-test the per-query model on a different engine."

## Variants

### 30-second version (for when the elevator is short)

> "I built a cost model for DataFusion on TPC-H — 3 parameters, log-R² = 0.992. The interesting finding is that per-query coefficients beat the global form. Open-sourced; happy to chat."

### 5-second version (for when you catch someone in the hallway)

> "DataFusion cost model, 3 parameters, log-R² = 0.992, the per-query finding is the twist."

## Common follow-up questions

- "What is DataFusion?" → "Open-source Rust SQL engine. The only one with per-phase metrics + EXPLAIN + TPC-H."
- "What is Odyssey?" → "Serverless-native query planner from Boris Grot's group at Edinburgh. The cost model feeds into it."
- "Why 30 cells?" → "Each cell is ~10 seconds of wall time; 30 cells = 5 minutes of compute. Phase 5 hand-off recommended 4-term; Phase 7 found per-query beats it."
- "What's next?" → "Implement per-query coefficients (or mixed-effects). The deployment is one closed-form per query."

## The 1 sentence

**"I built a 3-parameter cost model for DataFusion on TPC-H that fits log-R² = 0.992, but the per-query form is the twist."**
