"""Read one existing session terminal, capped at 64 KiB; never invoke Lambda."""
import hashlib
import json
from pathlib import Path
import boto3

DEST = Path(__file__).resolve().parent
BUCKET = 'harsh-lambda-full-v1-356764711652'
KEY = 'campaigns/lambda-granular-v3-capture-r10/auditor-sessions/v1/ff8fa07b-fff4-4d53-b9ba-6d715c7fef7d/END.json'
CAP = 65536
if (DEST / 'END.json').exists() or (DEST / 'full-get-receipt.json').exists():
    raise RuntimeError('EXISTING_EVIDENCE_REFUSE_OVERWRITE')
client = boto3.Session(profile_name='edinburgh-shyam', region_name='us-west-1').client('s3')
response = client.get_object(Bucket=BUCKET, Key=KEY)
body = response['Body']
try:
    if response['ContentLength'] > CAP:
        raise RuntimeError('END_EXCEEDS_64K_CAP')
    raw = body.read(CAP + 1)
    if len(raw) != response['ContentLength'] or len(raw) > CAP:
        raise RuntimeError('END_BODY_LENGTH_INVALID')
finally:
    body.close()
with (DEST / 'END.json').open('xb') as stream:
    stream.write(raw)
receipt = {'status': 'FULL_GET_PRESERVED_NOT_SESSION_SETTLED', 'bucket': BUCKET,
           'key': KEY, 'bytes': len(raw), 'sha256': hashlib.sha256(raw).hexdigest(),
           'version_id': response.get('VersionId'), 'etag': response.get('ETag'),
           'request_id': response.get('ResponseMetadata', {}).get('RequestId'),
           'http_status': response.get('ResponseMetadata', {}).get('HTTPStatusCode'),
           'body_cap_bytes': CAP, 'lambda_invocations': 0}
with (DEST / 'full-get-receipt.json').open('x') as stream:
    json.dump(receipt, stream, indent=2, sort_keys=True)
    stream.write('\n')
print(json.dumps(receipt, sort_keys=True))
