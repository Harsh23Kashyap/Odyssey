"""Push only closed V9 source preservation, activation/recovery and gate evidence."""
from pathlib import Path
import json,re,subprocess,time
r=Path(__file__).resolve().parents[1];repo=r.parents[5]
def out(*args):return subprocess.check_output(['git',*args],cwd=repo,text=True).strip()
assert out('branch','--show-current')=='codex/lambda-granular-v3-r10'
assert out('remote','get-url','origin')=='https://github.com/Harsh23Kashyap/Odyssey.git'
assert not out('diff','--cached','--name-only')
q=r/'Q';files=[]
dirs=['runtime99-cohort-observer-transition-v1/graph-issuer-v4','runtime99-cohort-observer-transition-v1/graph-install-v1','runtime99-cohort-observer-transition-v1/cap-selector-overlay-recovery-v1','actual-v9-source-closure-status-v3','actual-activated-controller-status-v4','actual-readiness-epoch-renewal-status-v5','study-v9-remote-closure-v1','study-activated-controller-v1']
for name in dirs:
 for p in (q/name).rglob('*'):
  if p.is_file() and not p.is_symlink() and '__pycache__' not in p.parts and p.suffix in ('.py','.json','.log','.txt','.html'):files.append(p)
for pat in ('repair_graph*.py','remove_unrecorded_historical_authority*.py','graph-*-patch-v1.json','apply_reviewed_graph*.py','issue_actual_cohort_graph*.py','issue_cohort_graph_install*.py','issue_cap_selector*.py','apply_cap_selector*.py','prepare_cap_selector*.py','update_actual_*controller_status*.py','update_actual_v9*.py','update_actual_readiness*.py','update_study_v9*.py','update_study_activated*.py','document_actual_controller_publication*.py','enforce_approved_cache_after_activation*.py'):
 files.extend(q.glob(pat))
for name in ('s3-preservation-progress-v1.json','remote-closure-v9-candidate.json'):
 files.append(q/'runtime99-cohort-observer-transition-v1/source-package-v1'/name)
files.append(q/'runtime99-cohort-observer-transition-v1/cap-bootstrap-v1/candidate-v6.json')
tri=r/'evidence/qualification/readiness-budget-epoch-v1/cell-cap-extension-three-cells-v1'
files.extend((tri/'controller-runtime99-bridge-candidate-v3').glob('*.json'))
files.extend(tri/n for n in ('candidate-v6.json','root-review-v6.json','activation-v6.json'))
files.extend(r/'evidence/gates'/n for n in ('forecast.json','inputs.json','input-heads.json','deploy.json'))
# Closed receipts only; exclude live campaign actions and any sealed action.
for folder in (r/'evidence/actions').iterdir():
 t=folder/'terminal.json'
 if not t.is_file() or t.stat().st_mtime<1794122800:continue
 d=json.loads(t.read_text());a=' '.join(map(str,d.get('argv',[])))
 if 'sealed-reserve' in a or d.get('sealed_reserve') is True:continue
 if d.get('operation') not in ('maintenance-command','forecast','inputs','input-heads','deploy','readiness'):continue
 for p in folder.rglob('*'):
  if p.is_file() and not p.is_symlink() and p.suffix in ('.json','.py','.log') and p.stat().st_size<2*1024**2:files.append(p)
files.extend([r.parent/'ENGINEERING-JOURNAL.md',repo/'Level2/reports/study-guide/edinburgh-study-guide.html',Path(__file__).resolve()])
files=sorted(set(files));secret=re.compile(rb'(?:AKIA[0-9A-Z]{16}|gh[pousr]_[A-Za-z0-9]{20,}|xox[baprs]-[A-Za-z0-9-]{15,}|X-Amz-Signature=[A-Fa-f0-9]{32,})')
for p in files:
 assert p.is_file() and not p.is_symlink() and p.stat().st_size<64*1024**2,str(p)
 assert not secret.search(p.read_bytes()),'SECRET_PATTERN:'+str(p)
paths=[str(p.relative_to(repo)) for p in files]
subprocess.run(['git','add','-f','--',*paths],cwd=repo,check=True)
assert set(out('diff','--cached','--name-only').splitlines())<=set(paths)
subprocess.run(['git','-c','core.whitespace=-blank-at-eof','diff','--cached','--check'],cwd=repo,check=True)
subprocess.run(['git','commit','-m','Verify V9 remote source closure and activate reviewed controller bridge'],cwd=repo,check=True)
subprocess.run(['git','push','origin','codex/lambda-granular-v3-r10'],cwd=repo,check=True,timeout=180)
print(json.dumps({'status':'VERIFIED_SOURCE_CLOSURE_AND_ACTIVATION_CHECKPOINT_PUSHED','head':out('rev-parse','HEAD'),'ahead_behind':out('rev-list','--left-right','--count','HEAD...origin/codex/lambda-granular-v3-r10'),'files':len(files)}))
