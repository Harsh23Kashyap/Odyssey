# Verified Parquet page codec example (trace sample)

Current-generation readiness attempt `3772403c-53a1-45b0-a022-eaa56a94a849` for `Q3-sf2-m10240-n1`; dispatched to `harsh-lambda-granular-v3-r10-g99a0fdc081f4-2731cf75-m10240` with package `abb21034d154c6129e7dd73bfd63cc4e29f4f91759c0ac7245ac3daa375d1aad`.
The sample came from trace chunk ordinals 25 and 26. Both exact-key S3 full-object reads matched expected size, ETag and SHA-256 with one SDK attempt each. Cumulative trace reads: 4 GETs / 8,983,248 bytes; forecasted upper bound $0.000754727, below the $0.01 cap.

Page identity (recorded IDs): file `16170860034336588502`, row group `91`, column `2233900632797512211`, page `114992`.
Trace-index metadata maps the file to `tmp/harsh-granular-v3-3772403c-53a1-45b0-a022-eaa56a94a849/lineitem.parquet`, column `l_orderkey` (`INT64`), and codec `SNAPPY`. The codec label comes from the column metadata registry, not from the page event itself.

Recorded page compressed size: **37,727 bytes**; recorded decompressed size: **37,721 bytes**. The page-size counter and codec-bytes counter agree for this exact page identity.
Measured `parquet.codec.decompress` span: **9,257 ns**. This is elapsed span duration, not CPU time or whole-query wall time. `parquet.values.decode` also records 13,764 ns for this identity.
Header/payload offsets recorded: `412283774` / `412283797`. Native page-type code is retained raw as `0`; no enum interpretation is asserted.

Outcome row binding: `evidence/raw/readiness.jsonl`, line 164, byte offset 46090819, length 440870, SHA-256 `0def899829bb442fb21e473566c26df00ffd9fd85fca30b983ab05437baf5fb3`.

Source references:
- `evidence/raw/readiness.jsonl` SHA-256 `a0947d684ab57261ac4a21fbbbd23ae27fd3674267caac42a327e275c227789b` — readiness ledger with exact attempt dispatch/outcome
- `evidence/attempts/readiness/Q3-sf2-m10240-n1/3772403c-53a1-45b0-a022-eaa56a94a849/request.json` SHA-256 `3d440f6f4294a46dcbca431cb6fc43b1ae688da44c96b3ecb491d463c253453e` — request and expected identity
- `evidence/attempts/readiness/Q3-sf2-m10240-n1/3772403c-53a1-45b0-a022-eaa56a94a849/trace/trace-index.json` SHA-256 `4f4fb8119017042bd8fa068f4c7893302bd4e794bd58bea5c55a10ac991254cb` — trace index including file/column metadata and event catalog
- `evidence/attempts/readiness/Q3-sf2-m10240-n1/3772403c-53a1-45b0-a022-eaa56a94a849/trace-audit.json` SHA-256 `02e8ae37b02f4d42658d9ff15ddde118f93b13c6a75597c159427c1d29334b92` — whole-trace identity audit
- `evidence/attempts/readiness/Q3-sf2-m10240-n1/3772403c-53a1-45b0-a022-eaa56a94a849/artifact-index.json` SHA-256 `82c13948b69ed4acdc9169b8dd294d944268630d6e53ac590c2d12788540b412` — full-object remote proof manifest
- `Q/parquet-codec-example-v1/runs-second-v2/5216c78c6d9a4720b940b33b60cec143/get-receipts-v2.json` SHA-256 `ff7cac97a22bff0a6efd5530a59d6f426a475afefea1115b790a22987985a671` — current two GET receipts
- `Q/parquet-codec-example-v1/runs-second-v2/5216c78c6d9a4720b940b33b60cec143/terminal-v2.json` SHA-256 `3dddb2b5eabc6da6f293619d116a30b35a52a84c061af724fcba458ad59db2d4` — bounded fetch and extraction result
- `python/trace_reader.py` SHA-256 `8f2bef1fd2d20572a6d5d3e1ece985d55d09e364bad3fc0df4ecf9488e2d3501` — pinned binary trace decoder and page metadata catalog
- `vendor/parquet-56.2.1/src/file/serialized_reader.rs` SHA-256 `9fac0f59be52ddf031a809f88df724cf8dbeea9e16edd03b349da4ff63712427` — native page size and codec instrumentation
- `vendor/parquet-56.2.1/src/column/reader.rs` SHA-256 `64cb86a1a5f501f106a4ec703c5ed37d6d7fbac0840061c7d37447764216d52e` — native values-decode instrumentation
