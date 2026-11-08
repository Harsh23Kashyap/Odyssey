"""Independently recheck retrieved bytes and page events, then append the example."""
import hashlib
import importlib.util
import json
import os
from pathlib import Path

root = Path(__file__).resolve().parents[1]
base = root / 'Q/parquet-codec-example-v1'
example_raw = (base / 'worked-example-v2.json').read_bytes()
assert hashlib.sha256(example_raw).hexdigest() == '41d1853f2fb9350056d144c0ae56da8a9c3f8ba84409225b2526d604f02fcd71'
example = json.loads(example_raw)
assert example['status'] == 'VERIFIED_REAL_PARQUET_PAGE_CODEC_EXAMPLE'
for ref in example['refs']:
    path = root / ref['path']
    with path.open('rb') as stream:
        assert hashlib.file_digest(stream, 'sha256').hexdigest() == ref['sha256']
    assert path.stat().st_size == ref['bytes']
run = base / 'runs-second-v2/5216c78c6d9a4720b940b33b60cec143'
receipts = json.loads((run / 'get-receipts-v2.json').read_text())['gets']
assert len(receipts) == 2 and sum(row['bytes'] for row in receipts) == 6202256
for row in receipts:
    path = root / row['local_path']
    assert row['http_status'] == 200 and row['sdk_attempts'] == 1 and path.stat().st_size == row['bytes']
    with path.open('rb') as stream:
        assert hashlib.file_digest(stream, 'sha256').hexdigest() == row['sha256']
reader_path = root / 'python/trace_reader.py'
spec = importlib.util.spec_from_file_location('pinned_page_reader', reader_path)
reader = importlib.util.module_from_spec(spec)
spec.loader.exec_module(reader)
assembled = run / 'assembled'
index = json.loads((assembled / 'trace-index.json').read_text())
identity = example['sample']['trace_identity']
events = [event for event in reader.events(assembled, index)
          if all(event[key] == value for key, value in identity.items())]
codec = [event for event in events if event['boundary'] == 'parquet.codec.decompress' and event['kind'] == 2]
assert len(codec) == 1 and codec[0]['duration_ns'] == 9257
assert any(event['kind'] == 1 and event['span_id'] == codec[0]['span_id'] for event in events)
for boundary in ('parquet.codec.bytes', 'parquet.page.sizes'):
    counters = [event for event in events if event['boundary'] == boundary and event['kind'] == 4]
    assert len(counters) == 1 and (counters[0]['value_a'], counters[0]['value_b']) == (37727, 37721)
decoded = [event for event in events if event['boundary'] == 'parquet.values.requested_produced' and event['kind'] == 4]
value_spans = [event for event in events if event['boundary'] == 'parquet.values.decode' and event['kind'] == 2]
assert any(event['duration_ns'] == 13764 for event in value_spans)
summary = {'status': 'ROOT_INDEPENDENT_PAGE_EVENT_REVIEW_PASSED', 'identity': identity,
           'codec_spans': len(codec), 'observed_values_decode_spans': len(value_spans),
           'observed_values_requested_produced': [{'requested': e['value_a'], 'produced': e['value_b']} for e in decoded],
           'sample_events': events, 'new_cloud_calls': False}
with (base / 'root-page-review-v1.json').open('x') as stream:
    json.dump(summary, stream, sort_keys=True, indent=2); stream.flush(); os.fsync(stream.fileno())
marker = '### Real traced Parquet page: compressed input, codec and values decode'
journal = root.parent / 'ENGINEERING-JOURNAL.md'
with journal.open() as stream:
    assert not any(marker in line for line in stream)
note = f'''\n\n{marker}

This is a selected page from current-worker readiness attempt `3772403c-53a1-45b0-a022-eaa56a94a849` (Q3, SF2, 10,240 MB, one partition), not a campaign average or model-validation result. Root independently rehashed both retrieved chunks and all cited local evidence, decoded the same page through the pinned trace reader, and matched its codec begin/end span and byte counters.

| Field | Recorded value |
|---|---|
| File / column | `lineitem.parquet` / `l_orderkey` (`INT64`) |
| Row group / recorded page ID | 91 / 114992 |
| Column codec registry | SNAPPY |
| Compressed page payload / codec input | 37,727 bytes |
| Expected uncompressed page payload / codec output size | 37,721 bytes |
| Codec elapsed span | 9,257 ns |
| One recorded values-decode elapsed span | 13,764 ns |
| Header / payload offsets | 412,283,774 / 412,283,797 |

The codec label comes from the captured column metadata registry. Page-size and codec-byte counters share the exact file/row-group/column/page identity and agree. The pinned Parquet source records the expected decompressed size before the codec call, then checks the returned buffer length against the page header; the later values-decode events and successful query provide the corresponding successful-consumption evidence. This distinguishes the counter's direct meaning from a separately instrumented output-length counter. A compressed payload can be slightly larger than its uncompressed form; the recorded sizes are retained without forcing a ratio below one.

These are elapsed spans, not operating-system CPU time. Nanosecond storage does not imply nanosecond accuracy. The 13,764 ns value is one decoder-call span rather than an assumed total for the page. The selected page has {len(value_spans)} observed values-decode end spans in the retrieved evidence; their exact counters and events are retained in [the independent page review](capture-v10/Q/parquet-codec-example-v1/root-page-review-v1.json). Produced-value counters describe physical values decoded and are not relabeled as Arrow output rows. The native page-type code is kept raw rather than interpreted without a source enum mapping.

Only four S3 GETs totaling 8,983,248 bytes were used across the initial and final bounded selections; the first selection contained no Parquet events and its negative result remains preserved. Both final full-object reads matched the recorded ETags, lengths and SHA-256 values with one SDK attempt each. The saved tariff forecast bounds retrieval cost at $0.000754727. No Lambda invocation, model fit, original-data edit or reserve access was performed for this example.

[Source-bound example and retrieval references](capture-v10/Q/parquet-codec-example-v1/worked-example-v2.json) and the root review retain numeric IDs, source hook paths, exact chunk identities, original outcome-row binding and unrounded values. This example demonstrates one directly captured codec operation; it is not a claim that nested codec and decoder timers add to query wall time.\n'''
with journal.open('a') as stream:
    stream.write(note); stream.flush(); os.fsync(stream.fileno())
print(json.dumps({'status': 'VERIFIED_PAGE_EXAMPLE_APPENDED', 'page_id': identity['page_id'],
                  'values_decode_spans': len(value_spans), 'value_counters': len(decoded)}))
