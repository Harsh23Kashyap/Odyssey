# PLAN 4.1–4.6 finite measurement capability matrix V2

Read-only source/document audit, 2026-11-01. No SDK, validator, campaign lock, source/gate change, trace-body download, Docker/QEMU or protected data access. This is capability documentation, not full-capture admission. Paths below are relative to capture-v10 unless the approved PLAN is named explicitly.

## Existing matrices and evidence first

The existing semantic contract is config/measurement-contract.json. Its 39-row companion config/worker-measurement-catalog.json is a generated source inventory, NOT the total event/hook inventory: many vendor labels below are outside those 39 rows. Both explicitly preserve source-inventory-versus-runtime-qualification distinctions. Existing scenario matrix: evidence/validation/scenario-runs/81c3a8dd4f8644c48c9687757c56be50/scenario-evidence.json. Existing source/evidence audits: fullscope-measurement-contract-audit-v1/AUDIT.md and predicate-preparation-existing-evidence-audit-v1/AUDIT.md under qualification.

Classification: **DIRECT** means an actual boundary/event/counter exists in source, not that every real run exercised it. **INCLUSIVE/MERGED** means the requested work shares a measured enclosing boundary, not a separable duration. **native-only** means original engine metric values are retained without a new granular boundary. **NOT_INSTRUMENTED** means no separate boundary for the named narrow step was found in the concrete inspected path. **NOT_APPLICABLE** requires the actual selected plan/config/path to omit the work. No entry is declared UNSUPPORTED merely because it lacks a hook: adding safe instrumentation and actually qualifying it are different questions.

Evidence classes stay separate: S=source hook and semantics; L=existing genuine local fixture/scenario receipt; A=saved AWS readiness/capture artifact. This audit reads source and small existing matrix/audit documents; it does not independently rederive every L/A artifact or issue current admission. A generic native metric or parent duration cannot certify a missing fine boundary.

## 4.1 Controller/application/protocol

| Requested work | Existing implementation and classification | Evidence and exact limit |
|---|---|---|
| Config/request construction/serialization/durable dispatch | python/controller.py execute_attempt transaction, python/operations.py ControllerTimings; DIRECT controller spans/append-before-send accounting | S; controller monotonic clock stays separate from worker/AWS. Not per-byte network measurement. |
| Invocation/reconciliation | controller SDK call/response, artifact identity/fullGET/platform joins/pending-resolution paths; DIRECT outer/operation measures | S and actual per-attempt receipts; SDK retries/credentials can fail before send. No generic invocation wall attributed to Lambda execution. |
| Handler parse/setup/runtime/registration | src/bin/bootstrap.rs typed request deserialize at548+, setup/storage/cleanup stage stopwatches; src/lib.rs prepare at840+, per-table registration via traced at851 | DIRECT broad stops; runtime transport JSON parse is outside typed-request boundary (explicit bootstrap request timing semantics). Environment identification, stale inspection and config subcalls can be INCLUSIVE in setup. |
| SQL/analysis/logical/physical optimization | lib.rs868/871 planning.sql_to_logical/logical_to_physical; session_state.rs366 planning.sql_parse; optimizer analyzer/mod.rs152–156 and optimizer.rs338–374 rule before/after names, rule index/pass, plan hashes; physical_planner.rs2067–2084 physical rules | DIRECT named rules and inclusive planning parents, S. Rule errors/abort do not imply an after hash exists; do not alter rule order to force a pair. |
| Features/plan serialization/canonical hashing | lib.rs226 canonical_physical_plan and871–920 prepared snapshots | DIRECT retained values and inclusive preparation, S. Not every schema/expression formatting allocation has a separate fine timer. |
| Prediction | precollection snapshot lib.rs920 prediction=null, prediction_status=CAPTURE_ONLY | NOT_APPLICABLE for this actual capture-only worker mode. Offline schema4 inference/explanation is a different phase; do not fabricate per-invocation prediction times. |
| Execution/results | lib.rs933+ register_plan/execute; result.materialize963, native metrics snapshot547+, bootstrap observation/result stages | DIRECT outer work plus MERGED kernel internals. Execution is one prepared physical plan, not a sum of all overlapping polls. |
| Evidence/cleanup | bootstrap serialization/persistence838, post-execution disjoint outer stage construction850–1000 and cleanup908; separate collector/export path | DIRECT outer stages, S/A per actual qualified attempt. Trace exporting is not recursively traced as workload S3; final observer/runtime response lies outside application wall as catalog states. |

