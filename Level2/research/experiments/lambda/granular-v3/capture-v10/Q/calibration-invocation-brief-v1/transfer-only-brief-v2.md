# Transfer-only conditioning invocation: `Q3-sf10-m1769-n1`

Attempt `6867904d-a8cd-4d5f-b978-3d69b854713d` is explicitly `fetch_only` (conditioning; not a retained/qualification query). It measures table-footprint transfer and verification only.

Controller round trip: 66053605833 ns. Application boundary: `application-future-wall-v1`.

Measured application outer stages (ns):
- `cleanup_ns`: 172775660
- `fetch_ns`: 42706377833
- `finalization_suffix_ns`: 1267460276
- `handler_ns`: 61773080005
- `input_verify_ns`: 17589084273
- `other_sequential_ns`: 37381963

SQL plan construction, query execution, joins, and decompression timings are **NOT APPLICABLE** for this request mode; this is not a missing query-metrics capture.
Trace integrity `COMPLETE`; full GET proof complete `True`. These nested task/partition sums are not additive query wall time.

Outcome row binding: line 868, byte offset 57856116, length 180621, SHA-256 `3d27e3fb1aafd6cf5691a2056cbec877721fa769da5335d359dff2bfacecf6eb`.

Evidence refs:
- `evidence/attempts/calibration/Q3-sf10-m1769-n1/6867904d-a8cd-4d5f-b978-3d69b854713d/request.json` SHA-256 `f41895e64b34f33bb3fa2221192024ba6b27823607caefbea5c05965375722f4`
- `evidence/attempts/calibration/Q3-sf10-m1769-n1/6867904d-a8cd-4d5f-b978-3d69b854713d/application-timing-join.json` SHA-256 `71665d829cc71d3d094c4548daedc1fe74c3ebe64021d82ac540f9d57d07749e`
- `evidence/attempts/calibration/Q3-sf10-m1769-n1/6867904d-a8cd-4d5f-b978-3d69b854713d/trace-audit.json` SHA-256 `7fa2d005c26d1df1e46000a4621b130a366ce5481d849129fc5a7e635954e9c5`
- `evidence/attempts/calibration/Q3-sf10-m1769-n1/6867904d-a8cd-4d5f-b978-3d69b854713d/artifact-index.json` SHA-256 `cd8da1ce441315d9ebad95a182ac2847734dd660d67df5964c6b5e170e8c3916`
- `evidence/raw/calibration.jsonl` SHA-256 `959ea4ac5b18c9469fe54770f32ac2da1a2324a2fd9734660603ef3d452a9764`
