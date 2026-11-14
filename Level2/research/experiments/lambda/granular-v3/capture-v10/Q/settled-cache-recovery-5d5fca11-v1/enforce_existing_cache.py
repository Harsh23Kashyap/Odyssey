"""Run the unchanged approved cache manager, never a query or gate operation."""
from pathlib import Path
import datetime
import hashlib
import json
import shutil
import sys
import traceback

OUT = Path(__file__).resolve().parent
CAP = OUT.parents[1]
freeze = json.loads((CAP / 'evidence/source/freeze.json').read_bytes())
rows = {row['path']: row for row in freeze['artifacts']}
source = CAP / 'python/remote_archive.py'
if hashlib.sha256(source.read_bytes()).hexdigest() != rows['python/remote_archive.py']['sha256']:
    raise RuntimeError('CACHE_MANAGER_SOURCE_NOT_FROZEN')
sys.path.insert(0, str(CAP / 'python'))
from remote_archive import enforce_cache

receipt = {'schema_version': 1, 'campaign_id': 'lambda-granular-v3-capture-r10',
           'started_utc': datetime.datetime.now(datetime.timezone.utc).isoformat(),
           'status': 'STARTED', 'free_bytes_before': shutil.disk_usage(CAP).free,
           'operation': 'UNCHANGED_APPROVED_CACHE_ENFORCEMENT',
           'query_invoked': False, 'gate_or_source_change': False}
with (OUT / 'cache-enforcement-STARTED.json').open('x') as stream:
    json.dump(receipt, stream, indent=2)
    stream.write('\n')
try:
    config = json.loads((CAP / 'config/campaign.json').read_bytes())
    result = enforce_cache(CAP, config)
    receipt.update(status='SUCCEEDED', result=result)
except Exception as error:
    receipt.update(status='FAILED', error_type=type(error).__name__, error=str(error),
                   exception_chain=traceback.format_exc())
receipt.update(finished_utc=datetime.datetime.now(datetime.timezone.utc).isoformat(),
               free_bytes_after=shutil.disk_usage(CAP).free)
with (OUT / 'cache-enforcement-result.json').open('x') as stream:
    json.dump(receipt, stream, indent=2)
    stream.write('\n')
print(json.dumps({key: receipt.get(key) for key in
                 ('status', 'error_type', 'error', 'result', 'free_bytes_before', 'free_bytes_after')}))