## 4.2 S3 object, attempt, body and destination

| Requested work | Actual boundary/callsite | Classification and limit |
|---|---|---|
| Object identity/returned checksum metadata | src/s3.rs547 expected identity; input_response_metadata550+; safe_request_metadata; per-attempt response metadata338+ | DIRECT records: bucket/key/expected size/SHA/version, returned ETag/checksum/version/status/request IDs when returned. Absent metadata stays absent, not invented verified version. |
| Task and semaphore queue | taskctx/ctx.instrument("s3.object") and tasks.spawn544; wait Instant/acquire and s3.semaphore.acquired546, queue_wait_ns547 | DIRECT construction/pre-spawn Begin landmark, acquire event and wait duration. TraceContext::instrument2798 synchronously emits Begin before tasks.spawn545 when enabled. Wait starts inside async body on first poll. Construction-to-acquire is INCLUSIVE scheduling/setup/wait; independent allocation begin/end, spawn CPU and explicit enqueue event pairs remain NOT_INSTRUMENTED. This is not a first-poll-only lifecycle start. |
| Logical request/observable attempts | request.send headers_ns549; AttemptTrace read_before_attempt257 and read_after_attempt326 | DIRECT logical wall/attempt events. Header-return does not mean body drained. Inter-attempt elapsed is derivable from event timestamps but INCLUSIVE/MERGED scheduling, not pure backoff. |
| Signing/transmission/headers | before_signing268, after_signing279, transmit301, headers311, sanitized signed request metadata283–290 | DIRECT public SDK hook timestamps. Bracketed signing is elapsed phase, not isolated cryptographic CPU. DNS/connect/TLS/socket/remote-server decomposition is NOT_INSTRUMENTED separately here; do not label transmit→headers pure wire time or claim source cannot ever expose it. |
| Body-read calls/bytes/first-last read | copy_input_body393+ timed each read; s3.body.read412/416/429, including zero/EOF and error; successful-prefix bytes/chunks462 | DIRECT call durations and event offsets; first/last positive reads can be derived with file/task identity. Failed-call unreported partial bytes are null (failure.partial_byte_semantics378); successful prefix remains exact. |
| File creation/write/flush/close | local_create_ns/create result553–555; s3.local.write464/467; local_flush_ns482–486; drop(file)/s3.local.close557 | DIRECT create/write/flush; close is an event after drop, not a separately awaited close duration/error result. Async destructor-close internals are NOT_INSTRUMENTED separately; do not assert close syscall timing. |
| Read-versus-write failures | input_io_failure phase/duration/oserror378 plus read and write branches | DIRECT classification and prefix counters. Exact bytes within failed read/write_all are API-unreported, not zero. |
| Per-file verification | src/input_verification.rs catalog metadata/size/open/read/hash/finalize/compare/failure fields | DIRECT read intervals versus hash-update work (S). Error path availability remains explicit. |
| Makespan/concurrency/required-completed-failed totals | s3.rs575 record union with makespan_ns, configured2/max observed, success and transferred bytes | DIRECT counters/outer wall; failed unreported bytes are not silently completed totals. |
| Workload output | output.source.sha256843, put875, HEAD reconciliation909, fullGET953, verify.body.read976+, sha256.update1011, complete1041 | DIRECT output SDK/verification hooks and attempts; PUT is SDK/body transport inclusive, not a separate per-chunk socket write trace. Collector traffic intentionally outside workload hooks578/823. |

Source tests at s3.rs1176–1515 cover synthetic HTTP checksum/retry/output behavior (including2PUTattempts and1verificationGET). They are local fixtures; this audit did not execute them or convert them to AWS evidence.

## 4.3 Parquet

