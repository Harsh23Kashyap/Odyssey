# Historical v2 import export

This directory is a provenance-linked export of the existing historical v2 evidence. It does not alter the active campaign source, `python/historical.py`, the original raw ledgers, or normalized metric rows.

## Normalized operator metrics

The original index refers to `evidence/historical/v2/operator-metrics.jsonl`, SHA-256 `2f8c8f6acac027dc644d8426fd84fdd5d0e9f7623d0e5baacf9a7f33cc5f7965`, with 1,251,536 rows and 764,802,755 decoded bytes. That uncompressed path is currently absent. The exact prior output is available as `v2/operator-metrics.jsonl.gz`, stored SHA-256 `c6135c1096dfa598734dacf27e604b24b46da0511bb65542d3ab8239fd4678db` (18,550,479 bytes). The pinned compression proof records a full gzip decode matching the original plaintext byte count and SHA-256; the export helper independently streamed and checked the gzip contents and row count before materialization.

The export therefore preserves the normalized operator table as an exact gzip encoding. It does not claim the plaintext JSONL file was restored, and it does not regenerate rows from the raw ledgers. `v2/source-index.json` is an exact copy of the original index. `v2/export-index.json` gives explicit source and export locators, including the gzip encoding and decoded identity. `EXPORT-MANIFEST.json` records all 48 exported members and their hashes.

## Count definitions

The index reports 4,222 dispatch records, 4,222 observation records, 11 controller-failure records, 1,527 unknown records, and 1,251,536 normalized metric rows. The audit reports 4,114 successful observations and 108 failed observations across the ledgers.

The plan's number 3,874 refers to successful observations in discovery, confirmation, and readiness: 1,919 discovery, 1,915 confirmation, and 40 readiness observations. The number of successful observations with nonempty operator metrics is 3,834: 1,919 discovery plus 1,915 confirmation. The 40 successful readiness observations and 240 successful calibration observations have no operator metrics. The source evidence therefore does not support describing 3,874 as full operator-metric payloads. This is an instrumentation scope gap, not an import loss.

Unknown metric names and units remain represented as in the prior normalized output. Historical direct Parquet decompression was not instrumented, and overlapping operator timings are not disjoint wall-time measurements.

## Provenance and campaign identity

`CAMPAIGN-IDENTITY.json` identifies the current repository campaign as `lambda-granular-v3-capture-r10` and the imported evidence generation as v2. It leaves the original historical campaign ID unasserted because the pinned source index does not provide a separately verified ID field.

The source index, phase 3.2 audit v4, gzip sidecar, full-decode proof, restore map, root review, export helper, and focused tests are included in the accompanying local archive packet. The packet is a preservation artifact; it is not a claim of current-campaign model fitting or campaign admission.
