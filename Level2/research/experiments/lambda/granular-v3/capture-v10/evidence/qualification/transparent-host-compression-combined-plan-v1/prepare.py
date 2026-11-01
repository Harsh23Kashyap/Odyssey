from pathlib import Path
import json,hashlib,importlib.util
r=Path(__file__).resolve().parents[3]
def ref(p):
 b=p.read_bytes();return {'path':str(p.relative_to(r)),'bytes':len(b),'sha256':hashlib.sha256(b).hexdigest()}
tool=r/'evidence/qualification/transparent-host-cache-compression-candidate-v4/compress.py';assert ref(tool)['sha256']=='8ab9e15ed02495fb8b62369d9259db30d9986b6e143e1fbad6a6c5dbcbd3ab9a'
spec=importlib.util.spec_from_file_location('frozen',tool);m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
a=r/'evidence/qualification/transparent-host-compression-actual-plan-v2/plan.json';b=r/'evidence/qualification/transparent-host-compression-workspace-plan-v1/plan.json';assert ref(a)['sha256']=='1da2049243014560b641e3485b3beedf900f322701f95c9893e6e8e2d2733f70'and ref(b)['sha256']=='49f0c7bd2c07a5d96b97971e43501fe1488b68dd1892e5217f3acd88c9245e95'
rows=json.loads(a.read_bytes())['rows']+json.loads(b.read_bytes())['rows'];assert len(rows)==2429
paths=set();inodes=set()
old=json.loads((r/'evidence/qualification/transparent-host-compression-actual-plan-v1/root-review.json').read_bytes());protected={m.safe(r,x['path']).resolve()for x in old['protected_refs']};pi={(p.stat().st_dev,p.stat().st_ino)for p in protected}
for x in old['protected_refs']:assert m.digest(m.safe(r,x['path']))==x['sha256']
for row in rows:
 p=m.selected_path(r,row['path']).resolve();ino=(row['dev'],row['inode']);assert p not in paths and ino not in inodes and p not in protected and ino not in pi;paths.add(p);inodes.add(ino);assert m.snapshot(r,row['path'])==row
out={'schema':'FINITE_HOST_COMPRESSION_PLAN_V1','rows':sorted(rows,key=lambda x:m.encoded(x['path'])),'planning_inputs':[ref(a),ref(b)],'proposed_execution_tool_ref':ref(tool),'source_only_not_approval':True,'pending_delete_proposals_become_stale_after_apply':True};p=Path(__file__).with_name('plan.json');p.open('xb').write(m.encoded(out));check={'status':'COMBINED_ACTUAL_PLAN_FRESH_BYTES_AND_METADATA_VERIFIED_NOT_APPROVAL','files':len(rows),'protected_refs_verified':len(old['protected_refs']),'protected_path_inode_collisions':0,'source_plan_rows_preserved':True,'query_calls':0,'plan_ref':ref(p)};Path(__file__).with_name('verification.json').open('x').write(json.dumps(check,sort_keys=True,indent=2)+'\n');print(json.dumps(check,sort_keys=True))
