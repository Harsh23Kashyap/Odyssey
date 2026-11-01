"""Read-only exact failed486 compiler cleanup reconciliation. Never resumes/unlinks."""
import hashlib,json,os,stat,importlib.util,inspect,ast
from pathlib import Path
ROOT=Path(__file__).resolve().parents[3];REPO=Path(__file__).resolve().parents[9]
TX='evidence/qualification/future-dev-intermediate-reclaim-v3/transactions/f60611f27c89460087c9e74c853bc385'
INTENT_SHA='2d282c4c2385cfd4c05b5ffeb82978f5621315a41c43c35a3cbf293f67b71ebd'
FAILURE_SHA='52334c492caf488fd4a48440e94780f21a02d2194f395a031281f7163f53b473'
TOOL='evidence/qualification/future-dev-intermediate-reclaim-v3/reclaim.py'
TOOL_SHA='e1e66143f0fcf80fcd89e329ea93fc3dc43062420310749c71a8424e3bbbb5f3'
REVIEW='evidence/qualification/future-dev-intermediate-reclaim-v3/root-execution-review.json'
REVIEW_SHA='ab6b9a6188fd89b5fe85982b3ba917d7d53049dfef203e34157314c66117c59f'
COUNT=486
ACTION='evidence/actions/69b1599b4a20496bab0df45c3a55d951'
def need(ok,reason):
 if not ok:raise ValueError(reason)
def sha(path):
 h=hashlib.sha256()
 with path.open('rb')as f:
  for b in iter(lambda:f.read(1024*1024),b''):h.update(b)
 return h.hexdigest()
def safe(root,name):
 p=Path(name);need(not p.is_absolute()and '..'not in p.parts,'UNSAFE_PATH');q=root
 for x in p.parts:q/=x;need(not q.is_symlink(),'SYMLINK')
 return q
def checked(root,name,digest):
 p=safe(root,name);need(p.is_file()and sha(p)==digest,'PIN_CHANGED');return json.loads(p.read_bytes())
def reconcile_files(repo,tx,rows,count):
 allowed={'intent.json','failure.json'}|{f'{i:05d}-{suffix}.json'for i in range(count)for suffix in ['started','done']}
 need({p.name for p in tx.iterdir()}==allowed,'PROGRESS_NAMESPACE_CHANGED')
 deleted={};logical=0
 for i,row in enumerate(rows[:count]):
  sp=safe(tx,f'{i:05d}-started.json');dp=safe(tx,f'{i:05d}-done.json');need(json.loads(sp.read_bytes())==row,'STARTED_ROW_CHANGED');need(json.loads(dp.read_bytes())=={'path':row['path'],'sha256':row['sha256']},'DONE_ROW_CHANGED');p=safe(repo,row['path']);need(not p.exists(),'DONE_FILE_REAPPEARED')
  need(sp.stat().st_mtime_ns<=dp.stat().st_mtime_ns,'PROGRESS_TIME_ORDER');key=tuple(row['stat'][:2]);deleted.setdefault(key,[]).append((sp.stat().st_mtime_ns,dp.stat().st_mtime_ns));logical+=row['stat'][2]
 changed=[];remaining=0
 for i,row in enumerate(rows[count:],start=count):
  p=safe(repo,row['path']);s=p.lstat();observed=[s.st_dev,s.st_ino,s.st_size,s.st_mtime_ns,s.st_ctime_ns,s.st_mode,s.st_nlink];old=row['stat'];need(stat.S_ISREG(s.st_mode)and not s.st_mode&0o111 and p.suffix in ('.rlib','.rmeta','.o'),'NOT_COMPILER_INTERMEDIATE');need(observed[:4]==old[:4]and observed[5]==old[5],'REMAINING_IDENTITY_CHANGED');intervals=deleted.get(tuple(old[:2]),[]);need(s.st_nlink==old[6]-len(intervals),'HARDLINK_COUNT_NOT_EXACT_KNOWN_DELETIONS')
  if intervals:
   need(any(a<=s.st_ctime_ns<=b for a,b in intervals),'CTIME_OUTSIDE_RECORDED_SELF_UNLINK');changed.append({'row':i,'path':row['path'],'old_nlink':old[6],'current_nlink':s.st_nlink,'known_deleted_aliases':len(intervals),'ctime_ns':s.st_ctime_ns})
  else:need(s.st_ctime_ns==old[4],'UNEXPLAINED_CTIME_CHANGE')
  need(sha(p)==row['sha256'],'REMAINING_BODY_CHANGED');need(p.lstat()==s,'REMAINING_CHANGED_DURING_HASH');remaining+=1
 return {'done_count':count,'remaining_count':remaining,'removed_logical_bytes':logical,'remaining_known_self_aliases':changed}
