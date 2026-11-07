import json,hashlib,stat
from pathlib import Path
root=Path.cwd(); path='Q/historical-inactive-artifact-preservation-v5/inventory-v5.json'; raw=(root/path).read_bytes(); assert hashlib.sha256(raw).hexdigest()=='959e42ee7b70b3359ab2d7e49428a77b5c6426c8916e33928296b9b74a87b436'; d=json.loads(raw); rows=d['members']; assert len(rows)==22 and sum(r['bytes'] for r in rows)==391718533
prior=set()
for ref in d['previous_inventory_refs']:
 b=(root/ref['path']).read_bytes(); assert len(b)==ref['bytes'] and hashlib.sha256(b).hexdigest()==ref['sha256']; x=json.loads(b)
 for row in x.get('members',[]): prior.add(row['path'])
protected=set(d['current_strict_proof_paths'])|set(d['current_native_paths_protected'])|set(d['current_toolchain_input_paths'])|prior
for row in rows:
 path=Path(row['path']); assert not path.is_absolute() and '..' not in path.parts and not set(path.parts)&{'reserve','sealed-reserve','trace','objects','source'}; assert any(str(path).startswith(v+'/') for v in d['candidate_family_roots']); assert str(path) not in protected and not any(str(path).startswith(v) for v in d['current_w_protected_prefixes']); p=root/path; assert not p.is_symlink(); s=p.stat(); assert s.st_nlink==row['nlink']==1 and s.st_ino==row['inode'] and s.st_dev==row['device'] and s.st_size==row['bytes'] and s.st_mtime_ns==row['mtime_ns'] and stat.S_IMODE(s.st_mode)==row['mode']; b=p.read_bytes(); assert hashlib.sha256(b).hexdigest()==row['sha256']; assert b[:4] in (b'PK\x03\x04',b'\x7fELF')
for ref in d['current_native_artifact_refs']:
 b=(root/ref['path']).read_bytes(); assert len(b)==ref['bytes'] and hashlib.sha256(b).hexdigest()==ref['sha256']
for name in ('current_build_manifest_ref','current_runtime99_index_ref','current_strict_result_ref'):
 ref=d[name]; b=(root/ref['path']).read_bytes(); assert len(b)==ref['bytes'] and hashlib.sha256(b).hexdigest()==ref['sha256']
print(json.dumps({'status':'ALL_22_INACTIVE_PATHS_BYTES_MODES_STATS_AND_LIVE_PROTECTIONS_VERIFIED_NO_UPLOAD_NO_RELEASE','files':len(rows),'bytes':sum(r['bytes'] for r in rows),'prior_path_count':len(prior),'prior_path_count_does_not_assert_local_presence':True,'inactive_duplicate_hashes_permitted_only_when_exact_current_paths_protected':True}))