| Requested work | Actual hook path | Classification/evidence |
|---|---|---|
| Range fetch/returned body | datasource-parquet reader.rs109–147 requested ranges + async read contexts; async_reader.mod.rs996 parquet.column_ranges.fetch | DIRECT requested ranges and outer fetch; individual native I/O internals remain inclusive. |
| Metadata/pruning | row_group_filter.rs75/91 range,116/138 statistics,221 Bloom decisions; opener312 schema map and399 selected row groups; serialized_reader724/755 page header parse | DIRECT hooks/counters; Bloom/page-index applicability is data/config dependent, not zero by assumption. Full footer-field substep separation needs the exact metadata hook dictionary; no new absence claim made from catalog39. |
| Predicate preparation | parquet async_reader/mod.rs593 row_group.read_setup;633 predicate index;643 predicate.fetch;656 predicate.decode_evaluate **before** projection fetch699 | DIRECT phase-specific predicate preparation parent plus MERGED decode/evaluate. Existing L: pushdown-enabled plain/Snappy fixture asserts predicate fetch/evaluate/decode_evaluate and value/level/batch boundaries; nine-file/source receipt join documented in predicate-preparation-existing-evidence-audit-v1. This hook is NOT missing. Ordinary Worker does not explicitly set pushdown true; AWS applicability requires actual config/plan/default evidence. |
| Codec/page/level/value | serialized_reader402–403 codec.bytes/decompress,596 column codec/type,608 codec.create,724/755 header parsing; column/reader direct repetition/definition/value decode/skip, dictionary install449–450 | DIRECT source calls, S/L. Codec absent for UNCOMPRESSED is NOT_APPLICABLE only with actual codec/input identity. Codec child totals overlap decoding parents. |
| Arrow/null/batch/schema | array_reader null/boolean/cached/struct consume_batch; batch.decode_to_arrow and ordinal; opener312 map_schema/418 map_batch | DIRECT type-specific consume/conversion and inclusive batch; null suboperations can remain MERGED within array construction. Generic Arrow whole-heap allocation is not per-array ownership evidence. |
| Stop/limit/dynamic pruning | async_reader635/667/689/691 stop counters; opener485 dynamic pruning | DIRECT reached-branch indicators. No event may mean path not reached or incomplete trace; qualification must distinguish them. |

## 4.4 Every operator/partition and internals

All following names are real installed vendor-source strings, not inferred from SQL or catalog row counts. Prefix P = vendor/datafusion-physical-plan-50.3.0/src/.

