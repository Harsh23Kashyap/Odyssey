"""Recover two immutable accepted-readiness auditor documents; never invoke compute."""
import hashlib
import json
from pathlib import Path
from datetime import datetime, timezone
import boto3
from botocore.config import Config

HERE = Path(__file__).resolve().parent
BUCKET = 'harsh-lambda-full-v1-356764711652'
PREFIX = 'campaigns/lambda-granular-v3-capture-r10/auditor-sessions/v1/f0e89cfc-79c2-471a-90af-89be00548fb3'
OBJECTS = (
    ('jobs/job-00000000.json', 'job-00000000.json', 72373,
     '12a867464799c4485f5c034457082c58b08cd7c0fe4eb6c807cab511aec52547'),
    ('results/job-00000000.json', 'result-00000000.json', 148948,
     '51973ada5990bb6f61de22aecb57ea88cdd1a8aa3c41ba253d6eac264641e7f1'),
)

def main():
    destination = HERE/'objects-r1'
    destination.mkdir(exist_ok=False)
    session = boto3.Session(profile_name='edinburgh-shyam', region_name='us-west-1')
    cfg = Config(connect_timeout=10, read_timeout=30, retries={'total_max_attempts': 2})
    sts = session.client('sts', config=cfg)
    identity = sts.get_caller_identity()
    if identity['Account'] != '356764711652' or not identity['Arn'].endswith(':user/harsh'):
        raise ValueError('UNEXPECTED_AWS_IDENTITY')
    s3 = session.client('s3', config=cfg)
    records = []
    for suffix, filename, length, expected in OBJECTS:
        key = PREFIX+'/'+suffix
        response = s3.get_object(Bucket=BUCKET, Key=key)
        try:
            data = response['Body'].read(length+1)
        finally:
            response['Body'].close()
        if len(data) != length or response['ContentLength'] != length:
            raise ValueError('NATIVE_DOCUMENT_SIZE_MISMATCH:'+suffix)
        if hashlib.sha256(data).hexdigest() != expected:
            raise ValueError('NATIVE_DOCUMENT_SHA_MISMATCH:'+suffix)
        json.loads(data)
        with (destination/filename).open('xb') as stream:
            stream.write(data)
            stream.flush()
            __import__('os').fsync(stream.fileno())
        records.append({'bucket': BUCKET, 'key': key, 'path': filename,
                        'bytes': length, 'sha256': expected,
                        'version_id': response.get('VersionId'),
                        'http_status': response['ResponseMetadata']['HTTPStatusCode'],
                        'request_id': response['ResponseMetadata']['RequestId']})
    result = {'status': 'FULL_GET_SHA_VERIFIED_NATIVE_DOCUMENTS',
              'completed_utc': datetime.now(timezone.utc).isoformat(),
              'scope': 'Original accepted readiness auditor job0 documents only; no worker or auditor Invoke, no new qualification.',
              'worker_invocations': 0, 'auditor_invocations': 0, 'objects': records}
    with (destination/'rehydration.json').open('x') as stream:
        json.dump(result, stream, indent=2, sort_keys=True)
        stream.write('\n')
    print(json.dumps(result, sort_keys=True))

if __name__ == '__main__':
    main()
