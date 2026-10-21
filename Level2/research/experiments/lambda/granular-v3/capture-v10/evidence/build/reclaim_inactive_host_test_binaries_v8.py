from pathlib import Path
import hashlib,json,shutil,subprocess
root=Path(__file__).resolve().parents[2]
base=root/'target/host-qualification/debug'
active=subprocess.check_output(['ps','-axo','comm=,args='],text=True)
if str(base) in active:raise RuntimeError('DEFAULT_TARGET_PROCESS_ACTIVE')
terminal=json.loads((root/'evidence/actions/bd575dd3f7ab4693bf8a47ee14a14392/terminal.json').read_text())
assert terminal['status']=='SUCCEEDED' and terminal['result']['status']=='VERIFIED_LOCAL_ONLY'
files=[]
for directory in (base,base/'deps'):
 for p in directory.iterdir():
  if not p.is_file() or p.is_symlink() or p.suffix:continue
  with p.open('rb') as f:magic=f.read(4)
  if magic in (bytes.fromhex('cffaedfe'),bytes.fromhex('feedfacf'),bytes.fromhex('cafebabe')):files.append(p)
rows=[]
for p in sorted(files):
 h=hashlib.sha256()
 with p.open('rb') as f:
  for b in iter(lambda:f.read(1048576),b''):h.update(b)
 rows.append({'path':str(p.relative_to(root)),'bytes':p.stat().st_size,'sha256':h.hexdigest(),'inode':p.stat().st_ino})
out=root/'evidence/build/inactive-host-test-binaries-reclamation-v8.json'
with out.open('x') as f:json.dump({'scope':'Rebuildable completed macOS host verification executables only; exact source and passing test receipts, x86 binaries, frozen release packages and raw evidence preserved. Per-file executable hashes retained before deletion.','before_free_bytes':shutil.disk_usage(root).free,'files':rows},f,indent=2)
for p in files:p.unlink()
print(json.dumps({'files':len(rows),'logical_bytes':sum(r['bytes'] for r in rows),'after_free_bytes':shutil.disk_usage(root).free}))