| Family / promised substeps | Actual labels and callsites | Capability / narrow unresolved point |
|---|---|---|
| Every node, stream, partition, polls/output/drop | P/granular_instrumentation.rs62–87 execute wrapper, operator.poll, stream_poll_identity and stream_drop; plan registration via lib.rs943 | DIRECT IDs/poll outcomes/first-last batches/drop. Native metrics retained for every reported name; optimized-away node is NOT_APPLICABLE only after examining actual plan. |
| Scan | Parquet paths above, generic node/stream wrappers | DIRECT nested reader/pruning/decode/map/fetch boundaries; not an independent scan label for each library instruction. |
| Filter | P/filter.rs644–692 filter.input_rows_columns, predicate.evaluate, predicate.into_array, project_input, selection_and_output, output_rows_columns | DIRECT evaluate/array/row counters; selection construction **MERGED** with output filter_record_batch at650/662. No separate selection-vs-output duration promised by current hook. |
| Projection | P/projection.rs433–441 expression/index, expression.evaluate, expression.into_array, output_batch, output_rows_columns | DIRECT expression evaluation/array/output construction; casts/arithmetic **MERGED** inside expr.evaluate, not individually timed expression kernels. |
| Join build | P/joins/utils.rs1676–1686 build.hash_and_insert, evaluate_keys, hash_keys, table_insert, rows_keys; hash_join/exec.rs1255 collect_and_construct,1321 concat,1193 dynamic_filter.bounds | DIRECT build key/hash/insertion/concat/bounds plus inclusive collection. Reservations observed by memory.pool callbacks (src/memory.rs232–250), not arbitrary allocator CPU. |
| Join probe/filter/matched-unmatched output | stream.rs274–279 lookup/hash_table_lookup/match counts,409 evaluate_keys,417 hash_keys,442 process_batch,584 unmatched_build; joins/utils.rs874 filter.evaluate,946 output.materialize,1054 indices.align,1715 equality_and_filter_indices | DIRECT fine steps; match enumeration/equality/filter-index construction are **MERGED** where one helper performs them. Lookup parent and child overlap. |
| Grouped aggregate | P/aggregates/row_hash.rs826–1003 group_batch, group_expressions, argument_expressions, filter_expressions, group.intern, accumulator.update/merge, emit, spill_decision, spill;1172+ second expression path | DIRECT fine grouping/arguments/filter/intern/update/merge/emission/decision. Allocator internals remain inclusive; pool reservation callbacks are distinct from physical heap bytes. |
| Scalar aggregate | P/aggregates/no_grouping.rs89 create_accumulators,141 finalize,203 batch,219 accumulator,223 filter,230 evaluate_arguments,240 update,242 merge,246 state bytes | DIRECT steps; no grouped lookup exists in no-group case (NOT_APPLICABLE to that path). |
| Sort / key work | P/sorts/sort.rs319 insert_batch,348 finish_and_merge,405 spill_append,446 spill_finish,533 sort_and_spill,662 in_memory,870 sort.batch | DIRECT outer kernel/append/finalization. **MERGED** sort.batch870 contains evaluate_to_sort_column, lexsort_to_indices, take_arrays and shrink/output construction; ordinary full-sort key/compare/materialize timings not separately exposed. |
| Top-K | P/topk/mod.rs228–318 insert/evaluate_keys/dynamic_filter/row_key_encoding/heap_selection/compact/early_completion/update_filter;591 emit/610 heap_output | DIRECT detailed Top-K path; do not call it missing by looking only in sorts/sort.rs. Actual Top-K node/path required for applicability. |
| Merge passes/fan-in/output | P/sorts/multi_level_merge.rs186 pass_runs/188 prepare_pass; sorts/merge.rs161 fan_in_batch_size,198 input_poll/index,218 select_and_emit_poll,302 materialize_output | DIRECT pass/fan-in/poll/materialization; selection+emit poll is MERGED. Streaming/partial variants without these labels retain generic poll/native metrics; don't transfer all merge-helper labels to every variant. |
| Repartition | P/repartition/mod.rs345 evaluate_keys,353 hash_keys,354 route_indices,382 output_materialize/383 destination_rows,974 input_task,983 input.next,995 batch/996 source_destination,1003 channel.send,1117/1185 receive_poll | DIRECT source/destination/routing/channel boundaries. Send elapsed includes backpressure; separate scheduler/queue-component split remains MERGED, not isolated CPU. |
| Coalesce / limit | P/coalesce/mod.rs118 buffer_batch,119 input_rows_bytes,176 buffered_batches,177 concatenate,178 outputrows; limit.rs429 slice_output,430 input_rows_remaining,434/444 stop.fetch_reached | DIRECT buffer/concat/slice/stop. Generic coalesce-partition polling does not produce a new exclusive upstream compute duration. |
| Spill | P/spill/mod.rs57 read,65 write,71 write_all,75 flush,132 open_read,140/189 ipc.read_and_decode,338 create,355 identity,358 writer_schema,371 ipc.encode_write,385 finish; spill_manager.rs82 allocate/99 encode_write_finish/156 stream_write/184 reader_setup | DIRECT file I/O and setup; IPC encoding/write and read/decode **MERGED** at declared helper boundaries. DIRECT per-temp-file unlink exists through the actually called patched tempfile helper: TempPath Drop402/close161 → granular_remove_file1128 → tempfile.file.unlink around fs::remove_file, with file ID and unlink_errno on error. The disk-manager wrapper owns NamedTempFile. This is a synchronous unlink-call interval, not a file-descriptor-close or total destruction duration; see dependency followup below. |
| Reservation/failure | src/memory.rs84 before reservation size;232 grow/238 shrink/244 try_grow with result; metadata explicitly says logical reservations/concurrent scope | DIRECT logical pool callbacks, not every Arrow/SDK/general allocator allocation. Native gauges/peaks remain native-only and scope-specific. |

## 4.5–4.6 metadata, resources and platform

lib.rs547 preserves native_name/name/variant/unit/value/native_value/display/availability for unknown future native metrics. A zero count can be measured; an unset elapsed metric must not be forced to measured0. Native ElapsedCompute is overlapping elapsed work, not CPU. lib.rs579–580 archives schema/properties/partition count, estimates with status-bearing debug representation, node/parent IDs and metrics; lib.rs920 retains SQL/input identity, canonical physical plan/hash, logical plan and structured nodes. Source snapshots alone do not prove every requested Parquet metadata/statistic field is populated for every input type; availability and scenario/input-shape checks must remain field-specific.

