"""Conditionally preserve one exact layer and install a temporary read capability."""
import datetime
import hashlib
import json
import subprocess
from pathlib import Path

import boto3
from botocore.exceptions import ClientError

q = Path(__file__).resolve().parent
cap = q.parents[1]
manifest = json.loads((q / 'active-build-manifest.json').read_text())
layer = cap / manifest['telemetry_layer_path']
raw = layer.read_bytes()
sha = hashlib.sha256(raw).hexdigest()
assert sha == manifest['telemetry_layer_sha256']
session = boto3.Session(profile_name='edinburgh-shyam', region_name='us-west-1')
identity = session.client('sts').get_caller_identity()
assert identity['Account'] == '356764711652' and identity['Arn'].endswith(':user/harsh')
s3 = session.client('s3')
bucket = 'harsh-lambda-full-v1-356764711652'
key = 'campaigns/lambda-granular-v3-capture-r10/engineering/telemetry-components-inputs/' + sha + '/telemetry-layer.zip'
created = False
try:
    s3.put_object(Bucket=bucket, Key=key, Body=raw, IfNoneMatch='*', ContentType='application/zip', Metadata={'sha256': sha})
    created = True
except ClientError as error:
    if error.response['ResponseMetadata']['HTTPStatusCode'] != 412:
        raise
response = s3.get_object(Bucket=bucket, Key=key)
h = hashlib.sha256(); count = 0
try:
    while True:
        block = response['Body'].read(1024 * 1024)
        if not block:
            break
        count += len(block); h.update(block)
        assert count <= len(raw)
finally:
    response['Body'].close()
assert count == len(raw) and h.hexdigest() == sha
url = s3.generate_presigned_url('get_object', Params={'Bucket': bucket, 'Key': key}, ExpiresIn=3600)
result = subprocess.run(['gh', 'secret', 'set', 'TELEMETRY_COMPONENT_LAYER_READ_URL', '--repo', 'Harsh23Kashyap/Odyssey'], input=url.encode(), capture_output=True, timeout=30)
assert result.returncode == 0, 'GITHUB_SECRET_INSTALL_FAILED'
receipt = {'schema': 'telemetry-component-layer-input-v1', 'utc': datetime.datetime.now(datetime.timezone.utc).isoformat(), 'bucket': bucket, 'key': key, 'bytes': count, 'sha256': sha, 'etag': response.get('ETag'), 'version_id': response.get('VersionId'), 'conditional_put_created': created, 'verification': 'FULL_GET_BYTES_SHA256', 'github_secret': 'TELEMETRY_COMPONENT_LAYER_READ_URL', 'capability_ttl_seconds': 3600, 'capability_value_recorded': False, 'lambda_invoked': False}
with (q / 'layer-stage-result-v1.json').open('x') as f:
    json.dump(receipt, f, indent=2); f.write('\n')
print(json.dumps(receipt))
