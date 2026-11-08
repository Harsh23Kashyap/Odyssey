"""Checkpoint completed recovery evidence only; no campaign admission changes."""
import subprocess,re
from pathlib import Path
root=Path(__file__).resolve().parents[1]
def git(*args,capture=False):
 return subprocess.run(['git',*args],cwd=root,check=True,text=True,capture_output=capture)
assert git('branch','--show-current',capture=True).stdout.strip()=='codex/lambda-granular-v3-r10'
assert not git('diff','--cached','--name-only',capture=True).stdout.strip()
files=[Path(__file__),root.parent/'ENGINEERING-JOURNAL.md']
for name in ('pack_redundant_git_objects_v1.py','pack_all_loose_git_objects_v2.py','record_git_headroom_recovery_v1.py'):
 files.append(root/'Q'/name)
for name in ('git-object-packing-v1','git-all-loose-object-packing-v2','git-headroom-recovery-checkpoint-v1','expected-stress-accounting-close-readiness-v2','run-until-qualification-stress-route-candidate-v1','run-until-qualification-stress-route-candidate-v2','post-qualification-runbook-readiness-v1'):
 files.extend(p for p in (root/'Q'/name).rglob('*') if p.is_file() and p.suffix in ('.py','.json','.md','.diff'))
for action in ('b030225006164bda893593667ea4eab5','7d9e36a070ef489da51bc5d4c72433d5','33af75927bc1493e8f00b824b252a9cf','cc1e04df671442b69753efdd7e5f7b92','dc36ef1dee0f4041b650360557cb8adf','aaf9aec26c49483195c01d64b20a76c1','17594fd5f1654b49a81a9e067d9f7cf5'):
 files.extend((root/'evidence/actions'/action).glob('*.json'))
secret=re.compile(rb'(?:AKIA[0-9A-Z]{16}|gh[pousr]_[A-Za-z0-9]{30,}|xoxb-[A-Za-z0-9-]{20,})')
for p in files:
 assert p.is_file() and not p.is_symlink() and p.stat().st_size<64*1024**2
 assert not secret.search(p.read_bytes())
git('add','-f','--',*map(str,sorted(set(files))))
git('diff','--cached','--check','--','*.py','*.json','*.diff')
git('commit','-m','Preserve verified disk recovery and isolated qualification runbook candidate')
git('push','origin','codex/lambda-granular-v3-r10')
print(git('rev-parse','HEAD',capture=True).stdout.strip())
