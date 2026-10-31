"""Root-only reversible source installation. Default is dry-run; no cloud/gates."""
import argparse,hashlib,json,os,stat,sys,time,uuid
from pathlib import Path
HERE=Path(__file__).resolve().parent;ROOT=HERE.parents[2]
sys.path.insert(0,str(ROOT/'python'));from actions import campaign_lock

def need(ok,code):
 if not ok:raise ValueError(code)
def sha(raw):return hashlib.sha256(raw).hexdigest()
def encoded(value):return (json.dumps(value,sort_keys=True,indent=2)+'\n').encode()
def sync(directory):
 fd=os.open(directory,os.O_RDONLY)
 try:os.fsync(fd)
 finally:os.close(fd)
def create(path,raw):
 path.parent.mkdir(parents=True,exist_ok=True)
 with path.open('xb') as out:out.write(raw);out.flush();os.fsync(out.fileno())
 sync(path.parent)
def safe(root,name):
 relative=Path(name);need(not relative.is_absolute() and '..' not in relative.parts and not any(p in ('reserve','sealed-reserve','confirmation') for p in relative.parts),'INSTALL_PATH_SCOPE')
 current=root
 for part in relative.parts:current/=part;need(not current.is_symlink(),'INSTALL_SYMLINK')
 need(current.resolve(strict=False).is_relative_to(root),'INSTALL_PATH_ESCAPE');return current
def reference(root,path):
 raw=path.read_bytes();return {'path':str(path.relative_to(root)),'bytes':len(raw),'sha256':sha(raw)}
def checked(root,ref):
 p=safe(root,ref['path']);raw=p.read_bytes();need(len(raw)==ref['bytes'] and sha(raw)==ref['sha256'],'INSTALL_REFERENCE_CHANGED:'+ref['path']);return raw

def invariant_paths(root):
 paths={b:root/'evidence/raw'/(b+'.jsonl') for b in ('readiness','stress','calibration','overhead','faults','auxiliary','discovery')}
 policy=json.loads((root/'python/archive_auditor_binding.json').read_bytes())
 for key in ('session_ledger_path','job_ledger_path','job_registry_path','job_status_path'):paths[key]=safe(root,policy[key])
 paths['original_stop']=root/'evidence/control/stop-request.json';return paths

def snapshot(root,paths):
 ack=root/'evidence/control/stop-resumed.json';need(not ack.exists() and not ack.is_symlink(),'INSTALL_LIVE_ACK_REFUSED')
 result={}
 for name,p in paths.items():
  need(not p.is_symlink(),'INSTALL_INVARIANT_SYMLINK')
  raw=p.read_bytes() if p.exists() else None;result[name]={'exists':raw is not None,'bytes':len(raw) if raw is not None else 0,'sha256':sha(raw) if raw is not None else None}
 return result

def state(root,row):
 path=safe(root,row['target']);need(not path.exists() or path.is_file(),'INSTALL_TARGET_NOT_FILE')
 current=sha(path.read_bytes()) if path.exists() else None
 before=row['before_expected']['sha256'] if row['before_expected'] else None
 after=row['after_candidate_ref']['sha256']
 if current==after:return 'AFTER' if before!=after else 'UNCHANGED'
 if current==before:return 'BEFORE'
 raise ValueError('INSTALL_UNREVIEWED_TARGET_BYTES:'+row['target'])

def atomic_replace(root,target,raw,mode):
 path=safe(root,target);path.parent.mkdir(parents=True,exist_ok=True);temporary=path.with_name('.'+path.name+'.install-'+uuid.uuid4().hex)
 try:
  create(temporary,raw);os.chmod(temporary,mode);os.replace(temporary,path);sync(path.parent)
 finally:
  if temporary.exists():temporary.unlink();sync(temporary.parent)

def validate_backups(root,directory,rows,intent,backups):
 need(isinstance(backups,list) and len(backups)==len(rows),'INSTALL_BACKUP_COUNT')
 need(isinstance(intent.get('before_modes'),list) and len(intent['before_modes'])==len(rows),'INSTALL_BACKUP_MODES')
 for index,(row,item) in enumerate(zip(rows,backups)):
  existed=row['before_expected'] is not None
  need(set(item)==({'target','existed','mode','ref'} if existed else {'target','existed','mode'}),'INSTALL_BACKUP_FIELDS')
  need(item['target']==row['target'] and item['existed'] is existed and type(item['mode']) is int and item['mode']==intent['before_modes'][index] and 0<=item['mode']<=0o777,'INSTALL_BACKUP_SUBJECT')
  if existed:
   expected=row['before_expected'];reference=item['ref'];expected_path=str((directory/'beforeimages'/(str(index)+'.bin')).relative_to(root))
   need(reference=={'path':expected_path,'bytes':expected['bytes'],'sha256':expected['sha256']},'INSTALL_BACKUP_IDENTITY')
   checked(root,reference)
 return backups

