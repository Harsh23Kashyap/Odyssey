# Fixed diagnostic fault output preservation

This namespace is separate from the ordinary warm-run package. It handles exactly two successful local fixture diagnostics whose worker trace is intentionally incomplete:

| Scenario | Captured output | Host launch action | Independent assessment action | Outcome |
|---|---|---|---|---|
| trace cap | `fault-recovery-v1/failure-trace_cap-run002-output` | `7331a9d382e84824b4f57a45106659a5` | `75612cd5f08b428d91a2d4dc0ceccaf6` | `TRACE_CAP`, attempted 50,000 events, written 23,831 |
| collector sink failure | `fault-recovery-v1/failure-collector_sink_failure-run001-output` | `aed9c47054914750a1c2e7d002d6167a` | `95722294817342069267c8fd8f5d85e3` | `COLLECTOR_SINK_FAILURE`, attempted and written 1,000 |

Both guest/container and matrix runs completed successfully. In each report, the worker trace is `incomplete`, the late helper receipt is `INCOMPLETE`, the failure type is triggered and typed, partial evidence is retained, and worker/helper teardown completed. The independent assessor classified each run as `PASSED_DIAGNOSTIC_ONLY`; neither is main admission or qualification evidence.

The sink-failure path reports network overlap as `NOT_APPLICABLE_NO_WORKER_CHUNK_PUT`. The checker verifies this status and gate=false directly, validates the independent assessor's fault record and memory caps, and separately filters raw report S3 events for zero request-chunk PUTs. It does not claim a network-overlap pass. The partial-round file is compared against the report after omitting exactly the two post-verification retirement fields; their verification receipts are checked.

## Prepared inventories

Trace-cap manifest:

`intents/failure-trace_cap-run002/76141c9a96a24391be30da05e24f75f4/manifest.json`

115 source files, 22,921,027 bytes; 20 selected files, 19,881,029 bytes.

Collector-sink manifest:

`intents/failure-collector_sink_failure-run001/18756dba10384a3dadee10c75346d8e3/manifest.json`

116 source files, 18,958,277 bytes; 20 selected files, 15,805,184 bytes.

These manifests have no root-review file yet. The preparer never writes a root approval, archives, or modifies source outputs. The archive wrapper revalidates the full inventory, launch and assessor action receipts, report terminal, and independent root review before it can issue any archive request. It pins the existing shared archive writer by SHA and requires a single full readback proving every member and the complete compressed archive bytes. Archive success remains separate from diagnostic success. No deletion or local offload is implemented.

Run local tests:

```sh
python3 -B -m unittest discover -s evidence/qualification/fault-diagnostic-output-preservation-v1 -p 'test_*.py'
```

Prepare or refresh one fixed inventory with:

```sh
python3 python/record_command.py --why 'Prepare fixed diagnostic inventory for review' -- \
  python3 evidence/qualification/fault-diagnostic-output-preservation-v1/prepare_diagnostic.py --scenario trace_cap
```

Use `--scenario collector_sink_failure` for the other fixed output. No AWS call is part of preparation.
