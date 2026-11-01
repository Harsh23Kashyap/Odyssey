"""Extract a page walkthrough from a complete saved local fixture trace."""
import collections
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / 'python'))
from trace_reader import events

FIXTURE = ROOT / 'evidence/actions/c35b1af9c68f4f9a9d311c1c2bb9955c/fixtures/granular-source-qualification-8133-02369787-aad5-4c74-84da-2314cedb6f53'
DIRECTORY = FIXTURE / 'trace-snappy-true'


def reference(path):
    raw = path.read_bytes()
    return {'path': str(path.relative_to(ROOT)), 'bytes': len(raw),
            'sha256': hashlib.sha256(raw).hexdigest()}


def safe_integers(value):
    if isinstance(value, dict):
        return {key: safe_integers(item) for key, item in value.items()}
    if isinstance(value, list):
        return [safe_integers(item) for item in value]
    if type(value) is int and abs(value) > 2**53 - 1:
        return str(value)
    return value


def main():
    index = json.loads((DIRECTORY / 'trace-index.json').read_bytes())
    shape = json.loads((FIXTURE / 'shape-snappy.json').read_bytes())
    assert shape['codec'] == 'SNAPPY'
    # Exhaust the generator: its chunk SHA/length/count checks run at chunk EOF.
    rows = list(events(DIRECTORY, index))
    assert index['complete'] is True
    assert len(rows) == index['written_events'] == index['attempted_events']
    pages = collections.defaultdict(list)
    for row in rows:
        if row['page_id'] is not None:
            pages[row['page_id']].append(row)
    selected = None
    for page, page_rows in pages.items():
        ends = {row['boundary'] for row in page_rows if row['kind'] == 2}
        if {'parquet.codec.decompress', 'parquet.values.decode'} <= ends:
            selected = (page, page_rows)
            break
    assert selected is not None
    page, page_rows = selected
    starts = {row['span_id']: row for row in page_rows if row['kind'] == 1}
    spans = []
    for row in page_rows:
        if row['kind'] != 2:
            continue
        start = starts[row['span_id']]
        assert start['boundary'] == row['boundary']
        assert start['parent_span_id'] == row['parent_span_id']
        assert start['thread_id'] == row['thread_id']
        assert start['offset_ns'] <= row['offset_ns'] and row['duration_ns'] >= 0
        spans.append({'boundary': row['boundary'], 'span_id': row['span_id'],
                      'parent_span_id': row['parent_span_id'],
                      'duration_ns': row['duration_ns'], 'thread_cpu_ns': row['thread_cpu_ns']})
    result = {'status': 'SAVED_LOCAL_PARQUET_PAGE_EXAMPLE_NOT_LAMBDA_OR_NEW_QUERY',
              'integer_encoding': 'Integers outside JavaScript exact range use decimal strings.',
              'reader_ref': reference(ROOT / 'python/trace_reader.py'),
              'analysis_source': reference(Path(__file__)),
              'index_ref': reference(DIRECTORY / 'trace-index.json'),
              'shape_ref': reference(FIXTURE / 'shape-snappy.json'),
              'full_trace_events_verified': len(rows), 'full_chunk_sha_size_counts_verified': True,
              'page_id': page, 'codec': shape['codec'], 'fixture_shape': shape,
              'selected_page_event_count': len(page_rows), 'selected_page_events': page_rows,
              'direct_span_values': spans,
              'semantics': 'Use recorded duration_ns for native span duration. Event-offset differences '
                           'include different recorder checkpoints and must not replace it. Codec time '
                           'is nested in page setup; counters are not zero-time measurements. '
                           'This tiny local qualification fixture is not production throughput evidence.'}
    output = Path(__file__).with_name('example.json')
    with output.open('x') as stream:
        json.dump(safe_integers(result), stream, indent=2, sort_keys=True)
        stream.write('\n')
    print(json.dumps({'output_ref': reference(output), 'full_events': len(rows),
                      'selected_page': page, 'selected_events': len(page_rows)}, sort_keys=True))


if __name__ == '__main__':
    main()
