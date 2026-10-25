"""Remove only regenerable native Cargo debug cache after retaining qualified artifacts."""
from pathlib import Path
import json,hashlib,shutil,subprocess,os,time
R=Path('.').resolve();assert R.name=='capture-v10';target=R/'target/debug';assert target.is_dir() and not target.is_symlink() and target.resolve().parent==R/'target'
processes=subprocess.check_output(['ps','-axo','pid=,comm='],text=True)
for row in processes.splitlines():
 parts=row.strip().split(None,1)
 if len(parts)==2:assert Path(parts[1]).name not in ('cargo','cargo-lambda','rustc','zig'),row
manifest=json.loads((R/'evidence/build/manifest.json').read_text())
base=R/manifest['lambda_dir'];checks=[(R/manifest['worker_package_path'],manifest['package_sha256']),(R/manifest['telemetry_layer_path'],manifest['telemetry_layer_sha256']),(base/'bootstrap/bootstrap',manifest['bootstrap_sha256']),(base/'telemetry-extension/bootstrap',manifest['extension_sha256']),(base.parent/'telemetry-limit-launcher',manifest['launcher_sha256'])]
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
for p,d in checks:assert p.is_file() and sha(p)==d and not p.is_relative_to(target)
out=R/'evidence/qualification/platform-group-allocation-v1/deployment/debug-cache-reclamation-v1.json';assert not out.exists();before=shutil.disk_usage(R).free
rows=[{'path':str(p.relative_to(target)),'bytes':p.stat().st_size} for p in target.rglob('*') if p.is_file() and not p.is_symlink()]
report={'status':'STARTED','classification':'REGENERABLE_CARGO_DEBUG_CACHE_ONLY','path':'target/debug','started_utc_ns':time.time_ns(),'file_count':len(rows),'logical_bytes':sum(x['bytes'] for x in rows),'free_bytes_before':before,'preserved':['src','vendor','crates','config','all evidence and raw archives','all final qualified build packages/binaries','target/x86_64-unknown-linux-gnu','target/release'],'inventory':rows}
with out.open('x') as f:json.dump(report,f)
shutil.rmtree(target)
for p,d in checks:assert sha(p)==d
report.update(status='REMOVED_REGENERABLE_DEBUG_CACHE',completed_utc_ns=time.time_ns(),free_bytes_after=shutil.disk_usage(R).free,qualified_artifact_hashes_unchanged=True)
out.write_text(json.dumps(report,indent=2)+'\n');print(json.dumps({k:v for k,v in report.items() if k!='inventory'}))
