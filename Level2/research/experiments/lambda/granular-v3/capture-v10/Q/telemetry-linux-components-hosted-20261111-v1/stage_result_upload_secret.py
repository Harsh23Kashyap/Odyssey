"""One-object, expiring result-upload capability; no secret value is persisted."""
import datetime
import json
import subprocess
import uuid
from pathlib import Path
import boto3
from botocore.config import Config

q = Path(__file__).resolve().parent
session = boto3.Session(profile_name='edinburgh-shyam', region_name='us-west-1')
identity = session.client('sts').get_caller_identity()
assert identity['Account'] == '356764711652' and identity['Arn'].endswith(':user/harsh')
bucket = 'harsh-lambda-full-v1-356764711652'
key = 'campaigns/lambda-granular-v3-capture-r10/engineering/telemetry-components-results/' + str(uuid.uuid4()) + '/results.zip'
url = session.client('s3', config=Config(signature_version='s3v4')).generate_presigned_url('put_object', Params={'Bucket': bucket, 'Key': key, 'ContentType': 'application/zip', 'IfNoneMatch': '*'}, ExpiresIn=3600)
result = subprocess.run(['gh', 'secret', 'set', 'TELEMETRY_COMPONENT_RESULT_WRITE_URL', '--repo', 'Harsh23Kashyap/Odyssey'], input=url.encode(), capture_output=True, timeout=30)
assert result.returncode == 0, 'SECRET_INSTALL_FAILED'
receipt = {'schema': 'component-result-write-capability-v1', 'utc': datetime.datetime.now(datetime.timezone.utc).isoformat(), 'status': 'CAPABILITY_PREPARED_NOT_OBJECT_UPLOAD', 'bucket': bucket, 'key': key, 'ttl_seconds': 3600, 'if_none_match': '*', 'value_recorded': False, 'github_secret': 'TELEMETRY_COMPONENT_RESULT_WRITE_URL', 'runtime_archive_max_bytes': 2097152}
with (q / 'result-upload-locator-v2.json').open('x') as f:
    json.dump(receipt, f, indent=2); f.write('\n')
print(json.dumps(receipt))
