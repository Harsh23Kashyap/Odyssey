"""Archive the exact windowed source bundle using the existing verified S3 path."""
import hashlib
import json
from pathlib import Path
import sys

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT / 'python'))
import remote_archive


def main():
    import boto3
    from botocore.config import Config
    assert hashlib.sha256((ROOT / 'python/remote_archive.py').read_bytes()).hexdigest() == 'b16659fa8def2faccf58c8a4fc039b7cca24f96de4921e66a7aed92494c3a66a'
    directory = ROOT / 'evidence/qualification/output-only-deployment-v2/source-freezes/output-digest-windowed-r1'
    destination = directory / 'source-bundle-s3-receipt.json'
    assert not destination.exists(), 'Receipt exists; inspect it instead of overwriting'
    freeze_path = directory / 'freeze.json'
    freeze = json.loads(freeze_path.read_bytes())
    assert freeze['source_candidate_manifest_sha256'] == 'a796dff3405a03e1bb96571604716621f306135f97da89aa98d93b5a7c4b1482'
    bundle = ROOT / freeze['source_bundle']['path']
    raw_sha = hashlib.sha256(bundle.read_bytes()).hexdigest()
    assert raw_sha == freeze['source_bundle']['sha256'] == '8d44975349c701b17da3c29cbd124c5e0f2c96b21e9ea0d896d7ab25d04cc96e'
    assert bundle.stat().st_size == freeze['source_bundle']['bytes'] == 90007993
    config = json.loads((ROOT / 'config/campaign.json').read_bytes())
    assert config['aws']['bucket'] == 'harsh-lambda-full-v1-356764711652'
    session = boto3.Session(profile_name='edinburgh-shyam', region_name='us-west-1')
    assert session.client('sts').get_caller_identity()['Account'] == '356764711652'
    s3 = session.client('s3', config=Config(connect_timeout=10, read_timeout=60, retries={'max_attempts': 2}))
    reference = remote_archive._upload_representation(s3, config, bundle, raw_sha, bundle.stat().st_size)
    receipt = dict(status='SOURCE_BUNDLE_S3_FULL_BYTES_VERIFIED', reference=reference,
                   freeze_sha256=hashlib.sha256(freeze_path.read_bytes()).hexdigest(),
                   source_candidate_manifest_sha256=freeze['source_candidate_manifest_sha256'],
                   lambda_invocations=0)
    with destination.open('x') as stream:
        json.dump(receipt, stream, sort_keys=True, indent=2)
        stream.write('\n')
    print(json.dumps(receipt, sort_keys=True))


if __name__ == '__main__':
    main()
