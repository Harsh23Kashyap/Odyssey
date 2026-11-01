"""Exact reviewed compiler intermediates only; inspect default, root owns apply."""
import argparse,hashlib,json,os,stat,subprocess,sys,time,uuid,shutil
from pathlib import Path
REPO=Path(__file__).resolve().parents[9];ROOT=Path(__file__).resolve().parents[3];HERE=Path(__file__).resolve().parent
MIN_FREE=51539607552
RESTORE_METADATA_RESERVE=160*1024**2
FIXED_INVENTORY_REL='evidence/qualification/future-dev-intermediate-reclaim-v1/eligible-files.json'
FIXED_INVENTORY_SHA='2aa1fb0c3f9adf0395b739a8f0f3bc6643111305c10d13194f4eb4e11f0bf2dc'
def restore_space_guard(free, restore):
 need(free >= (RESTORE_METADATA_RESERVE if restore else MIN_FREE),'RESTORE_METADATA_RESERVE' if restore else 'MIN_FREE_GUARD')
def fixed_inventory(root,path):
 expected=clean_path(root,FIXED_INVENTORY_REL);need(Path(path).absolute()==expected.absolute() and sha(expected)==FIXED_INVENTORY_SHA,'FIXED_SELECTION_CHANGED')
 value=json.loads(Path(path).read_bytes());need(len(value['eligible_files'])==5379,'FIXED_SELECTION_COUNT');return value
ROOTS=('crates/granular-trace/target/debug','cloudwatch-only-v1/target/debug','cloudwatch-only-v1/crates/granular-trace/target/debug','cloudwatch-only-v2/crates/granular-trace/target/debug','capture-v3/crates/granular-trace/target/debug','capture-v9/crates/granular-trace/target/debug')
def need(ok,code):
 if not ok:raise ValueError(code)
def sha(p):
 h=hashlib.sha256()
 with Path(p).open('rb') as f:
  for b in iter(lambda:f.read(1024*1024),b''):h.update(b)
 return h.hexdigest()
def clean_path(repo,name):
 rel=Path(name);need(not rel.is_absolute() and '..' not in rel.parts,'UNSAFE_PATH');p=repo
 for part in rel.parts:p/=part;need(not p.is_symlink(),'SYMLINK_REFUSED')
 return p
def identity(p):
 s=p.lstat();need(stat.S_ISREG(s.st_mode) and not s.st_mode&0o111 and p.suffix in ('.rlib','.rmeta','.o'),'NOT_ELIGIBLE_COMPILER_INTERMEDIATE')
 return [s.st_dev,s.st_ino,s.st_size,s.st_mtime_ns,s.st_ctime_ns,s.st_mode,s.st_nlink]
def live_compile():
 r=subprocess.run(['pgrep','-alf','(^|/)(cargo|rustc|rust-lld|ld.lld)( |$)'],capture_output=True,text=True);need(r.returncode in (0,1),'PROCESS_CHECK_FAILED');need(not r.stdout.strip(),'LIVE_COMPILER_REFUSED')
def tracked(repo):
 r=subprocess.run(['git','ls-files','-z'],cwd=repo,capture_output=True);need(r.returncode==0,'GIT_CHECK_FAILED');return set(r.stdout.decode().split('\0'))
def validate_row(repo,row,tracked_names):
 p=clean_path(repo,row['path']);g=repo/'Level2/research/experiments/lambda/granular-v3';need(any(p.is_relative_to(g/x) for x in ROOTS),'OUTSIDE_EXACT_DEV_ROOTS');need(row['path'] not in tracked_names,'TRACKED_FILE_REFUSED');need(identity(p)==row['stat'],'FILE_METADATA_CHANGED');need(sha(p)==row['sha256'] and identity(p)==row['stat'],'FILE_BYTES_CHANGED');return p
