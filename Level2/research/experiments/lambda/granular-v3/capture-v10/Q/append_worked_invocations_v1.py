"""Publish reviewed examples after independently validating exact source rows."""
import hashlib
import json
import os
from pathlib import Path

root = Path(__file__).resolve().parents[1]
base = root / 'Q/calibration-invocation-brief-v1'
examples = []
for filename, block in [('transfer-only-brief-v2.json', 'calibration'), ('current-generation-query-brief.json', 'readiness')]:
    document = json.loads((base / filename).read_text())
    binding = document['source_outcome_row']
    with (root / 'evidence/raw' / (block + '.jsonl')).open('rb') as stream:
        stream.seek(binding['byte_offset']); raw = stream.read(binding['byte_length'])
    assert hashlib.sha256(raw).hexdigest() == binding['row_sha256']
    outcome = json.loads(raw)
    assert outcome['record_type'] == 'OUTCOME' and outcome['attempt_id'] == document['attempt_id']
    assert outcome['qualification']['benchmark_eligible'] is True
    examples.append(document)
transfer, query = examples
assert transfer['request_mode'] == 'fetch_only' and transfer['cohort'] == 'conditioning'
assert query['deployment_identity']['function_name'] == 'harsh-lambda-granular-v3-r10-g99a0fdc081f4-2731cf75-m10240'
assert query['deployment_identity']['package_sha256'] == 'abb21034d154c6129e7dd73bfd63cc4e29f4f91759c0ac7245ac3daa375d1aad'
joins = sorted(query['native_join_metrics'], key=lambda value: value['node_id'])
assert [value['node_id'] for value in joins] == [4, 6]
marker = '### Worked transfer and current-worker SQL invocations, 8 November 2026'
journal = root.parent / 'ENGINEERING-JOURNAL.md'
with journal.open() as stream:
    assert not any(marker in line for line in stream)
lines = ['\n\n' + marker, '',
    'These are individual measured examples for explaining the system, not model-validation results or averages. The transfer sample is conditioning data; the SQL sample is readiness data. They differ in scale, memory and request mode, so their timing difference is not a controlled memory comparison.', '',
    '**Transfer-only example.** Attempt `6867904d-a8cd-4d5f-b978-3d69b854713d`, `Q3-sf10-m1769-n1`, selects the Q3 table footprint but its request mode is `fetch_only`. SQL planning, execution, joins and decompression are NOT_APPLICABLE for that request. The application-future handler wall boundary is 61,773,080,005 ns.', '',
    '| Disjoint outer stage | Recorded ns | Seconds |', '|---|---:|---:|']
for name in ('fetch_ns', 'input_verify_ns', 'other_sequential_ns', 'cleanup_ns', 'finalization_suffix_ns'):
    value = transfer['application_stage_ns'][name]
    lines.append(f'| `{name}` | {value:,} | {value / 1e9:.6f} |')
assert sum(transfer['application_stage_ns'][key] for key in ('fetch_ns', 'input_verify_ns', 'other_sequential_ns', 'cleanup_ns', 'finalization_suffix_ns')) == transfer['application_stage_ns']['handler_ns']
lines += ['', 'Those five disjoint stages sum exactly to this handler boundary. The 66,053,605,833 ns controller round trip is a different boundary and clock domain; it is not an additional handler stage.', '',
    '**Actual SQL example on the current native worker.** Readiness attempt `3772403c-53a1-45b0-a022-eaa56a94a849`, `Q3-sf2-m10240-n1`, executed SQL through generation `g99a0fdc081f4-2731cf75`. The ledger records query correctness, trace completeness, archive completeness and eligibility as true. Its application-future handler wall time is 13,720,653,631 ns; selected stages include S3 fetch 8,757,123,025 ns, input verification 2,698,071,705 ns, planning 173,543,676 ns and query collection 1,699,542,713 ns. This selected list is not the full additive handler partition.', '',
    '| HashJoinExec node | Build-input rows | Native input_rows | Output rows | Native build_time ns | Native join_time ns | Native elapsed_compute ns |',
    '|---|---:|---:|---:|---:|---:|---:|']
for join in joins:
    metric = join['metrics']
    keys = ('build_input_rows', 'input_rows', 'output_rows', 'build_time', 'join_time', 'elapsed_compute')
    assert all(metric[key]['availability'] == 'MEASURED' for key in keys)
    values = [int(metric[key]['value']) for key in keys]
    lines.append('| ' + str(join['node_id']) + ' | ' + ' | '.join(f'{value:,}' for value in values) + ' |')
lines += ['', 'These native timers are retained under their original names. They are elapsed measures that may contain nested or overlapping work, not operating-system CPU measurements. Do not add them to obtain query wall time or interpret their ratio to query wall time as CPU utilization. Both nodes report one partition. The captured metric summary does not explicitly identify the probe-side input; no probe-side name is invented. Native build_mem_used gauges remain available in the raw summary, but this worked table does not relabel their unresolved native units.', '',
    'The trace-audit artifact for this readiness example records completeness; it does not itself carry a full-GET status field. Archive-completeness and full object verification must be traced through their separate receipts rather than inferred from that omitted field.', '',
    '[Transfer source-row binding and evidence references](capture-v10/Q/calibration-invocation-brief-v1/transfer-only-brief-v2.json) and [current-worker query source-row binding and evidence references](capture-v10/Q/calibration-invocation-brief-v1/current-generation-query-brief.json) preserve exact ledger offsets, byte lengths and row SHA-256 values. Those remain stable as the ledgers append. Earlier drafts using a historical worker or treating transfer-only execution as missing query metrics are superseded by these reviewed examples.', '',
    'A directly traced Parquet codec/page example and a worked fitted prediction remain pending. No discovery fitting, confirmation analysis or reserve inspection was performed for these examples.', '']
with journal.open('a') as stream:
    stream.write('\n'.join(lines)); stream.flush(); os.fsync(stream.fileno())
print(json.dumps({'status': 'REVIEWED_WORKED_INVOCATIONS_APPENDED', 'examples': 2, 'raw_data_changed': False}))
