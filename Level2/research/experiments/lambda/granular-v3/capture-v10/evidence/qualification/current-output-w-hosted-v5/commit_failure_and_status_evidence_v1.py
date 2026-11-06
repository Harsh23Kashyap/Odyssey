from pathlib import Path
import subprocess,re
here=Path(__file__).resolve().parent;root=here.parents[2];repo=root.parents[5]
def git(*a):return subprocess.run(['git',*a],cwd=repo,capture_output=True,text=True,check=True).stdout.strip()
assert git('rev-parse','HEAD')=='4769e75a9a64aab8aa26f32d6a0e6bde98f2104c' and not git('diff','--cached','--name-only')
files=[root.parent/'ENGINEERING-JOURNAL.md',root.parents[4]/'reports/study-guide/edinburgh-study-guide.html']
files+=list((here.parent/'current-output-w-hosted-v4/run-42251752090-failure').glob('*'))
files+=[p for p in (here/'provenance-recovery-v1').rglob('*')if p.is_file()]
files+=[here/n for n in ['actual-sparse-v5-positive.json','record_repair_and_auth_state_v1.py','source-pushed-auth-pending-checkpoint-v1.json','recover_excluded_cache_headroom_v1.py','excluded-cache-headroom-recovery-v1.json','evict_verified_control_packet_cache_v1.py','verified-control-packet-cache-eviction-v1.json',Path(__file__).name]]
for p in files:
 assert p.is_file() and not p.is_symlink();raw=p.read_bytes();assert not re.search(rb'(?:AKIA|ASIA)[A-Z0-9]{16}|[?&]X-Amz-Signature=[0-9a-f]{32}|gh[pousr]_[A-Za-z0-9]{20,}|-----BEGIN [A-Z ]*PRIVATE KEY-----\r?\n[A-Za-z0-9+/=]{32,}',raw),str(p)
paths=sorted(str(p.relative_to(repo))for p in files);git('add','-f','--',*paths);assert set(git('diff','--cached','--name-only').splitlines())<=set(paths)
print(git('-c','core.editor=true','commit','-m','Preserve actual output failure, source preflight and current research status'));print('HEAD',git('rev-parse','HEAD'));print('PUSH_PENDING_AWS_INPUT_SETUP')
