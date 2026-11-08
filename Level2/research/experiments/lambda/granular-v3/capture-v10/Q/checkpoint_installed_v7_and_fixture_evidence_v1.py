"""Push tested controller correction and honest verification follow-up evidence."""
import json,re,subprocess
from pathlib import Path
r=Path(__file__).resolve().parents[1]
def git(*a,capture=False):return subprocess.run(['git',*a],cwd=r,check=True,text=True,capture_output=capture)
assert git('branch','--show-current',capture=True).stdout.strip()=='codex/lambda-granular-v3-r10';assert not git('diff','--cached','--name-only',capture=True).stdout.strip()
b=r/'Q/runtime99-cohort-observer-transition-v1';result=json.loads((b/'install-transaction-v2/result.json').read_bytes());assert result['canonical_python_suite_exit_code']==0
files=[r/x for x in result['changed_paths']]+[Path(__file__),r.parent/'ENGINEERING-JOURNAL.md',r.parents[4]/'reports/study-guide/edinburgh-study-guide.html']
for name in ('prepare_cohort_observer_cap_bootstrap_v1.py','prepare_v6_install_transaction_v1.py','prepare_v7_install_transaction_v1.py','install_reviewed_v6_controller_v1.py','install_reviewed_v7_controller_v1.py','review_source_stage_v7_root_v1.py','verify_v6_transaction_rollback_v1.py','update_study_v6_transaction_checkpoint_v1.py','prepare_fixture_corrected_stage_v7_v1.py','repair_v7_draft_authority_literal_v1.py','prepare_v7_test_fixtures_v1.py','run_v7_fixture_subset_v1.py'):
 p=r/'Q'/name
 if p.is_file():files.append(p)
for name in ('source-contract-candidate-v7','cap-bootstrap-v1','install-transaction-v1','install-transaction-v2'):
 files.extend(p for p in (b/name).rglob('*') if p.is_file() and p.suffix in ('.py','.json','.md','.log'))
for aid in ('367a7a1b69e843538b3a27a254313660','ea5d4422991d42979df878aa98f7b701','d4fbdea28a354c50a1f00f7bece869c3','93762774d7e04f10a7f0febadfab45d1','cb7ebdbeb9794ccd88680b9c3eb15388','dd7277069f724c84bdd56acea7312583','51bd9a5d8fba497583a729622af2bc0b','55a6fe3415f14bfab4fd7e12cd37e961','cc944c44854b40519d323700045fb525','d49b02d96afe4180ace0774d9d417a58','457246fac764434b91439c0281122410','5ccefaed52e144098b8b33c5ec7d4088','333847f7da28406eaa7e8637c5eaa57c','e9fcb32ab10041b3a122847bad3e1e6e','da5fd7ae2a814e9ab34459da3db2aaf5','1af5d412acb84500af845ec2d0e82ea4'):
 d=r/'evidence/actions'/aid
 for name in ('started.json','terminal.json','input-snapshots.json','command.stderr.log','command.stdout.log','python-tests.stderr.log'):
  p=d/name
  if p.is_file():files.append(p)
secret=re.compile(rb'(?:AKIA[0-9A-Z]{16}|gh[pousr]_[A-Za-z0-9]{30,}|xoxb-[A-Za-z0-9-]{20,})')
for p in files:assert p.is_file() and not p.is_symlink() and p.stat().st_size<64*1024**2 and not secret.search(p.read_bytes())
git('add','-f','--',*map(str,sorted(set(files))))
git('-c','core.whitespace=-blank-at-eof','diff','--cached','--check','--','*.py','*.json')
git('commit','-m','Install tested controller correction and preserve local verification follow-up')
git('push','origin','codex/lambda-granular-v3-r10');print(git('rev-parse','HEAD',capture=True).stdout.strip())
