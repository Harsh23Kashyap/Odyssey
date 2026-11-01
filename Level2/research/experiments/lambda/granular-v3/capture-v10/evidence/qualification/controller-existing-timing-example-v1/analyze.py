"""Verify one saved controller trace; never run a query or alter its evidence."""
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
ATTEMPT = '00d5ae92-62be-4b21-bfd2-14bf5ec11619'
BASE = ROOT / 'evidence/attempts/calibration/Q3-sf1-m10240-n1' / ATTEMPT
TRACE = BASE / 'controller-timings/54b4f6b81f274fd687f3c40d3fae0ff5'
EPISODE = ROOT / 'evidence/qualification/calibration-v5-cache-pause-independent-assessment-v1/episode-assessment.json'


def reference(path):
    raw = path.read_bytes()
    return {'path': str(path.relative_to(ROOT)), 'bytes': len(raw),
            'sha256': hashlib.sha256(raw).hexdigest()}


def main():
    raw = (TRACE / 'events.jsonl').read_bytes()
    assert raw.endswith(b'\n')
    seal = json.loads((TRACE / 'sealed.json').read_bytes())
    header = json.loads((TRACE / 'started.json').read_bytes())
    assert seal['status'] == 'TIMING_EVENTS_SEALED' and seal['unfinished_scopes'] == 0
    assert seal['events_bytes'] == len(raw)
    assert seal['events_sha256'] == hashlib.sha256(raw).hexdigest()
    assert header['attempt_id'] == ATTEMPT and header['unit'] == 'ns'
    assert header['clock'] == 'time.monotonic_ns'
    rows = [json.loads(line) for line in raw.splitlines()]
    starts, ends, unknown = {}, {}, []
    for row in rows:
        assert row['clock_domain'] == header['clock_domain']
        if row['event'] not in ('STARTED', 'TERMINAL'):
            unknown.append(row)
            continue
        target = starts if row['event'] == 'STARTED' else ends
        assert row['id'] not in target
        target[row['id']] = row
    assert set(starts) == set(ends)
    spans = []
    for ident, start in starts.items():
        end = ends[ident]
        assert start['name'] == end['name']
        assert end['duration_ns'] == end['offset_ns'] - start['offset_ns'] >= 0
        parent = start['parent_id']
        if parent is not None:
            assert parent in starts
            assert starts[parent]['offset_ns'] <= start['offset_ns']
            assert end['offset_ns'] <= ends[parent]['offset_ns']
        spans.append({'id': ident, 'parent_id': parent, 'name': start['name'],
                      'start_offset_ns': start['offset_ns'], 'end_offset_ns': end['offset_ns'],
                      'duration_ns': end['duration_ns'], 'status': end['status']})
    episode = json.loads(EPISODE.read_bytes())
    outcomes = [r for r in episode['outcomes'] if r['attempt_id'] == ATTEMPT]
    assert len(outcomes) == 1
    error = json.loads((BASE / 'controller-error.json').read_bytes())
    assert error['attempt_id'] == ATTEMPT and error['pending'] is False
    result = {'status': 'SAVED_CONTROLLER_TIMING_EXAMPLE_VERIFIED_NOT_NEW_MEASUREMENT',
              'attempt_id': ATTEMPT, 'unit': 'ns', 'clock_domain': header['clock_domain'],
              'inputs': [reference(p) for p in (TRACE / 'events.jsonl', TRACE / 'started.json',
                         TRACE / 'sealed.json', EPISODE, BASE / 'controller-error.json')],
              'analysis_source': reference(Path(__file__)), 'event_count': len(rows),
              'span_count': len(spans), 'unknown_events_preserved': unknown,
              'all_span_pairs_and_durations_verified': True, 'spans': spans,
              'episode_outcome': outcomes[0], 'controller_error': error,
              'semantics': 'Inclusive controller-only intervals can overlap. Never sum all spans. '
                           'This conditioning fetch-only observation is not SQL, decoder or model data.'}
    output = Path(__file__).with_name('example.json')
    with output.open('x') as stream:
        json.dump(result, stream, indent=2, sort_keys=True)
        stream.write('\n')
    print(json.dumps({'output_ref': reference(output), 'event_count': len(rows),
                      'span_count': len(spans), 'status': result['status']}, sort_keys=True))


if __name__ == '__main__':
    main()