def transaction(root,rows,paths,authorization,apply_step=atomic_replace,resume=None):
 """Called under the genuine campaign lock after exact external review."""
 if resume:need(len(resume)==32 and all(c in '0123456789abcdef' for c in resume),'INSTALL_RESUME_ID')
 base=safe(root,'evidence/qualification/calibration-source-installations');directory=safe(root,str((base/(resume or uuid.uuid4().hex)).relative_to(root)))
 if base.exists():
  for old in base.iterdir():
   need(old.is_dir() and not old.is_symlink(),'INSTALL_TRANSACTION_FORMAT')
   terminal=old/'terminal.json'
   if terminal.exists():
    need(not terminal.is_symlink(),'INSTALL_TERMINAL_SYMLINK')
    status=json.loads(terminal.read_bytes()).get('status')
    need(status in ('INSTALLED_SOURCE_BYTES_ONLY_NOT_GATE_ADMISSION','ROLLED_BACK'),'INSTALL_PREVIOUS_MANUAL_RECOVERY_REQUIRED')
   else:need(old==directory,'INSTALL_UNFINISHED_TRANSACTION_REQUIRES_RESUME')
 if resume:
  need(not (directory/'terminal.json').exists(),'INSTALL_TERMINAL_TRANSACTION_CANNOT_RESUME')
  intent=json.loads(safe(root,str((directory/'intent.json').relative_to(root))).read_bytes())
  need(intent['authorization']==authorization and intent['operations']==rows,'INSTALL_RESUME_SUBJECT_CHANGED')
  before=intent['invariants_before'];need(snapshot(root,paths)==before,'INSTALL_RESUME_LEDGER_STOP_CHANGED')
  for row in rows:state(root,row)
 else:
  need(not directory.exists(),'INSTALL_TRANSACTION_EXISTS');before=snapshot(root,paths)
  for row in rows:need(state(root,row) in ('BEFORE','UNCHANGED'),'INSTALL_ALREADY_AFTER_REQUIRES_EXPLICIT_RESUME')
  parents=set();modes=[]
  for row in rows:
   path=safe(root,row['target']);modes.append(stat.S_IMODE(path.stat().st_mode) if path.exists() else 0o644);parent=path.parent
   while parent!=root and not parent.exists():parents.add(str(parent.relative_to(root)));parent=parent.parent
  intent={'created_parent_directories':sorted(parents,key=lambda p:(len(Path(p).parts),p)),'before_modes':modes,'status':'STARTED','started_utc_ns':time.time_ns(),'authorization':authorization,'operations':rows,'invariants_before':before}
  create(directory/'intent.json',encoded(intent))
 manifest=directory/'beforeimages.json';seal=directory/'beforeimages-ready.json'
 if seal.exists():
  value=json.loads(safe(root,str(seal.relative_to(root))).read_bytes())
  need(value.get('intent_ref')==reference(root,directory/'intent.json') and value.get('manifest_ref')==reference(root,manifest),'INSTALL_BACKUP_SEAL_CHANGED')
  backups=validate_backups(root,directory,rows,intent,json.loads(checked(root,value['manifest_ref'])))
 else:
  # A pre-backup crash is recoverable only while every source remains BEFORE.
  for index,row in enumerate(rows):
   need(state(root,row) in ('BEFORE','UNCHANGED'),'INSTALL_UNSEALED_AFTERIMAGE_REFUSED')
   path=safe(root,row['target']);need(not path.exists() or stat.S_IMODE(path.stat().st_mode)==intent['before_modes'][index],'INSTALL_BEFORE_MODE_CHANGED')
  if manifest.exists():backups=validate_backups(root,directory,rows,intent,json.loads(manifest.read_bytes()))
  else:
   backups=[]
   for index,row in enumerate(rows):
    path=safe(root,row['target']);item={'target':row['target'],'existed':row['before_expected'] is not None,'mode':intent['before_modes'][index]}
    if item['existed']:
     raw=path.read_bytes();expected=row['before_expected'];need(len(raw)==expected['bytes'] and sha(raw)==expected['sha256'],'INSTALL_BEFOREIMAGE_CHANGED');backup=safe(root,str((directory/'beforeimages'/(str(index)+'.bin')).relative_to(root)))
     if backup.exists():need(backup.read_bytes()==raw,'INSTALL_PARTIAL_BACKUP_CHANGED')
     else:create(backup,raw)
     item['ref']=reference(root,backup)
    backups.append(item)
   validate_backups(root,directory,rows,intent,backups);create(manifest,encoded(backups))
  create(seal,encoded({'intent_ref':reference(root,directory/'intent.json'),'manifest_ref':reference(root,manifest)}))
 try:
  for row in rows:
   if state(root,row)!='AFTER' and row['operation']!='UNCHANGED':
    raw=checked(root,row['after_candidate_ref']);mode=next(b['mode'] for b in backups if b['target']==row['target']);apply_step(root,row['target'],raw,mode)
  for row in rows:need(state(root,row) in ('AFTER','UNCHANGED'),'INSTALL_AFTERIMAGE_MISSING')
  need(snapshot(root,paths)==before,'INSTALL_LEDGER_STOP_OR_ACK_CHANGED')
 except BaseException as error:
  rollback_errors=[];validate_backups(root,directory,rows,intent,backups)
  for backup,row in reversed(list(zip(backups,rows))):
   try:
    current=state(root,row)
    if current=='AFTER':
     if backup['existed']:atomic_replace(root,row['target'],checked(root,backup['ref']),backup['mode'])
     else:path=safe(root,row['target']);path.unlink();sync(path.parent)
   except BaseException as rollback_error:rollback_errors.append({'target':row['target'],'error':str(rollback_error)})
  for relative in reversed(intent.get('created_parent_directories',[])):
   try:
    parent=safe(root,relative)
    if parent.exists():parent.rmdir();sync(parent.parent)
   except OSError as parent_error:rollback_errors.append({'directory':relative,'error':str(parent_error)})
  try:need(snapshot(root,paths)==before,'INSTALL_ROLLBACK_INVARIANTS_CHANGED')
  except BaseException as invariant_error:rollback_errors.append({'invariants':str(invariant_error)})
  result={'status':'ROLLBACK_FAILED_REQUIRES_MANUAL_RECOVERY' if rollback_errors else 'ROLLED_BACK','completed_utc_ns':time.time_ns(),'error':{'type':type(error).__name__,'message':str(error)},'rollback_errors':rollback_errors,'authorization':authorization}
  create(directory/'terminal.json',encoded(result));raise
 # Terminal publication errors must never roll back an already committed tree.
 result={'status':'INSTALLED_SOURCE_BYTES_ONLY_NOT_GATE_ADMISSION','completed_utc_ns':time.time_ns(),'invariants_unchanged':True,'operations':len(rows),'authorization':authorization}
 create(directory/'terminal.json',encoded(result));return dict(result,transaction=str(directory.relative_to(root)))