src/resources.rs and resources/ supply actual process CPU/RSS/thread/FD/storage/cgroup sampling and checkpoints; source/measurement contracts retain target100ms and actual ticks/errors/misses/overhead. src/application_timing.rs keeps disjoint outer wall stages and direct finalization suffix; synchronous thread CPU spans require same-thread completion. Logical reservation/worker telemetry heap cumulative process peaks are NOT isolated query memory peaks. python/platform_logs.py joins raw Telemetry/CloudWatch identities and actual status/runtimeDone/platform evidence separately; a saved readiness REPORT is not a fresh block-wide platform certificate.

L evidence: the existing scenario matrix and source-bound actual verify-local receipt c35b1af9… (SUCCEEDED/VERIFIED_LOCAL_ONLY), including explicit predicate fixture assertions. A evidence: readiness-duckdb-reference-crosscheck-v1/summary.json describes40 accepted saved readiness cells and20 saved DuckDB references; current calibration outcome flags and retained native metric artifacts are real per-attempt evidence. Neither proves every conditional spill/Top-K/pruning/error hook ran in the current AWS plan. No large trace index/body or remote data was reread by this audit; exact A coverage remains a separate receipt join.

## Actionable differences before full capture

1. **Already implemented, do not reinstrument on a catalog-count guess:** fine join/aggregate/repartition/Top-K/merge/spill labels, public S3 attempt/signing/body/write hooks, and the special Parquet predicate-preparation path.
2. **Document actual merged capability instead of pretending exclusive substeps:** filter selection/output, projection casts/arithmetic, ordinary full-sort keys/lexsort/materialization, join equality/filter-index work, merge select/emit, spill IPC encode/write and read/decode. PLAN permits inclusive parents when unsafe to split, but each narrower promise must be explicitly marked MERGED; the generic availability enum alone is insufficient documentation.
3. **Concrete narrow event limits:** task construction already has a pre-spawn Begin landmark and acquire wait is direct; separate allocation/spawn CPU/enqueue pairs, awaited close duration/error and opaque transport-component decomposition are not established by the inspected worker S3 hooks. No claim that implementation is impossible. Decide whether existing observable-hook scope satisfies the approved promise; do not call these measured because a parent exists.
4. **Coverage evidence gap, not necessarily missing code:** retain a finite per-label/conditional-path validation join for source/L/A, especially spill, Top-K, page/Bloom pruning and failure/cancellation. Source names and a union of unrelated boundary dictionaries do not prove every occurrence. Reuse genuine existing scenario/receipt outputs first; no new build/run is requested by this audit.
5. **Admission remains separate:** actual current native correctness/trace integrity/resource contract/platform, overhead/fault qualification, original input identities and all ordinary gates remain required. Nothing here changes source, allowances, behavior or selection.

## Current pin comparison: concrete documentation gap

Observed 2026-11-01T07:34:57.625464+00:00. Five of six generated catalog source identities differ from current source bytes; only application_timing matches. Thus the catalog is a historical declared semantic inventory, not a freshly validated current-source pin set. This audit does not establish whether differences are behavior changes or later source-only refactoring; do not infer runtime hook absence or invalidate package equivalence from SHA difference alone. Before final acceptance, join the catalog to retained original source objects and current source compatibility evidence, or separately regenerate/review the inventory through the normal source process. No config was changed and no admission was issued.

