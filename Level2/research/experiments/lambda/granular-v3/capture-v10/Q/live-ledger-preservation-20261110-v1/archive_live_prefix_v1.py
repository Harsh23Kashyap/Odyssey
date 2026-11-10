"""Archive exact ledger-input bytes; no Lambda call or live ledger mutation."""
from pathlib import Path
import datetime, gzip, hashlib, json, os, sys, argparse, re
import boto3
from botocore.config import Config
from botocore.exceptions import ClientError

BASE = Path(__file__).resolve().parent
CAP = BASE.parents[1]
parser = argparse.ArgumentParser()
parser.add_argument('--source-proof', required=True)
parser.add_argument('--archive-id', required=True)
args = parser.parse_args()
if re.fullmatch('[a-f0-9]{32}', args.archive_id) is None: raise ValueError('ARCHIVE_ID_INVALID')
proof_path = (BASE / args.source_proof).resolve()
if not proof_path.is_relative_to(BASE.resolve()) or not proof_path.is_file(): raise ValueError('SOURCE_PROOF_PATH_INVALID')
OUT = BASE / 'historical-prefix-archives-v1' / args.archive_id
OUT.mkdir(exist_ok=False)
NOW = lambda: datetime.datetime.now(datetime.timezone.utc).isoformat()

def save(name, value):
    with (OUT / name).open('x') as stream:
        json.dump(value, stream, indent=2, sort_keys=True)
        stream.write('\n'); stream.flush(); os.fsync(stream.fileno())

save('STARTED.json', {'schema_version': 1, 'campaign_id': 'lambda-granular-v3-capture-r10',
    'started_utc': NOW(), 'operation': 'Compress, conditionally archive and full-GET verify immutable ledger prefix',
    'query_invoked': False, 'reserve_access': False})
try:
    if sys.flags.optimize:
        raise RuntimeError('OPTIMIZED_ASSERTIONS_FORBIDDEN')
    source_proof = json.loads(proof_path.read_bytes())
    assert source_proof['action_id'] == args.archive_id
    assert source_proof['kind'] == 'LIVE_APPEND_ONLY_PREFIX_NOT_TERMINAL_BATCH'
    assert source_proof['controller_action_id'] == '644346d0c4bc40359b3128b8053dc86d'
    assert source_proof['batch_complete'] is False
    source = CAP / source_proof['payload_path']
    assert source.is_file() and not source.is_symlink() and source.resolve().is_relative_to(BASE.resolve())
    assert type(source_proof['bytes']) is int and 0 < source_proof['bytes'] <= 256 * 1024 * 1024
    assert source.stat().st_size == source_proof['bytes']
    compressed = OUT / 'overhead-ledger-prefix.jsonl.gz'
    raw_hash = hashlib.sha256(); raw_bytes = 0
    with source.open('rb') as src, compressed.open('xb') as target:
        with gzip.GzipFile(filename='', mode='wb', fileobj=target, mtime=0, compresslevel=6) as zipped:
            while chunk := src.read(1024 * 1024):
                raw_hash.update(chunk); raw_bytes += len(chunk); zipped.write(chunk)
        target.flush(); os.fsync(target.fileno())
    assert raw_hash.hexdigest() == source_proof['sha256'] and raw_bytes == source_proof['bytes']
    decoded_hash = hashlib.sha256(); decoded_bytes = 0
    with gzip.open(compressed, 'rb') as stream:
        while chunk := stream.read(1024 * 1024):
            decoded_bytes += len(chunk)
            assert decoded_bytes <= raw_bytes
            decoded_hash.update(chunk)
    assert decoded_bytes == raw_bytes and decoded_hash.hexdigest() == raw_hash.hexdigest()
    compressed_hash = hashlib.sha256()
    with compressed.open('rb') as stream:
        while chunk := stream.read(1024 * 1024): compressed_hash.update(chunk)
    sha = compressed_hash.hexdigest(); size = compressed.stat().st_size
    cfg = Config(connect_timeout=8, read_timeout=30, retries={'max_attempts': 2})
    session = boto3.Session(profile_name='edinburgh-shyam', region_name='us-west-1')
    assert session.client('sts', config=cfg).get_caller_identity()['Account'] == '356764711652'
    bucket = 'harsh-lambda-full-v1-356764711652'
    key = 'campaigns/lambda-granular-v3-capture-r10/engineering/live-ledger-preservation-20261110-v1/ledger-prefix/' + sha + '/overhead-ledger-prefix.jsonl.gz'
    s3 = session.client('s3', config=cfg)
    save('upload-started.json', {'schema_version': 1, 'started_utc': NOW(), 'bucket': bucket,
        'key': key, 'bytes': size, 'sha256': sha, 'source_bytes': raw_bytes,
        'source_sha256': raw_hash.hexdigest(), 'conditional_write': 'IfNoneMatch=*'})
    try:
        with compressed.open('rb') as stream:
            response = s3.put_object(Bucket=bucket, Key=key, Body=stream, ContentLength=size,
                ContentType='application/gzip', IfNoneMatch='*',
                Metadata={'sha256': sha, 'source-sha256': raw_hash.hexdigest()})
        put_status = 'CREATED_CONDITIONALLY'
    except ClientError as error:
        if error.response.get('ResponseMetadata', {}).get('HTTPStatusCode') != 412: raise
        response = {}; put_status = 'EXISTING_OBJECT_REQUIRES_FULL_READBACK'
    get_args = {'Bucket': bucket, 'Key': key}
    if response.get('VersionId') is not None: get_args['VersionId'] = response['VersionId']
    remote = s3.get_object(**get_args); body = remote['Body']; remote_hash = hashlib.sha256(); count = 0
    try:
        while chunk := body.read(1024 * 1024):
            count += len(chunk); assert count <= size; remote_hash.update(chunk)
    finally: body.close()
    assert count == size and remote_hash.hexdigest() == sha
    result = {'schema_version': 1, 'campaign_id': 'lambda-granular-v3-capture-r10',
        'status': 'IMMUTABLE_LEDGER_PREFIX_ARCHIVED_AND_FULL_GET_SHA_VERIFIED', 'finished_utc': NOW(),
        'source_proof_ref': {'path': str(proof_path.relative_to(CAP)), 'sha256': hashlib.sha256(proof_path.read_bytes()).hexdigest()},
        'source_ref': {'path': str(source.relative_to(CAP)), 'bytes': raw_bytes, 'sha256': raw_hash.hexdigest()},
        'compressed_ref': {'path': str(compressed.relative_to(CAP)), 'bytes': size, 'sha256': sha},
        'remote_ref': {'bucket': bucket, 'key': key, 'bytes': count, 'sha256': remote_hash.hexdigest(),
            'etag': remote.get('ETag'), 'version_id': remote.get('VersionId'), 'verification': 'DOWNLOADED_FULL_OBJECT_SHA256'},
        'put_status': put_status, 'local_decode_verification': 'FULL_DECOMPRESSED_BYTES_SHA256_MATCH',
        'gzip_mtime': 0, 'query_invoked': False, 'live_ledger_mutated': False, 'reserve_access': False,
        'scope': 'One exact live append-only overhead ledger prefix; pending attempts remain pending. Not a terminal batch or full campaign closure.'}
    save('result.json', result)
    print(json.dumps(result))
except BaseException as error:
    save('failed.json', {'schema_version': 1, 'finished_utc': NOW(), 'status': 'FAILED',
        'error_type': type(error).__name__, 'error': str(error), 'query_invoked': False})
    raise
