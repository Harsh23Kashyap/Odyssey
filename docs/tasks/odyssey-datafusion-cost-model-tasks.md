# Odyssey DataFusion Cost Model Tasks

**Source:** `docs/source/meeting-notes/2026-06-12-odyssey-datafusion-transcript.md` and `docs/source/meeting-notes/2026-06-12-odyssey-datafusion-raw-transcript.md`  
**Goal:** Build a DataFusion-backed execution cost model that can plug into Odyssey's serverless planner.

## 1. Understand The Meeting Direction

- [x] Explain SQL as declarative: SQL states the result, not the execution order.
  - [x] Use the cars example: filter blue cars, then group by model.
  - [x] Explain why grouping before filtering can still be correct but slower.
  - [x] Explain that another valid operator order can be faster under different constraints.
- [x] Explain the planner, cost model, and execution engine split.
  - [x] Planner explores valid operator orders and system configurations.
  - [x] Cost model estimates time and money cost for each candidate plan.
  - [x] Execution engine runs the selected physical plan and does not choose correctness or optimality.
- [x] Explain Odyssey's contribution.
  - [x] Serverless query execution already existed before Odyssey.
  - [x] Odyssey changes planning and cost modelling for serverless workers.
  - [x] Odyssey searches for Pareto cost-latency plans rather than one fixed plan.

## 2. Understand The Worker Cost Model

- [x] Describe execution as a DAG of workers and data transfers.
  - [x] Nodes represent workers running operators.
  - [x] Edges represent data movement, often through S3.
  - [x] Repeated stages form a pipeline: fetch, process, write.
- [x] Use the per-worker timing model.
  - [x] `T0`: worker/Lambda spawn time.
  - [x] `T1`: fetch time for input bytes.
  - [x] `T2`: processing time for the operator.
  - [x] `T3`: write time for output bytes.
- [x] Separate what each term depends on.
  - [x] `T1` depends mostly on input size and storage bandwidth.
  - [x] `T2` depends on input size and operator type.
  - [x] `T3` depends mostly on output size and storage bandwidth.
  - [x] `T0` matters when scaling to many workers or Lambda invocations.
- [x] Keep the first model simple.
  - [x] Start with linear or piecewise-linear fits.
  - [x] Add complexity only if simple models fail.
  - [x] Compare predicted runtime against measured runtime.

## 3. Prepare The Local DataFusion Baseline

- [x] Keep the current Rust demo working.
  - [x] Run `python3.11 datafusion-demo/scripts/create_parquet.py`.
  - [x] Run `cargo check` in `datafusion-demo/`.
  - [x] Run `cargo run` in `datafusion-demo/`.
  - [x] Confirm output includes the explain plan and four employee rows.
- [x] Confirm the current DataFusion API usage.
  - [x] `register_parquet` points to `data/employees.parquet`.
  - [x] `df.clone().explain(false, false)?.collect().await?` runs before `df.collect()`.
  - [x] `print_batches` shows Arrow RecordBatch output.
- [x] Avoid unnecessary scope early.
  - [x] Do not start with Ballista planner internals.
  - [x] Do not start with AWS/S3.
  - [x] Do not try to support every SQL query immediately.

## 4. Learn DataFusion, Arrow, And Parquet Mechanics

- [x] Learn how DataFusion represents plans.
  - [x] Inspect `EXPLAIN` output for simple queries.
  - [x] Identify scan, filter, projection, aggregate, join, sort, and repartition operators.
  - [x] Map DataFusion operator names to generic database operator names.
- [x] Learn Parquet read phases.
  - [x] Footer read.
  - [x] Row group metadata inspection.
  - [x] Column chunk selection.
  - [x] Decompression.
  - [x] Decode into Arrow arrays.
- [x] Learn Arrow execution basics.
  - [x] RecordBatch structure.
  - [x] Column arrays.
  - [x] Vectorized operator processing.
  - [x] Difference between Parquet storage and Arrow memory format.

## 5. Generate Benchmark Datasets

- [x] Create a dataset manifest.
  - [x] Add 50+ combinations in `datafusion-demo/benchmarks/datasets_manifest.yaml`.
  - [x] Cover scan, projection, filter, group by, join, sort, partition, mixed, and schema stress targets.
  - [x] Include smoke, small, medium, large, and stress presets.
- [x] Add a data generator.
  - [x] Implement `datafusion-demo/scripts/generate_benchmark_data.py`.
  - [x] Write generated files under `datafusion-demo/data/generated/`.
  - [x] Write run metadata to `metadata.jsonl`.
  - [x] Enforce `--max-bytes` budget guards.
  - [x] Support `--preset`, `--only`, `--dry-run`, and `--overwrite`.
