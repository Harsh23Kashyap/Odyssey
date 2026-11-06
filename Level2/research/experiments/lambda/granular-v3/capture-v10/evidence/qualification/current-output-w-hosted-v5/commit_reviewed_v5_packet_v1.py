from pathlib import Path
import hashlib,json,re,subprocess
here=Path(__file__).resolve().parent;root=here.parents[2];repo=root.parents[5]
def git(*args):return subprocess.run(['git',*args],cwd=repo,capture_output=True,text=True,check=True).stdout.strip()
def safe(files):
 for p in files:
  assert p.is_file() and not p.is_symlink(),str(p)
  raw=p.read_bytes();assert not re.search(rb'(?:AKIA|ASIA)[A-Z0-9]{16}|[?&]X-Amz-Signature=[0-9a-f]{32}|gh[pousr]_[A-Za-z0-9]{20,}|-----BEGIN [A-Z ]*PRIVATE KEY-----\r?\n[A-Za-z0-9+/=]{32,}',raw),str(p)
def commit(files,msg):
 safe(files);assert not git('diff','--cached','--name-only')
 paths=sorted({str(p.relative_to(repo))for p in files});git('add','-f','--',*paths)
 assert set(git('diff','--cached','--name-only').splitlines())<=set(paths)
 print(git('-c','core.editor=true','commit','-m',msg));print('HEAD',git('rev-parse','HEAD'))
assert git('branch','--show-current')=='codex/lambda-granular-v3-r10'
assert git('rev-parse','HEAD')=='28fd72b67c8165e71f0cad6dc66fa0344fc97aff'
r=json.loads((here/'root-execution-review-v1.json').read_bytes())
for row in r['files']:
 p=root/row['path'];assert len(p.read_bytes())==row['bytes'] and hashlib.sha256(p.read_bytes()).hexdigest()==row['sha256']
files=[here/n for n in ['hosted_w_driver_v5.py','inputs-v5.json','setup_read_secrets_v5.py','source-repair-descriptor-v1.json','test_W_v5_repair.py','workflow-candidate-v1.yml','failure-diagnosis-and-successor-binding-requirements-v1.json','recursive-contract-and-review-sparse-audit-v1.json']]
files+=list((here/'fixture-json').glob('*.json'))
files+=[root/row['path']for row in r['files']if not subprocess.run(['git','ls-files','--error-unmatch','--',str((root/row['path']).relative_to(repo))],cwd=repo,capture_output=True).returncode==0]
files=[p for p in files if p.name not in ('root-execution-review-v1.json',)]
commit(files,'Package complete output fixture references and check compile-time inputs')
commit([here/'root-execution-review-v1.json',here/'root-execution-review-DRAFT-v1.json',here/'issue_root_review_v1.py',repo/'.github/workflows/edinburgh-granular-v3-output-w-native-v5.yml',here/'test_actual_sparse_preflight_v5.py',Path(__file__)],'Review bounded output build and functional workflow with exact source pins')
print('PUSH_NOT_PERFORMED_REQUIRE_EXACT_SPARSE_POSITIVE')
