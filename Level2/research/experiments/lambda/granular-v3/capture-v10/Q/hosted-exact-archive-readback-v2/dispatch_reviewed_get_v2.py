"""Set a short-lived GET-only secret and dispatch the reviewed archive audit once."""
import datetime
import hashlib
import json
from pathlib import Path
import subprocess
import boto3
from botocore.config import Config

base = Path(__file__).resolve().parent
target_path = base / 'targets/historical-cache-v4.json'
review_path = base / 'root-review-v2.json'
target = json.loads(target_path.read_bytes())
obj = target['object']
out = base / 'dispatch-run-v2'
out.mkdir(exist_ok=False)
def write(name, data):
    (out / name).write_text(json.dumps(data, indent=2) + '\n')
def now():
    return datetime.datetime.now(datetime.timezone.utc).isoformat()
head = subprocess.check_output(['git', 'rev-parse', 'HEAD'], text=True).strip()
write('STARTED.json', {'utc': now(), 'head': head, 'workflow': 408424526, 'query_invoked': False})
session = boto3.Session(profile_name='edinburgh-shyam', region_name='us-west-1')
identity = session.client('sts', config=Config(connect_timeout=5, read_timeout=10, retries={'total_max_attempts': 1})).get_caller_identity()
assert identity['Account'] == '356764711652'
assert identity['Arn'] == 'arn:aws:iam::356764711652:user/harsh'
client = session.client('s3', config=Config(signature_version='s3v4', s3={'addressing_style': 'virtual'}))
url = client.generate_presigned_url('get_object', Params={'Bucket': obj['bucket'], 'Key': obj['key'], 'IfMatch': obj['etag'], 'ExpectedBucketOwner': obj['expected_bucket_owner'], 'ResponseContentEncoding': 'identity'}, ExpiresIn=900, HttpMethod='GET')
import types
reader_path = base / 'stream_exact_archive_signed_get_v2.py'
assert hashlib.sha256(reader_path.read_bytes()).hexdigest() == '4c09d4f57a75ed252bbd307713f82246d506ce15a061f1a412a5f552c580f937'
reader = types.ModuleType('reviewed_reader_preflight')
reader.__file__ = str(reader_path)
exec(compile(reader_path.read_bytes(), str(reader_path), 'exec'), reader.__dict__)
reader.validate_url(url, target)
subprocess.run(['gh', 'secret', 'set', 'HOSTED_EXACT_ARCHIVE_PRESIGNED_GET_URL', '--repo', 'Harsh23Kashyap/Odyssey'], input=url, text=True, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
write('secret-receipt.json', {'utc': now(), 'url_sha256': hashlib.sha256(url.encode()).hexdigest(), 'expires_seconds': 900, 'method': 'GET', 'object': obj, 'raw_url_saved': False})
del url
request = {'ref': 'codex/lambda-granular-v3-r10', 'inputs': {'root_review_sha256': hashlib.sha256(review_path.read_bytes()).hexdigest(), 'target_manifest_path': 'Q/hosted-exact-archive-readback-v2/targets/historical-cache-v4.json', 'target_manifest_sha256': hashlib.sha256(target_path.read_bytes()).hexdigest()}}
write('dispatch-request.json', request)
write('DISPATCH_STARTED.json', {'utc': now(), 'head': head, 'request': request})
result = subprocess.run(['gh', 'api', 'repos/Harsh23Kashyap/Odyssey/actions/workflows/408424526/dispatches', '--input', str(out / 'dispatch-request.json')], capture_output=True, text=True)
write('dispatch-result.json', {'utc': now(), 'returncode': result.returncode, 'stdout': result.stdout, 'stderr': result.stderr, 'head': head, 'reconcile_before_any_repeat': True})
raise SystemExit(result.returncode)