def inspect(root,contract_review=None,resume=None):
 root=Path(root).resolve()
 if resume:
  need(len(resume)==32 and all(c in '0123456789abcdef' for c in resume),'INSTALL_RESUME_ID')
  need(not safe(root,'evidence/qualification/calibration-source-installations/'+resume+'/terminal.json').exists(),'INSTALL_TERMINAL_TRANSACTION_CANNOT_RESUME')
 plan=json.loads((HERE/'install-plan.json').read_bytes());rows=list(plan['operations'])
 inventory=json.loads((HERE/'inventory.json').read_bytes())
 for name,item in inventory['files'].items():
  raw=(HERE/name).read_bytes();need(len(raw)==item['bytes'] and sha(raw)==item['sha256'],'INSTALL_BUNDLE_INVENTORY_CHANGED:'+name)
 for ref in (plan['base_source_freeze_ref'],plan['base_build_manifest_ref']):checked(root,ref)
 invariants=json.loads((HERE/'install-invariants.json').read_bytes());ledger=checked(root,invariants['calibration_ledger_ref']);checked(root,invariants['stop_request_ref'])
 records=[json.loads(line) for line in ledger.splitlines()];counts={k:sum(r['record_type']==k for r in records) for k in ('DISPATCH','OUTCOME','RESOLUTION')}
 need(counts==invariants['calibration_counts'],'INSTALL_CALIBRATION_COUNTS_CHANGED')
 need(not (root/'evidence/control/stop-resumed.json').exists() and not (root/'evidence/control/stop-resumed.json').is_symlink(),'INSTALL_LIVE_ACK_REFUSED')
 contract_ref=None
 if contract_review is not None:
  path=Path(contract_review);path=path if path.is_absolute() else root/path;relative=str(path.relative_to(root));path=safe(root,relative);contract_ref=reference(root,path);review=json.loads(path.read_bytes());pending=plan['pending_contract_review_pointer']
  need(review.get('status')==pending['required_real_review_status'] and review.get('source_contract_ref')==pending['required_source_contract_ref'],'INSTALL_REAL_CONTRACT_REVIEW_REQUIRED')
  pointer=encoded({'review_ref':contract_ref});rows.append({'target':pending['target'],'before_expected':pending['before_expected'],'after_candidate_ref':None,'operation':'REPLACE','pointer_bytes_hex':pointer.hex()})
  # Keep exact pointer bytes in an in-memory row until a real transaction can
  # durably materialize them; dry-run never writes a pointer candidate.
 for row in rows:
  if row.get('pointer_bytes_hex'):
   row['after_candidate_ref']={'path':'__pointer_pending_transaction__','bytes':len(bytes.fromhex(row['pointer_bytes_hex'])),'sha256':sha(bytes.fromhex(row['pointer_bytes_hex']))}
  else:checked(root,row['after_candidate_ref'])
  actual=state(root,row);need(actual in ('BEFORE','UNCHANGED') or resume,'INSTALL_BEFOREIMAGE_MISMATCH')
 return plan,rows,contract_ref

