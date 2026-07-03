# Odyssey DataFusion Meeting Transcript

**Date:** 2026-06-12  
**Source:** `ODYSSEY.m4a` plus user-corrected transcript  
**Status:** Cleaned working transcript, edited for clarity rather than verbatim quotation

## Summary

The meeting clarified the next research direction: keep Odyssey's serverless planner idea, but replace the custom execution engine with Apache DataFusion where possible. DataFusion should be treated as a fast local execution engine: it can execute scans, filters, joins, group by, sorts, and other operators over Arrow/Parquet data, but it does not decide Odyssey's serverless plan by itself.

The next task is to benchmark DataFusion as an execution engine and build a simple cost model for it. Start locally with one worker/core, vary operator type and data size, and measure how runtime scales. Later, vary cores and possibly run on AWS Lambda. The output should be charts and constants that can plug into the existing Odyssey planner/cost-model structure.

## Corrected Transcript Notes

### 1. SQL Describes What, Not How

The example query is over a table of cars. A user might ask for blue cars grouped by model type, such as sedan or hatchback. Logically, the query has two operations:

1. Filter rows to keep only blue cars.
2. Group the remaining rows by model type.

The operations can sometimes be reordered and still return a correct result. For example, grouping first and filtering later may still work, but it can be much slower because the engine groups many rows that could have been discarded early. SQL is declarative: it states the desired result, not the execution order.

This is the planner's job. The planner takes the SQL query, decomposes it into operators such as filter, group by, join, scan, partition, and sort, then chooses an operator ordering that is correct and optimized for the target goal: lower latency, lower monetary cost, less memory, or another system constraint.

### 2. Planner, Cost Model, and Execution Engine

The query-processing pipeline has three main pieces:

1. **Planner:** explores valid operator orders and system configurations.
2. **Cost model:** estimates the time and money cost of executing a candidate plan on a given system.
3. **Execution engine:** blindly follows the chosen physical plan and produces the result.

The execution engine does not decide correctness or optimization. It only receives a detailed plan describing how to execute the query.

In Odyssey, the paper's key contribution is not merely using serverless workers. Prior work already explored serverless execution engines. Odyssey asks: if the execution engine is made of serverless workers, how must the planner and cost model change to produce good plans automatically?

### 3. Worker-Level Cost Model

The meeting introduced a simple mental model for cost estimation. Treat a query execution pipeline as a directed acyclic graph. Each node is a worker doing one operation, and edges are data transfers between workers through S3.

For one worker, split time into:

- **T0: spawn time:** time to start the worker, especially relevant when scaling to many Lambdas.
- **T1: fetch time:** time to read input data, usually from S3 or local storage.
- **T2: process time:** time to run an operator such as filter, group by, join, or partition.
- **T3: write time:** time to write output data back to S3 or local storage.

T1 and T3 mostly depend on data size and storage bandwidth. T2 depends on both data size and operator type. There are only a handful of core operators, so the benchmarking problem is manageable: measure a small set of operator/data-size combinations, then fit simple formulas.

The goal is to predict runtime before execution. If actual runtime is close to the model's prediction, the model is good enough for the planner to compare plans.

## DataFusion Replacement Logic

Odyssey's original system has a custom planner, custom cost model, and custom execution engine. That gave full control, but it limits usability because a small research execution engine cannot support all SQL queries like a production engine.

The proposed replacement is:

- Keep Odyssey's planner algorithm.
- Keep the cost-model structure, but recalibrate it for DataFusion.
- Replace the custom execution engine with DataFusion as the execution backend.
- Add or reuse an orchestrator that tells DataFusion what operator/plan fragment to run.

DataFusion is the "fast horse": it can execute efficiently once told what to do. It should not be treated as the Odyssey planner. Ballista exists as a distributed system around DataFusion, but it is a large planner and should not be the starting point.

## Initial Benchmarking Plan

Start with local experiments. AWS/S3 can come later because S3 mostly changes fetch/write time; local experiments are enough to model decompression and processing first.

### Variables

- Data size: start small and scale upward.
- Operator type: scan, filter, group by, join, partition, sort.
- Core count: start with one core, then vary cores after the one-core model works.
- File format: Parquet is acceptable; Arrow is also useful because more query engines are adopting Arrow.

### First Experiments

1. Generate local Parquet or Arrow files of increasing size.
2. Run simple DataFusion queries:
   - table scan
   - filter
   - group by
   - join
   - sort
3. Record total runtime.
4. If possible, instrument DataFusion to separate:
   - Parquet decompression time
   - Arrow decode time
   - operator processing time
5. Plot data size vs runtime per operator.
6. Fit the simplest model first, likely linear or piecewise linear.

### Query Sources

Use TPC-H as the benchmark family because Odyssey uses it in the paper. Start with simple TPC-H queries from the paper, inspect their query plans, and identify the operators that need modelling. A query-plan visualizer such as HyperDB can help decompose SQL into table scan, filter, join, group by, and sort operators.

## Practical Next Steps

1. Keep the current local DataFusion demo working.
2. Add a benchmark harness that can generate datasets at multiple sizes.
3. Add DataFusion queries for the first operator set: scan, filter, group by.
4. Capture timing results in CSV or JSON.
5. Produce charts for runtime vs data size.
6. Extend to joins and sorts.
7. Only after local modelling works, test Lambda/AWS behaviour.

## Task Extraction

The task list in `docs/tasks/odyssey-datafusion-cost-model-tasks.md` is derived from two sources: the reader-generated raw transcript and the user-corrected transcript. The raw transcript preserves timestamps and the full audio-derived wording; this cleaned note normalizes the technical intent.

The final work breaks into four tracks:

- **Understand the system model:** explain SQL as declarative, separate planner/cost model/execution engine, and describe why Odyssey changes the planner and cost model for serverless workers.
- **Prepare DataFusion as the execution backend:** keep the current Rust demo running, learn how DataFusion exposes plans, and avoid starting with Ballista planner internals.
- **Measure operator costs:** benchmark scan, filter, group by, join, partition, and sort across data sizes, first locally with fixed core count.
- **Build a usable cost model:** fit simple formulas for T1 fetch, T2 operator processing, T3 write, then add T0 spawn and AWS/Lambda behaviour after the local model is stable.

## What To Avoid Initially

- Do not start by reading Ballista planner internals.
- Do not start with complex machine-learning cost models.
- Do not optimize for every SQL query at once.
- Do not begin with AWS/S3 unless local measurements are already clear.

The recommended path is simple first: one worker, fixed cores, local data, few operators, clear graphs.
