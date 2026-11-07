import subprocess,json,hashlib,zipfile,io,os
from pathlib import Path
cap=Path.cwd(); base=cap/'Q/hosted-exact-archive-readback-v3'; runid=42399195767; out=base/('hosted-run-'+str(runid)); out.mkdir(exist_ok=False)
def get(url,name):
 b=subprocess.check_output(['gh','api',url]); p=out/name
 with p.open('xb') as f: f.write(b); f.flush(); os.fsync(f.fileno())
 return b
def ref(p):
 b=p.read_bytes(); return {'path':str(p.relative_to(cap)),'bytes':len(b),'sha256':hashlib.sha256(b).hexdigest()}
repo='repos/Harsh23Kashyap/Odyssey'; run=json.loads(get(repo+'/actions/runs/'+str(runid),'github-run.json')); disp=json.loads((base/'dispatch-run-v1/STARTED.json').read_text()); assert run['id']==runid and run['status']=='completed' and run['conclusion']=='success' and run['event']=='workflow_dispatch' and run['head_sha']==disp['head'] and run['head_branch']=='codex/lambda-granular-v3-r10' and run['workflow_id']==408424526
arts=json.loads(get(repo+'/actions/runs/'+str(runid)+'/artifacts','github-artifacts.json'))['artifacts']; arts=[a for a in arts if a['name']=='hosted-exact-archive-v3-proof-'+str(runid)]; assert len(arts)==1; a=arts[0]; assert not a['expired'] and 0<a['size_in_bytes']<8*1024**2
zraw=get(repo+'/actions/artifacts/'+str(a['id'])+'/zip','artifact.zip'); assert len(zraw)==a['size_in_bytes'] and 'sha256:'+hashlib.sha256(zraw).hexdigest()==a['digest']
z=zipfile.ZipFile(io.BytesIO(zraw)); names=z.namelist(); assert len(names)<=16 and len(names)==len(set(names))
for name in names:
 assert Path(name).name==name and name in ('preflight.json','STARTED.json','progress.json','member-audit.json','terminal.json'); body=z.read(name); assert len(body)<8*1024**2; (out/name).open('xb').write(body)
t=json.loads((out/'terminal.json').read_text()); auditraw=(out/'member-audit.json').read_bytes(); m=json.loads(auditraw); targetrel='Q/hosted-exact-archive-readback-v3/targets/historical-cache-v5.json'; traw=(cap/targetrel).read_bytes(); target=json.loads(traw); obj=target['object']; reviewrel='Q/hosted-exact-archive-readback-v3/reviews/historical-cache-v5-root-review-v1.json'; rraw=(cap/reviewrel).read_bytes()
assert t['status']=='FULL_GET_AND_ALL_MEMBERS_SHA256_VERIFIED' and t['http_status']==200 and t['request_id']; assert t['target_manifest_ref']=={'path':targetrel,'bytes':len(traw),'sha256':hashlib.sha256(traw).hexdigest()} and t['root_review_sha256']==hashlib.sha256(rraw).hexdigest() and t['root_review_path']==reviewrel; assert t['object']==obj and t['get_attempts']==1 and t['bytes_received']==obj['bytes']==389810336 and t['archive_sha256']==obj['sha256'] and t['response_etag']==obj['etag'] and t['response_content_length']==obj['bytes']; assert hashlib.sha256(auditraw).hexdigest()==t['member_audit_sha256'] and len(auditraw)==t['member_audit_bytes']; assert t['members_verified']==22 and t['logical_bytes_verified']==391718533
for flag in ('archive_file_written','member_files_extracted','aws_credentials_used','query_invoked','reserve_access'): assert t[flag] is False
assert m['status']=='ALL_MEMBERS_VERIFIED_FROM_FULL_GET' and m['member_count']==22 and m['logical_bytes']==391718533 and m['target_manifest_ref']==t['target_manifest_ref'] and m['object']==obj
inventory=json.loads((cap/target['member_manifest_ref']['path']).read_text()); by={x['path']:x for x in inventory['members']}; assert len(m['members'])==22
for row in m['members']:
 path=row.get('path',row.get('archive_member')); assert path in by
 for key in ('bytes','sha256','mode','uid','gid','mtime_ns'):
  if key in row: assert row[key]==by[path][key]
 assert row.get('verified',True) is True
proof={'schema':'root-verified-hosted-v5-full-get-v1','status':'ROOT_VERIFIED_V5_FULL_GET_AND_ALL_22_MEMBERS','run_id':runid,'head_sha':run['head_sha'],'run_metadata_ref':ref(out/'github-run.json'),'artifact_metadata_ref':ref(out/'github-artifacts.json'),'artifact_zip_ref':ref(out/'artifact.zip'),'terminal_ref':ref(out/'terminal.json'),'member_audit_ref':ref(out/'member-audit.json'),'target_manifest_ref':t['target_manifest_ref'],'root_review_ref':{'path':reviewrel,'bytes':len(rraw),'sha256':hashlib.sha256(rraw).hexdigest()},'archive_sha256':t['archive_sha256'],'archive_bytes':t['bytes_received'],'member_count':22,'logical_bytes':391718533,'get_request_id':t['request_id'],'campaign_admission':False,'local_release_authorized':False,'query_invoked':False}
p=out/'root-verified-proof-v1.json'; p.open('x').write(json.dumps(proof,sort_keys=True,indent=2)+'\n'); print(json.dumps(proof,sort_keys=True))
