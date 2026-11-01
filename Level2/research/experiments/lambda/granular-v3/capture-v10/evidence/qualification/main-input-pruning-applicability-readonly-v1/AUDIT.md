# Main-input page/Bloom applicability: bounded evidence result

Read-only, 2026-11-01. No input body/footer open or download, SDK, native validator/test/build, lock, source/gate change or protected-data access. This is an evidence lookup with a bounded stopping point, not a new metadata framework or admission result.

## Genuine local decision values now resolved

The actual recorded raw-parse action `4ee413ef942e4a6e89c53dd6187f3965` is SUCCEEDED/exit0; command-start/exit/terminal argv and stdout/stderr hashes were independently joined. Its saved stdout reports both exact predicate-fixture indexes, whose small index hashes match current bytes. It reports full chunk SHA/length/count verification for15908 and16510events respectively; this audit did not rerun that parsing or open the chunks.

For EACH fixture, statistics decisions=16 with value1, page decisions=64 with value1, Bloom decisions=16 with value2. Thus the positive-pruning uncertainty in the earlier dictionary-only join is resolved for these specific fixtures: no negative selection/prune decision was observed, and the Bloom branch reports absent metadata. These are generated local fixtures, not the32 frozen main input objects. This cannot establish main-input absence or transfer fixture configuration to AWS.

## Existing main-input summaries actually found

`config/dataset-manifest.json` is the exact32-file identity/schema summary. Its per-file fields are:

`arrow_schema, columns, compression, local_path, row_groups, rows, s3_key, scale_factor, sha256, size_bytes, table`

It records rows, row-group count, compression and Arrow schema alongside exact object/local identity. It contains no per-column Bloom offset/length, Bloom availability, column-index or offset-index availability field. Missing fields mean **NOT_RECORDED in this summary**, not “Bloom absent.”

`evidence/inputs/remote-heads.json` and `remote-full.json` contain32 corresponding object-identity and HEAD/fullGET verification entries. They establish object retrieval/identity scope, not Parquet footer Bloom/page-index content. Neither is a substitute for per-column metadata. No raw object/footer was opened here.

A bounded name/content search of existing config, evidence/inputs, evidence/references and evidence/validation JSON documents <=1MiB found no matching explicit `bloom_filter_offset`, `bloom_filter_length`, `column_index_offset`, `has_column_index`, `has_offset_index` or `has_bloom_filter` metadata field. This excludes neither differently named evidence nor larger/out-of-scope summaries. Qualification trees with huge clone outputs/action logs/raw traces and user input bodies were not exhaustively scanned.

## Result and stopping point

**Insufficient existing per-main-input evidence in this bounded lookup to declare Bloom or page-index metadata absent.** Do not label all32 main inputs NOT_APPLICABLE from catalog silence. Conversely, do not invent a positive Bloom fixture as a universal requirement if the exact main input metadata later proves absence. The existing source hook and local absence-path evaluation remain valid source/local evidence.

The smallest remaining evidence need is a genuine existing or separately authorized per-input/per-column metadata summary bound to the exact32 object hashes, or exact main-runtime decision values with corresponding metadata identity. That evidence can establish actual NOT_APPLICABLE versus applicable positive/negative branch coverage. No such artifact was located here; this audit stops rather than downloading, parsing raw data, implementing a new producer or inferring absence from defaults.

The pending checksum/storage/upload scenarios and current native fault/overhead/platform/resource/trace admission remain separate. This lookup does not reopen them or issue scientific GO.

## Checked source documents and action evidence

| Document | Bytes | SHA-256 |
|---|---:|---|
| `config/dataset-manifest.json` | 22282 | `378aa63a88b12a968e2ac336cd841928a449cc3e3bb9e2b8c53966417c3b296b` |
| `evidence/inputs/remote-full.json` | 22857 | `abf4695f9da82f4b4f03ebb63de89c2bf28d85ca829a4e24d7bfabec66af4bc6` |
| `evidence/inputs/remote-heads.json` | 60993 | `8e8f7fb7f5e64a814c5cbed706de54883d0d1f8cbccf21dd5b564a5a7d31b044` |
| `evidence/actions/4ee413ef942e4a6e89c53dd6187f3965/started.json` | 1729 | `061aa0a436d7603b0291fcd1e47ae83440412c475485810216d14b545edb7bab` |
| `evidence/actions/4ee413ef942e4a6e89c53dd6187f3965/terminal.json` | 1852 | `3f2137a42e159d11c082bd563816864bcc6846746d472c90eb7461e9459cbf45` |
| `evidence/actions/4ee413ef942e4a6e89c53dd6187f3965/command-started.json` | 1493 | `209189b13c218f50f6cfbae23a887eda89e59082cf4b7ed9f3ffe5b0d4915566` |
| `evidence/actions/4ee413ef942e4a6e89c53dd6187f3965/command-exit.json` | 1531 | `f6572e692cc346d029cd31759dbb7a957310ef26197997b1748243dfb85c7b34` |
| `evidence/actions/4ee413ef942e4a6e89c53dd6187f3965/command.stdout.log` | 1313 | `fa75f7e915bcf8013dd2545996d2ae4bd1163d6f1a05fbaffce4313223ef428e` |
| `evidence/actions/4ee413ef942e4a6e89c53dd6187f3965/command.stderr.log` | 0 | `e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855` |
