"""Preserve five already round-trip-verified VM archives with S3 service SHA256.

Single PutObject only; no deletion, Lambda invocation, or benchmark mutation.
This is service-verified FULL_OBJECT SHA256, not an independent GET verification.
"""
import argparse
import base64
import hashlib
import json
import os
from pathlib import Path
import tempfile

CAPTURE = Path(__file__).resolve().parents[3]
STORE = CAPTURE / 'evidence/build/inactive-vm-local-archives-r1'
BUCKET = 'harsh-lambda-full-v1-356764711652'


def sha(path):
    h = hashlib.sha256()
    with path.open('rb') as f:
        for data in iter(lambda: f.read(1024 * 1024), b''):
            h.update(data)
    return h.hexdigest()


def save(path, data):
    fd, temporary = tempfile.mkstemp(dir=path.parent, prefix='.receipt-')
    try:
        with os.fdopen(fd, 'w') as f:
            json.dump(data, f, indent=2, sort_keys=True)
            f.write('\n')
            f.flush()
            os.fsync(f.fileno())
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def verify_head(head, row):
    expected = base64.b64encode(bytes.fromhex(row['archive_sha256'])).decode()
    if (head.get('ChecksumSHA256') != expected
            or head.get('ChecksumType') != 'FULL_OBJECT'
            or head.get('ContentLength') != row['archive_bytes']):
        raise ValueError('S3_SERVICE_FULL_OBJECT_SHA256_OR_LENGTH_MISMATCH')


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--execute', action='store_true')
    args = parser.parse_args()
    manifest = STORE / 'archive-result.json'
    rows = json.loads(manifest.read_text())['files']
    if len(rows) != 5:
        raise ValueError('EXPECTED_EXACTLY_FIVE_ARCHIVES')
    for row in rows:
        p = CAPTURE / row['archive_path']
        if p.parent != STORE or p.is_symlink() or not p.is_file():
            raise ValueError('NONREGULAR_OR_UNEXPECTED_ARCHIVE')
        if not 0 < p.stat().st_size == row['archive_bytes'] < 5_000_000_000:
            raise ValueError('ARCHIVE_SIZE')
        if sha(p) != row['archive_sha256']:
            raise ValueError('LOCAL_ARCHIVE_SHA256')
    print(json.dumps({'files': 5, 'bytes': sum(r['archive_bytes'] for r in rows),
                      'manifest_sha256': sha(manifest), 'deletion': False}), flush=True)
    if not args.execute:
        return
    import boto3
    from botocore.config import Config
    from botocore.exceptions import ClientError
    session = boto3.Session(profile_name='edinburgh-shyam', region_name='us-west-1')
    config = Config(connect_timeout=10, read_timeout=120, retries={'total_max_attempts': 2})
    identity = session.client('sts', config=config).get_caller_identity()
    if identity['Account'] != '356764711652' or not identity['Arn'].endswith(':user/harsh'):
        raise ValueError('AWS_IDENTITY')
    s3 = session.client('s3', config=config)
    for row in rows:
        p = CAPTURE / row['archive_path']
        checksum = base64.b64encode(bytes.fromhex(row['archive_sha256'])).decode()
        key = 'campaigns/lambda-granular-v3-capture-r10/local-cache/objects/' + row['archive_sha256']
        print('START ' + p.name, flush=True)
        try:
            head = s3.head_object(Bucket=BUCKET, Key=key, ChecksumMode='ENABLED')
        except ClientError as e:
            if str(e.response['Error']['Code']) not in ('404', 'NoSuchKey', 'NotFound'):
                raise
            with p.open('rb') as f:
                response = s3.put_object(Bucket=BUCKET, Key=key, Body=f,
                                         ContentLength=row['archive_bytes'],
                                         ChecksumAlgorithm='SHA256', ChecksumSHA256=checksum,
                                         IfNoneMatch='*')
            save(p.with_name(p.name + '.put-receipt.json'), response)
            head = s3.head_object(Bucket=BUCKET, Key=key, ChecksumMode='ENABLED')
        verify_head(head, row)
        if sha(p) != row['archive_sha256']:
            raise ValueError('LOCAL_CHANGED_DURING_UPLOAD')
        receipt = {'status': 'S3_SERVICE_FULL_OBJECT_SHA256_VERIFIED',
                   'independent_download_verification': False, 'bucket': BUCKET, 'key': key,
                   'version_id': head.get('VersionId'), 'etag': head['ETag'],
                   'sha256': row['archive_sha256'], 'bytes': row['archive_bytes'],
                   'checksum_type': head['ChecksumType'], 'service_sha256_base64': head['ChecksumSHA256'],
                   'head_request_id': head['ResponseMetadata']['RequestId'],
                   'original_image': row, 'local_archive_retained': True,
                   'source_manifest_sha256': sha(manifest)}
        save(p.with_name(p.name + '.s3-service-receipt.json'), receipt)
        print('VERIFIED ' + p.name, flush=True)


if __name__ == '__main__':
    main()
