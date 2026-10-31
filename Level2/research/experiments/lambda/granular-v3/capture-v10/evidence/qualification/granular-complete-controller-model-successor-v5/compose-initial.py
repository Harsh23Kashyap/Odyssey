from pathlib import Path
import json,hashlib,shutil,os
r=Path.cwd();q=r/'evidence/qualification';old=q/'granular-complete-controller-model-successor-v4';new=q/'granular-complete-controller-model-successor-v5';consumer=q/'typed-presend-consumer-candidate-v2';recovery=q/'credential-presend-recovery-candidate-v2'
assert os.statvfs(r).f_bavail*os.statvfs(r).f_frsize>51539607552+12*1024**2;new.mkdir();(new/'candidate').mkdir()
def enc(x):return (json.dumps(x,indent=2,sort_keys=True)+'\n').encode()
def ref(p):
 b=p.read_bytes();return dict(path=str(p.relative_to(r)),bytes=len(b),sha256=hashlib.sha256(b).hexdigest())
def target(n):
 p=new/'candidate'/n;return p if p.exists()else old/'candidate'/n
plan=json.loads((old/'composition.json').read_bytes());rows=plan['source_files']
for row in rows:
 p=r/row['candidate_ref']['path']
 if p.stat().st_size<=1024**2:
  dest=new/'candidate'/row['active_path'];dest.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(p,dest)
for n in ['python/platform_logs.py','python/model_production_adapter/excluded.py','python/presend_resolution.py']:
 dest=new/'candidate'/n;dest.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(consumer/'candidate'/n,dest)
subject=json.loads((recovery/'subject.json').read_bytes());mapping=json.loads((consumer/'offline-source-map.json').read_bytes());deps=list(mapping.values())+[x for x in subject['refs']if x['path']not in mapping];deps +=[ref(recovery/'subject.json'),ref(recovery/'recover.py')];deps=sorted({x['path']:x for x in deps}.values(),key=lambda x:x['path']);assert len(deps)==11
p=target('python/presend_resolution.py');s=p.read_text();s+='\nDEPENDENCY_REFS='+repr(deps)+'''\ndef dependency_paths(root):
 return frozenset(ref['path']for ref in DEPENDENCY_REFS)
def source_paths(root):
 root=Path(root).resolve()
 for ref in DEPENDENCY_REFS:checked(root,ref)
 return [safe(root,ref['path'])for ref in DEPENDENCY_REFS]
''';p.write_text(s)
p=target('python/archive.py');s=p.read_text();needle='    sources.extend(archived_catalog_source_paths(root))\n';assert s.count(needle)==1;s=s.replace(needle,needle+"    if (root / 'python/presend_resolution.py').is_file():\n        from presend_resolution import source_paths as presend_source_paths\n        sources.extend(presend_source_paths(root))\n");p.write_text(s)
p=target('python/calibration_epoch_admission.py');s=p.read_text();s=s.replace('    replay=replay_dependency_paths(root)\n    key=',"    replay=replay_dependency_paths(root)\n    from presend_resolution import dependency_paths\n    presend=dependency_paths(root)\n    key=");s=s.replace('historical,review,runtime,prior,replay)','historical,review,runtime,prior,replay,presend)').replace('historical|review|runtime|prior|replay\n','historical|review|runtime|prior|replay|presend\n');p.write_text(s)
p=target('python/archive_auditor_session.py');s=p.read_text();s=s.replace("extension={'python/actions.py'","extension={'python/presend_resolution.py', 'python/actions.py'");s=s.replace("    historical=controller_only_historical_paths(root)\n", "    historical=controller_only_historical_paths(root)\n    from presend_resolution import dependency_paths,source_paths as presend_source_paths\n    presend_paths=dependency_paths(root);presend_source_paths(root)\n");s=s.replace("set(replay_dependency_paths(root)) or any", "set(replay_dependency_paths(root))|set(presend_paths) or any");p.write_text(s)
for n in ['issuer-pins.json','runtime/adapter-pins.json']:
 p=target('python/model_production_adapter/'+n);j=json.loads(p.read_bytes())
 for name in j:j[name]=ref(target(name)if target(name).exists()else r/name)['sha256']
 p.write_bytes(enc(j))
p=target('python/calibration_epoch_auditor_contract.json');contract=json.loads(p.read_bytes());contract['managed_source_hashes']['python/presend_resolution.py']=''
for n in contract['managed_source_hashes']:contract['managed_source_hashes'][n]=ref(target(n))['sha256']
p.write_bytes(enc(contract))
rows.append(dict(active_path='python/presend_resolution.py',candidate_ref=ref(target('python/presend_resolution.py')),before_ref=None,before_snapshot_ref=None))
for row in rows:row['candidate_ref']=ref(target(row['active_path']))
for dep in deps:rows.append(dict(active_path=dep['path'],candidate_ref=dep,before_ref=dep,before_snapshot_ref=dep,controller_only_dependency=True))
rows.sort(key=lambda x:x['active_path']);changed=[x['active_path']for x in rows if x['before_ref']is None or x['before_ref']['sha256']!=x['candidate_ref']['sha256']];plan=dict(status='SOURCE_ONLY_THIN_V5_COMPOSITION_NO_INSTALL_OR_GATE_AUTHORITY',source_files=rows,changed_paths=changed,complete_candidate_files=len(rows),operational_candidate_files=67,managed_subject_count=len(contract['managed_source_hashes']),controller_only_dependency_refs=deps,physical_candidate_tree_is_thin=True,preserved_v4_inventory_ref=ref(old/'inventory.json'),typed_consumer_inventory_ref=ref(consumer/'inventory.json'),review_pointer_included=False)
(new/'composition.json').write_bytes(enc(plan));print('logical',len(rows),'managed',len(contract['managed_source_hashes']),'changes',len(changed),'physicalbytes',sum(x.stat().st_size for x in new.rglob('*')if x.is_file()))
