# Data Fusion Cost Model Experiment Review

**Date:** July 2026

**Project:** DataFusion Runtime Cost Model

**Meeting Type:** Research Progress Review

---

# Executive Summary

## Objective

Develop a lightweight analytical cost model capable of predicting **DataFusion query execution latency** from query characteristics instead of relying on DataFusion's current heuristic estimates.

Current prototype successfully demonstrates feasibility using synthetic workloads, but the methodology is not yet rigorous enough for research-quality results.

The mentor's recommendation is to transition from **synthetic experiments** to **TPC-H**, instrument DataFusion internally, and measure execution at the operator level instead of relying solely on end-to-end runtimes.

---

# Current Status

## Completed

### Synthetic Dataset Generator

Created synthetic Parquet datasets across multiple scales.

Compression formats evaluated:

* Snappy
* GZip
* ZSTD

Largest dataset

* ~412 MB
* ~10 million rows
* 20 row groups
* 500K rows/group

---

### Operator Coverage

Implemented benchmarking for

* Single operators
* Two-operator pipelines
* Three-operator pipelines
* Four-plus operator chains

Total:

> **704 operator combinations**

Operators included combinations involving

* Scan
* Filter
* Projection
* Group By
* Sort

---

### Benchmark Methodology

Each workload executed

* 10 iterations
* Median latency recorded
* P95 latency recorded

Execution mode

* Single-threaded

---

### Initial Cost Model

Implemented

Linear Regression

* L2 Regularization

Goal:

Estimate

```
Runtime = f(Dataset Size, Compression, Operators, Operator Count, etc.)
```

---

# Major Findings

## 1. Sort dominates runtime

Observations

Median runtime

≈ Linear growth

P95 runtime

≈ Sharp increase

The primary contributor

Sort operator

Sort produced

* largest variance
* largest outliers
* worst scalability

However,

mentor advised not optimizing sort first because

database engines already invest heavily in optimized distributed sorting algorithms.

Focus should instead remain on representative analytical operators.

---

## 2. End-to-End Measurements are Insufficient

Current pipeline

```text
Read File
↓
Decode
↓
Execute Operators
↓
Return Result
↓
Measure Total Runtime
```

Problem

This combines

* file I/O
* OS scheduling
* CPU contention
* cache effects
* decoding
* operator execution
* thread waiting

into one measurement.

As a result,

the regression model cannot distinguish

> "Why did execution take 500 ms?"

It only knows

> "Execution took 500 ms."

---

Mentor recommendation

Instrument DataFusion internally.

Instead measure

```text
Read Start
↓
Read End
↓
Decode Start
↓
Decode End
↓
Operator Start
↓
Operator End
↓
Write Start
↓
Write End
```

This creates a

component-wise cost model.

---

## 3. Decode Cost Estimation

Current approach

Estimated

```
Decode Cost = End-to-End − Known Operator Cost
```

This relies on inference.

Mentor feedback

Not necessarily incorrect

but

not scientifically defensible.

Instead

collect decode timestamps directly.

---

# Important Technical Discussion

## Parquet Storage Layout

One of the largest teaching moments during the meeting.

Parquet is **columnar**, not row-based.

Internally

```
Parquet File

├── Row Group 1
│   ├── Column A
│   ├── Column B
│   ├── Column C
│
├── Row Group 2
│   ├── Column A
│   ├── Column B
│
└── ...
```

Each

Column Chunk

is compressed independently.

Advantages

* Read only required columns
* Better compression
* SIMD-friendly scans
* Parallel row-group processing

---

### Parallelism Insight

Since row groups are independent,

```
20 row groups
↓
20 workers
↓
parallel reads
```

Potential future work

Row-group-level scheduling.

---

# Why TPC-H?

The mentor recommended abandoning random synthetic queries in favor of the **TPC-H benchmark**, the de facto industry standard for evaluating analytical database engines. TPC-H models a business decision-support workload over eight relational tables and contains **22 standardized SQL queries** that stress scans, filters, joins, aggregations, sorting, and grouping. It is widely used to compare systems such as DataFusion, DuckDB, Spark, ClickHouse, and commercial analytical databases. ([TPC][1])

TPC-H offers:

* Standardized datasets
* Standardized SQL workloads
* Reproducible results
* Easy comparison with published research
* Representative OLAP operator mix

---

# Data Generator

The project will use

**tpchgen-rs**

Repository

