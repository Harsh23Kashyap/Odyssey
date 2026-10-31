from pathlib import Path
import json,hashlib,shutil,os
r=Path.cwd();q=r/'evidence/qualification';old=q/'granular-complete-controller-model-successor-v3';new=q/'granular-complete-controller-model-successor-v4';reserve=q/'reserve-publication-source-candidate-v2'
assert os.statvfs(r).f_bavail*os.statvfs(r).f_frsize>51539607552+40*1024**2
new.mkdir()
for p in old.iterdir():
 if p.name in ('inventory.json','composition.json','local-test-results.json'):continue
 if p.is_dir():shutil.copytree(p,new/p.name)
 else:shutil.copyfile(p,new/p.name)
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def enc(x):return (json.dumps(x,indent=2,sort_keys=True)+'\n').encode()
def ref(p):return dict(path=str(p.relative_to(r)),bytes=p.stat().st_size,sha256=sha(p))
for name in ('actions.py','record_command.py'):
 shutil.copyfile(reserve/'candidate/python'/name,new/'candidate/python'/name);shutil.copyfile(reserve/'before/python'/name,new/'before/python'/name)
p=new/'candidate/python/archive_auditor_session.py';s=p.read_text();needle="extension={'python/auxiliary_roles.py'";assert s.count(needle)==1;s=s.replace(needle,"extension={'python/actions.py', 'python/record_command.py', 'python/auxiliary_roles.py'");p.write_text(s)
for name in ('issuer-pins.json','runtime/adapter-pins.json'):
 p=new/'candidate/python/model_production_adapter'/name;data=json.loads(p.read_bytes())
 for n in data:data[n]=sha(new/'candidate'/n if(new/'candidate'/n).is_file()else r/n)
 p.write_bytes(enc(data))
p=new/'candidate/python/calibration_epoch_auditor_contract.json';data=json.loads(p.read_bytes());managed=data['managed_source_hashes'];managed.update({'python/actions.py':'','python/record_command.py':''})
for n in managed:managed[n]=sha(new/'candidate'/n)
p.write_bytes(enc(data))
plan=json.loads((old/'composition.json').read_bytes());rows=plan['source_files']
for name in ('python/actions.py','python/record_command.py'):rows.append(dict(active_path=name,before_ref=ref(r/name),before_snapshot_ref=ref(new/'before'/name),candidate_ref=ref(new/'candidate'/name)))
for row in rows:
 name=row['active_path'];row['candidate_ref']=ref(new/'candidate'/name)
 if row.get('before_snapshot_ref'):row['before_snapshot_ref']=ref(new/'before'/name)
rows.sort(key=lambda x:x['active_path']);plan['source_files']=rows;plan['changed_paths']=[x['active_path']for x in rows if x['before_ref']is None or x['before_ref']['sha256']!=x['candidate_ref']['sha256']];plan['complete_candidate_files']=len(rows);plan['managed_subject_count']=len(managed);plan['changed_from_v3']=[str(p.relative_to(new/'candidate'))for p in sorted((new/'candidate').rglob('*'))if p.is_file()and(not(old/'candidate'/p.relative_to(new/'candidate')).exists()or p.read_bytes()!=(old/'candidate'/p.relative_to(new/'candidate')).read_bytes())];plan.pop('changed_from_v2',None);plan['reserve_publication_inventory_ref']=ref(reserve/'inventory.json');plan['preserved_v3_inventory_ref']=ref(old/'inventory.json');(new/'composition.json').write_bytes(enc(plan))
for p in (new/'test_composition.py',):
 s=p.read_text().replace('self.assertEqual(plan[\'managed_subject_count\'],61)','self.assertEqual(plan[\'managed_subject_count\'],63)').replace('self.assertEqual(plan[\'complete_candidate_files\'],64)','self.assertEqual(plan[\'complete_candidate_files\'],66)').replace("self.assertEqual(len(plan['changed_paths']),18)","self.assertEqual(len(plan['changed_paths']),20)");p.write_text(s)
print(len(rows),len(managed),len(plan['changed_paths']),plan['changed_from_v3'])
