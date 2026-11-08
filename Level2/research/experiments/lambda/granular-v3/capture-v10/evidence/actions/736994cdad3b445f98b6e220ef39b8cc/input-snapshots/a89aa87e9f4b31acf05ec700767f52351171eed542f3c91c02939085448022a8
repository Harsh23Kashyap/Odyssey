"""Replay saved tiny-query evidence through the production trace auditor."""
import argparse
import hashlib
import json
import os
from pathlib import Path

from helper_capture import audit_target_samples
from trace_reader import inspect


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('native_root', type=Path)
    args = parser.parse_args()
    root = args.native_root.resolve(strict=True)
    if 'sealed-reserve' in root.parts:
        parser.error('reserve access denied')
    fixture = root / 'result/fixture'
    source = fixture / 'evidence.json'
    evidence = json.loads(source.read_text())
    worker = evidence['worker_before_runtime_done']
    if (evidence.get('complete') is not True or evidence.get('used_real_aws_credentials') is not False
            or worker.get('workload') != 'TINY_Q6_SNAPPY_LOCAL_ONLY'
            or worker.get('query_success') is not True or worker.get('correctness_success') is not True):
        raise ValueError('not a completed tiny Q6 fixture')
    trace = root / 'trace-replay'
    trace.mkdir(exist_ok=False)
    uploads = {event['key']: event for event in evidence['s3_events'] if event.get('method') == 'PUT'}
    prefix = evidence['late_receipt']['artifact_prefix']
    def uploaded(name):
        event = uploads[prefix + '/trace/' + name]
        relative = event['body_path'].split('/output/fixture/', 1)[1]
        path = (fixture / relative).resolve(strict=True)
        if not path.is_relative_to(fixture.resolve()) or path.is_symlink():
            raise ValueError('unsafe saved object path')
        with path.open('rb') as stream:
            digest = hashlib.file_digest(stream, 'sha256').hexdigest()
        if digest != event['sha256'] or path.stat().st_size != event['bytes']:
            raise ValueError('saved object identity mismatch')
        return path
    index_path = uploaded('trace-index.json')
    index = json.loads(index_path.read_text())
    os.link(index_path, trace / 'trace-index.json')
    for chunk in index['chunks']:
        name = chunk['filename']
        if Path(name).name != name:
            raise ValueError('unsafe chunk filename')
        os.link(uploaded(name), trace / name)
    audited = inspect(trace)
    resources = audit_target_samples(uploaded('target-process.jsonl'), evidence['late_receipt'])
    required = ('parquet.codec.decompress', 'parquet.values.decode',
                'parquet.batch.decode_to_arrow', 'operator.execute', 'operator.poll')
    if 'input_verification_success' in worker:
        if worker['input_verification_success'] is not True:
            raise ValueError('tiny fixture input verification failed')
        verification = worker.get('input_verification')
        if (not isinstance(verification, list) or len(verification) != 1
                or verification[0].get('success') is not True
                or verification[0].get('checksum_complete') is not True
                or verification[0].get('actual_sha256') != verification[0].get('expected_sha256')
                or verification[0].get('bytes_read') != verification[0].get('expected_size_bytes')):
            raise ValueError('tiny fixture checksum evidence is incomplete or mismatched')
        required += ('input.verify.read', 'input.verify.hash')
    counts = audited.get('boundary_event_counts', {})
    missing = [name for name in required if counts.get(name, 0) == 0]
    result = {'schema_version': 1, 'source_evidence_sha256': hashlib.sha256(source.read_bytes()).hexdigest(),
        'scope': 'Tiny local Q6 correctness and trace coverage, not Lambda performance or TPC-H SF1',
        'complete': audited['complete'] and resources['complete'] and not missing,
        'trace': audited, 'resources': resources, 'missing_required_boundaries': missing,
        'query_success': worker['query_success'], 'correctness_success': worker['correctness_success'],
        'input_rows': worker['input_rows'], 'expected_revenue': worker['expected_revenue']}
    (root / 'query-evidence-audit.json').open('x').write(json.dumps(result, indent=2) + '\n')
    print(json.dumps({'complete': result['complete'], 'events': audited['events'],
                      'missing': missing, 'trace_errors': audited['errors'],
                      'resource_errors': resources['errors']}))
    return 0 if result['complete'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
