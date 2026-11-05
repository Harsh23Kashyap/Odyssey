"""Conditional current-source archive preservation with independent streamed member audit."""
import argparse, base64, hashlib, json, tarfile
from pathlib import Path, PurePosixPath
import boto3
from botocore.config import Config
from botocore.exceptions import ClientError

ACCOUNT = "356764711652"
BUCKET = "harsh-lambda-full-v1-356764711652"
SOURCE = "7b316c7d04ca2a7cc6ae1fe656ec9a4176aff6c481116c3e14ab06d883482e5d"
BUILD = "4dcfc75e032868568a72e37f04247dacb9c52db8e90602a9c08f9483e6725f17"

def digest(path):
    h = hashlib.sha256()
    with path.open('rb') as body:
        for chunk in iter(lambda: body.read(1024**2), b''): h.update(chunk)
    return h.hexdigest()

class ObservedBody:
    def __init__(self, body, limit):
        self.body, self.limit, self.count, self.hash = body, limit, 0, hashlib.sha256()
    def read(self, size=-1):
        chunk = self.body.read(min(1024**2, size) if size >= 0 else 1024**2)
        self.count += len(chunk)
        if self.count > self.limit: raise ValueError('REMOTE_ARCHIVE_OVERSIZE')
        self.hash.update(chunk)
        return chunk

def audit(body, manifest):
    rows = manifest['source_members'] + manifest['control_members']
    expected = {r['archive_member']: r for r in rows}
    if len(expected) != len(rows): raise ValueError('DUPLICATE_MANIFEST_MEMBER')
    seen, raw = set(), 0
    with tarfile.open(fileobj=body, mode='r|gz') as archive:
        for member in archive:
            if member.name not in expected or member.name in seen: raise ValueError('UNEXPECTED_MEMBER')
            row = expected[member.name]
            if not member.isfile() or member.size != row['bytes'] or member.mode != row['mode']:
                raise ValueError('REMOTE_MEMBER_METADATA')
            h = hashlib.sha256(); count = 0
            with archive.extractfile(member) as source:
                for chunk in iter(lambda: source.read(1024**2), b''):
                    count += len(chunk); h.update(chunk)
            if count != row['bytes'] or h.hexdigest() != row['sha256']: raise ValueError('REMOTE_MEMBER_HASH')
            seen.add(member.name); raw += count
    while body.read(1024**2): pass
    if seen != set(expected): raise ValueError('MISSING_REMOTE_MEMBER')
    return {'member_count': len(seen), 'raw_bytes': raw,
            'rows_sha256': manifest['source_rows_sha256'],
            'all_rows_sha256': manifest.get('rows_sha256'), 'all_members_verified': True}

def validate_manifest(manifest):
    source, controls = manifest['source_members'], manifest['control_members']
    if manifest['schema'] != 'current-source-control-archive-manifest-v1': raise ValueError('MANIFEST_SCHEMA')
    if len(source) != 45999 or len(controls) != 2: raise ValueError('MANIFEST_COUNTS')
    encoded = json.dumps(source, sort_keys=True, separators=(',', ':'), ensure_ascii=False).encode()
    if hashlib.sha256(encoded).hexdigest() != manifest['source_rows_sha256']: raise ValueError('SOURCE_ROWS_DIGEST')
    names = set(); raw = 0
    for row in source + controls:
        name = row['archive_member']; parts = PurePosixPath(name).parts
        if not name or name.startswith('/') or any(p in ('', '.', '..') for p in name.split('/')) or '\\' in name or not parts or name in names:
            raise ValueError('UNSAFE_OR_DUPLICATE_MEMBER')
        if row['type'] != 'file' or type(row['mode']) is not int or not 0 <= row['mode'] <= 0o777 or type(row['bytes']) is not int or row['bytes'] < 0:
            raise ValueError('MANIFEST_MEMBER_METADATA')
        if len(row['sha256']) != 64 or any(c not in '0123456789abcdef' for c in row['sha256']): raise ValueError('MANIFEST_MEMBER_SHA')
        names.add(name); raw += row['bytes']
    if raw > 4*1024**3: raise ValueError('MANIFEST_RAW_BOUND')
    if manifest['archive_member_count'] != len(names) or manifest['raw_member_bytes'] != raw or manifest['source_member_count'] != len(source):
        raise ValueError('DECLARED_COUNTS_OR_BYTES')
    ordered = sorted(source + controls, key=lambda row: row['archive_member'])
    canonical = json.dumps(ordered, sort_keys=True, separators=(',', ':'), ensure_ascii=False).encode()
    if manifest['members'] != ordered or hashlib.sha256(canonical).hexdigest() != manifest['rows_sha256']:
        raise ValueError('ALL_ROWS_BINDING')
    if {r['archive_member'] for r in controls} != {'__closure_control__/evidence/source/freeze.json', '__closure_control__/evidence/build/manifest.json'}:
        raise ValueError('CONTROL_MEMBER_SET')
    if any(r['archive_member'] != r['path'] for r in source): raise ValueError('SOURCE_PATH_MAPPING')

