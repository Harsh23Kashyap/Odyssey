"""Bounded read-only S3 list of this campaign's platform-status prefix."""
import datetime as dt
import hashlib
import json
import os
import pathlib
import time
import uuid
import zlib

ROOT = pathlib.Path(__file__).resolve().parents[1]
CONFIG = json.loads((ROOT / 'config/campaign.json').read_bytes())
AWS = CONFIG['aws']
CAMPAIGN = CONFIG['campaign_id']
EXPECTED = ('lambda-granular-v3-capture-r10', 'harsh-lambda-full-v1-356764711652', 'edinburgh-shyam', 'us-west-1')
assert (CAMPAIGN, AWS['bucket'], AWS['profile'], AWS['region']) == EXPECTED
PREFIX = f'campaigns/{CAMPAIGN}/platform-status/'
MAX_PAGES, MAX_KEYS, MAX_METADATA = 100, 100_000, 16 * 1024 * 1024
# S3 LIST cost allowance: 100 requests at USD 0.005/1,000 = USD 0.0005.
FORECAST = {'operation': 's3:ListObjectsV2 only', 'bucket': AWS['bucket'], 'prefix': PREFIX,
            'max_pages': MAX_PAGES, 'max_keys': MAX_KEYS, 'max_saved_metadata_bytes': MAX_METADATA,
            'max_attempts_per_request': 1, 'cost_model_usd_per_1000_list_requests': 0.005,
            'cost_bound_usd': 0.0005, 'get_put_invoke_deploy_reserve_calls': 0}
OUT = ROOT / 'Q/platform-status-prefix-list-v1' / ('run-' + uuid.uuid4().hex)
OUT.mkdir(parents=True, mode=0o700)

def durable(path, raw):
    with path.open('xb') as f:
        f.write(raw); f.flush(); os.fsync(f.fileno())
    fd = os.open(path.parent, os.O_RDONLY); os.fsync(fd); os.close(fd)

def canon(obj): return (json.dumps(obj, sort_keys=True, separators=(',', ':')) + '\n').encode()
def utc(): return dt.datetime.now(dt.timezone.utc).isoformat()

durable(OUT / 'forecast.json', canon(FORECAST))
durable(OUT / 'started.json', canon({'status': 'STARTED', 'utc': utc(), 'forecast_sha256': hashlib.sha256(canon(FORECAST)).hexdigest()}))
import boto3
from botocore.config import Config
sdk = {'boto3': boto3.__version__}
try:
    import botocore
    sdk['botocore'] = botocore.__version__
except Exception:
    pass
session = boto3.Session(profile_name=AWS['profile'], region_name=AWS['region'])
s3 = session.client('s3', config=Config(retries={'total_max_attempts': 1, 'mode': 'standard'},
                                        s3={'addressing_style': 'path'}))
start = time.monotonic_ns(); pages = []; key_count = 0; size_sum = 0; metadata_bytes = 0
continuation = None; complete = False; stop_reason = None
while len(pages) < MAX_PAGES:
    if key_count >= MAX_KEYS:
        stop_reason = 'MAX_KEYS_BOUND'; break
    # Do not fetch a page if the metadata budget is near its hard ceiling.
    if metadata_bytes >= MAX_METADATA - 1_000_000:
        stop_reason = 'METADATA_BUDGET_PREPAGE'; break
    limit = min(1000, MAX_KEYS - key_count)
    args = {'Bucket': AWS['bucket'], 'Prefix': PREFIX, 'MaxKeys': limit}
    if continuation is not None: args['ContinuationToken'] = continuation
    response = s3.list_objects_v2(**args)
    meta = response.get('ResponseMetadata', {})
    contents = response.get('Contents', [])
    page = {'page': len(pages) + 1, 'request_id': meta.get('RequestId'),
            'http_status': meta.get('HTTPStatusCode'), 'prefix': response.get('Prefix'),
            'key_count': response.get('KeyCount', len(contents)),
            'is_truncated': response.get('IsTruncated') is True,
            'objects': [{'key': o['Key'], 'size': o['Size'], 'etag': o.get('ETag'),
                         'last_modified': o['LastModified'].isoformat() if o.get('LastModified') else None,
                         'storage_class': o.get('StorageClass')} for o in contents]}
    page_raw = canon(page)
    if metadata_bytes + len(page_raw) > MAX_METADATA:
        # The response has been fetched but is not persisted in full; terminate honestly.
        stop_reason = 'METADATA_BUDGET_PAGE_TOO_LARGE'
        break
    durable(OUT / f'page-{len(pages)+1:03d}.json', page_raw)
    metadata_bytes += len(page_raw); pages.append({'page': page['page'], 'request_id': page['request_id'],
                                                     'key_count': page['key_count'], 'metadata_bytes': len(page_raw)})
    key_count += len(contents); size_sum += sum(o['Size'] for o in contents)
    if not response.get('IsTruncated'):
        complete = True; stop_reason = 'PREFIX_LIST_COMPLETE'; break
    continuation = response.get('NextContinuationToken')
    if not continuation:
        stop_reason = 'TRUNCATED_WITHOUT_CONTINUATION_TOKEN'; break
if not complete and stop_reason is None: stop_reason = 'MAX_PAGE_BOUND'
terminal = {'status': 'COMPLETE' if complete else 'INCOMPLETE_BOUNDED_LIST', 'utc': utc(),
            'campaign_id': CAMPAIGN, 'bucket': AWS['bucket'], 'region': AWS['region'], 'prefix': PREFIX,
            'pages_persisted': len(pages), 'request_ids': [p['request_id'] for p in pages],
            'status_key_count': key_count, 'listed_object_size_sum_bytes': size_sum,
            'saved_metadata_bytes': metadata_bytes, 'limits': {'max_pages': MAX_PAGES, 'max_keys': MAX_KEYS,
            'max_saved_metadata_bytes': MAX_METADATA}, 'stop_reason': stop_reason,
            'elapsed_ns': time.monotonic_ns() - start, 'sdk_versions': sdk, 'forecast': FORECAST,
            'listed_pages': pages, 'aws_calls': {'list_objects_v2': len(pages) + (1 if stop_reason == 'METADATA_BUDGET_PAGE_TOO_LARGE' else 0),
            'get': 0, 'put': 0, 'lambda_invoke': 0, 'deploy': 0, 'reserve': 0}}
durable(OUT / 'terminal.json', canon(terminal))
print(json.dumps({'run_dir': str(OUT.relative_to(ROOT)), **{k: terminal[k] for k in ('status','status_key_count','listed_object_size_sum_bytes','pages_persisted','saved_metadata_bytes','stop_reason','elapsed_ns','request_ids','sdk_versions')}}))
