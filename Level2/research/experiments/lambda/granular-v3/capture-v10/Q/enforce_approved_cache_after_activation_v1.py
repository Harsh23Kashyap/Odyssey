"""Run the existing approved trace-cache policy without changing its budgets."""
import json,sys
from pathlib import Path
r=Path(__file__).resolve().parents[1];sys.path.insert(0,str(r/'python'))
from actions import atomic_create_json,campaign_lock
from remote_archive import enforce_cache
c=json.loads((r/'config/campaign.json').read_text());p=c['local_archive_cache']
assert p['mode']=='s3_durable_bounded' and p['min_free_bytes']==51539607552 and p['max_bytes']==17179869184
with campaign_lock(r):
 result=enforce_cache(r,c);out=r/'Q/approved-cache-enforcement-after-activation-v1/result.json';atomic_create_json(out,result);print(json.dumps(result))
