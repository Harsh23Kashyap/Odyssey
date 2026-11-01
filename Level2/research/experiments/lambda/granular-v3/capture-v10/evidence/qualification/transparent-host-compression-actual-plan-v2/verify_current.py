from pathlib import Path
import importlib.util,json,hashlib
root=Path(__file__).resolve().parents[3];q=root/'evidence/qualification/transparent-host-cache-compression-candidate-v3/compress.py'
assert hashlib.sha256(q.read_bytes()).hexdigest()=='73cd04971951d2819fbf5e26a5f5ec38ff046d5784113c0720da436147c04890'
spec=importlib.util.spec_from_file_location('reviewed_compress',q);m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
p=Path(__file__).with_name('plan.json');d=json.loads(p.read_bytes());assert hashlib.sha256(p.read_bytes()).hexdigest()=='1da2049243014560b641e3485b3beedf900f322701f95c9893e6e8e2d2733f70'
old=json.loads((root/'evidence/qualification/transparent-host-compression-actual-plan-v1/root-review.json').read_bytes());refs=old['protected_refs'];protected={(root/x['path']).resolve()for x in refs};inodes={(p.stat().st_dev,p.stat().st_ino)for p in protected}
for x in refs:assert m.digest(root/x['path'])==x['sha256']
for row in d['rows']:
 p=m.selected_path(root,row['path'])if hasattr(m,'selected_path')else m.safe(root,row['path']);assert p.resolve()not in protected and(row['dev'],row['inode'])not in inodes;assert m.snapshot(root,row['path'])==row
out={'status':'ACTUAL_REMAINING_PLAN_ROOT_BYTES_AND_METADATA_VERIFIED_NOT_APPLY','verified_files':len(d['rows']),'logical_bytes':sum(x['bytes']for x in d['rows']),'protected_refs_verified':len(refs),'protected_collision_count':0,'plan_sha256':hashlib.sha256(m.encoded(d)).hexdigest(),'tool_sha256':m.digest(q),'old_failed_transaction_resumed':False}
p=Path(__file__).with_name('root-current-check.json');p.open('x').write(json.dumps(out,sort_keys=True,indent=2)+'\n');print(json.dumps(out,sort_keys=True))
