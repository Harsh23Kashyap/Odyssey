"""Prepare a bounded lossless archive of exact local compiler outputs; never delete."""
import hashlib,json,os,shutil,tarfile,stat
from pathlib import Path
ROOT=Path.cwd().resolve()
SOURCE=ROOT/'target/debug'
OUT=ROOT/'evidence/qualification/canonical-debug-cache-preservation-v2'
FLOOR=51539607552
MAX_ARCHIVE=512*1024*1024
MARGIN=128*1024*1024
def sha(p):
 h=hashlib.sha256()
 with p.open('rb') as f:
  for b in iter(lambda:f.read(1048576),b''):h.update(b)
 return h.hexdigest()
def write(name,value):
 p=OUT/name
 with p.open('x') as f:
  json.dump(value,f,indent=2,sort_keys=True);f.write('\n');f.flush();os.fsync(f.fileno())
class GuardedOutput:
 def __init__(self,f):self.f=f;self.n=0
 def write(self,b):
  if self.n+len(b)>MAX_ARCHIVE:raise RuntimeError('ARCHIVE_CAP')
  if shutil.disk_usage(ROOT).free<FLOOR+MARGIN+len(b):raise RuntimeError('DISK_MARGIN')
  n=self.f.write(b);self.n+=n;return n
 def tell(self):return self.n
 def flush(self):return self.f.flush()
assert SOURCE.is_dir() and not SOURCE.is_symlink()
assert not (OUT/'intent.json').exists()
assert shutil.disk_usage(ROOT).free>FLOOR+MAX_ARCHIVE+MARGIN
paths=sorted(SOURCE.rglob('*'))
assert len(paths)<30000
assert all(not p.is_symlink() for p in paths)
files=[p for p in paths if p.is_file()]
assert all(stat.S_ISREG(p.stat().st_mode) for p in files)
assert sum(p.stat().st_size for p in files)<6*1024**3
identity=SOURCE.stat()
rows=[dict(path=str(p.relative_to(SOURCE)),bytes=p.stat().st_size,sha256=sha(p)) for p in files]
write('intent.json',dict(source=str(SOURCE),dev=identity.st_dev,inode=identity.st_ino,files=rows,source_bytes=sum(r['bytes'] for r in rows),scope='compiler outputs only; originals retained until separate remote verification and reviewed reclaim',floor_bytes=FLOOR,max_archive_bytes=MAX_ARCHIVE))
archive=OUT/'debug-cache.tar.gz'
with archive.open('xb') as raw:
 guarded=GuardedOutput(raw)
 with tarfile.open(fileobj=guarded,mode='w|gz',compresslevel=6,format=tarfile.PAX_FORMAT) as t:
  for p in files:
   info=t.gettarinfo(str(p),arcname=str(p.relative_to(SOURCE)))
   if info.isreg():
    with p.open('rb') as f:t.addfile(info,f)
   else:
    assert info.islnk() and info.linkname in {r['path'] for r in rows}
    t.addfile(info)
 raw.flush();os.fsync(raw.fileno())
expected={r['path']:r for r in rows};seen=set()
with tarfile.open(archive,'r:gz') as t:
 for m in t:
  assert (m.isfile() or m.islnk()) and m.name in expected and m.name not in seen
  if m.islnk():assert m.linkname in seen
  else:assert m.size==expected[m.name]['bytes']
  h=hashlib.sha256();n=0
  with t.extractfile(m) as f:
   for b in iter(lambda:f.read(1048576),b''):h.update(b);n+=len(b)
  assert n==expected[m.name]['bytes'] and h.hexdigest()==expected[m.name]['sha256']
  seen.add(m.name)
assert seen==set(expected)
assert all(sha(SOURCE/r['path'])==r['sha256'] for r in rows)
assert {str(p.relative_to(SOURCE)) for p in SOURCE.rglob('*') if p.is_file()}==set(expected)
write('prepared.json',dict(status='LOCAL_ARCHIVE_ALL_MEMBERS_VERIFIED',archive=str(archive),bytes=archive.stat().st_size,sha256=sha(archive),source_files=len(rows),source_bytes=sum(r['bytes'] for r in rows),deleted=False,remote_verified=False,free_bytes=shutil.disk_usage(ROOT).free))
print('LOCAL_ARCHIVE_ALL_MEMBERS_VERIFIED',len(rows),archive.stat().st_size)
