import json,hashlib,base64,gzip,tarfile
from pathlib import Path
root=Path.cwd(); rel='Q/execution-environment-closure-v1/v9-restore-delta-v1.json'; raw=(root/rel).read_bytes(); assert hashlib.sha256(raw).hexdigest()=='b9a790408972e16f7ecc8e11dbe5d053a853cae30d01ad0e3dbbca318d48030c'; d=json.loads(raw)
def checked(ref):
 b=(root/ref['path']).read_bytes(); assert len(b)==ref['bytes'] and hashlib.sha256(b).hexdigest()==ref['sha256']; return b
m9raw=base64.b64decode(d['original_v9_manifest_base64'],validate=True); assert m9raw==checked(d['original_v9_manifest_ref']); m9=json.loads(m9raw)
m10raw=checked(d['v10_manifest_ref']); m10=json.loads(m10raw); a10=json.loads(checked(d['v10_local_member_audit_ref'])); proof=json.loads(checked(d['v10_remote_full_get_ref']))
rows10=[dict(r,archive_member='payload/'+r['path']) for r in m10['files']]; rsha=hashlib.sha256(json.dumps(rows10,sort_keys=True,separators=(',',':')).encode()).hexdigest(); assert proof['member_audit']['all_rows_sha256']==rsha and proof['member_audit']['all_members_verified'] is True and proof['status']=='FULL_REMOTE_CONTROL_PACKET_AND_ALL_MEMBERS_VERIFIED'
expected10=[{'path':'manifest-v10.json','bytes':len(m10raw),'mode':420,'sha256':hashlib.sha256(m10raw).hexdigest()}]+[{**r,'path':'payload/'+r['path']} for r in m10['files']]; assert expected10==a10['members']; assert len(expected10)==proof['member_audit']['member_count']==45; assert sum(r['bytes'] for r in expected10)==proof['member_audit']['raw_bytes']; assert proof['full_get']=={'bytes':proof['bytes'],'sha256':proof['sha256']}
by10={r['path']:r for r in expected10}; missing={(r['path'] if r['path'].startswith('payload/') else 'payload/'+r['path']):r for r in d['v9_payloads_missing_from_v10']}; expected9=d['original_v9_member_metadata']; assert len(expected9)==40
for row in expected9:
 if row['path']=='manifest-v9.json': assert row['sha256']==hashlib.sha256(m9raw).hexdigest()
 elif row['path'] in missing:
  r=missing[row['path']]; b=base64.b64decode(r['base64'],validate=True); assert len(b)==row['bytes']==r['bytes'] and hashlib.sha256(b).hexdigest()==row['sha256']==r['sha256'] and r['mode']==row['mode']
 else: assert by10[row['path']]==row
class Sink:
 def __init__(self): self.count=0; self.h=hashlib.sha256()
 def write(self,b): self.count+=len(b); self.h.update(b); return len(b)
 def flush(self): pass
class Reader:
 def __init__(self,inner): self.inner=inner; self.count=0; self.h=hashlib.sha256()
 def read(self,n=-1):
  b=self.inner.read(n); self.count+=len(b); self.h.update(b); return b
sink=Sink(); n=0
with tarfile.open(root/d['original_v9_archive_ref']['path'],'r|gz') as src:
 with gzip.GzipFile(fileobj=sink,mode='wb',mtime=0,filename='') as gz:
  with tarfile.open(fileobj=gz,mode='w|') as out:
   for old in src:
    row=expected9[n]; assert old.isfile() and old.name==row['path'] and old.size==row['bytes'] and old.mode==row['mode']; r=Reader(src.extractfile(old)); info=tarfile.TarInfo(old.name); info.size=old.size; info.mode=old.mode; info.uid=info.gid=0; info.mtime=0; out.addfile(info,r); assert r.count==row['bytes'] and r.h.hexdigest()==row['sha256']; n+=1
assert n==40 and sink.count==d['original_v9_archive_ref']['bytes'] and sink.h.hexdigest()==d['original_v9_archive_ref']['sha256']
print(json.dumps({'status':'EXACT_V9_COMPRESSED_RECONSTRUCTION_AND_V10_PLUS_DELTA_COVERAGE_VERIFIED_NO_ARCHIVE_WRITTEN','archive_bytes':sink.count,'archive_sha256':sink.h.hexdigest(),'members':n,'v10_payloads':36,'delta_payloads':3,'local_manifest_preserved':True,'network_used':False,'eviction_performed':False}))
