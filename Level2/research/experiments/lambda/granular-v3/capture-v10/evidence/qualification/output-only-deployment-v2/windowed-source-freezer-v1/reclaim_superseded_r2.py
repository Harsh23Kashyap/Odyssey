"""Preserve all superseded r2 bytes locally and on S3 before cache eviction."""
import hashlib
import json
from pathlib import Path
import shutil
import sys
import tarfile

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT / 'python'))
import remote_archive


def sha(path):
    h = hashlib.sha256()
    with path.open('rb') as stream:
        while block := stream.read(1024 * 1024):
            h.update(block)
    return h.hexdigest()


def main():
    import boto3
    from botocore.config import Config
    assert sha(ROOT / 'python/remote_archive.py') == 'b16659fa8def2faccf58c8a4fc039b7cca24f96de4921e66a7aed92494c3a66a'
    base = ROOT / 'evidence/qualification/output-only-deployment-v2'
    source = base / 'source-candidates/archived-r2'
    output = base / 'source-freezes/archived-r2-forensic-cache-r1'
    assert source.is_dir() and not source.is_symlink() and not output.exists()
    output.mkdir()
    files = {}
    for path in sorted(source.rglob('*')):
        assert not path.is_symlink(), path
        if path.is_file():
            files[path.relative_to(source).as_posix()] = dict(bytes=path.stat().st_size, sha256=sha(path))
    assert files and 'SOURCE-CANDIDATE-MANIFEST.json' in files
    inventory = output / 'inventory.json'
    inventory.write_text(json.dumps(files, sort_keys=True, indent=2) + '\n')
    bundle = output / 'source.tar.gz'
    with tarfile.open(bundle, 'x:gz', compresslevel=1) as archive:
        for name in files:
            archive.add(source / name, arcname=name, recursive=False)
    seen = set()
    with tarfile.open(bundle, 'r:gz') as archive:
        for member in archive:
            assert member.isfile() and member.name in files and member.name not in seen
            seen.add(member.name)
            data = archive.extractfile(member).read()
            assert len(data) == files[member.name]['bytes']
            assert hashlib.sha256(data).hexdigest() == files[member.name]['sha256']
    assert seen == set(files)
    config = json.loads((ROOT / 'config/campaign.json').read_bytes())
    assert config['aws']['bucket'] == 'harsh-lambda-full-v1-356764711652'
    session = boto3.Session(profile_name='edinburgh-shyam', region_name='us-west-1')
    assert session.client('sts').get_caller_identity()['Account'] == '356764711652'
    s3 = session.client('s3', config=Config(connect_timeout=10, read_timeout=60, retries={'max_attempts': 2}))
    reference = remote_archive._upload_representation(s3, config, bundle, sha(bundle), bundle.stat().st_size)
    (output / 's3-full-byte-receipt.json').write_text(json.dumps(reference, sort_keys=True, indent=2) + '\n')
    # Recheck the entire live cache after remote verification; never evict a changed tree.
    actual = set()
    for path in source.rglob('*'):
        assert not path.is_symlink(), path
        if path.is_file():
            name = path.relative_to(source).as_posix()
            actual.add(name)
            assert name in files and path.stat().st_size == files[name]['bytes'] and sha(path) == files[name]['sha256']
    assert actual == set(files)
    (output / 'expanded-source-manifest.json').write_bytes((source / 'SOURCE-CANDIDATE-MANIFEST.json').read_bytes())
    shutil.rmtree(source)
    result = dict(status='SUPERSEDED_EXPANDED_CACHE_EVICTED_ALL_BYTES_ARCHIVED', files=len(files),
                  local_archive=str(bundle.relative_to(ROOT)), reference=reference,
                  inventory_sha256=sha(inventory), remote_deleted=False, lambda_invocations=0)
    (output / 'eviction.json').write_text(json.dumps(result, sort_keys=True, indent=2) + '\n')
    print(json.dumps(result, sort_keys=True))


if __name__ == '__main__':
    main()
