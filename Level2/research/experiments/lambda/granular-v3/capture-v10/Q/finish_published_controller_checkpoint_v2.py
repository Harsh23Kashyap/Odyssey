"""Checkpoint only completed controller publication and source preparation evidence."""
import hashlib,json,re,subprocess
from pathlib import Path
r=Path(__file__).resolve().parents[1];repo=r.parents[5]
def out(*a):return subprocess.check_output(['git',*a],cwd=repo,text=True).strip()
assert out('branch','--show-current')=='codex/lambda-granular-v3-r10'
assert out('remote','get-url','origin')=='https://github.com/Harsh23Kashyap/Odyssey.git'
# A prior git add staged the public subset before refusing ignored evidence.
existing=set(out('diff','--cached','--name-only').splitlines())
b=r/'Q/runtime99-cohort-observer-transition-v1';files=[]
for name in ('metadata-publisher-v2','source-package-v1','graph-issuer-v3'):
 for p in (b/name).rglob('*'):
  if p.is_file() and not p.is_symlink() and p.suffix in ('.py','.json','.log') and '__pycache__' not in p.parts and p.name!='s3-preservation-progress-v1.json':files.append(p)
for n in ('publication-protocol-v2.json','publication_wire_v2.py','publish_runtime99_build_rekey_v7_candidate.py'):
 files.append(b/'metadata-publisher-v1'/n)
for rel in ('evidence/build/manifest.json','evidence/gates/build.json','Q/update_actual_published_controller_status_v2.py','Q/run_bounded_v9_preservation_v1.py','Q/issue_source_preservation_forecast_and_review_v1.py'):
 files.append(r/rel)
for action in ('9c16ef3071364fbeb57a8a7c9045dbf4','e88fc86f33cd45c9be397149f81c7d97','b9a3dc92f4494e5285cb968bb7915a8c','7772141fd89d4d56831fc697ebdcbab7'):
 for p in (r/'evidence/actions'/action).rglob('*'):
  if p.is_file() and p.suffix in ('.json','.py','.log'):files.append(p)
for sub in ('Q/closed-verify-local-identity-compression-v1','Q/actual-published-controller-status-v2','Q/study-published-controller-20261108-v1'):
 for p in (r/sub).rglob('*'):
  if p.is_file() and p.suffix in ('.py','.json','.html','.txt') and 'recovery' not in str(p.relative_to(r/sub)) and p.stat().st_size<1024**2:files.append(p)
files.extend([r.parent/'ENGINEERING-JOURNAL.md',repo/'Level2/reports/study-guide/edinburgh-study-guide.html',Path(__file__).resolve()])
files=sorted(set(files));pattern=re.compile(rb'(?:AKIA[0-9A-Z]{16}|gh[pousr]_[A-Za-z0-9]{20,}|xox[baprs]-[A-Za-z0-9-]{15,}|X-Amz-Signature=[A-Fa-f0-9]{32,})')
for p in files:
 assert p.is_file() and not p.is_symlink() and p.stat().st_size<64*1024**2,str(p)
 assert not pattern.search(p.read_bytes()),'SECRET_PATTERN:'+str(p)
assert existing <= {str(p.relative_to(repo)) for p in files} | {'Level2/research/experiments/lambda/granular-v3/capture-v10/Q/checkpoint_published_controller_v9_preparation_v1.py'}
subprocess.run(['git','add','-f','--',*[str(p.relative_to(repo)) for p in files]],cwd=repo,check=True)
subprocess.run(['git','-c','core.whitespace=-blank-at-eof','diff','--cached','--check'],cwd=repo,check=True)
subprocess.run(['git','commit','-m','Publish verified controller metadata and preserve V9 source package preparation'],cwd=repo,check=True)
subprocess.run(['git','push','origin','codex/lambda-granular-v3-r10'],cwd=repo,check=True,timeout=180)
print(json.dumps({'status':'SCOPED_PUBLICATION_CHECKPOINT_PUSHED','head':out('rev-parse','HEAD'),'ahead_behind':out('rev-list','--left-right','--count','HEAD...origin/codex/lambda-granular-v3-r10'),'files':len(files)}))
