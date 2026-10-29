import hashlib,json,sys
from pathlib import Path
r=Path.cwd();p=r/'python/controller.py'
assert hashlib.sha256(p.read_bytes()).hexdigest()=='848ed0823887cc01799d8091b61b404d24ac5d997205b966bd12d3025a4af912'
assert not (r/'evidence/orders/calibration-storage-guard.json').exists()
assert not (r/'evidence/raw/reserve.jsonl').exists() and not (r/'evidence/raw/reserve.jsonl').is_symlink()
sys.path.insert(0,str(r/'python'))
import campaign,controller
for gate in ('stress','platform-stress'):campaign.require_gate(r,gate)
v=controller.storage_guard_catalog(r,'calibration')
print(json.dumps({'status':'CANONICAL_CALIBRATION_STORAGE_CATALOG_CREATED','source_ledgers':v['source_ledgers'],'allowance_count':len(v['allowance_bytes']),'aws_calls':0,'worker_invocations':0},sort_keys=True))
