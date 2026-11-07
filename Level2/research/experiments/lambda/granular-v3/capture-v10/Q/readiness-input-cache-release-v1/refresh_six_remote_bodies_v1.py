"""One bounded full GET per exact cache object; retain proof, never body files."""
import hashlib
import json
import os
import signal
from datetime import datetime, timezone
from pathlib import Path
import boto3
import botocore
from botocore.config import Config

root = Path.cwd()
base = root/'Q/readiness-input-cache-release-v1'
raw = (base/'inventory-v1.json').read_bytes()
assert hashlib.sha256(raw).hexdigest() == 'bf08ba97e2aa9109463e4c57858ed9a63b400996390350223999a351e528f6ad'
inventory = json.loads(raw)
assert len(inventory['members']) == 6 and inventory['logical_bytes'] == 686312638
assert boto3.__version__ == '1.43.103' and botocore.__version__ == '1.43.103'
folder = base/'fresh-full-get-v1'
folder.mkdir(exist_ok=False)

def write(name, value):
    with (folder/name).open('x') as out:
        json.dump(value, out, sort_keys=True, indent=2)
        out.write('\n'); out.flush(); os.fsync(out.fileno())

write('STARTED.json', {'status':'STARTED_NO_OBJECT_REQUEST_YET','utc':datetime.now(timezone.utc).isoformat(),
    'max_get_requests':6,'max_body_bytes':686312638,'lambda_invoked':False,'reserve_access':False,
    'cost_forecast_usd':0.10,'cost_basis':'Conservative transfer allowance for at most 686312638 bytes plus six GETs; actual billing pending, prior archive tariff context retained separately.'})
session = boto3.Session(profile_name='edinburgh-shyam', region_name='us-west-1')
config = Config(retries={'total_max_attempts':1},connect_timeout=5,read_timeout=20)
caller = session.client('sts',config=config).get_caller_identity()
assert caller['Account'] == '356764711652' and caller['Arn'] == 'arn:aws:iam::356764711652:user/harsh'
write('caller.json',{'account':caller['Account'],'arn':caller['Arn'],'request_id':caller['ResponseMetadata']['RequestId']})
client = session.client('s3',config=config)
results = []
def expired(*_):
    raise TimeoutError('BOUND_600_SECONDS')
signal.signal(signal.SIGALRM,expired)
signal.alarm(600)
try:
    for index, row in enumerate(inventory['members']):
        assert row['remote_bucket'] == 'harsh-lambda-full-v1-356764711652'
        write(f'{index:02d}-started.json',{'path':row['path'],'key':row['remote_key'],'status':'GET_DISPATCH_INTENT','attempt':1})
        response = client.get_object(Bucket=row['remote_bucket'],Key=row['remote_key'],ExpectedBucketOwner='356764711652')
        body = response['Body']
        count = 0; digest = hashlib.sha256()
        try:
            assert response['ResponseMetadata']['HTTPStatusCode'] == 200 and response['ContentLength'] == row['bytes']
            for chunk in iter(lambda:body.read(1024*1024),b''):
                count += len(chunk)
                assert count <= row['bytes']
                digest.update(chunk)
        finally:
            body.close()
        assert count == row['bytes'] and digest.hexdigest() == row['sha256']
        result = {'path':row['path'],'bucket':row['remote_bucket'],'key':row['remote_key'],
            'bytes':count,'sha256':digest.hexdigest(),'status':'FRESH_FULL_GET_SHA256_VERIFIED',
            'etag':response['ETag'],'version_id':response.get('VersionId'),
            'request_id':response['ResponseMetadata']['RequestId'],'http_status':200,'get_attempts':1}
        write(f'{index:02d}-verified.json',result)
        results.append(result)
    write('terminal.json',{'status':'ALL_SIX_FRESH_FULL_GET_VERIFIED','objects':results,'body_bytes':sum(x['bytes'] for x in results),
        'local_body_files_written':False,'query_invoked':False,'lambda_invoked':False,'reserve_access':False})
    print('ALL_SIX_FRESH_FULL_GET_VERIFIED')
except Exception as exc:
    write('terminal.json',{'status':'FAILED_RECONCILE_NO_AUTOMATIC_RETRY','completed_objects':results,'error_class':type(exc).__name__})
    raise
finally:
    signal.alarm(0)
