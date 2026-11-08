"""Push actual frozen controller source and verified local transition evidence."""
import json,re,subprocess
from pathlib import Path
r=Path(__file__).resolve().parents[1]
def git(*args,capture=False):return subprocess.run(['git',*args],cwd=r,check=True,text=True,capture_output=capture)
assert git('branch','--show-current',capture=True).stdout.strip()=='codex/lambda-granular-v3-r10';assert not git('diff','--cached','--name-only',capture=True).stdout.strip()
b=r/'Q/runtime99-cohort-observer-transition-v1';c=json.loads((b/'source-contract-candidate-v8/source-contract-candidate-v1.json').read_bytes())
files=[Path(__file__),r/'evidence/source/freeze.json',r.parent/'ENGINEERING-JOURNAL.md',r.parents[4]/'reports/study-guide/edinburgh-study-guide.html']
for row in c['files']:
 files.extend((r/row['path'],r/'evidence/source/objects'/row['after']['sha256']))
for name in ('source-contract-candidate-v8','install-transaction-v3','hosted-prefreeze-candidate-v1','source-transition-proposal-v2'):
 files.extend(p for p in (b/name).rglob('*') if p.is_file() and p.suffix in ('.py','.json','.md','.log'))
for name in ('postfreeze-build-candidate-v1.json','postfreeze-build-candidate-result-v1.json','strict-source-transition-result-v1.json'):
 files.append(b/name)
for name in ('current-t01-historical-freeze-binding-v2','actual-frozen-controller-status-v1'):
 files.extend(p for p in (r/'Q'/name).rglob('*') if p.is_file() and p.suffix in ('.py','.json','.md','.html','.txt'))
for name in ('prepare_hosted_prefreeze_selector_candidate_v1.py','prepare_final_cohort_stage_v8_v1.py','review_source_stage_v8_root_v1.py','prepare_v8_install_transaction_v1.py','install_reviewed_v8_controller_v1.py','issue_final_hosted_prefreeze_review_v1.py','prepare_actual_frozen_controller_build_candidate_v1.py','issue_actual_source_transition_and_verify_v1.py','update_actual_frozen_controller_status_v1.py','update_study_actual_controller_freeze_v1.py'):
 files.append(r/'Q'/name)
q=r/'evidence/qualification/readiness-budget-epoch-v1/cell-cap-extension-three-cells-v1/controller-runtime99-cohort-observer-v1';files.extend(q.glob('*.json'))
for name in ('prepare','references','verify-local','freeze-source'):files.append(r/'evidence/gates'/f'{name}.json')
for aid in ('7aa9830ecb9f4a6893219cbb7f834c68','9c6bd80621e545f780154ea521700d42','2d25a44b7b6143d8a1dd43cc7b6fcbc6','bb68ad07bfe445408fd983587f6ad217','b8b45fe52c5f4408beeca0b729f1d1b5','40788b22132d4536a98583edce28130c','a8598171c00642cc845dbb3d963c0682','d50a2733094a4e1e8f7bd6dbdb75abcb','8b99073ce22f4d24969f38fa0b49ed12','89cbb7f337e94c41ab5f6e3f80b03967','6440548acf7f490880fb406b2a835bb0','de949daf8fc941559c3d7ffc6048c7a7','1aafb293c40d4516b33554760d76640b','aa9115c14b6e4f0c924695ef6d440455','bed1c7d0878f4d8ead9fa33f52f2d658'):
 d=r/'evidence/actions'/aid
 for name in ('started.json','terminal.json','input-snapshots.json','command.stderr.log','command.stdout.log','python-tests.stderr.log','hosted-native-test-adoption.json','local-checks.json'):
  p=d/name
  if p.is_file():files.append(p)
secret=re.compile(rb'(?:AKIA[0-9A-Z]{16}|gh[pousr]_[A-Za-z0-9]{30,}|xoxb-[A-Za-z0-9-]{20,})')
for p in files:assert p.is_file() and not p.is_symlink() and p.stat().st_size<64*1024**2 and not secret.search(p.read_bytes()),str(p)
git('add','-f','--',*map(str,sorted(set(files))))
git('-c','core.whitespace=-blank-at-eof','diff','--cached','--check','--','*.py','*.json')
git('commit','-m','Freeze verified controller source and preserve strict native transition evidence')
git('push','origin','codex/lambda-granular-v3-r10');print(git('rev-parse','HEAD',capture=True).stdout.strip())
