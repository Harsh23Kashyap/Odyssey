"""Run complete local gate with disk guard and explicit test-only debug metadata policy."""
import hashlib,json,os,sys,subprocess,shutil
from pathlib import Path
ROOT=Path.cwd().resolve()
OUT=ROOT/'evidence/qualification/integrated-repair-full-verification-v1'
GUARD=ROOT/'evidence/qualification/warm-off-vm-preparer-v6/storage_guard.py'
# Exact guard identity is validated against the separately frozen source inventory below.
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def write(name,x):
 with (OUT/name).open('x') as f:json.dump(x,f,indent=2);f.write('\n');f.flush();os.fsync(f.fileno())
# Guard SHA captured directly from qualified guard source, bound in policy at preparation.
policy=json.loads((OUT/'policy-v2.json').read_text())
assert sha(GUARD)==policy['guard_sha256']
assert not (OUT/'intent.json').exists()
for name in ('reclaim-done.json',):
 p=ROOT/'evidence/qualification/canonical-debug-cache-preservation-v3'/name
 assert json.loads(p.read_text())['status']=='EXACT_ARCHIVED_DEBUG_CACHE_RECLAIMED'
p=ROOT/'evidence/qualification/build-scratch-vm-ancestor-offload-v2/reclaim-done.json'
assert json.loads(p.read_text())['status']=='TWO_EXACT_S3_PROVEN_VM_ANCESTORS_OFFLOADED'
floor=51539607552
assert shutil.disk_usage(ROOT).free>=floor+3*1024**3
env=os.environ.copy()
env.update(CARGO_PROFILE_DEV_DEBUG='0',CARGO_PROFILE_TEST_DEBUG='0',CARGO_INCREMENTAL='0',PYTHONDONTWRITEBYTECODE='1')
command=[sys.executable,'-B',str(GUARD),'--work',str(ROOT),'--root',str(ROOT),'--floor-bytes',str(floor),'--start-headroom-bytes',str(1024**3),'--stop-headroom-bytes',str(512*1024**2),'--poll-ms','100','--receipt',str(OUT/'storage-guard.json'),'--cancel-receipt',str(OUT/'storage-cancel.json'),'--stdout',str(OUT/'verify.stdout.log'),'--stderr',str(OUT/'verify.stderr.log'),'--',sys.executable,'-B','python/campaign.py','verify-local']
write('intent.json',dict(command=command,test_environment={k:env[k] for k in ('CARGO_PROFILE_DEV_DEBUG','CARGO_PROFILE_TEST_DEBUG','CARGO_INCREMENTAL')},scope='Every canonical verify-local check retained; test-only symbols/incremental caches disabled. Release profile and worker workload unchanged.',free_before=shutil.disk_usage(ROOT).free,guard_sha256=sha(GUARD)))
r=subprocess.run(command,env=env)
write('result.json',dict(exit_code=r.returncode,free_after=shutil.disk_usage(ROOT).free,scope='Full verify-local gate; release build and Linux runtime qualification remain separate.'))
raise SystemExit(r.returncode)