- [ ] Choose initial file format.
  - [x] Start with Parquet if easiest because Odyssey already uses Parquet.
  - [ ] Add Arrow IPC later if useful.
- [ ] Create datasets at increasing sizes.
  - [x] Tiny smoke-test dataset.
  - [x] Small dataset that runs quickly.
  - [x] Medium dataset that makes timing differences visible.
  - [ ] Larger dataset once the harness is stable.
- [x] Control dataset shape.
  - [x] Numeric columns for filters and aggregations.
  - [x] Categorical columns for group by.
  - [x] Join keys for join experiments.
  - [x] Sort keys for sort experiments.
- [x] Record dataset metadata.
  - [x] Row count.
  - [x] Column count.
  - [x] File size.
  - [x] Compression codec.
  - [x] Row group size if configurable.
- [x] Useful commands:
  - [x] Smoke data: `python3.11 datafusion-demo/scripts/generate_benchmark_data.py --preset smoke --max-bytes 10GB`
  - [x] Preview small set: `python3.11 datafusion-demo/scripts/generate_benchmark_data.py --preset all-small --dry-run`
  - [x] Generate one dataset: `python3.11 datafusion-demo/scripts/generate_benchmark_data.py --only medium_filter_mixed_100k --max-bytes 10GB`

## 6. Build The Operator Benchmark Harness

- [x] Define a repeatable command for each benchmark.
  - [x] Input dataset path.
  - [x] Query/operator name.
  - [x] Iteration count.
  - [x] Output result path.
- [x] Start with first operators.
  - [x] Table scan.
  - [x] Filter.
  - [x] Group by.
- [ ] Extend after baseline works.
  - [x] Join.
  - [x] Sort.
  - [ ] Partition/repartition.
  - [x] Projection-only query.
- [x] Reduce measurement noise.
  - [x] Run warm-up iterations.
  - [x] Run multiple measured iterations.
  - [x] Report median and variance.
  - [ ] Keep machine load stable during runs.

## 7. Capture Timing And Result Data

- [x] Define a results schema.
  - [x] Timestamp.
  - [x] Git commit or code version.
  - [x] DataFusion version.
  - [x] Dataset name.
  - [x] File format.
  - [x] Storage backend: local disk, MinIO, or S3.
  - [x] Row count.
  - [x] Input bytes.
  - [x] Output bytes if available.
  - [x] Operator/query name.
  - [x] Core/thread configuration.
  - [x] Runtime milliseconds.
  - [x] Warm-up count.
  - [x] Iteration count.
- [x] Store results in a machine-readable format.
  - [x] CSV for quick plotting.
  - [x] JSON if nested metadata is needed.
- [x] Preserve explain plans.
  - [x] Save `EXPLAIN` output per query.
  - [x] Link each benchmark row to the plan used.

## 8. Separate Cost Components Where Possible

- [x] First measure total query runtime.
- [ ] Then investigate finer timing.
  - [ ] Parquet decompression time.
  - [ ] Parquet-to-Arrow decode time.
  - [ ] Operator processing time.
  - [ ] Output write time.
- [ ] Check whether DataFusion exposes existing metrics.
  - [ ] Look for execution metrics in explain/analyze output.
  - [ ] Check whether `EXPLAIN ANALYZE` exposes operator timings.
  - [ ] Only instrument DataFusion source if built-in metrics are insufficient.

## 9. Fit The First Cost Model

- [ ] Build per-operator curves.
  - [ ] Runtime vs input bytes.
  - [ ] Runtime vs row count.
  - [ ] Runtime vs output bytes where relevant.
- [ ] Fit simple formulas.
  - [ ] `T1 = input_bytes / read_bandwidth`.
  - [ ] `T2_filter = a * rows + b`.
  - [ ] `T2_group_by = a * rows + b * groups + c`.
  - [ ] `T3 = output_bytes / write_bandwidth`.
- [ ] Validate the model.
  - [ ] Hold out some dataset sizes.
  - [ ] Predict runtime before running.
  - [ ] Compare predicted vs actual.
  - [ ] Record error percentage.
- [ ] Decide if the simple model is good enough.
  - [ ] If errors are acceptable, keep it simple.
  - [ ] If not, add variables one at a time.

## 10. Vary Core Count After One-Core Model Works

- [ ] Run the same benchmarks under fixed core/thread settings.
  - [ ] One core.
  - [ ] Two cores.
  - [ ] Four cores if available.
