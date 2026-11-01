# Existing main-input metadata: genuine producer and tooling

Read-only metadata lookup, 2026-11-01. No original input body or footer was opened, hashed or downloaded; no SDK, build/install, test, native validator or operational lock. Source/gates unchanged. This supersedes the earlier bounded lookup's “not located” result, without changing that frozen audit.

## Existing producer and executable

Genuine parent granular-v3 action `d982b8806b0d4c73bb2bee409eaa9855` is SUCCEEDED/exit0. Its started/terminal argv agree and terminal outputs bind the exact catalog and all32 per-input JSONs. Its actual command was:

```sh
/Users/harshkashyap/Projects/Research/University\ of\ Edinburgh/.implementation/lambda-full-v1/Level2/lambda-benchmark/.venv/bin/python python/workloads.py metadata --manifest config/dataset-manifest.json --output evidence/metadata/parquet
```

That executable still exists. A version/origin-only import (no input paths) reported DuckDB1.5.5 in that same environment's python3.14/site-packages/duckdb. The catalog's metadata_engine agrees1.5.5. A separately discovered uv cache1.4.1 is NOT the producer and must not be silently substituted. No environment installation/network was needed.

Do **not** rerun the historical command merely for a footer-only lookup: workloads.parquet_catalog112–169 first rehashes each entire frozen input, then captures metadata and serialized footers. It is not a footer-only command. Existing outputs already cover this task more efficiently.

## Exact main-input join and Bloom fields

Parent `granular-v3/evidence/metadata/parquet/catalog.json` is ACTUAL_METADATA_ARCHIVED/count32/query_executed=false. Its input_manifest_sha256 matches current capture-v10 dataset-manifest bytes. Every input metadata JSON was freshly hash-checked against catalog and genuine terminal output; its complete input dict matches the current table/scale manifest entry exactly. These are original metadata documents, not a new input read. Total JSON inspected24,398,645B; largest10,123,059B. No raw pages/serialized footers were read.

Across19,909 row-group column chunks, **all bloom_filter_offset and bloom_filter_length fields are NULL** in the actual DuckDB metadata output. Thus the existing per-input evidence reports no Bloom location/length for any selected main column chunk. This is stronger than manifest-field silence. Its provenance and SQL API null semantics must be retained; it is not a raw-footer reparse or an independently replayed metadata extraction. Do not claim positive Bloom pruning is required for an input with no reported Bloom location. A stricter raw-format absence attestation can use the already preserved footers after separate authorization instead of redownloading data.

All legacy `index_page_offset` fields are NULL too, but **this is not the modern column-index/offset-index availability test**. Actual parquet_metadata columns are:

`file_name,row_group_id,row_group_num_rows,row_group_num_columns,row_group_bytes,column_id,file_offset,num_values,path_in_schema,type,stats_min,stats_max,stats_null_count,stats_distinct_count,stats_min_value,stats_max_value,compression,encodings,index_page_offset,dictionary_page_offset,data_page_offset,total_compressed_size,total_uncompressed_size,key_value_metadata,bloom_filter_offset,bloom_filter_length,min_is_exact,max_is_exact,row_group_compressed_bytes,geo_bbox,geo_types`.

Modern column_index_offset/length and offset_index_offset/length are absent from this DuckDB API. Existing per-input availability explicitly says NOT_EXPOSED_BY_THIS_DUCKDB_API for those structures, and stores exact original FileMetaData compact-Thrift footer bytes/offset/length/SHA. Those are potential existing recovery inputs, not an assertion the modern indexes are absent. This audit checked their declared refs only, not their bytes. No complete all-three-availability command is claimed from DuckDB alone.

## Minimal future command scope, if a recorded root read is still needed

For **Bloom only**, the existing producer environment supports this metadata SQL capability (do not execute against inputs until separately recorded/authorized):

