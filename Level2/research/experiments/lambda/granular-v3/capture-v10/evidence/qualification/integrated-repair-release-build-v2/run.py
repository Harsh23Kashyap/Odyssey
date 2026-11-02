import hashlib,json,os,subprocess,sys,shutil
from pathlib import Path
ROOT=Path.cwd().resolve()
OUT=ROOT/'evidence/qualification/integrated-repair-release-build-v2'
GUARD=ROOT/'evidence/qualification/warm-off-vm-preparer-v6/storage_guard.py'
policy=json.loads((OUT/'policy.json').read_text())
assert hashlib.sha256(GUARD.read_bytes()).hexdigest()==policy['guard_sha256']
sys.path.insert(0,str(ROOT/'python'))
from campaign import require_verified_sources
verified=require_verified_sources(ROOT)
floor=51539607552
assert shutil.disk_usage(ROOT).free>=floor+3*1024**3
command=[sys.executable,'-B',str(GUARD),'--work',str(ROOT),'--root',str(ROOT),'--floor-bytes',str(floor),'--start-headroom-bytes',str(1024**3),'--stop-headroom-bytes',str(512*1024**2),'--poll-ms','100','--receipt',str(OUT/'storage-guard.json'),'--cancel-receipt',str(OUT/'storage-cancel.json'),'--stdout',str(OUT/'build.stdout.log'),'--stderr',str(OUT/'build.stderr.log'),'--',sys.executable,'-B','evidence/qualification/integrated-repair-release-build-v2/freeze_then_build.py']
with (OUT/'intent.json').open('x') as f:json.dump(dict(status='STARTED_CANONICAL_RELEASE_BUILD',command=command,verified_source_identity_sha256=hashlib.sha256(json.dumps(verified,sort_keys=True,separators=(',',':')).encode()).hexdigest(),free_before=shutil.disk_usage(ROOT).free,worker_reuse=False,release_profile_override_requested=False,lambda_invocation=False),f,indent=2);f.write('\n');f.flush();os.fsync(f.fileno())
r=subprocess.run(command)
with (OUT/'result.json').open('x') as f:json.dump(dict(exit_code=r.returncode,free_after=shutil.disk_usage(ROOT).free,scope='Canonical x86 Linux worker/helper/static launcher release build only; Linux memory and campaign admission remain separate.'),f,indent=2);f.write('\n')
raise SystemExit(r.returncode)