| Catalog source | Declared SHA-256 | Current SHA-256 | Match |
|---|---|---|---|
| `src/application_timing.rs` | `18061437f8ff3354409cb5d4d107cfc9d7c77d3289f3e85520f8b58b2711457a` | `18061437f8ff3354409cb5d4d107cfc9d7c77d3289f3e85520f8b58b2711457a` | True |
| `src/input_verification.rs` | `10987af54e5c8afea5d2d06335a7ec2c7975a3124b61672e7bdfa4f0de1e3a52` | `b57dea925c487393faa5c4abe433ac1e3cd5199a3d644e384c6abc078171befd` | False |
| `src/s3.rs` | `b147e4705e54c0a5aeb66a2cb190300dc276512021045cb051b7bb41b1e2c516` | `7ad91a2a4b1429eb78a3ffd3a851e650b04878b9c35ac0c0a76c5e64f9b47154` | False |
| `src/bin/bootstrap.rs` | `00a7e3152332505e9aae3ad5380d0b3ba8ad752a6fd42af691618e3fa650b0af` | `78f4af29911236d913a5f6875f9fa390385fa5527c60484c004179c02a7f4c39` | False |
| `src/lib.rs` | `5bcc244f568cb9fa5db1da0cc3160fa66d32de9dd67fc19fe359437af31a4a9a` | `0b6a67198c81e58f0422f5647f4ce1734fbbfbe8fa0368c1dfbce7eec0489050` | False |
| `src/auxiliary.rs` | `ec39ed019b389de905711f5ce18c569db11e3e5c3076289ec9559b16fe7c7a32` | `2da76dffbfb35071a1c021b937421d5576140a95d00a11508267bed33e3d79c3` | False |

## Observed source and existing-evidence pins

These are small-source/evidence-document hashes, not a full native closure validation.

| Source or document | Bytes | SHA-256 |
|---|---:|---|
| `config/measurement-contract.json` | 2507 | `bdcd9b02b964aa66040d33396963994b06d30b4630d767d642c6266c8d55de52` |
| `config/worker-measurement-catalog.json` | 53282 | `ba6cae6f294959070a7ae7ec07c584544f1ce4f58233e840cf56f4e0c2c50d90` |
| `src/s3.rs` | 74431 | `7ad91a2a4b1429eb78a3ffd3a851e650b04878b9c35ac0c0a76c5e64f9b47154` |
| `src/input_verification.rs` | 17502 | `b57dea925c487393faa5c4abe433ac1e3cd5199a3d644e384c6abc078171befd` |
| `src/memory.rs` | 13356 | `4088437471c28c076a11ae58309be33fd3ae6b088609c0acb1c29c8659bcfdae` |
| `src/resources.rs` | 39849 | `458b0747bc137da859175df44e12417865281d2cb2ee6f1735d20c60cec2c08f` |
| `src/application_timing.rs` | 12598 | `18061437f8ff3354409cb5d4d107cfc9d7c77d3289f3e85520f8b58b2711457a` |
| `src/lib.rs` | 55719 | `0b6a67198c81e58f0422f5647f4ce1734fbbfbe8fa0368c1dfbce7eec0489050` |
| `src/bin/bootstrap.rs` | 76366 | `78f4af29911236d913a5f6875f9fa390385fa5527c60484c004179c02a7f4c39` |
| `python/controller.py` | 179855 | `9b75ca536d8f524139267d5e64b420710cbc41cb7ef39193a096e09a0b796c15` |
| `python/operations.py` | 25103 | `c163a9c82294f011e5458ac0eb34e1f876a32d3988a0358a3f18afffdded713d` |
| `python/platform_logs.py` | 29572 | `59c1c992917477e48ed4ff3521829bbfd2966229a5c943ff5ee93bba9ac0acc4` |
| `tests/rust_instrumentation_fixture.rs` | 35983 | `797b5986d29b1b2d58f56e2a198d9cecd5c0f05ca11842a0d6216feafe948a2c` |
| `evidence/validation/scenario-runs/81c3a8dd4f8644c48c9687757c56be50/scenario-evidence.json` | 65505 | `a41faa30421f643038709fb351da9830f53cadda5e325b8296c07be59ee5ca51` |
| `vendor/datafusion-physical-plan-50.3.0/src/filter.rs` | 56295 | `dffd171cd3b3084b090618109ff53970f0d2effad0559f61bc7a9c066ed547ee` |
| `vendor/datafusion-physical-plan-50.3.0/src/projection.rs` | 55204 | `0b9c603203cdf88fd6e100fd4d8d048cdc9a27d3764e0fe6ed31ce470cfa9bf8` |
| `vendor/datafusion-physical-plan-50.3.0/src/joins/utils.rs` | 101692 | `1b3a020d8c07fdf3c1f7039448345d2dc248fb2f9fe5bb4a47d7c0bb0fa09aa5` |
| `vendor/datafusion-physical-plan-50.3.0/src/joins/hash_join/exec.rs` | 159513 | `c363b61db759f6958dca2acd155435ccbaf86c70041282206aff3f39e70beb8a` |
| `vendor/datafusion-physical-plan-50.3.0/src/joins/hash_join/stream.rs` | 22601 | `1c017746fcdd43d143222bb157dc36a176ed7206b549882adaa52fe832a38e6b` |
| `vendor/datafusion-physical-plan-50.3.0/src/aggregates/row_hash.rs` | 54249 | `16448f0f35524a6cc935f2326a684af61a2f989a6c2e1dba9b4f7ba608053361` |
| `vendor/datafusion-physical-plan-50.3.0/src/aggregates/no_grouping.rs` | 9601 | `87ab6b450b8a49b40c99e53611f10cdca069fa483438c9493fa2c3a26ee5a1da` |
| `vendor/datafusion-physical-plan-50.3.0/src/sorts/sort.rs` | 89825 | `5af33bcd0106776079c9e5381320a06edb172ed9a971df036efe6199a97b7d12` |
| `vendor/datafusion-physical-plan-50.3.0/src/sorts/merge.rs` | 23282 | `66e582c95c618b5a9afd350e2f3f67fb5a57f1209b7f8748d70ba5429e3135b4` |
| `vendor/datafusion-physical-plan-50.3.0/src/sorts/multi_level_merge.rs` | 21829 | `94c4667ba637a5d3a5649e93bd362513a9351b9aeb938c0bbca448e184048880` |
| `vendor/datafusion-physical-plan-50.3.0/src/topk/mod.rs` | 44467 | `b4d07ac4af16c4112b9e6d085a30a0c5cee981d5bb4fe8f75f71fecd98a317f1` |
| `vendor/datafusion-physical-plan-50.3.0/src/repartition/mod.rs` | 72097 | `7b414d7e3a396eba99c6bffc621143b792bb2677e157cd3d24897aab129da35b` |
| `vendor/datafusion-physical-plan-50.3.0/src/spill/mod.rs` | 37204 | `dd7bf1a1701c70151b1b0025380c9ff72fc66492c85651597b32493c26231085` |
| `vendor/datafusion-physical-plan-50.3.0/src/coalesce/mod.rs` | 23351 | `f632a6dcc7d17c36217f540c22a565a42a7c1f49278b18838a2d5b096560b621` |
| `vendor/parquet-56.2.1/src/arrow/async_reader/mod.rs` | 101989 | `73e2a567d3f33e59e70ada9489b847fcd5085276abe19d65e6a56d96d7ae5aba` |
| `vendor/parquet-56.2.1/src/file/serialized_reader.rs` | 106321 | `9fac0f59be52ddf031a809f88df724cf8dbeea9e16edd03b349da4ff63712427` |
| `vendor/parquet-56.2.1/src/column/reader.rs` | 49272 | `64cb86a1a5f501f106a4ec703c5ed37d6d7fbac0840061c7d37447764216d52e` |

