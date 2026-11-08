"""Verify one existing diagnostic bundle remotely; never remove local evidence."""
import hashlib
import json
import os
import stat
import time
from pathlib import Path
import boto3
from botocore.config import Config

root = Path(__file__).resolve().parents[1]
base = root / 'evidence/qualification/memory-probe/candidate-helper-retest-x86-v2'
receipt_path = base / 'archive-v2-upload-v1/archive-receipt.json'
receipt_raw = receipt_path.read_bytes()
assert hashlib.sha256(receipt_raw).hexdigest() == '357d664c687404bd1739f1565905bc5047013398cb74aa7a01e40098d101de4a'
receipt = json.loads(receipt_raw)
row = next(r for r in receipt['run_evidence_items'] if r['name'] == 'guest-results.tar.gz')
assert row['bytes'] == 78237051 and row['full_get_sha256_verified'] is True
assert row['sha256'] == '470cb2f7cf815fa2b0e126e28e596adfa8572ee741897e0ccfde906fe4dd7dcb'
assert row['s3_key'].startswith('campaigns/lambda-granular-v3-capture-r10/qualification-host/candidate-helper-retest-x86-v2/')
path = root / row['local_path']
current = root
for part in Path(row['local_path']).parts:
    current /= part
    assert not current.is_symlink()
st = path.stat()
assert stat.S_ISREG(st.st_mode) and st.st_size == row['bytes'] and st.st_nlink == 1
with path.open('rb') as stream: assert hashlib.file_digest(stream, 'sha256').hexdigest() == row['sha256']
out = root / 'Q/candidate-diagnostic-remote-verification-v3'
out.mkdir(exist_ok=False)
def save(name, data):
    with (out / name).open('x') as stream:
        json.dump(data, stream, indent=2); stream.write('\n'); stream.flush(); os.fsync(stream.fileno())
    fd = os.open(out, os.O_RDONLY); os.fsync(fd); os.close(fd)
forecast = {'max_get_calls': 1, 'max_bytes': row['bytes'], 'max_sdk_attempts': 1, 'max_elapsed_seconds': 600,
            'cost_upper_usd': 0.02, 'large_local_payload_writes': False,
            'put_invoke_deploy_delete_reserve_calls': 0}
save('forecast.json', forecast)
save('started.json', {'status': 'STARTED', 'utc_ns': time.time_ns(), 'source_receipt_sha256': hashlib.sha256(receipt_raw).hexdigest(), 'object': row, 'forecast': forecast})
start = time.monotonic_ns()
try:
    client = boto3.Session(profile_name='edinburgh-shyam', region_name='us-west-1').client(
        's3', config=Config(connect_timeout=10, read_timeout=30, retries={'total_max_attempts': 1}))
    response = client.get_object(Bucket=receipt['s3_bucket'], Key=row['s3_key'])
    assert response['ResponseMetadata']['HTTPStatusCode'] == 200
    assert response['ContentLength'] == row['bytes']
    save('response.json', {'request_id': response['ResponseMetadata']['RequestId'], 'etag': response['ETag'], 'bytes': response['ContentLength'], 'http_status': 200})
    sha = hashlib.sha256(); count = 0
    with response['Body'] as body:
        while chunk := body.read(1024**2):
            count += len(chunk); assert count <= row['bytes']
            sha.update(chunk)
            if count % (8 * 1024**2) == 0:
                with (out / 'progress.jsonl').open('a') as progress:
                    progress.write(json.dumps({'bytes_read': count, 'elapsed_ns': time.monotonic_ns() - start, 'bytes_read': locals().get('count')}) + '\n'); progress.flush(); os.fsync(progress.fileno())
            assert time.monotonic_ns() - start < 600_000_000_000
    assert count == row['bytes'] and sha.hexdigest() == row['sha256']
    after = path.stat()
    assert (st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns) == (after.st_dev, after.st_ino, after.st_size, after.st_mtime_ns)
    result = {'status': 'EXACT_DIAGNOSTIC_BUNDLE_FULL_GET_VERIFIED_LOCAL_COPY_RETAINED',
              'bucket': receipt['s3_bucket'], 'key': row['s3_key'], 'bytes': count, 'sha256': sha.hexdigest(),
              'etag': response['ETag'], 'version_id': response.get('VersionId'),
              'request_id': response['ResponseMetadata']['RequestId'],
              'http_status': 200, 'full_get_sha256_verified': True,
              'elapsed_ns': time.monotonic_ns() - start,
              'local_path': row['local_path'], 'local_copy_removed': False,
              'classification': receipt['classification'],
              'local_preimage': {'device': st.st_dev, 'inode': st.st_ino, 'bytes': st.st_size,
                  'mtime_ns': st.st_mtime_ns, 'mode': stat.S_IMODE(st.st_mode), 'uid': st.st_uid, 'gid': st.st_gid},
              'restore': 'GET the exact key with IfMatch etag; verify bytes and SHA before atomic restoration at local_path.',
              'aws_calls': {'get': 1, 'put': 0, 'invoke': 0, 'deploy': 0, 'delete': 0, 'reserve': 0}}
    save('terminal.json', result); print(json.dumps(result))
except BaseException as error:
    save('terminal.json', {'status': 'FAILED_LOCAL_COPY_RETAINED', 'error_type': type(error).__name__, 'error': str(error), 'elapsed_ns': time.monotonic_ns() - start, 'bytes_read': locals().get('count')})
    raise
