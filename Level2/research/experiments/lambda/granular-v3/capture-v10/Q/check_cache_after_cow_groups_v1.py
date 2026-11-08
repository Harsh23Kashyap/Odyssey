from pathlib import Path
import sys,json,shutil,time
r=Path(__file__).resolve().parents[1];sys.path.insert(0,str(r/'python'))
from actions import campaign_lock,atomic_create_json
from campaign import configuration
from remote_archive import enforce_cache,CacheHoldError
q=r/'Q/cache-after-cow-groups-v1';q.mkdir();start=time.monotonic_ns()
with campaign_lock(r):
 try:result=enforce_cache(r,configuration(r));error=None
 except CacheHoldError as e:result=None;error=str(e)
x={'status':'CACHE_WITHIN_POLICY' if error is None else 'CACHE_HOLD_REMAINS','result':result,'error':error,'elapsed_ns':time.monotonic_ns()-start,'free_bytes_after':shutil.disk_usage(r).free,'query_invoked':False,'reserve_access':False};atomic_create_json(q/'result.json',x);print(json.dumps(x))