<https://github.com/clflushopt/tpchgen-rs>

Advantages

* Native Rust implementation
* Direct Parquet generation
* Extremely fast generation
* Built by Apache DataFusion contributors
* Supports large scale factors efficiently ([DataFusion][2])

Example

```
SF=1   ≈ 1 GB TBL   ≈ 340 MB Parquet
SF=10  ≈ 10 GB TBL  ≈ 3.6 GB Parquet
```

---

# Representative Queries

Rather than immediately implementing all 22 TPC-H queries, the mentor suggested beginning with **five representative queries** identified in their research methodology. The goal is to cover the dominant operator patterns while minimizing implementation effort.

Although the exact five will come from the cited paper, they are intended to collectively exercise:

| Operator | Purpose |
| ---------------------- | ------------------------ |
| Scan | Sequential table access |
| Filter | Predicate evaluation |
| Projection | Column pruning |
| Aggregation / Group By | Analytical summarization |
| Join | Multi-table execution |
| Sort / Order By | Ordering and ranking |

These five representative queries act as a "smoke test" for the complete workload: if the cost model performs well on them, it is expected to generalize well to the broader benchmark. (The exact query IDs should be taken from the referenced paper rather than chosen arbitrarily.)

---

# Instrumentation Plan

Instead of

```
Query
↓
Runtime
```

collect

```
Read
Decode
Deserialize
Scan
Filter
Projection
Join
Aggregate
Sort
Write
Total
```

Each stage

gets

* start timestamp
* end timestamp

This allows regression to learn

individual operator costs.

---

# Regression Strategy

Mentor strongly advised

Start Simple.

Version 1

```
Runtime = Read × Processing × Write
```

Only

3 coefficients.

If prediction error remains high

then add

* Operator Type
* Compression
* Row Count
* Column Count
* Cardinality
* Join Count

Incrementally.

Goal

Smallest model

that explains variance.

---

# Scale Factor Strategy

TPC-H Scale Factors

| SF | Approx Dataset Size |
| --- | ------------------: |
| 1 | ~1 GB |
| 10 | ~10 GB |
| 100 | ~100 GB |

For current hardware

RAM

24 GB

Maximum recommended

≈24 GB

No swapping allowed.

Swap introduces

uncontrolled latency.

---

# Validation Strategy

The previous 704 synthetic experiments are **not discarded**. Instead, they become a baseline against which the new instrumentation-based measurements will be compared.

Validation workflow:

1. Run representative TPC-H queries.
2. Collect fine-grained operator timings.
3. Fit the new regression model.
4. Compare predictions against the original end-to-end model.
5. If both approaches converge on similar trends, confidence in the cost model increases substantially.

---

# Immediate Deliverables

### Dataset

* Generate TPC-H datasets with `tpchgen-rs`
* Scale factors 1–24
* Parquet format
* Snappy compression

### DataFusion

* Instrument internal execution
* Capture timestamps around read, decode, scan, filter, join, aggregate, sort, and write

### Benchmark

* Implement the five representative TPC-H queries from the referenced paper
* Execute in single-threaded mode
* Record median and P95 latency

### Modeling

* Build a three-coefficient regression model
* Add variables only if necessary
* Validate against the earlier end-to-end experiments

---

# Long-Term Research Roadmap

**Phase 1 (Current)**

* Synthetic datasets
* End-to-end measurements
* Initial regression

**Phase 2**

* TPC-H datasets
* Representative queries
* Fine-grained instrumentation
* Simple cost model

**Phase 3**

* Validate predictions
* Expand feature set if required
* Compare against DataFusion's existing heuristics

**Phase 4**

* Investigate row-group parallelism
* Multi-threaded execution
* Adaptive cost modeling
* Integration into the DataFusion optimizer

---

# Overall Outcome

The meeting confirmed that the project direction is sound, but the experimental methodology needs to become more rigorous. Rather than optimizing the current synthetic benchmark, the work will now align with standard database systems research by adopting **TPC-H**, using **tpchgen-rs** for dataset generation, instrumenting **DataFusion** to collect operator-level timings, and developing an interpretable regression-based cost model from those measurements. This transition moves the project from a proof of concept toward a publishable and reproducible systems research workflow.

[1]: https://www.tpc.org/tpch/ "TPC-H Homepage"
[2]: https://datafusion.apache.org/blog/2025/04/10/fastest-tpch-generator/ "tpchgen-rs World's fastest open source TPC-H data generator"
