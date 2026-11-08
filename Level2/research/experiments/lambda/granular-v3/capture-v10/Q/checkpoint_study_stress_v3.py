"""Push the verified study checkpoint and reviewed isolated candidate changes."""
from pathlib import Path
import subprocess,re
root=Path(__file__).resolve().parents[1]
def git(*a,capture=False):return subprocess.run(['git',*a],cwd=root,check=True,text=True,capture_output=capture)
assert git('branch','--show-current',capture=True).stdout.strip()=='codex/lambda-granular-v3-r10'
assert not git('diff','--cached','--name-only',capture=True).stdout.strip()
files=[Path(__file__),root/'Q/update_study_stress_accounting_v3.py',root.parent/'ENGINEERING-JOURNAL.md',root.parents[4]/'reports/study-guide/edinburgh-study-guide.html']
for name in ('study-stress-accounting-checkpoint-v3','run-until-qualification-stress-route-candidate-v2'):
 files.extend(p for p in (root/'Q'/name).rglob('*') if p.is_file() and p.suffix in ('.py','.json','.md','.html'))
for aid in ('478d0f17753e4d6f9c45ff9d16f1af39','e339482902584a4eb7b2920e7be952b3','81df7888694840c0829e9cb2fa4a93d3','8104b0ef0bf84852923004a4237c689e'):
 files.extend((root/'evidence/actions'/aid).glob('*.json'))
secret=re.compile(rb'(?:AKIA[0-9A-Z]{16}|gh[pousr]_[A-Za-z0-9]{30,}|xoxb-[A-Za-z0-9-]{20,})')
for p in files:
 assert p.is_file() and not p.is_symlink() and p.stat().st_size<64*1024**2
 assert not secret.search(p.read_bytes())
git('add','-f','--',*map(str,sorted(set(files))))
git('diff','--cached','--check','--','*.py','*.json')
git('commit','-m','Update study checkpoint with stress limitations and strict runbook proof checks')
git('push','origin','codex/lambda-granular-v3-r10')
print(git('rev-parse','HEAD',capture=True).stdout.strip())