def check_census(repo,inventory,m):
 # Same reviewed census, with only the exact existing transaction intent metadata
 # added to its already exact original-selection exemption. No namespace skip.
 known={str(safe(ROOT,TX+'/intent.json').resolve()):INTENT_SHA}
 for i,row in enumerate(inventory['eligible_files'][:COUNT]):
  for suffix,value in [('started',row),('done',{'path':row['path'],'sha256':row['sha256']})]:
   raw=(json.dumps(value,sort_keys=True)+'\n').encode();known[str(safe(ROOT,TX+f'/{i:05d}-{suffix}.json').resolve())]=hashlib.sha256(raw).hexdigest()
 source=inspect.getsource(m.refuse_current_proof_references)
 marker="  original=ROOT/FIXED_INVENTORY_REL"
 need(source.count(marker)==1,'PINNED_CENSUS_SHAPE_CHANGED')
 source=source.replace(marker,"  if str(file.resolve()) in KNOWN:\n   need(sha(file)==KNOWN[str(file.resolve())],'EXACT_PARTIAL_METADATA_CHANGED');continue\n"+marker)
 namespace=dict(m.__dict__,KNOWN=known)
 exec(compile(source,'<exact-pinned-census-with-progress-refs>','exec'),namespace)
 namespace['refuse_current_proof_references'](repo,inventory)

def check():
 tx=safe(ROOT,TX);intent=checked(ROOT,TX+'/intent.json',INTENT_SHA);failure=checked(ROOT,TX+'/failure.json',FAILURE_SHA);need(failure['status']=='FAILED_REQUIRES_MANUAL_RECONCILIATION'and failure['message']=='FILE_METADATA_CHANGED','FAILURE_SCOPE');review=checked(ROOT,REVIEW,REVIEW_SHA);need(intent['review_sha256']==REVIEW_SHA,'REVIEW_INTENT_JOIN');need(intent['authorization']=={'inventory_sha256':'2aa1fb0c3f9adf0395b739a8f0f3bc6643111305c10d13194f4eb4e11f0bf2dc','tool_sha256':TOOL_SHA},'INTENT_AUTHORITY');need(review['status']=='ROOT_APPROVED_EXACT_DEV_INTERMEDIATE_UNLINK'and all(review[k]==v for k,v in intent['authorization'].items()),'ROOT_REVIEW_AUTHORITY')
 need(intent['restore_headroom_only']is True and review.get('restore_headroom_only')is True and intent['worker_dispatch_floor_bytes']==review.get('worker_dispatch_floor_bytes')==51539607552 and intent['metadata_reserve_bytes']==review.get('metadata_reserve_bytes')==167772160,'RESTORATION_SCOPE_CHANGED')
 action=json.loads(safe(ROOT,ACTION+'/terminal.json').read_bytes());started=json.loads(safe(ROOT,ACTION+'/command-started.json').read_bytes());exited=json.loads(safe(ROOT,ACTION+'/command-exit.json').read_bytes());need(action['status']=='FAILED'and exited['exit_code']!=0 and action['argv']==started['argv']==exited['argv']and TOOL in action['argv']and '--restore-headroom-only'in action['argv']and REVIEW in action['argv'],'FAILED_ACTION_SCOPE_CHANGED');need(sha(safe(ROOT,ACTION+'/command.stdout.log'))==exited['stdout_sha256']and sha(safe(ROOT,ACTION+'/command.stderr.log'))==exited['stderr_sha256'],'FAILED_ACTION_LOG_CHANGED')
 tool=safe(ROOT,TOOL);need(sha(tool)==TOOL_SHA,'TOOL_CHANGED');sp=importlib.util.spec_from_file_location('original_reclaim_checker',tool);m=importlib.util.module_from_spec(sp);sp.loader.exec_module(m);inventory=m.fixed_inventory(ROOT,ROOT/m.FIXED_INVENTORY_REL);need(inventory==intent['inventory'],'INTENT_SELECTION_CHANGED');m.live_compile();check_census(REPO,inventory,m);need(m.current_protected(ROOT)==intent['protected_before'],'PROTECTED_STATE_CHANGED');names=m.tracked(REPO)
 for row in inventory['eligible_files']:need(row['path']not in names,'TRACKED_SELECTION');need(any(safe(REPO,row['path']).is_relative_to(REPO/'Level2/research/experiments/lambda/granular-v3'/x)for x in m.ROOTS),'OUTSIDE_FIXED_ROOTS')
 result=reconcile_files(REPO,tx,inventory['eligible_files'],COUNT);need(m.current_protected(ROOT)==intent['protected_before'],'PROTECTED_STATE_CHANGED_AFTER');return dict(result,status='READ_ONLY_PARTIAL_RECONCILIATION_CONSISTENT_NOT_RESUMED',new_unlinks=0,dispatch_admitted=False,original_failure_preserved=True,ctime_semantics='Consistent with exact recorded self-unlinks, not proof against arbitrary same-process or adversarial filesystem interference.')
if __name__=='__main__':print(json.dumps(check(),sort_keys=True,indent=2))
