from pathlib import Path
import json,hashlib,os,sys
r=Path.cwd();b=r/'evidence/qualification/output-role-promotion-windowed-v2'
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
def safe(rel):
 p=Path(rel);assert not p.is_absolute() and '..' not in p.parts and not any('reserve' in s.lower() for s in p.parts)
 q=r
 for part in p.parts:q=q/part;assert not q.is_symlink()
 assert q.is_file();return q
source=Path('evidence/qualification/output-only-deployment-v2/qualification-packet-windowed-v5-r1/qualified-output-role-candidate.json');assert sha(safe(source))=='f541510611f6593ec7189268c34bc9dd17cc571a232dc3e6fa6e824e0fffd0a0'
m=json.loads(safe(source).read_bytes());prior=dict(m);catalog=safe(m['fixture_catalog_path']);assert sha(catalog)==m['fixture_catalog_sha256']=='a80844a2f4a4978a8c16933e04c3d31cedc23f7b85e1cbb29f52539b5dcf6c62';m['fixture_catalog_path']='config/output-fixture-catalog.json'
assert [k for k in m if m[k]!=prior[k]]==['fixture_catalog_path']
manifest=b/'qualified-output-role-canonical-candidate.json'
with manifest.open('x') as f:json.dump(m,f,sort_keys=True,indent=2);f.write('\n')
view=b/'rootview';view.mkdir(exist_ok=False);refs={}
def link(rel,path,expected=None):
 rel=Path(rel);assert not rel.is_absolute() and '..' not in rel.parts and not any('reserve' in s.lower() for s in rel.parts)
 path=safe(path.relative_to(r));actual=sha(path);assert expected is None or actual==expected
 if str(rel) in refs:assert refs[str(rel)]==actual;return
 dest=view/rel;dest.parent.mkdir(parents=True,exist_ok=True);os.link(path,dest);assert not dest.is_symlink() and sha(dest)==actual;refs[str(rel)]=actual
for key in ('source_freeze','build_manifest','build_recipe','package','catalog','index','qualification_receipt'):
 link(m[key+'_path'],safe(m[key+'_path']),m[key+'_sha256'])
link(m['fixture_catalog_path'],catalog,m['fixture_catalog_sha256'])
for rel in ('config/campaign.json','config/workloads.json','config/dataset-manifest.json'):
 link(rel,safe(rel))
fixture=json.loads(catalog.read_bytes());link(fixture['manifest_path'],safe(fixture['manifest_path']),fixture['manifest_sha256'])
for row in fixture['fixtures']:link(row['archive_receipt_path'],safe(row['archive_receipt_path']),row['archive_receipt_sha256'])
candidate=r/'evidence/qualification/auxiliary-controller-renewal-v3/candidate';sys.path.insert(0,str(candidate));import worker_roles,layer_boundary
assert sha(candidate/'worker_roles.py')=='daaf96a424ff1c98a1eaf1bf0ed32b58a86a1f240e31d70100a1398c2201f7ef'
assert sha(candidate/'layer_boundary.py')=='3cf50a3d1e822f626a74ba83729dfe61daf9a317a1d5840b7a8aa3ade2e14472'
link(worker_roles._FIXTURE_PUBLISHER_PATH,safe(worker_roles._FIXTURE_PUBLISHER_PATH),worker_roles._FIXTURE_PUBLISHER_SHA256)
relmanifest=manifest.relative_to(r);link(relmanifest,manifest)
cfg=json.loads((view/'config/campaign.json').read_bytes());role=worker_roles.load_output_role(view,cfg,relmanifest,main_identity=m['main_identity'])
assert len(role['catalog'])==12 and sorted(role['functions'])==[1769,10240]
receipt={'status':'ACTUAL_PACKET_STRICT_W_ROOTVIEW_PASSED_NOT_PROMOTED','original_manifest':str(source),'original_sha256':sha(safe(source)),'candidate_manifest':str(relmanifest),'candidate_sha256':sha(manifest),'only_changed_field':'fixture_catalog_path','original_fixture_path':prior['fixture_catalog_path'],'canonical_fixture_path':m['fixture_catalog_path'],'fixture_catalog_sha256':sha(catalog),'rootview_inputs':refs,'output_cells':12,'function_memories':sorted(role['functions']),'rootview_kind':'regular hardlinks read only by strict loader; no edits through links','active_config_or_role_changed':False,'aws_calls':0,'worker_invocations':0}
with (b/'strict-rootview-receipt.json').open('x') as f:json.dump(receipt,f,sort_keys=True,indent=2);f.write('\n')
print(json.dumps({k:receipt[k] for k in ('status','candidate_sha256','output_cells','aws_calls','active_config_or_role_changed')},sort_keys=True))
