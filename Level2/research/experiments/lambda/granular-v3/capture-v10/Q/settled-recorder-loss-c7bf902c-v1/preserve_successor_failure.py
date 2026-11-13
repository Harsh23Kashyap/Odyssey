"""Preserve the newly settled failure; no query invocation or recovery permission."""
from pathlib import Path
import base64
import datetime
import gzip
import hashlib
import json
import os
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'python'))
from actions import campaign_lock, run_action, atomic_create_json, digest

ATTEMPT = 'fe924b59-d1c4-4ecc-8051-3074376e1518'
CELL = 'Q18-sf10-m1769-n2-off'
CASE = ROOT / 'Q/settled-recorder-loss-fe924b59-v1'
PROFILE = ['--profile', 'edinburgh-shyam', '--region', 'us-west-1',
           '--cli-connect-timeout', '5', '--cli-read-timeout', '60']


def aws(arguments):
    result = subprocess.run(['aws', *arguments, *PROFILE], capture_output=True, text=True)
    if result.returncode:
        raise RuntimeError(result.stderr[-3000:])
    return json.loads(result.stdout or '{}')


def body(directory):
    CASE.mkdir(exist_ok=False)
    ledger = ROOT / 'evidence/raw/overhead.jsonl'
    before = ledger.stat()
    pairs = []
    cell_rows = []
    dispatch_count = outcome_count = 0
    with ledger.open('rb') as stream:
        for raw in stream:
            row = json.loads(raw)
            dispatch_count += row.get('record_type') == 'DISPATCH'
            outcome_count += row.get('record_type') in ('OUTCOME', 'RESOLUTION')
            if row.get('cell_id') == CELL:
                cell_rows.append(row)
            if row.get('attempt_id') == ATTEMPT:
                pairs.append((raw, row))
    assert len(pairs) == 2 and [p[1]['record_type'] for p in pairs] == ['DISPATCH', 'OUTCOME']
    assert dispatch_count == outcome_count == 999
    dispatch, outcome = [p[1] for p in pairs]
    assert outcome['cohort'] == 'excluded' and outcome['qualification']['benchmark_eligible'] is False
    assert outcome['observation']['failure']['category'] == 'TELEMETRY_EXTENSION_FAILURE'
    index_path = ROOT / outcome['artifact_index_path']
    index = json.loads(index_path.read_bytes())
    verified = []
    with tempfile.TemporaryDirectory(prefix='q18-successor-preservation-') as temporary:
        temporary = Path(temporary)
        for i, artifact in enumerate(index['artifacts']):
            source = artifact['source']
            destination = temporary / ('partial-' + str(i))
            response = aws(['s3api', 'get-object', '--bucket', source['bucket'], '--key', source['key'],
                            '--if-match', source['etag'], str(destination)])
            assert destination.stat().st_size == artifact['bytes'] and digest(destination) == artifact['sha256']
            verified.append({'source': source, 'bytes': artifact['bytes'], 'sha256': artifact['sha256'],
                             'verification': 'DOWNLOADED_FULL_OBJECT_SHA256', 'response': response})
        compressed = temporary / 'overhead-ledger-prefix.jsonl.gz'
        source_hash = hashlib.sha256()
        with ledger.open('rb') as source, compressed.open('wb') as raw_output:
            with gzip.GzipFile(filename='', fileobj=raw_output, mode='wb', compresslevel=5, mtime=0) as target:
                while chunk := source.read(1024 * 1024):
                    source_hash.update(chunk)
                    target.write(chunk)
        after = ledger.stat()
        assert (before.st_ino, before.st_size, before.st_mtime_ns) == (after.st_ino, after.st_size, after.st_mtime_ns)
        compressed_sha = digest(compressed)
        bucket = index['artifacts'][0]['source']['bucket']
        key = ('engineering/settled-recorder-loss-fe924b59-v1/ledger-prefix/' + compressed_sha
               + '/overhead-ledger-prefix.jsonl.gz')
        upload = aws(['s3api', 'put-object', '--bucket', bucket, '--key', key, '--body', str(compressed),
                      '--if-none-match', '*', '--checksum-sha256',
                      base64.b64encode(bytes.fromhex(compressed_sha)).decode(),
                      '--metadata', 'sha256=' + compressed_sha])
        downloaded = temporary / 'verified-ledger.gz'
        get = aws(['s3api', 'get-object', '--bucket', bucket, '--key', key,
                   '--if-match', upload['ETag'], str(downloaded)])
        assert downloaded.stat().st_size == compressed.stat().st_size and digest(downloaded) == compressed_sha
        decoded = hashlib.sha256()
        decoded_bytes = 0
        with gzip.open(downloaded, 'rb') as stream:
            while chunk := stream.read(1024 * 1024):
                decoded.update(chunk)
                decoded_bytes += len(chunk)
        assert decoded.hexdigest() == source_hash.hexdigest() and decoded_bytes == before.st_size
        archived = {'source': {'path': 'evidence/raw/overhead.jsonl', 'bytes': before.st_size,
                               'sha256': source_hash.hexdigest()},
                    'remote': {'bucket': bucket, 'key': key, 'bytes': compressed.stat().st_size,
                               'sha256': compressed_sha, 'version_id': upload.get('VersionId'),
                               'etag': upload['ETag'], 'verification': 'FULL_GET_GZIP_DECODED_SOURCE_SHA256'},
                    'upload_response': upload, 'get_response': get}
    request_id = outcome['platform']['request_id']
    group = '/aws/lambda/' + dispatch['deployment_identity']['function_name']
    start = dispatch['dispatch_started_utc_ns'] // 1_000_000
    logs = aws(['logs', 'filter-log-events', '--log-group-name', group,
                '--filter-pattern', '"' + request_id + '"', '--start-time', str(start - 60_000),
                '--end-time', str(start + 1_200_000), '--max-items', '100'])
    assert any(event['message'].rstrip('\n') == outcome['platform']['raw_report']
               for event in logs.get('events', []))
    report = {'status': 'SETTLED_SUCCESSOR_EXTENSION_CRASH_EVIDENCE_PRESERVED',
              'checked_utc': datetime.datetime.now(datetime.timezone.utc).isoformat(),
              'attempt_id': ATTEMPT, 'cell_id': CELL,
              'dispatch_row_sha256': hashlib.sha256(pairs[0][0]).hexdigest(),
              'outcome_row_sha256': hashlib.sha256(pairs[1][0]).hexdigest(),
              'failure': outcome['observation']['failure'], 'qualification': outcome['qualification'],
              'partial_objects': verified, 'ledger_archive': archived,
              'cloudwatch': {'log_group': group, 'request_id': request_id, 'response': logs},
              'charged_q18_attempts': sum(r['record_type'] == 'DISPATCH' for r in cell_rows),
              'q18_conditioning_successes': 0, 'q18_retained_successes': 0,
              'approved_cell_cap': 9, 'available_slots': 3, 'minimum_new_successes_required': 5,
              'overhead_dispatches_charged': dispatch_count, 'overhead_outcomes': outcome_count,
              'resource_exhaustion_proven_for_extension_crash': False,
              'query_invoked_by_this_action': False, 'dispatch_authorized': False}
    destination = CASE / 'assessment-and-preservation.json'
    atomic_create_json(destination, report)
    return {'status': report['status'], 'artifact_paths': [destination], 'query_invoked': False,
            'dispatch_authorized': False}


if __name__ == '__main__':
    with campaign_lock(ROOT):
        receipt = run_action(ROOT, 'preserve-settled-successor-extension-crash', sys.argv, body,
            inputs=[Path(__file__), ROOT / 'evidence/actions/65e879d1031f406bb8d3dd6b39e815f2/terminal.json'],
            why='Preserve independently verified remote partial objects, the exact stopped ledger and correlated CloudWatch report; do not retry or reclassify the crash.')
        print(json.dumps({'action_id': receipt['action_id'], 'status': receipt['status'], 'result': receipt['result']}))