```python
import duckdb
c = duckdb.connect(':memory:')
rows = c.execute('SELECT file_name,row_group_id,column_id,path_in_schema,bloom_filter_offset,bloom_filter_length FROM parquet_metadata(?)', [EXACT_MANIFEST_LOCAL_PATH]).fetchall()
```

It is a metadata function, not SELECT workload rows. Yet a fresh call is unnecessary for the already hash-bound32 outputs. To answer modern page-index availability, use the **existing serialized footer artifacts**, a pinned compatible compact-Thrift reader and ColumnChunk optional fields; this audit did not locate/validate a ready pinned one-command reader in the actual producer environment and will not fabricate one or invoke input I/O. Source vendored Parquet format definitions establish fields exist, but source presence is not a usable installed CLI. Existing external pyarrow cache fragments are not a reviewed substitute.

The earlier empty-file DuckDB1.4.1 schema-only probe refused “needs at least one file” without any input file path; it supplied no data evidence. It was not used as the producer.

## Per-input existing evidence (no Bloom offsets reported)

All rows below bind original JSONs from parent granular-v3. All column chunks in each row have both Bloom fields NULL; exact table/scale/object identity joins were checked against current manifest. No unchanged-input body claim is inferred from metadata reads alone.

| Table | Scale | Column chunks | Existing JSON bytes | SHA-256 |
|---|---:|---:|---:|---|
| customer | 1 | 32 | 51670 | `559e8c62526d2f593c33976d6aa7881fba7341ddf5b074ce520c087963534f36` |
| lineitem | 1 | 848 | 1035701 | `e17c0bb748d061d9d6c7cccdb2b3685af04ec2e1cc29c79bcf107b243305fb93` |
| nation | 1 | 4 | 15248 | `8ddecb78ba4e72b15253905b18eb94e0f1375bbc87847051bf538ad7cb7af97c` |
| orders | 1 | 144 | 186423 | `adacad9782768864529b6397c455a8e520a6056ef26b270ecebe09c9bd6b24b8` |
| part | 1 | 18 | 34952 | `9ea165f12d5025ac7e021277a061e61aac09a5fd067bc5bf1f06247f8bbc9e17` |
| partsupp | 1 | 80 | 108168 | `f1c53e7959b8badfdafc930cdb440ab04839d74d21611ccb35d1646030f034fa` |
| region | 1 | 3 | 13506 | `76d5975b4cdcc4d78ab302132316564f3eefc5a4134c85fa597b981b4f46b79f` |
| supplier | 1 | 7 | 20756 | `81dcb5b903abca980394cd48d4e7556a2c5cea0a063ee2379cf4cfecd60e4b06` |
| customer | 2 | 56 | 80863 | `d273d644c110e8ae7943ee778bf45a1f7ca1026884b5fdac6f730b73ee0d8d14` |
| lineitem | 2 | 1680 | 2036053 | `c05ee72b6a3cee97cfdb409671c6568d05047e03e4cf63120625ac5e7925ae2d` |
| nation | 2 | 4 | 15248 | `c8676c20b930235808d8db00f728f075f04ac0865ae7f16f6abb26245c272cb9` |
| orders | 2 | 279 | 348869 | `17c6ccda483b8aef6770775cecaf114f434f6421b562a4f647592cd532daac84` |
| part | 2 | 36 | 56531 | `634345cfd31f7bb6364bca276af5831cc1457bdb4c53e2fc54f1c2f13555e74f` |
| partsupp | 2 | 155 | 199199 | `cce27520551bf0d5bee8fbe4960de98725d530f1cdc570105f6397c31f9fd6ac` |
| region | 2 | 3 | 13506 | `992227e520673af7f938c4d331307df1cac9356248f4e9d4c8a4571b72d97f82` |
| supplier | 2 | 7 | 20752 | `03fcece58a3838457db6a1c4b24f60cf7bf447a71dac290bb49e81f10091db4d` |
| customer | 5 | 144 | 187739 | `70a0f9036a148219b314721a6a8eecc9302f7d9fe41cd3de3c4d649160803d4b` |
| lineitem | 5 | 4192 | 5060253 | `e53272912ec915ae875f2d87a1bbcd2674a628612633e8eb3a00e9b7b4937494` |
| nation | 5 | 4 | 15248 | `0ecd9405f4925a2af5a7d62208b663cc09f4c299f3c21bec0960e18ee5c72727` |
| orders | 5 | 693 | 847905 | `b42b6c1088e64809e0364db6b5638168b0207c726e4508ff25df431fa96435ac` |
| part | 5 | 90 | 121374 | `aefed8c72b97b968761d92ad73d9451460bbff15ca2c8b634c013f1c7305c8d8` |
| partsupp | 5 | 385 | 478845 | `350a00c27ad916adceb6c0243ee9618e0ba3c242d4b822aa383a65ef11297b3d` |
| region | 5 | 3 | 13506 | `d50746e881aa9052c054a7ff4fd6f6c27933f49b12c308a03c523a16804946a5` |
| supplier | 5 | 14 | 29280 | `68a752d61f162063de60b491b2761d9cc4e5ce428bcbca06b1ba41711b6e4b58` |
| customer | 10 | 280 | 353750 | `f9f5ea0efdc9c90b3c0ab7476ee2705b77e102c6dbea81ce86f8b666c5e3213d` |
| lineitem | 10 | 8384 | 10123059 | `74040200daa6aa120ca4561d4e1e4f780e762457440e1a48481697edffe29e2e` |
| nation | 10 | 4 | 15262 | `94d73e6a3de85dd7d748535b1b1ca3cf493fd9c891419f08215fdd9dc43f9484` |
| orders | 10 | 1386 | 1684910 | `d4569c263a005035d5e2ab037742706f72b457012872b5b8613366ae6ddcef95` |
| part | 10 | 180 | 229758 | `f48f2caf3e0d11cc32d429f587b3989ddde5bd8f857b19cc154bba93120f394c` |
| partsupp | 10 | 770 | 948967 | `b14e6aa6045224291ff453016dd44735dc551d83d68abad9d4e686621539a4ab` |
| region | 10 | 3 | 13518 | `9e7198091602fc67d801fed5e4a90d48835622c592faaad692c19eabdd686901` |
| supplier | 10 | 21 | 37826 | `1ac147a3e6161016b010d7079b9312cfb61cdf11fa65350fc577bb193dae4663` |

