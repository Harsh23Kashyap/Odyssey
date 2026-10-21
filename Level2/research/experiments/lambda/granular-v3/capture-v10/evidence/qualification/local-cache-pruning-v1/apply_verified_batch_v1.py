"""Reclaim only the root-reviewed, remotely verified duplicate cache batch."""
from pathlib import Path
import hashlib,json,os,shutil,subprocess
ROOT=Path(__file__).resolve().parents[3]
def sha(p):
 h=hashlib.sha256()
 with p.open('rb') as f:
  for b in iter(lambda:f.read(8*1024**2),b''):h.update(b)
 return h.hexdigest()
manifest=Path(__file__).with_name('pruning-manifest.json')
assert sha(manifest)=='5deef1b6161a6e712fa5e0ce90dc18dd4405d3b7ca416801f17033ea9477e17d'
v=json.loads(manifest.read_text());assert len(v['candidates'])==12
for line in subprocess.check_output(['ps','-axo','comm='],text=True).splitlines():
 assert Path(line.strip()).name not in ('qemu-system-x86_64','cargo','rustc'),'ACTIVE_VM_OR_COMPILER'
allowed=[(ROOT/'evidence/qualification/memory-probe').resolve(),Path('/tmp/edinburgh-qual').resolve()]
paths=[]
for row in v['candidates']:
 p=Path(row['path']);assert p.is_file() and not p.is_symlink()
 resolved=p.resolve();assert any(resolved.is_relative_to(a) for a in allowed)
 assert p.name.endswith(('.tar.gz','.qcow2'))
 assert p.stat().st_size==row['bytes'] and sha(p)==row['sha256']
 for field in ('receipt','index'):
  ref=Path(row[field]['path']);assert ref.is_file() and sha(ref)==row[field]['sha256']
 receipt=json.loads(Path(row['receipt']['path']).read_text())
 assert any(o.get('key')==row['remote']['key'] and o.get('sha256')==row['remote']['sha256'] and o.get('bytes')==row['remote']['bytes'] and o.get('full_get_sha256_verified') is True for o in receipt['objects'])
 assert row['remote']['full_get_sha256_verified'] is True and row['index']['full_get_sha256_verified'] is True
 paths.append(resolved)
assert len(set(paths))==12
parent=ROOT/'evidence/qualification/memory-probe/full-system-x86-v1/run-003/offline-run.qcow2'
chain=json.loads(subprocess.check_output(['qemu-img','info','--backing-chain','--output=json',str(parent)],text=True))
assert isinstance(chain,list)
for entry in chain:
 assert Path(entry['filename']).resolve() not in paths
journal=Path(__file__).with_name('applied-batch-v1.jsonl')
with journal.open('x') as f:
 def emit(value):f.write(json.dumps(value,sort_keys=True)+'\n');f.flush();os.fsync(f.fileno())
 before=shutil.disk_usage(ROOT).free
 emit({'status':'STARTED','manifest_sha256':sha(manifest),'files':12,'before_free_bytes':before,'parent_backing_chain':chain})
 for row in v['candidates']:
  p=Path(row['path']);emit({'status':'UNLINK_STARTED','path':str(p),'sha256':row['sha256'],'remote':row['remote']});p.unlink();emit({'status':'LOCAL_CACHE_UNLINKED','path':str(p),'remote_bytes_retained':True})
 after=shutil.disk_usage(ROOT).free
 emit({'status':'COMPLETE','removed_files':12,'logical_bytes':sum(r['bytes'] for r in v['candidates']),'after_free_bytes':after,'observed_free_change_bytes':after-before,'dispatch_threshold_bytes':48*1024**3,'dispatch_threshold_met':after>=48*1024**3})
print(json.dumps({'status':'VERIFIED_LOCAL_CACHE_BATCH_RECLAIMED','removed_files':12,'before_free_bytes':before,'after_free_bytes':after,'observed_free_change_bytes':after-before,'dispatch_threshold_met':after>=48*1024**3}))
