"""Push reviewed immutable staging and its receipt, excluding active publisher drafts."""
import subprocess,re
from pathlib import Path
r=Path(__file__).resolve().parents[1]
def git(*args,capture=False):return subprocess.run(['git',*args],cwd=r,check=True,text=True,capture_output=capture)
assert git('branch','--show-current',capture=True).stdout.strip()=='codex/lambda-granular-v3-r10'
assert not git('diff','--cached','--name-only',capture=True).stdout.strip()
base=r/'Q/runtime99-cohort-observer-transition-v1'
files=[Path(__file__),r/'Q/review_source_stage_v6_root_v1.py',r/'Q/define_controller_publication_protocol_v1.py',base/'metadata-publisher-v1/publication-protocol-v1.json',r.parent/'ENGINEERING-JOURNAL.md']
for name in ('source-contract-candidate-v5','source-contract-candidate-v6'):
 files.extend(p for p in (base/name).rglob('*') if p.is_file() and p.suffix in ('.json','.py','.md'))
for aid in ('fa61bd1970d24f2cb1a794a68a144152','8a10701f344444e28ee7ae89f9373707','fa11e7edcd4749abbe68f52e67a7a757','fb5787c4b1934d0382d780bd8f8559cd','838b038f452648d1a668b233acf295b1'):
 files.extend((r/'evidence/actions'/aid).glob('*.json'))
secret=re.compile(rb'(?:AKIA[0-9A-Z]{16}|gh[pousr]_[A-Za-z0-9]{30,}|xoxb-[A-Za-z0-9-]{20,})')
for p in files:
 assert p.is_file() and not p.is_symlink() and p.stat().st_size<64*1024**2
 assert not secret.search(p.read_bytes())
git('add','-f','--',*map(str,sorted(set(files))))
git('diff','--cached','--check','--','*.py','*.json')
git('commit','-m','Preserve reviewed controller transition staging and exact publication protocol')
git('push','origin','codex/lambda-granular-v3-r10')
print(git('rev-parse','HEAD',capture=True).stdout.strip())