def current_protected(root):
 """Capture ACTUAL future identities, never an earlier206-attempt snapshot."""
 names={'evidence/source/freeze.json','evidence/build/manifest.json','evidence/qualification/telemetry-allocation-x86.json','config/campaign.json','python/calibration_epoch_auditor_contract.json','python/calibration_epoch_auditor_review.json','python/calibration_epoch_runtime_binding.json'}
 build=json.loads((root/'evidence/build/manifest.json').read_bytes());contract=json.loads((root/'python/calibration_epoch_auditor_contract.json').read_bytes());names.update(contract['managed_source_hashes'])
 for key,legacy in [('worker_package_path','worker.zip'),('telemetry_layer_path','telemetry-layer.zip')]:names.add(build.get(key) or 'evidence/build/'+legacy)
 names.add('evidence/control/stop-request.json');mandatory=set(names)
 policy=json.loads((root/'python/archive_auditor_binding.json').read_bytes())
 names.update(policy[k] for k in ('session_ledger_path','job_ledger_path','job_registry_path','job_status_path'))
 names.update('evidence/raw/'+b+'.jsonl' for b in ('readiness','stress','calibration','overhead','faults','auxiliary','discovery'))
 need(not (root/'evidence/control/stop-resumed.json').exists() and not (root/'evidence/control/stop-resumed.json').is_symlink(),'LIVE_ACK_REFUSED')
 result={}
 for name in sorted(names):
  p=clean_path(root,name);need(name not in mandatory or p.is_file(),'PROTECTED_REQUIRED_FILE_MISSING:'+name);result[name]={'exists':p.exists(),'bytes':p.stat().st_size if p.exists() else None,'sha256':sha(p) if p.exists() else None}
 return result
def durable(path,value):
 path.parent.mkdir(parents=True,exist_ok=True);raw=(json.dumps(value,sort_keys=True)+'\n').encode()
 with path.open('xb') as f:f.write(raw);f.flush();os.fsync(f.fileno())
 fd=os.open(path.parent,os.O_RDONLY)
 try:os.fsync(fd)
 finally:os.close(fd)
def inspect(repo,inventory,*,restore=False):
 live_compile();restore_space_guard(shutil.disk_usage(repo).free,restore);names=tracked(repo)
 for row in inventory['eligible_files']:validate_row(repo,row,names)
 return {'status':'DRY_RUN_EXACT_FILES_VALIDATED_NO_DELETE','files':len(inventory['eligible_files']),'logical_bytes':sum(r['stat'][2] for r in inventory['eligible_files'])}
def refuse_current_proof_references(repo,inventory):
 g=repo/'Level2/research/experiments/lambda/granular-v3';selected={str(repo/r['path']) for r in inventory['eligible_files']};scopes=[clean_path(repo,x) for x in inventory['proof_scan_scopes']]
 command=['rg','-l','--glob','*.json','--glob','!**/rootview*/**','--glob','!**/candidate/**','--glob','!**/rollback-snapshot/**','--glob','!**/source-snapshot/**','--glob','!**/reserve/**','--glob','!**/sealed-reserve/**','--glob','!**/confirmation/**','--max-filesize','32M','target/debug',*map(str,scopes)]
 result=subprocess.run(command,capture_output=True,text=True);need(result.returncode in (0,1),'PROOF_SCAN_FAILED')
 for name in result.stdout.splitlines():
  file=Path(name)
  if file.is_relative_to(HERE):continue
  # Preserve immutable original selection metadata; permit only these exact bytes.
  original=ROOT/FIXED_INVENTORY_REL
  if file.resolve()==original.resolve():
   need(sha(file)==FIXED_INVENTORY_SHA,'ORIGINAL_SELECTION_METADATA_CHANGED');continue
  rel=file.relative_to(g);owner=g/rel.parts[0] if rel.parts[0].startswith(('capture-v','cloudwatch-only-v')) else g
  try:document=json.loads(file.read_bytes())
  except (ValueError,UnicodeError):raise ValueError('PROOF_JSON_UNREADABLE:'+name)
  todo=[(document,None)]
  while todo:
   value,parent=todo.pop()
   if isinstance(value,dict):todo.extend((v,value) for v in value.values())
   elif isinstance(value,list):todo.extend((v,parent) for v in value)
   elif isinstance(value,str) and 'target/debug' in value and isinstance(parent,dict) and any(k in parent for k in ('sha256','sha256_hex','digest','expected_sha256')):
    choices=[Path(value)] if Path(value).is_absolute() else [repo/value,g/value,owner/value]
    need(not any(str(p) in selected for p in choices),'CURRENT_HASH_BOUND_PROOF_NAMES_CANDIDATE')