def main():
    p = argparse.ArgumentParser(); p.add_argument('--directory', type=Path, required=True)
    args = p.parse_args(); directory = args.directory.resolve()
    archive = directory/'current-source-control.tar.gz'; mp = directory/'manifest-v1.json'
    output = directory/'s3-full-readback-proof-v1.json'
    if output.exists(): raise ValueError('EXISTING_PROOF_REQUIRES_RECONCILIATION')
    if mp.is_symlink() or mp.stat().st_size > 64*1024**2: raise ValueError('MANIFEST_BOUND')
    manifest_sha = digest(mp)
    manifest = json.loads(mp.read_text()); n = archive.stat().st_size; sha = digest(archive)
    validate_manifest(manifest)
    if archive.is_symlink() or not 0 < n <= 1024**3: raise ValueError('LOCAL_ARCHIVE_BOUND')
    # Parent identity bytes must be present as exact archive control members.
    controls = {r['archive_member']: r for r in manifest['control_members']}
    if controls['__closure_control__/evidence/source/freeze.json']['sha256'] != SOURCE or controls['__closure_control__/evidence/build/manifest.json']['sha256'] != BUILD:
        raise ValueError('WRONG_PARENT_IDENTITIES')
    cfg = Config(connect_timeout=5, read_timeout=60, retries={'total_max_attempts': 1})
    session = boto3.Session(profile_name='edinburgh-shyam', region_name='us-west-1')
    who = session.client('sts', config=cfg).get_caller_identity()
    if who['Account'] != ACCOUNT or who['Arn'] != 'arn:aws:iam::356764711652:user/harsh': raise ValueError('WRONG_AWS_IDENTITY')
    s3 = session.client('s3', config=cfg, endpoint_url='https://s3.us-west-1.amazonaws.com')
    key = 'campaigns/lambda-granular-v3-capture-r10/qualification/current-source-control-archive-v1/'+sha+'/current-source-control.tar.gz'
    common = {'Bucket': BUCKET, 'Key': key, 'ExpectedBucketOwner': ACCOUNT}
    put = None
    try: head = s3.head_object(**common)
    except ClientError as exc:
        if exc.response['ResponseMetadata']['HTTPStatusCode'] != 404: raise
        with archive.open('rb') as body:
            put = s3.put_object(**common, Body=body, ContentLength=n, IfNoneMatch='*',
                ChecksumSHA256=base64.b64encode(bytes.fromhex(sha)).decode(), Metadata={'sha256': sha})
        head = s3.head_object(**common)
    if head['ContentLength'] != n: raise ValueError('REMOTE_LENGTH')
    if head.get('VersionId') is not None: common['VersionId'] = head['VersionId']
    response = s3.get_object(**common); body = ObservedBody(response['Body'], n)
    try: members = audit(body, manifest)
    finally: response['Body'].close()
    if body.count != n or body.hash.hexdigest() != sha or response['ETag'] != head['ETag']: raise ValueError('FULL_GET_IDENTITY')
    if digest(archive) != sha or digest(mp) != manifest_sha: raise ValueError('LOCAL_INPUT_CHANGED')
    result = {'schema': 'source-control-full-s3-readback-v1', 'status': 'FULL_REMOTE_ARCHIVE_AND_ALL_MEMBERS_VERIFIED',
        'bucket': BUCKET, 'key': key, 'bytes': n, 'sha256': sha, 'etag': response['ETag'], 'version_id': response.get('VersionId'),
        'get_request_id': response['ResponseMetadata']['RequestId'], 'put_performed': put is not None,
        'full_get': {'bytes': body.count, 'sha256': body.hash.hexdigest()}, 'member_audit': members,
        'manifest_sha256': manifest_sha, 'source_freeze_sha256': SOURCE, 'build_manifest_sha256': BUILD,
        'auditor_sha256': digest(Path(__file__)), 'lambda_invoked': False, 'campaign_admission': False}
    with output.open('x') as f: json.dump(result, f, indent=2, sort_keys=True); f.write('\n')
    print(result['status'], n, members['member_count'])

if __name__ == '__main__': main()
