"""Verify archived leaf removal and retained backing ancestry after root apply."""
from pathlib import Path
import json,hashlib,shutil,datetime
ROOT=Path(__file__).resolve().parents[3];HERE=Path(__file__).resolve().parent
removed=[]
for name in ['archive-overlay-packet-v1','archive-overlay-packet-v2','archive-overlay-packet-v3']:
 d=HERE/name; m=json.loads((d/'overlay-chain-manifest.json').read_text());r=json.loads((d/'archive-receipt.json').read_text())
 assert r['local_prune_performed'] is False # historical archive boundary, intentionally unchanged
 for row in m['leaves']:
  assert not (ROOT/row['path']).exists(),row['path'];removed.append(row['path'])
  for a in row['backing_chain'][1:]:assert (ROOT/a['path']).is_file(),a['path']
p=ROOT/'evidence/qualification/memory-probe/full-system-x86-v1/run-003/offline-run.qcow2'
h=hashlib.sha256(p.read_bytes()).hexdigest();assert h=='5a0a0321726472b76b64b16ec20838cf5d7410a1fbcf863e8719bbfbb831c5d7'
free=shutil.disk_usage(ROOT).free
out={'checked_utc':datetime.datetime.now(datetime.timezone.utc).isoformat(),'apply_action_id':'fc414e9e67294e0ca0b65bf7be6f0c27','removed_leaf_count':len(removed),'removed_leaves':removed,'sealed_parent_sha256':h,'all_backing_ancestors_present':True,'available_bytes':free,'dispatch_guard_bytes':48*1024**3,'dispatch_disk_guard_pass':free>=48*1024**3,'cloud_dispatches':0,'limitation':'Disk guard is a point-in-time observation; controller checks it again before dispatch. Historical archive receipts retain their pre-prune local state.'}
assert len(removed)==11 and out['dispatch_disk_guard_pass']
with (HERE/'post-apply-disk-check.json').open('x') as f:json.dump(out,f,indent=2,sort_keys=True);f.write('\n')
print(json.dumps(out))