def apply(repo,root,inventory_path,review_path,*,restore=False):
 # No caller may skip actual native lock or exact review, even when source is unchanged.
 sys.path.insert(0,str(root/'python'));from actions import campaign_lock
 with campaign_lock(root):
  inventory=fixed_inventory(root,inventory_path);review=json.loads(review_path.read_bytes())
  expected={'inventory_sha256':sha(inventory_path),'tool_sha256':sha(Path(__file__))}
  need(review.get('status')=='ROOT_APPROVED_EXACT_DEV_INTERMEDIATE_UNLINK' and all(review.get(k)==v for k,v in expected.items()),'EXACT_ROOT_REVIEW_REQUIRED')
  need(not restore or review.get('restore_headroom_only')is True and review.get('worker_dispatch_floor_bytes')==MIN_FREE and review.get('metadata_reserve_bytes')==RESTORE_METADATA_RESERVE,'EXACT_RESTORE_REVIEW_REQUIRED')
  inspect(repo,inventory,restore=restore);refuse_current_proof_references(repo,inventory);before=current_protected(root);names=tracked(repo);directory=HERE/'transactions'/uuid.uuid4().hex
  if (HERE/'transactions').exists():
   need(all((p/'terminal.json').is_file() for p in (HERE/'transactions').iterdir()),'UNFINISHED_TRANSACTION_MANUAL_RECONCILIATION_REQUIRED')
  durable(directory/'intent.json',{'status':'STARTED','authorization':expected,'review_sha256':sha(review_path),'protected_before':before,'free_before':shutil.disk_usage(repo).free,'restore_headroom_only':restore,'worker_dispatch_floor_bytes':MIN_FREE,'metadata_reserve_bytes':RESTORE_METADATA_RESERVE,'inventory':inventory})
  try:
   for i,row in enumerate(inventory['eligible_files']):
    restore_space_guard(shutil.disk_usage(repo).free,restore);live_compile();p=validate_row(repo,row,names);live_compile();need(identity(p)==row['stat'],'FINAL_FILE_METADATA_CHANGED')
    durable(directory/f'{i:05d}-started.json',row);live_compile();p=validate_row(repo,row,names);p.unlink();fd=os.open(p.parent,os.O_RDONLY)
    try:os.fsync(fd)
    finally:os.close(fd)
    durable(directory/f'{i:05d}-done.json',{'path':row['path'],'sha256':row['sha256']})
   need(current_protected(root)==before,'PROTECTED_IDENTITY_CHANGED');after_free=shutil.disk_usage(repo).free;restored=after_free>=MIN_FREE;durable(directory/'terminal.json',{'status':'COMPLETE' if restored else 'INCOMPLETE_HEADROOM_REQUIRES_REVIEW','protected_unchanged':True,'free_after':after_free,'worker_dispatch_floor_bytes':MIN_FREE,'worker_dispatch_admitted':False});need(restored,'HEADROOM_NOT_RESTORED_NO_DISPATCH')
  except BaseException as e:
   durable(directory/'failure.json',{'status':'FAILED_REQUIRES_MANUAL_RECONCILIATION','type':type(e).__name__,'message':str(e)});raise
  return {'status':'COMPLETE','transaction':str(directory)}
if __name__=='__main__':
 p=argparse.ArgumentParser(description=__doc__);p.add_argument('--inventory',type=Path,default=ROOT/FIXED_INVENTORY_REL);p.add_argument('--apply',action='store_true');p.add_argument('--review',type=Path);p.add_argument('--restore-headroom-only',action='store_true');a=p.parse_args()
 if a.apply:need(a.review is not None,'ROOT_REVIEW_REQUIRED');r=apply(REPO,ROOT,a.inventory,a.review,restore=a.restore_headroom_only)
 else:need(not a.restore_headroom_only,'RESTORE_REQUIRES_EXACT_REVIEWED_APPLY');r=inspect(REPO,fixed_inventory(ROOT,a.inventory))
 print(json.dumps(r,sort_keys=True))