## V2 corrections and followed deletion/close dependency

V1 remains immutable at SHA c4ef20c772dd08f70cf729a63c71ff5bb1953f35665cafacb691c0d157732a3d. Its narrow creation/deletion statements were bounded inspection limits; V2 follows the actual helper paths and corrects the matrix, without changing instrumentation or claiming runtime coverage.

The current provenance bridge is `evidence/qualification/worker-catalog-current-provenance-bridge-v1/BRIDGE.md`, 12056B, SHA ca2e8d1669a9cb16d0d49f18fd8582ce35d89eb8906976ac53ccd3c50bd68bb2. Its original 8797-byte prefix was independently hash-matched to ce733ed55cc683bf85b628d3697c837199980964eb9583e13a8d65334002bb97 and preserved separately as `BRIDGE-original-prefix-ce733ed5.md` in that directory. Both original source-provenance evidence and the appended task-construction clarification remain available.

**Construction source:** granular-trace/src/lib.rs2798 emits Begin and saves the start in Instrumented's constructor when enabled. s3.rs545 evaluates this before passing the future to spawn. The local wait Instant is first evaluated inside the async body; acquired event546 and queue_wait_ns measure semaphore acquisition elapsed, excluding scheduling before first poll. There is no separate exact enqueue event timestamp. Instrumented::poll2970 has an absent-start fallback, but the normal enabled constructor already populated start. Async poll durations/return state and PinnedDrop cancellation remain distinct. Do not label inclusive construction-to-acquire elapsed pure scheduler or queue time.

