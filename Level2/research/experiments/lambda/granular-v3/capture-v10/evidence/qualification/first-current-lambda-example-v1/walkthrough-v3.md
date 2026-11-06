# First current Lambda readiness example

Attempt `da1848c1-6792-4acf-aeaa-b709477920f0` ran Q3/SF2, 10,240 MB, N1 on the actual published function/version recorded below. This is one readiness sample, not a main campaign result.

Function `harsh-lambda-granular-v3-r10-g551bea9dfff1-e2a178a2-m10240:1`; query success `True`, correctness `True`.

The application-future handler boundary includes the measured finalization suffix. The older observation handler field is the prefix, not the full handler.

| Direct stage | Measured milliseconds |
|---|---:|
| cleanup_ns | 94.789924 |
| feature_snapshot_ns | 0.761516 |
| fetch_ns | 7891.382132 |
| finalization_suffix_ns | 2784.077550 |
| handler_ns | 15645.192094 |
| input_verify_ns | 2676.208185 |
| metric_harvest_ns | 1.660459 |
| other_sequential_ns | 36.176826 |
| planning_ns | 174.643311 |
| pre_execution_persist_ns | 55.294687 |
| pre_execution_serialize_ns | 6.533014 |
| query_collect_ns | 1748.573511 |
| reference_load_ns | 0.082680 |
| result_materialize_ns | 3.959387 |
| result_validate_ns | 0.060804 |
| runtime_setup_ns | 104.671238 |
| table_register_ns | 66.316870 |

Stage intervals follow the frozen application timing contract. Do not add the handler total to its components.

The selected `parquet.codec.decompress` span `973` lasted **739541 ns**, with thread CPU `737761` (MEASURED). Node `9`, partition `0`, file `17962755182798809025`, row group `0`, column `18440936477476561907`, page `971`.

The selected `join.probe.hash_table_lookup` span `4320` lasted **160130 ns**, with thread CPU `158676` (MEASURED). Node `6`, partition `0`, file `None`, row group `None`, column `None`, page `None`.

The JSON preserves raw begin/end records, page-associated codec/page byte counters, actual join node metrics, input hashes and ledger line hashes. Codec-byte values follow the frozen dictionary: compressed bytes and expected decompressed bytes; page-size counters follow the page header. Missing associated counters remain absent.

The pinned reader streamed all **407,948** events across **26** local chunks and checked each chunk’s decoded bytes, count and SHA. Saved complete trace/identity audits remain separately referenced.

The offline walkthrough generator made no additional cloud calls, downloads, query dispatch, source/journal edits or reserve access. These flags describe the generator only; the underlying actual Lambda invocation and S3 activity are separately recorded.

The selected page belongs to `tmp/harsh-granular-v3-da1848c1-6792-4acf-aeaa-b709477920f0/customer.parquet`, column `c_custkey` (`INT64`), with recorded codec **SNAPPY**. Its measured codec byte counter is **171,543 compressed bytes → 342,856 expected decompressed bytes**. These are actual event values for the selected file/row-group/column/page identity, not inferred zeros.

Selected HashJoinExec node 6 has the following saved native metrics (overlapping work, not additive wall stages):

| Metric | Actual value | Unit |
|---|---:|---|
| elapsed_compute | 94245754 | ns |
| output_rows | 294419 | rows |
| join_time | 33066661 | ns |
| build_time | 33808583 | ns |
| build_input_rows | 60359 | native_count |
