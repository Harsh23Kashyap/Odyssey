# One real Q3 Lambda invocation

Attempt `da1848c1-6792-4acf-aeaa-b709477920f0`; cell `Q3-sf2-m10240-n1`.

This is a qualification observation, not an independently validated model result.

| Recorded stage | Seconds |
|---|---:|
| fetch_ns | 7.891382 |
| input_verify_ns | 2.676208 |
| query_collect_ns | 1.748574 |
| finalization_suffix_ns | 2.784078 |
| handler_ns | 15.645192 |

All disjoint model stages sum exactly to the recorded handler boundary. Input verification is separate from S3 fetch. Query collection contains overlapping operator and codec work, so those timers must not be added to the table above.

2 join nodes retain their original metric names, units, partition labels and values in example.json.
26 trace chunks are indexed; 0 currently exist in the bounded local cache. Codec-duration and page-byte examples remain pending trace parsing.

## The two recorded joins

Both nodes are HashJoinExec in partition 0. Values below preserve the native DataFusion metric meanings.

| Node | Build input rows | Native input_rows | Output rows | build_time (ms) | join_time (ms) |
|---|---:|---:|---:|---:|---:|
| 4 | 294,419 | 6,469,877 | 61,420 | 357.384203 | 110.028600 |
| 6 | 60,359 | 1,457,116 | 294,419 | 33.808583 | 33.066661 |

Node 6 emits 294,419 rows; node 4 records 294,419 build input rows. This matching count is consistent with the nested join pipeline, but row-count equality alone does not establish a plan edge.

`build_time` wraps polling the shared build-side future in collect_build_side. It is not a pure hash-insertion timer or CPU measurement. `join_time` covers probe-batch processing and unmatched-build output paths; it is not a pure lookup timer. Native input_rows is retained under its native name because some join output paths also increment it. Detailed trace spans are required to split these activities further.

Inspected source: vendor/datafusion-physical-plan-50.3.0/src/joins/hash_join/stream.rs, ranges 355–385, 440–460 and 578–625. Codec byte counters in vendor/parquet-56.2.1/src/file/serialized_reader.rs:370–412 record the actual compressed codec input and expected decompressed payload, excluding a DataPage V2 level prefix where applicable. They must not be substituted for total object-transfer bytes.

Archive restoration attempt failed with LoginRefreshRequired before any trace GET completed. See restore-started.json and restore-result.json. No query was invoked.
