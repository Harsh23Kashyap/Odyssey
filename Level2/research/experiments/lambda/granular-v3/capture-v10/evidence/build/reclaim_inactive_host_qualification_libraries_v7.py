from pathlib import Path
import json,shutil,subprocess
root=Path(__file__).resolve().parents[2]
for line in subprocess.check_output(['ps','-axo','comm='],text=True).splitlines():
 if Path(line.strip()).name in ('cargo','rustc'):raise RuntimeError('ACTIVE_COMPILER')
terminal=json.loads((root/'evidence/actions/bd575dd3f7ab4693bf8a47ee14a14392/terminal.json').read_text())
assert terminal['status']=='SUCCEEDED' and terminal['result']['status']=='VERIFIED_LOCAL_ONLY'
base=(root/'target/host-qualification/debug').resolve(strict=True)
assert base.is_relative_to((root/'target').resolve(strict=True))
files=sorted(p for p in base.rglob('*') if p.is_file() and not p.is_symlink() and p.suffix in ('.rlib','.rmeta','.o'))
assert all(p.resolve().is_relative_to(base) for p in files)
rows=[{'path':str(p.relative_to(root)),'bytes':p.stat().st_size,'mtime_ns':p.stat().st_mtime_ns} for p in files]
out=root/'evidence/build/inactive-host-qualification-libraries-reclamation-v7.json'
with out.open('x') as f:json.dump({'scope':'Rebuildable host verification static libraries/metadata/objects after final tests passed; all executables/dynamic libraries/release files/source/raw evidence preserved','before_free_bytes':shutil.disk_usage(root).free,'files':rows},f,indent=2)
for p in files:p.unlink()
print(json.dumps({'files':len(rows),'logical_bytes':sum(r['bytes'] for r in rows),'after_free_bytes':shutil.disk_usage(root).free}))