## Authority refs

| Document | Bytes | SHA-256 |
|---|---:|---|
| `Level2/research/experiments/lambda/granular-v3/evidence/metadata/parquet/catalog.json` | 19942 | `7b6cc4ed86674ddffc197731eb0740ec6997660b161f0c2331498a12263992d8` |
| `Level2/research/experiments/lambda/granular-v3/evidence/actions/d982b8806b0d4c73bb2bee409eaa9855/started.json` | 1346 | `920738c5926771385894c39a9fd8c4bbc31822e0c48575e9f6f520b22a85ae97` |
| `Level2/research/experiments/lambda/granular-v3/evidence/actions/d982b8806b0d4c73bb2bee409eaa9855/terminal.json` | 14241 | `6c4541141c1e23eb199a2330bd2a1e3f32466ca7722150d98094806c88e19a0a` |
| `Level2/research/experiments/lambda/granular-v3/capture-v10/config/dataset-manifest.json` | 22282 | `378aa63a88b12a968e2ac336cd841928a449cc3e3bb9e2b8c53966417c3b296b` |
| `Level2/research/experiments/lambda/granular-v3/capture-v10/python/workloads.py` | 12128 | `2fadf193609d5072314c953d84aa9f2a6153f6e7a46cc8608422306b8954bec7` |

This is existing local metadata provenance, not AWS timing/positive-pruning proof, current compiled-source equality, full measurement admission or a new gate. No additional execution is approved. Modern index availability remains a bounded explicit gap.