**Actually followed spill ownership chain:** `spill/spill_manager.rs82` calls RuntimeEnv disk_manager.create_tmp_file inside spill.file.allocate. The resolved upstream datafusion-execution50.3.0 disk_manager.rs270–303 returns RefCountedTempFile containing a NamedTempFile and a parent TempDir. Drop376–384 subtracts logical disk usage; normal field destruction then reaches NamedTempFile/TempPath. This upstream file was inspected at the exact local Cargo registry source path recorded below, not a nonexistent vendored execution directory. Cargo.lock1639–1642 pins datafusion-execution50.3.0 with registry checksum a4cec0a57653bec7b933fb248d3ffa3fa3ab3bd33bd140dc917f714ac036f531. This audit did not rerun dependency resolution or native compiled-source equality.

**Patched tempfile is real selected dependency:** Cargo.toml55 patches tempfile to vendor/tempfile-3.27.0; Cargo.lock4171–4172 lists3.27.0. TempPath::drop at file/mod.rs402–407 calls granular_remove_file unless cleanup disabled; TempPath::close161–166 calls the same helper and returns its result while preventing a second deletion. NamedTempFile::close727–730 delegates to path.close. Helper1128–1133 obtains the active trace context/file ID from path, calls granular_trace::measure("tempfile.file.unlink", || fs::remove_file(path)), and records raw unlink errno on Err. measure2826–2835 marks the span error before returning that same Result. Thus per-file unlink start/end/error and file identity are **DIRECT when an active trace context exists**, including destructor-triggered deletion. Drop retains upstream ignored-result semantics; a trace error counter is diagnostic, not a returned Drop error. Disabled cleanup, prior persistence or absence of active context must be classified from the actual path, not treated as measured success.

**Worker final cleanup:** bootstrap.rs880 instruments input remove_file;892–899 instruments recursive spill-directory remove_dir_all as cleanup.spill_delete, recording returned errors into cleanup_errors. This is DIRECT directory-cleanup elapsed, **INCLUSIVE/MERGED** across files and asynchronous filesystem work, distinct from each tempfile unlink helper. It cannot supply per-file attribution for an unobserved earlier destructor.

**Close precision:** GranularSpillFile owns std::fs::File and directly wraps read/write/write_all/flush; it has no separately instrumented Drop/close in the inspected source. The tempfile unlink hook does not instrument descriptor closure. NamedTempFile.close returns deletion result, not a measured kernel close status; field drops are not separately timed. Worker input local-close remains a post-drop event. Separate descriptor-close syscall duration/error is therefore **NOT_INSTRUMENTED** in these paths; no UNSUPPORTED assertion is made. No logical Drop elapsed is substituted for syscall time.

These followups establish source capability, not that a particular local/AWS trace contains every corresponding deletion or poll event. Existing conditional scenario/trace-completeness qualification remains necessary. No code, SDK, lock, validators, execution or protected-data operation occurred.

### Additional observed source pins

| Source | Bytes | SHA-256 |
|---|---:|---|
| `crates/granular-trace/src/lib.rs` | 166726 | `74f59a5bf907e20bae1fcfd6642c2366a9b4261ed66110cb371ad5f95b40cbbd` |
| `Cargo.toml` | 2473 | `a43ca292048181236f3df5bbc523737a9fd6c98d414e1183cb5f64ba648ff413` |
| `Cargo.lock` | 119755 | `e76ef5087f99af146bd4edeea75e233c635fe72daae9f6bc06bcd0cb6100f74b` |
| `vendor/tempfile-3.27.0/src/file/mod.rs` | 37659 | `cc86bb4f7f90b1947a38278862f6cec17609a487014b710b8d4323f5f7c11bfc` |
| `vendor/datafusion-physical-plan-50.3.0/src/spill/spill_manager.rs` | 10982 | `822544b2f4fedada744e5c1ef884747bd53fe4c8f52e5d42b4a2382297d1bb19` |
| `/Users/harshkashyap/.cargo/registry/src/index.crates.io-1949cf8c6b5b557f/datafusion-execution-50.3.0/src/disk_manager.rs` | 18618 | `7e3a46c7d00a82ffb9897663ca4761375b95369c3ab77e9a0081842f53c8d98c` |