- [ ] Measure scaling.
  - [ ] Check whether doubling cores roughly halves processing time.
  - [ ] Identify operators that do not scale linearly.
  - [ ] Track overheads introduced by parallelism.
- [ ] Update model parameters.
  - [ ] Add core count as a variable for `T2`.
  - [ ] Keep fetch/write terms separate from CPU-bound terms.

## 11. Map TPC-H Queries To Operators

- [ ] Identify the TPC-H queries used in the Odyssey paper.
- [ ] Start with simpler queries first.
- [ ] Use a query-plan visualizer or DataFusion explain output.
  - [ ] Table scan.
  - [ ] Filter.
  - [ ] Join.
  - [ ] Group by.
  - [ ] Sort.
  - [ ] Partition/repartition.
- [ ] Create a query-to-operator matrix.
  - [ ] Query name.
  - [ ] Operators present.
  - [ ] Estimated complexity.
  - [ ] Whether the local benchmark already covers those operators.

## 12. Add Local MinIO Object-Store Experiments

- [ ] Run MinIO locally before using AWS S3.
  - [ ] Start a local MinIO server with a dedicated benchmark bucket.
  - [ ] Upload generated Parquet benchmark datasets to MinIO.
  - [ ] Keep the same dataset names and metadata used for local-disk benchmarks.
- [ ] Measure S3-like local object-store costs.
  - [ ] Fetch bandwidth from MinIO.
  - [ ] Write bandwidth to MinIO.
  - [ ] Effect of object size.
  - [ ] Effect of request concurrency.
  - [ ] Difference between local disk read time and MinIO object fetch time.
- [ ] Run the same operator benchmarks with MinIO-backed input.
  - [ ] Table scan.
  - [ ] Filter.
  - [ ] Group by.
  - [ ] Join if the baseline harness already supports it.
- [ ] Record MinIO results separately.
  - [ ] Mark `storage_backend = minio` in the result schema.
  - [ ] Save MinIO endpoint, bucket, object path, and client settings.
  - [ ] Compare local disk vs MinIO timings before moving to real S3.
- [ ] Use MinIO results to refine the model.
  - [ ] Estimate local object-store `T1` fetch time.
  - [ ] Estimate local object-store `T3` write time.
  - [ ] Keep `T2` processing separate from object-store transfer time.

## 13. Add AWS/Lambda Experiments Later

- [x] Run local experiments first.
- [ ] Run MinIO object-store experiments before real S3.
- [ ] Move to Lambda only after local processing model is stable.
- [ ] For Lambda experiments, measure:
  - [ ] `T0` spawn/cold-start time.
  - [ ] Runtime at fixed memory sizes.
  - [ ] Core count implied by memory size.
  - [ ] DataFusion binary/package startup overhead.
- [ ] For S3 experiments, measure:
  - [ ] Fetch bandwidth.
  - [ ] Write bandwidth.
  - [ ] Effect of object size.
  - [ ] Effect of request concurrency.
- [ ] Compare MinIO and S3 measurements.
  - [ ] Identify which overheads are local-object-store only.
  - [ ] Identify which overheads carry over to real S3.
- [ ] Stop if AWS costs exceed free tier; ask for lab account access.

## 14. Produce Deliverables

- [x] Short documentation page explaining what was measured.
- [x] Benchmark result CSV/JSON files.
- [x] Initial all-small local disk plots and summary artifacts.
- [x] Selected-medium and full-medium local disk plots and summary artifacts.
- [x] Full-large local disk plots and granular summary artifacts.
- [x] Final combined local benchmark report and filterable dashboard.
- [x] Final shareable HTML benchmark dashboard with supplemental aggregate, union, left-join, and focused 10M measurements.
- [ ] Plots for each operator.
  - [x] Runtime vs data size.
  - [ ] Runtime vs core count.
  - [ ] Predicted vs actual runtime.
- [ ] Draft cost-model constants.
- [x] One-page summary for the next meeting.
  - [x] What worked.
  - [x] What did not work.
  - [ ] Current model error.
  - [x] Next experiment.

## 15. Open Questions To Resolve

- [ ] Should the first benchmark use Parquet only, Arrow only, or both?
- [ ] Which exact TPC-H queries from the paper should be modelled first?
- [ ] What error threshold is acceptable for the first cost model?
- [ ] Should the harness be written in Rust, Python driving Rust binaries, or both?
- [ ] Does DataFusion expose enough operator metrics without source instrumentation?
- [ ] What format should Odyssey consume for calibrated model constants: YAML, JSON, or code?
- [ ] Should MinIO use Docker Compose, a local binary, or a scripted one-command setup?