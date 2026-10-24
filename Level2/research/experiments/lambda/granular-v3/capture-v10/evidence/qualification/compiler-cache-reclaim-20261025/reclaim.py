"""Remove only reconstructible compiler intermediates after gate-path checks."""
from pathlib import Path
import sys,json,subprocess,hashlib
root=Path(__file__).resolve().parents[3];sys.path.insert(0,str(root/'python'))
from actions import digest,atomic_create_json
folder=Path(__file__).resolve().parent
processes=subprocess.check_output(['ps','-axo','comm='],text=True)
assert not any(Path(line.strip()).name in ('cargo','cargo-lambda','rustc','zig','cc','clang','clang++','rust-lld','ld','ld64','lld','cc1','cc1plus') for line in processes.splitlines()),'LIVE_COMPILER'
target=(root/'target/debug').resolve();assert target.is_dir() and not (root/'target').is_symlink()
for gate in (root/'evidence/gates').glob('*.json'):
 d=json.loads(gate.read_text());p=root/d['receipt_path'];receipt=json.loads(p.read_text())
 for output in receipt.get('outputs',[]):
  q=(root/output['path']).resolve();assert not q.is_relative_to(target),'GATE_REFERENCES_COMPILER_CACHE'
rows=[];size=0
for p in sorted((target/'deps').glob('*'),key=lambda p:p.stat().st_size,reverse=True):
 if p.is_file() and not p.is_symlink() and p.suffix in ('.rlib','.rmeta','.o'):
  rows.append({'path':str(p.relative_to(root)),'bytes':p.stat().st_size,'sha256':digest(p)});size+=p.stat().st_size
  if size>=4*1024**3:break
assert size>=3*1024**3
atomic_create_json(folder/'inventory.json',{'scope':'REBUILDABLE_TARGET_DEBUG_INTERMEDIATES_ONLY','rows':rows,'bytes':size,'source_and_packages_preserved':True})
for row in rows:
 p=root/row['path'];assert p.is_file() and not p.is_symlink() and p.resolve().is_relative_to(target)
 assert p.stat().st_size==row['bytes'] and digest(p)==row['sha256'];p.unlink()
import shutil
free=shutil.disk_usage(root).free
atomic_create_json(folder/'result.json',{'removed_files':len(rows),'logical_bytes':size,'free_bytes':free,'disk_guard_pass':free>=51539607552})
assert free>=51539607552,'GUARD_STILL_LOW'
print(json.dumps({'removed_files':len(rows),'logical_bytes':size,'free_bytes':free}))
