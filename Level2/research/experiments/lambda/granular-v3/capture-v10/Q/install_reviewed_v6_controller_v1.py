"""Install the exact reviewed controller delta under lock with rollback on failure."""
import argparse,hashlib,json,os,stat,sys,subprocess
from pathlib import Path
r=Path(__file__).resolve().parents[1];sys.path.insert(0,str(r/'python'))
from actions import campaign_lock
ap=argparse.ArgumentParser();ap.add_argument('--source-review',required=True);ap.add_argument('--source-review-sha256',required=True);a=ap.parse_args()
b=r/'Q/runtime99-cohort-observer-transition-v1';p=b/'install-transaction-v1/plan.json';plan=json.loads(p.read_bytes())
def sha(raw):return hashlib.sha256(raw).hexdigest()
def ident(p):
 raw=p.read_bytes();return {'bytes':len(raw),'sha256':sha(raw),'mode':stat.S_IMODE(p.stat().st_mode)}
vpath=r/a.source_review;assert vpath.resolve().is_relative_to(b.resolve()) and not vpath.is_symlink()
raw=vpath.read_bytes();assert sha(raw)==a.source_review_sha256
v=json.loads(raw);assert v['status']=='ROOT_REVIEWED_STAGED_INTEGRATION_FOR_OFFLINE_QUALIFICATION_ONLY' and v['installation'] is False
contract=b/'source-contract-candidate-v6/source-contract-candidate-v1.json';cr={'path':str(contract.relative_to(r)),'bytes':contract.stat().st_size,'sha256':sha(contract.read_bytes())}
assert v['contract_ref']==cr
out=b/'install-transaction-v1/result.json';assert not out.exists()
def replace(path,raw,mode):
 tmp=path.with_name(path.name+'.v6-install-tmp');assert not tmp.exists()
 with tmp.open('xb') as s:s.write(raw);s.flush();os.fsync(s.fileno())
 tmp.chmod(mode);os.replace(tmp,path)
 fd=os.open(path.parent,os.O_RDONLY);os.fsync(fd);os.close(fd)
with campaign_lock(r):
 for ref in plan['source_parent'].values():
  x=ident(r/ref['path']);assert x['bytes']==ref['bytes'] and x['sha256']==ref['sha256']
 for row in plan['changes']:
  target=r/row['path'];assert not target.is_symlink()
  assert (ident(target) if target.exists() else None)==row['before']
  assert ident(r/row['staged_path'])==row['after']
 # Stream only public ledgers; the unopened reserve is outside this transition.
 assert (r/'evidence/raw').is_dir()
 for ledger in (r/'evidence/raw').glob('*.jsonl'):
  if ledger.parent.name=='sealed-reserve':continue
  dispatched=set();settled=set()
  for line in ledger.open():
   x=json.loads(line);kind=x.get('record_type');aid=x.get('attempt_id')
   if kind=='DISPATCH':dispatched.add(aid)
   elif kind in ('OUTCOME','RESOLUTION'):settled.add(aid)
  assert not dispatched-settled,('PENDING_DISPATCHES',str(ledger))
 done=[]
 try:
  for row in plan['changes']:
   replace(r/row['path'],(r/row['staged_path']).read_bytes(),row['after']['mode']);done.append(row)
  for row in plan['changes']:assert ident(r/row['path'])==row['after']
  subprocess.run([sys.executable,'-B','-m','unittest','discover','-s','tests','-v'],cwd=r,check=True)
 except BaseException:
  for row in reversed(done):
   target=r/row['path']
   if row['before'] is None:target.unlink()
   else:replace(target,(b/'install-transaction-v1/beforeimages'/row['path']).read_bytes(),row['before']['mode'])
  raise
 result={'status':'EXACT_CONTROLLER_DELTA_INSTALLED_PENDING_NORMAL_VERIFICATION','contract_ref':cr,'source_review_ref':{'path':a.source_review,'bytes':len(raw),'sha256':sha(raw)},'changed_paths':[x['path'] for x in done],'canonical_python_suite_exit_code':0,'native_binary_changed':False,'freeze_or_build_changed':False,'gate_written':False,'campaign_admission':False,'deployment_authorized':False}
 out.write_text(json.dumps(result,indent=2)+'\n');print(json.dumps(result))
