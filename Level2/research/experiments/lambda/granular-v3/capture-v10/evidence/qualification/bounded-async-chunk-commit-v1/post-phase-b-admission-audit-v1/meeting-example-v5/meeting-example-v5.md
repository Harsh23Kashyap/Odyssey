# Meeting example v5: page trace and historical join

This note presents two separate evidence examples. The current trace is from a hosted local mock; the join metrics are historical v2 Lambda evidence.

## Current Q6 page trace (hosted local mock)

Run 42088200661 / artifact 13443632220 completed the Q6/SF1 bootstrap fixture with query, correctness, and trace completion recorded. The offline trace-diagnostic process reports no AWS, network, Docker invocation, Lambda invocation, model fitting, or reserve access. Those flags describe only that local diagnostic process. The hosted fixture separately downloaded its scoped inputs over HTTPS, invoked Docker with `--network=none`, and ran local loopback mock Lambda-runtime and S3 servers inside the container. Run execution evidence records `lambda_invoked=false`, `query_started=true`, and `query_success=true`; this is a hosted local-mock fixture, not a Lambda invocation. The workflow also uploaded a GitHub artifact. The later archive S3 PUT and full GET are separate preservation actions recorded by the linked readback receipt.

The archived trace-index metadata maps exact decimal-string file ID `5195090204829246280` to `tmp/harsh-granular-v3-fixture-full-bootstrap-q6-sf1-v1-001/lineitem.parquet` and exact decimal-string column ID `10402299410278419201` to `l_quantity` (`SNAPPY`, `INT64`). The example is row group 27, page entity ID 3531; the reader ID is 3494 and the page ordinal is 0. 236 compressed bytes and 400 uncompressed bytes. The file-range values are Parquet file-range metadata, not an observed S3 body transfer range. The mapping comes from the cached trace-index catalog; no Parquet input was reopened.

The completed page `decode_setup` span is 9,274 ns; the nested `codec.decompress` span is 4,387 ns. The codec duration is included in the parent interval. These are monotonic elapsed durations, not UTC timestamps or OS CPU time. Trace event counts include begin and end records, so 2,968 events correspond to 1,484 completed spans per boundary.

File and column IDs are hashes, not decoded labels. Reader ID, page ordinal, and page entity ID are separate trace fields. `opener.rs:110-120` hashes `file_location.to_string()` for the file ID; `serialized_reader.rs:591-599` hashes the schema column path; `crates/granular-trace/src/lib.rs:1570-1575` implements 64-bit FNV-1a over UTF-8 bytes. Source-file hashes are in the JSON companion.

Artifact ZIP SHA-256: `9f9f24d565fc2c77c686b351bc2e3d75ae41289046e3fcb0b0d32a678f3df23e` (32,600,348 bytes). The full S3 readback receipt reports the same byte count and SHA-256.

## Historical v2 Q3 join

Historical confirmation record line 26 is a cold successful Q3, SF10, 6144 MB, 2-partition observation with correctness PASS. It records 3,362,647,739 input bytes and 76,486,052 rows, two `HashJoinExec` nodes, and five `RepartitionExec` nodes. Metrics are per partition and kept as reported.

The two joins have `build_time`, `join_time`, and `elapsed_compute` values; the repartition nodes have per-partition `repartition_time`. These are not disjoint intervals: do not add build and join timers, partitions, or operators to estimate query wall time. The recorded timings are not OS CPU time.

The normalized operator stream was fully decompressed and hashed: 1,251,536 rows and 764,802,755 bytes, SHA-256 `2f8c8f6acac027dc644d8426fd84fdd5d0e9f7623d0e5baacf9a7f33cc5f7965`. Its selected HashJoin rows point back to raw ledger line 26. Full paths, record hashes, indexes, metrics and provenance are in `meeting-example-v5.json`.

## Scope

The first example describes a current hosted fixture only. The second is a historical v2 Lambda observation. Neither is a current v3 campaign result, model-selection claim, or standalone codec-cost measurement.

Machine-readable v5 stores 64-bit file/column/page entity IDs as decimal strings to preserve exact integers across JSON tooling. It also records reader ID 3494 and page ordinal 0 in separate fields. The earlier v1, v2, v3, and v4 drafts are preserved. V5 corrects only the attribution scope of diagnostic side-effect flags; it does not change the recorded trace values, timer values, or identifiers.
