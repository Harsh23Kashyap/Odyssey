import hashlib,json
from pathlib import Path
B=Path(__file__).resolve().parent
F='8b178c97e102f3bbe6390e0a07987d7525b4bd4d7d8beb4958ad6a54a8761eb3'
M='058aa84b25035fde26c1d0fd7881160712b81d3eb84ea7f23eeabe03b3814976'
def sha(p):
 h=hashlib.sha256()
 with p.open('rb') as f:
  for b in iter(lambda:f.read(1024*1024),b''):h.update(b)
 return h.hexdigest()
result=[]
for name in ('q3-004','q9-001'):
 base=B/name
 for folder,manifest in [('fixture','preparation-manifest.json'),('bundle','selected-files.sha256.json')]:
  r=json.loads((base/folder/manifest).read_text())
  for row in r['files']:
   rel=Path(row['path']);assert not rel.is_absolute() and '..' not in rel.parts
   p=base/folder/rel;assert p.is_file() and not p.is_symlink()
   assert p.stat().st_size==row['bytes'] and sha(p)==row['sha256'],p
 lock=json.loads((base/'fixture/identity-lock.json').read_text());assert lock['source_freeze_manifest_sha256']==F and lock['build_manifest_sha256']==M
 prep=json.loads((base/'vm/preparation-receipt.json').read_text());assert prep['status']=='PREPARED_NOT_LAUNCHED'
 assert prep['guest_limits']['nic']=='none' and prep['guest_limits']['helper_address_space_limit_bytes']==41943040
 for key in ('host_guard','qemu_wrapper','guarded_launch_command','seed_iso','overlay'):
  r=prep[key];p=Path(r['path']);assert sha(p)==r['sha256'],key
 qmp=(base/'vm/qmp-path.txt').read_text().strip();assert qmp.startswith('/tmp/edinburgh-qual-') and len(qmp.encode())<100
 result.append({'fixture':name,'prepared_receipt_sha256':sha(base/'vm/preparation-receipt.json'),'fixture_manifest_sha256':sha(base/'fixture/preparation-manifest.json'),'file_identities_verified':True})
out=B/'root-prelaunch-review.json'
with out.open('x') as f:json.dump({'status':'ROOT_PRELAUNCH_IDENTITIES_VERIFIED','source_freeze':F,'build_manifest':M,'fixtures':result,'runtime_qualification_claimed':False},f,indent=2);f.write('\n')
print(json.dumps(result))
