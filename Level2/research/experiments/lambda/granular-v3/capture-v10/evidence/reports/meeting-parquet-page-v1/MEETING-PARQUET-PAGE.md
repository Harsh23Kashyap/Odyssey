# A real Snappy-compressed Parquet page, explained

This is one page from accepted readiness attempt `b0fe236c-7545-4a24-b069-89aca8d5e700`, Q3/SF10/10,240 MB/N1, AWS request `ac34e633-b9d7-44ea-97d7-ea05ff291064`. It is a fully instrumented readiness measurement, not a fitted-model result or a representative codec benchmark. No SQL query was rerun to obtain this example.

## What was inside the page?

The actual trace metadata identifies `customer.parquet`, row group 0, column `c_custkey` (INT64), codec **SNAPPY**. Page ID **4134** belongs to file ID `10781943215297168359`, column ID `18440936477476561907`, node 9, partition 0, thread 3. Its reader ID is 4121 and reader ordinal is 0.

The native page type is 2: **DICTIONARY_PAGE**, as defined by the pinned Parquet format source. This is a dictionary used to decode later data pages; its 42,857 dictionary values are not a claim that this page contains 42,857 query-result rows. The saved encoding code is 0. The page header starts at file byte 4 and the payload at byte 24.

```text
customer.parquet → c_custkey dictionary page
171,543 compressed bytes
          ↓ Snappy decompressor: 820,092 ns
342,856 uncompressed bytes
          ↓ install dictionary: 452,608 ns
42,857 dictionary values available to later page decoding
```

The compressed payload is about half the uncompressed payload. This is a single measured page, not a compression ratio for the entire file.

| Directly saved measurement | Exact value | Readable conversion |
|---|---:|---:|
| Page compressed size | 171,543 bytes | — |
| Page uncompressed size | 342,856 bytes | — |
| Codec input/output bytes | 171,543 / 342,856 | Matches page sizes for this page |
| `parquet.codec.decompress` | 820,092 ns | 0.820092 ms |
| Inclusive `parquet.page.decode_setup` | 842,183 ns | 0.842183 ms |
| `parquet.dictionary.install` | 452,608 ns | 0.452608 ms |
| Dictionary value count | 42,857 | Not query-result rows |

**How to explain it:** “Snappy stores a smaller representation on disk. For this actual dictionary page, we passed 171,543 bytes to Snappy and got 342,856 bytes back. The direct decompressor call took 0.820092 milliseconds. Then the dictionary-install boundary took 0.452608 milliseconds. We can distinguish these operations because the trace recorded their own spans and page identity.”

## How do we know the duration is real?

The codec span is 4136, parent 4135. Its begin event has sequence 204689 at worker offset 57,656,369,344 ns; its end has sequence 204690 at offset 57,657,190,267 ns. Both identify the same page, node, partition and OS-thread identifier. The end outcome is **Returned**, and records **820,092 ns** directly. The surrounding page-setup span 4135 begins at sequence 204687 and ends at 204691 with Returned outcome. Dictionary-install span 4137 has complete begin/end events 204694/204695, also Returned.

Use the recorded `duration_ns` rather than silently replacing it with the difference between emitted event timestamps. The span guard measures its own elapsed duration, and event emission records offsets separately; for this codec span the offset difference is 820,923 ns. That small difference reflects the distinct recording boundaries. The worker clock domain is `worker:b0fe236c-7545-4a24-b069-89aca8d5e700`; the saved UTC anchor is `1793096167419843347` unix nanoseconds. UTC anchors aid correlation, not cross-machine monotonic subtraction.

`parquet.page.decode_setup` includes the decompressor call: adding 0.820092 ms to 0.842183 ms would double count. Dictionary installation is a separate observed boundary afterward. These local operations also sit inside broader reader/operator/query work. Do not sum all nested spans to claim a query wall-time decomposition. None of these durations is an isolated OS CPU measurement. This dictionary page does not establish the value-decode duration of a later data page or batch.

## Retrieval and integrity evidence

The source artifact index is:

`evidence/attempts/readiness/Q3-sf10-m10240-n1/b0fe236c-7545-4a24-b069-89aca8d5e700/artifact-index.json`

We retrieved exactly three trace objects, ordinals **0, 5, 56**, totaling **5,146,616 bytes**, plus copied the already-local verified compact trace index. The first two chunks contain S3-transfer activity. Chunk 56 contains the selected page. Each retrieval used a full S3 GET with the archived ETag in `If-Match`, followed by exact byte-length and SHA-256 comparison against the archived full-object verification receipt. No byte ranges or partial-object hashes were accepted. The bucket is unversioned; the receipt documents that future replacement is possible, so the saved hashes remain essential.

Chunk 56 is **2,767,608 bytes**, SHA-256 `368879bc3539fa9e24f1a6b705c3387d5c70b873bcaa141477203fefe3f10071`. Its decoded full chunk event count and hash were checked by the actual `python/trace_reader.py` streaming reader, SHA-256 `8f2bef1fd2d20572a6d5d3e1ece985d55d09e364bad3fc0df4ecf9488e2d3501`. This matches the historical archive verifier's recorded reader hash.

`selected-page.json` retains every decoded event for this page present in the selected chunk. `page-checks-and-provenance.json` records the pair checks, source snapshots and hashes. `get-receipts.json` preserves commands, returned metadata and full-object checks. `extract.py` reproduces the selection using `trace_reader.events` and the verified three-chunk subset. `rehydrate.py` is bounded to three chunks and 12 MiB; its successful receipts already consume that allowance.

This is a complete local check of these page spans and three chunks, **not a new full-invocation trace integrity audit**. The accepted observation supplies the earlier full trace/correctness/qualification status. Missing parent spans outside the selected subset are not fabricated or declared audited here. No reserve, global cache manifest, active source, campaign gate, journal or study-guide file was changed by this extraction.

## Pinned source interpretation

Saved source snapshots explain each field:

- `vendor/parquet-56.2.1/src/file/serialized_reader.rs:402–403`: byte counter and direct decompressor boundary. For DataPageV2, level-byte offsets can make codec bytes differ from page sizes; here the actual dictionary-page values match.
- Same file, lines 878–893: page identity, native type, header/payload offsets and compressed/uncompressed sizes.
- `vendor/parquet-56.2.1/src/column/reader.rs:449–450`: dictionary encoding/value counter and dictionary installation.
- `vendor/parquet-56.2.1/src/format.rs:594`: dictionary-page type 2.
- `crates/granular-trace/src/lib.rs:232–252`: event kind/outcome codes; lines 2925–2950: direct span elapsed duration on drop.

Absolute original paths and SHA-256 hashes are retained in the provenance JSON. These source snapshots explain the measurements; this extraction does not independently recertify the whole binary build closure.
