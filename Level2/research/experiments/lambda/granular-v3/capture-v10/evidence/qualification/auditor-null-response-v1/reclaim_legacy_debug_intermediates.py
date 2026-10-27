from pathlib import Path
import json,subprocess,shutil,time
root=Path.cwd(); target=root.parent/'cloudwatch-only-v1/target/debug'
assert target.is_dir() and not target.is_symlink()
assert not any(Path(x.strip()).name in ('cargo','rustc') for x in subprocess.check_output(['ps','-axo','comm='],text=True).splitlines())
files=sorted(p for p in target.rglob('*') if p.is_file() and not p.is_symlink() and p.suffix in ('.rlib','.rmeta','.o'))
rows=[{'path':str(p.relative_to(root.parent)),'bytes':p.stat().st_size} for p in files]
receipt=root/'evidence/build'/f'legacy-rebuildable-debug-intermediates-{time.time_ns()}.json'
record={'status':'INVENTORIED_BEFORE_PRUNE','scope':'Inactive cloudwatch-only-v1 generated debug rlib/rmeta/object files only; no source, evidence, executable, release binary or dependency source removed','before_free_bytes':shutil.disk_usage(root).free,'files':rows}
receipt.write_text(json.dumps(record,indent=2)+'\n')
for p in files:p.unlink()
record.update(status='REBUILDABLE_INTERMEDIATES_PRUNED',logical_bytes_removed=sum(x['bytes'] for x in rows),after_free_bytes=shutil.disk_usage(root).free)
receipt.write_text(json.dumps(record,indent=2)+'\n')
print(json.dumps({'receipt':str(receipt.relative_to(root)),'files':len(files),'logical_bytes_removed':record['logical_bytes_removed'],'free_bytes':record['after_free_bytes']}))