def execute(root,contract_review,install_review,resume=None):
 root=Path(root).resolve()
 with campaign_lock(root):
  plan,rows,contract_ref=inspect(root,contract_review,resume);need(contract_ref is not None,'INSTALL_CONTRACT_REVIEW_REQUIRED')
  review_path=Path(install_review);review_path=review_path if review_path.is_absolute() else root/review_path;review_ref=reference(root,safe(root,str(review_path.relative_to(root))));review=json.loads(checked(root,review_ref))
  expected={'bundle_inventory_ref':reference(root,HERE/'inventory.json'),'install_plan_ref':reference(root,HERE/'install-plan.json'),'installer_ref':reference(root,Path(__file__).resolve()),'contract_review_ref':contract_ref}
  need(review.get('status')=='ROOT_APPROVED_EXACT_CALIBRATION_SOURCE_BUNDLE_INSTALL' and all(review.get(k)==v for k,v in expected.items()),'INSTALL_EXACT_ROOT_REVIEW_REQUIRED')
  authorization=dict(expected,actual_install_review_ref=review_ref)
  # Materialize the already reviewed pointer bytes only inside the real
  # installation transaction evidence directory, never active source yet.
  pointer=[r for r in rows if r.get('pointer_bytes_hex')][0];raw=bytes.fromhex(pointer.pop('pointer_bytes_hex'));material=root/'evidence/qualification/calibration-source-install-pointer-objects'/sha(raw)
  if material.exists():need(material.read_bytes()==raw,'INSTALL_POINTER_OBJECT_CHANGED')
  else:create(material,raw)
  pointer['after_candidate_ref']=reference(root,material)
  return transaction(root,rows,invariant_paths(root),authorization,resume=resume)

def main():
 p=argparse.ArgumentParser(description=__doc__);p.add_argument('--root',type=Path,default=ROOT);p.add_argument('--contract-review',type=Path);p.add_argument('--review',type=Path);p.add_argument('--apply',action='store_true');p.add_argument('--resume');a=p.parse_args()
 if a.apply:
  need(a.contract_review is not None and a.review is not None,'INSTALL_ACTUAL_REVIEWS_REQUIRED');result=execute(a.root,a.contract_review,a.review,a.resume)
 else:
  _,rows,contract=inspect(a.root,a.contract_review,a.resume);result={'status':'DRY_RUN_ONLY','operations':len(rows),'real_contract_review_ref':contract,'contract_review_pending':contract is None,'active_install_performed':False}
 print(json.dumps(result,sort_keys=True,indent=2))
if __name__=='__main__':main()
