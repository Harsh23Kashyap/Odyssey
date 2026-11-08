# Current-generation query readiness worked invocation: `Q3-sf2-m10240-n1`

Readiness attempt `3772403c-53a1-45b0-a022-eaa56a94a849`; query success/correctness, trace and archive are recorded true; benchmark eligibility is recorded true.
Dispatch generation: `harsh-lambda-granular-v3-r10-g99a0fdc081f4-2731cf75-m10240`; package SHA-256 `abb21034d154c6129e7dd73bfd63cc4e29f4f91759c0ac7245ac3daa375d1aad`.

Memory: 10240 MB. Application timing boundary: `application-future-wall-v1`.

Selected measured outer stages (ns):
- `planning_ns`: 173543676
- `query_collect_ns`: 1699542713
- `fetch_ns`: 8757123025
- `input_verify_ns`: 2698071705
- `handler_ns`: 13720653631

Trace audit complete: `True`. These nested task/partition sums are not additive query wall time. Full GET proof status is not present in this trace-audit artifact.

Native join operator metrics (node, value, unit, semantics):
```json
[
  {
    "metrics": {
      "build_input_rows": {
        "availability": "MEASURED",
        "semantics": "native",
        "unit": "native_count",
        "value": "294419"
      },
      "build_mem_used": {
        "availability": "MEASURED",
        "semantics": "native",
        "unit": "native_gauge",
        "value": "13623656"
      },
      "build_time": {
        "availability": "MEASURED",
        "semantics": "overlapping_elapsed_work",
        "unit": "ns",
        "value": "353140196"
      },
      "elapsed_compute": {
        "availability": "MEASURED",
        "semantics": "overlapping_elapsed_work",
        "unit": "ns",
        "value": "789735120"
      },
      "input_rows": {
        "availability": "MEASURED",
        "semantics": "native",
        "unit": "native_count",
        "value": "6469877"
      },
      "join_time": {
        "availability": "MEASURED",
        "semantics": "overlapping_elapsed_work",
        "unit": "ns",
        "value": "118662130"
      },
      "output_rows": {
        "availability": "MEASURED",
        "semantics": "native",
        "unit": "rows",
        "value": "61420"
      }
    },
    "name": "HashJoinExec",
    "node_id": 4,
    "partition_count": 1
  },
  {
    "metrics": {
      "build_input_rows": {
        "availability": "MEASURED",
        "semantics": "native",
        "unit": "native_count",
        "value": "60359"
      },
      "build_mem_used": {
        "availability": "MEASURED",
        "semantics": "native",
        "unit": "native_gauge",
        "value": "2711192"
      },
      "build_time": {
        "availability": "MEASURED",
        "semantics": "overlapping_elapsed_work",
        "unit": "ns",
        "value": "34112366"
      },
      "elapsed_compute": {
        "availability": "MEASURED",
        "semantics": "overlapping_elapsed_work",
        "unit": "ns",
        "value": "94628798"
      },
      "input_rows": {
        "availability": "MEASURED",
        "semantics": "native",
        "unit": "native_count",
        "value": "1457116"
      },
      "join_time": {
        "availability": "MEASURED",
        "semantics": "overlapping_elapsed_work",
        "unit": "ns",
        "value": "32975171"
      },
      "output_rows": {
        "availability": "MEASURED",
        "semantics": "native",
        "unit": "rows",
        "value": "294419"
      }
    },
    "name": "HashJoinExec",
    "node_id": 6,
    "partition_count": 1
  }
]
```
The metrics report `build_input_rows` and aggregate `input_rows`; this artifact does not separately label the probe-side identity. The measured `planning_ns` stage is available, but no separately named plan-build timer is present.

`elapsed_compute`, `join_time`, `build_time`, and trace durations are elapsed measures that can overlap; they are not OS CPU time and must not be added to claim query wall time. Keep the direct outer handler wall boundary separate.

Outcome row binding: `evidence/raw/readiness.jsonl`, line 164, byte offset 46090819, length 440870, SHA-256 `0def899829bb442fb21e473566c26df00ffd9fd85fca30b983ab05437baf5fb3`.

Evidence references:
- `evidence/attempts/readiness/Q3-sf2-m10240-n1/3772403c-53a1-45b0-a022-eaa56a94a849/request.json` SHA-256 `3d440f6f4294a46dcbca431cb6fc43b1ae688da44c96b3ecb491d463c253453e`
- `evidence/attempts/readiness/Q3-sf2-m10240-n1/3772403c-53a1-45b0-a022-eaa56a94a849/application-timing-join.json` SHA-256 `cf0c2dd216971b4901ed7475dc623ea8f986a4cc0f877532c9e1fd85f8b7862e`
- `evidence/attempts/readiness/Q3-sf2-m10240-n1/3772403c-53a1-45b0-a022-eaa56a94a849/plan-comparison.json` SHA-256 `7dffc989cef48bab3f05a24f095e5834d821cfb2c472a2d75b54e4e85178bbbe`
- `evidence/attempts/readiness/Q3-sf2-m10240-n1/3772403c-53a1-45b0-a022-eaa56a94a849/trace-audit.json` SHA-256 `02e8ae37b02f4d42658d9ff15ddde118f93b13c6a75597c159427c1d29334b92`
- `evidence/attempts/readiness/Q3-sf2-m10240-n1/3772403c-53a1-45b0-a022-eaa56a94a849/artifact-index.json` SHA-256 `82c13948b69ed4acdc9169b8dd294d944268630d6e53ac590c2d12788540b412`
- `evidence/raw/readiness.jsonl` SHA-256 `a0947d684ab57261ac4a21fbbbd23ae27fd3674267caac42a327e275c227789b`
