# Query readiness worked invocation: `Q3-sf2-m10240-n1`

Readiness attempt `bb5a4a74-b8a8-408a-a68b-9fa3a38fd1e7`; query success/correctness, trace and archive are recorded true; benchmark eligibility is recorded true.

Memory: 10240 MB. Application timing boundary: `application-future-wall-v1`.

Selected measured outer stages (ns):
- `planning_ns`: 173041149
- `query_collect_ns`: 1691649460
- `fetch_ns`: 6381457054
- `input_verify_ns`: 2720936355
- `handler_ns`: 11393290004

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
        "value": "326666520"
      },
      "elapsed_compute": {
        "availability": "MEASURED",
        "semantics": "overlapping_elapsed_work",
        "unit": "ns",
        "value": "727450008"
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
        "value": "108166524"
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
        "value": "32454861"
      },
      "elapsed_compute": {
        "availability": "MEASURED",
        "semantics": "overlapping_elapsed_work",
        "unit": "ns",
        "value": "91660911"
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
        "value": "33124399"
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

Outcome row binding: `evidence/raw/readiness.jsonl`, line 20, byte offset 1264696, length 437250, SHA-256 `0279c02ca57d9074d424ba80079c69d6d7c65338be83e9884727a3f9d6a5eebb`.

Evidence references:
- `evidence/attempts/readiness/Q3-sf2-m10240-n1/bb5a4a74-b8a8-408a-a68b-9fa3a38fd1e7/request.json` SHA-256 `a0c58f1dd1e69def9328a2c8093c6114a00dff18904787bb872bcccf0cdb2415`
- `evidence/attempts/readiness/Q3-sf2-m10240-n1/bb5a4a74-b8a8-408a-a68b-9fa3a38fd1e7/application-timing-join.json` SHA-256 `1cea1fc70004b182a3b235266696a8c9ef145100a96c2bcf4922cbe95f36cefb`
- `evidence/attempts/readiness/Q3-sf2-m10240-n1/bb5a4a74-b8a8-408a-a68b-9fa3a38fd1e7/plan-comparison.json` SHA-256 `5e21b1ec61e1e4246b4122695f785bfbb15234b4d3327ca8b7e6c35e32951240`
- `evidence/attempts/readiness/Q3-sf2-m10240-n1/bb5a4a74-b8a8-408a-a68b-9fa3a38fd1e7/trace-audit.json` SHA-256 `0a01275124ac71b4da5b68285f8e13abe07d6d502fb782eb253a5fe9859cfde5`
- `evidence/attempts/readiness/Q3-sf2-m10240-n1/bb5a4a74-b8a8-408a-a68b-9fa3a38fd1e7/artifact-index.json` SHA-256 `efab6497914ed4e6a296fc8c4ee225fffeff264735d7ba31be5f78b8b7439eee`
- `evidence/raw/readiness.jsonl` SHA-256 `a0947d684ab57261ac4a21fbbbd23ae27fd3674267caac42a327e275c227789b`
