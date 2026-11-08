"""Push completed gap diagnostics and verified historical-import evidence only."""
import subprocess,re
from pathlib import Path
root=Path(__file__).resolve().parents[1]
def git(*a,capture=False):return subprocess.run(['git',*a],cwd=root,check=True,text=True,capture_output=capture)
assert git('branch','--show-current',capture=True).stdout.strip()=='codex/lambda-granular-v3-r10'
assert not git('diff','--cached','--name-only',capture=True).stdout.strip()
files=[Path(__file__),root.parent/'ENGINEERING-JOURNAL.md',root.parents[4]/'reports/study-guide/edinburgh-study-guide.html',root/'Q/record_platform_calibration_gap_v1.py',root/'Q/advance_after_platform_calibration_v1.py',root/'evidence/platform/calibration/e24d9127dfd945d7b31ed1c550785f90/index.json']
for name in ('platform-calibration-gap-checkpoint-v1','platform-calibration-to-overhead-v1','historical-v2-import-verification-v1'):
 files.extend(p for p in (root/'Q'/name).rglob('*') if p.is_file() and p.suffix in ('.py','.json','.md'))
for aid in ('0b3ad9abf7764ea68ed1ed5244287928','168ecd424de442b382799044bf45a19a','2a62b3ff21364b16aafe85dc90a87da0','e05741cd5799444ba9fe266b80627683','0a0408d0ee6e4f86ab3212d06aa1e19d','cc60f2ba9883485390a3fee0dabd0714','18f7a15787d7465cae109d6ce1650a6c'):
 files.extend((root/'evidence/actions'/aid).glob('*.json'))
secret=re.compile(rb'(?:AKIA[0-9A-Z]{16}|gh[pousr]_[A-Za-z0-9]{30,}|xoxb-[A-Za-z0-9-]{20,})')
for p in files:
 assert p.is_file() and not p.is_symlink() and p.stat().st_size<64*1024**2
 assert not secret.search(p.read_bytes())
git('add','-f','--',*map(str,sorted(set(files))))
git('diff','--cached','--check','--','*.py','*.json')
git('commit','-m','Preserve incomplete platform calibration and historical import verification')
git('push','origin','codex/lambda-granular-v3-r10')
print(git('rev-parse','HEAD',capture=True).stdout.strip())
