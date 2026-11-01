"""Finite host-cache byte-preserving compression; no automatic selection or resume."""
import hashlib,json,os,stat,subprocess
from pathlib import Path
SCOPES=('target/debug','crates/telemetry-fixed-heap/target/debug','crates/telemetry-shared-ring/target/debug','crates/granular-trace/target/debug','evidence/build/output-role-candidate/a796dff3405a03e1bb96571604716621f306135f97da89aa98d93b5a7c4b1482/attempt-1/cargo-target')
MIN_FREE=51539607552
MAX_FILES=10000

def need(ok,label):
 if not ok: raise RuntimeError(label)
def encoded(x): return (json.dumps(x,sort_keys=True,separators=(',',':'))+'\n').encode()
def digest(p):
 h=hashlib.sha256()
 with p.open('rb') as f:
  while b:=f.read(1024*1024): h.update(b)
 return h.hexdigest()
def safe(root,rel):
 r=Path(rel);need(not r.is_absolute() and '..' not in r.parts and r.parts,'BAD_PATH')
 p=root
 for part in r.parts:
  p=p/part;need(not p.is_symlink(),'SYMLINK')
 need(p.resolve().is_relative_to(root.resolve()),'OUTSIDE_ROOT');return p
def scoped(rel):
 p=Path(rel)
 return 'release' not in p.parts and any(p!=Path(s) and p.is_relative_to(Path(s)) for s in SCOPES)
CAPTURE_SUFFIX=('Level2','research','experiments','lambda','granular-v3','capture-v10')
WORKSPACE_DEBUG_SCOPES=(
 'Level2/research/experiments/lambda/granular-v3/capture-v3/crates/granular-trace/target/debug',
 'Level2/research/experiments/lambda/granular-v3/capture-v9/crates/granular-trace/target/debug',
 'Level2/research/experiments/lambda/granular-v3/cloudwatch-only-v1/crates/granular-trace/target/debug',
 'Level2/research/experiments/lambda/granular-v3/cloudwatch-only-v1/target/debug',
 'Level2/research/experiments/lambda/granular-v3/cloudwatch-only-v2/crates/granular-trace/target/debug',
 'Level2/research/experiments/lambda/granular-v3/crates/granular-trace/target/debug',
 'Level2/tpch-benchmark/target/debug')
def selected_path(root,locator):
 """Typed finite workspace cache paths never widen ordinary evidence safe()."""
 root=Path(root)
 if isinstance(locator,str):
  need(scoped(locator),'FOREIGN_SCOPE');p=safe(root,locator)
 else:
  need(isinstance(locator,dict)and set(locator)=={'kind','relative_path'}and locator['kind']=='WORKSPACE_DEBUG_CACHE_V1','BAD_WORKSPACE_LOCATOR')
  need(not root.is_symlink()and root==root.resolve()and tuple(root.parts[-6:])==CAPTURE_SUFFIX,'EXACT_CAPTURE_ROOT_REQUIRED')
  anchor=root.parents[5];need(anchor/root.relative_to(anchor)==root,'WORKSPACE_ANCHOR')
  rel=locator['relative_path'];need(isinstance(rel,str),'BAD_WORKSPACE_LOCATOR');r=Path(rel)
  need(not r.is_absolute()and '..'not in r.parts and 'release'not in r.parts and any(r!=Path(s)and r.is_relative_to(Path(s))for s in WORKSPACE_DEBUG_SCOPES),'FOREIGN_WORKSPACE_SCOPE')
  p=safe(anchor,rel)
 # Copy staging must be on same filesystem as target and operational root.
 need(p.lstat().st_dev==root.stat().st_dev,'SELECTED_FILESYSTEM_MISMATCH')
 return p

def snapshot(root,rel):
 p=selected_path(root,rel);s=p.lstat()
 need(stat.S_ISREG(s.st_mode) and s.st_uid==os.getuid() and s.st_nlink==1,'NOT_OWN_REGULAR_SINGLE_LINK')
 need(getattr(s,'st_flags',0)==0,'FLAGS_NOT_ZERO')
 need(256*1024<=s.st_size<=256*1024**2,'SIZE_BOUND')
 row={'path':rel,'bytes':s.st_size,'mode':stat.S_IMODE(s.st_mode),'uid':s.st_uid,'gid':s.st_gid,'mtime_ns':s.st_mtime_ns,'ctime_ns':s.st_ctime_ns,'dev':s.st_dev,'inode':s.st_ino,'flags':getattr(s,'st_flags',0),'allocated_bytes':s.st_blocks*512}
 row['sha256']=digest(p);t=p.lstat();need((s.st_dev,s.st_ino,s.st_size,s.st_mtime_ns,s.st_ctime_ns)==(t.st_dev,t.st_ino,t.st_size,t.st_mtime_ns,t.st_ctime_ns),'SOURCE_CHANGED_DURING_HASH');return row

def no_writers(root):
 p=subprocess.run(['ps','-axo','pid=,comm='],capture_output=True,text=True)
 need(p.returncode==0 and not p.stderr,'PS_FAILED')
 names={'cargo','rustc','rust-lld','ld','clang','clang++','cc','gcc'}
 need(not any(Path(line.split()[-1]).name in names for line in p.stdout.splitlines() if line.split()),'COMPILER_OR_LINKER_LIVE')
 return {'ps_sha256':hashlib.sha256(p.stdout.encode()).hexdigest()}
def closed(p):
 r=subprocess.run(['/usr/sbin/lsof','-nP',str(p)],capture_output=True,text=True)
 need(r.returncode==1 and not r.stdout and not r.stderr,'OPEN_FILE_OR_LSOF_ERROR')
def space(root,extra,policy=None):
 reserve=MIN_FREE
 if policy is not None:
  need(policy.get('allow_restoration_below_dispatch_floor') is True and policy.get('dispatch_floor_unchanged')==MIN_FREE,'RESTORATION_ALLOWANCE_REQUIRED')
  reserve=policy.get('min_operation_reserve')
  need(type(reserve) is int and 1024**3<=reserve<=MIN_FREE,'RESTORATION_RESERVE_BOUND')
 v=os.statvfs(root);need(v.f_bavail*v.f_frsize>=reserve+extra+4*1024**2,'FREE_SPACE_GUARD')
def census_terminal(root,review):
 terminal=review['census_v4_terminal_ref'];path=safe(root,terminal['path'])
 need(digest(path)==terminal['sha256'],'CENSUS_TERMINAL_CHANGED')
 t=json.loads(path.read_bytes());started=json.loads(safe(root,str(path.with_name('started.json').relative_to(root))).read_bytes())
 need(t.get('schema_version')==3 and t.get('status') in ('SUCCEEDED','FAILED','INTERRUPTED') and type(t.get('completed_utc_ns')) is int and t['completed_utc_ns']>=t.get('started_utc_ns',0),'CENSUS_NOT_TERMINAL')
 need(t.get('operation')=='engineering-command' and t.get('cwd')==str(root) and started.get('status')=='STARTED','CENSUS_OPERATION')
 need(all(t.get(k)==started.get(k) for k in ('schema_version','action_id','operation','argv','cwd','started_utc_ns','inputs')),'CENSUS_STARTED_JOIN')
 need(path==root/'evidence/actions'/t['action_id']/'terminal.json','CENSUS_ACTION_PATH')
 argv=t.get('argv');need(isinstance(argv,list) and argv==review.get('census_v4_argv'),'CENSUS_ARGV_JOIN')
 tool='evidence/qualification/current-debug-cache-selection-v4/select_cache.py'
 occurrences=[i for i,v in enumerate(argv) if v in (tool,str(root/tool))]
 need(len(occurrences)==1,'CENSUS_COMMAND_SCOPE')
 args=argv[occurrences[0]+1:]
 need(len(args)==4 and args[0]=='--build-action' and len(args[1])==32 and all(c in '0123456789abcdef' for c in args[1]) and args[2]=='--output','CENSUS_COMMAND_ARGUMENTS')
 need(Path(args[3]).parent==Path(tool).parent and Path(args[3]).suffix=='.json','CENSUS_OUTPUT_SCOPE')
 return t
def create(p,obj):
 body=encoded(obj)
 with p.open('xb') as f:f.write(body);f.flush();os.fsync(f.fileno())
 fsync(p.parent)
def fsync(p):
 fd=os.open(p,os.O_RDONLY)
 try:os.fsync(fd)
 finally:os.close(fd)
def plan(root,paths):
 need(0<len(paths)<=MAX_FILES and len({encoded(x)for x in paths})==len(paths),'PLAN_BOUND')
 no_writers(root)
 rows=[]
 for rel in sorted(paths,key=encoded):
  row=snapshot(root,rel);closed(selected_path(root,rel));rows.append(row)
 return {'schema':'FINITE_HOST_COMPRESSION_PLAN_V1','rows':rows,'source_only_not_approval':True,'pending_delete_proposals_become_stale_after_apply':True}

def one(root,row,tx,number,policy=None):
 """Called only by locked reviewed transaction. Never blind-resume STARTED files."""
 rel=row['path'];p=selected_path(root,rel);no_writers(root);closed(p)
 need(snapshot(root,rel)==row,'SOURCE_DRIFT');space(root,row['bytes']*2,policy)
 stage=tx/(str(number)+'.compressed');start=tx/(str(number)+'.STARTED.json')
 need(tx.stat().st_dev==p.stat().st_dev,'STAGING_FILESYSTEM_MISMATCH')
 need(not stage.exists() and not stage.is_symlink(),'STAGING_EXISTS')
 create(start,{'row':row,'staging':stage.name,'policy':'NO_BLIND_RESUME_RECONCILE_START_AND_DONE'})
 try:
  r=subprocess.run(['/usr/bin/ditto','--hfsCompression','--noclone',str(p),str(stage)],capture_output=True,text=True)
  need(r.returncode==0,'DITTO_FAILED');need(not stage.is_symlink(),'STAGING_SYMLINK')
  s=stage.lstat();need(stat.S_ISREG(s.st_mode) and s.st_nlink==1,'STAGING_NOT_REGULAR')
  need((s.st_size,stat.S_IMODE(s.st_mode),s.st_uid,s.st_gid,s.st_mtime_ns)==(row['bytes'],row['mode'],row['uid'],row['gid'],row['mtime_ns']),'COPY_METADATA_MISMATCH')
  need(getattr(s,'st_flags',0)==32,'COPY_NOT_COMPRESSED')
  need(digest(stage)==row['sha256'],'COPY_HASH_MISMATCH')
  with stage.open('rb') as f:os.fsync(f.fileno())
  no_writers(root);closed(p);need(snapshot(root,rel)==row,'SOURCE_DRIFT_BEFORE_REPLACE');space(root,0,policy)
  if s.st_blocks*512>=row['allocated_bytes']:
   skipped={'path':rel,'sha256':row['sha256'],'bytes':row['bytes'],'before':row,'staging':stage.name,'staging_sha256':digest(stage),'staging_allocated_bytes':s.st_blocks*512,'status':'SKIPPED_NO_REDUCTION','original_replaced':False,'staging_preserved':True}
   need(skipped['staging_sha256']==row['sha256'],'COPY_HASH_CHANGED_BEFORE_SKIP')
   create(tx/(str(number)+'.SKIPPED.json'),skipped);return skipped
  os.replace(stage,p);fsync(p.parent)
  a=p.lstat();need(digest(p)==row['sha256'] and a.st_size==row['bytes'],'POST_REPLACE_BYTES_MISMATCH')
  done={'path':rel,'sha256':row['sha256'],'bytes':row['bytes'],'before':row,'after':{'inode':a.st_ino,'ctime_ns':a.st_ctime_ns,'flags':getattr(a,'st_flags',0),'allocated_bytes':a.st_blocks*512},'status':'SAME_BYTES_PATH_COMPRESSED','delete_proposals_stale':True}
  create(tx/(str(number)+'.DONE.json'),done);return done
 except BaseException as e:
  create(tx/(str(number)+'.FAILED.json'),{'error_type':type(e).__name__,'error':str(e)[:1024],'status':'REFUSED_OR_RECONCILIATION_REQUIRED','source_may_already_be_replaced':not stage.exists()})
  raise

def apply(root,document,review,tx_relative,protected):
 """Root future execution only. Review and protected paths are explicit finite inputs."""
 need(review.get('status')=='ROOT_APPROVED_EXACT_HOST_COMPRESSION','EXACT_REVIEW_REQUIRED')
 need(review.get('plan_sha256')==hashlib.sha256(encoded(document)).hexdigest(),'PLAN_REVIEW_MISMATCH')
 need(review.get('tool_sha256')==digest(Path(__file__)),'TOOL_REVIEW_MISMATCH')
 need(review.get('protected_refs')==protected and protected,'PROTECTED_REVIEW_MISMATCH')
 need(review.get('census_v4_terminal_ref') and review.get('ack_relative'),'CENSUS_TERMINAL_AND_ACK_REQUIRED')
 census_terminal(root,review)
 policy=review.get('restoration_space_policy');need(policy is not None,'RESTORATION_ALLOWANCE_REQUIRED');space(root,0,policy)
 rows=document['rows'];need(document.get('schema')=='FINITE_HOST_COMPRESSION_PLAN_V1' and 0<len(rows)<=MAX_FILES and len({encoded(x['path'])for x in rows})==len(rows),'BAD_PLAN')
 selected={selected_path(root,r['path']).resolve()for r in rows};protected_paths={safe(root,r['path']).resolve()for r in protected}
 need(not selected & protected_paths,'SELECTED_PROTECTED_OVERLAP')
 need(not {(p.stat().st_dev,p.stat().st_ino)for p in selected}&{(p.stat().st_dev,p.stat().st_ino)for p in protected_paths},'SELECTED_PROTECTED_INODE_OVERLAP')
 # Existing unchanged native lock; no caller-supplied lock boolean.
 import sys
 sys.path.insert(0,str(root/'python'))
 from actions import campaign_lock
 with campaign_lock(root):
  ack=safe(root,review['ack_relative']);need(not ack.exists(),'ACK_PRESENT')
  def invariant():
   for ref in protected:need(digest(safe(root,ref['path']))==ref['sha256'],'PROTECTED_BYTES_CHANGED')
   need(not ack.exists(),'ACK_PRESENT')
  invariant();no_writers(root)
  tx=safe(root,tx_relative);need(tx_relative.startswith('evidence/qualification/transparent-host-compression-transactions/'),'BAD_TX_NAMESPACE');tx.mkdir(parents=True,exist_ok=False);fsync(tx.parent)
  create(tx/'INTENT.json',{'plan':document,'review':review,'protected_refs':protected})
  try:
   outcomes=[]
   for i,row in enumerate(rows):invariant();outcomes.append(one(root,row,tx,i,policy))
   invariant();space(root,0,policy);create(tx/'TERMINAL.json',{'status':'COMPLETE_SAME_BYTES_AND_PATHS','files':len(rows),'compressed_files':sum(x['status']=='SAME_BYTES_PATH_COMPRESSED'for x in outcomes),'skipped_no_reduction_files':sum(x['status']=='SKIPPED_NO_REDUCTION'for x in outcomes),'pending_delete_proposals_stale':True})
  except BaseException:
   create(tx/'TERMINAL.json',{'status':'FAILED_REQUIRES_EXACT_RECONCILIATION_NO_RESUME'});raise

if __name__=='__main__':
 import argparse
 ap=argparse.ArgumentParser(description='Finite source-only candidate; no discovery. Explicit reviewed apply only.')
 ap.add_argument('--root',type=Path,required=True);ap.add_argument('--plan',type=Path,required=True);ap.add_argument('--plan-sha256',required=True)
 ap.add_argument('--execute-reviewed-compression',action='store_true');ap.add_argument('--review',type=Path);ap.add_argument('--review-sha256');ap.add_argument('--transaction-relative')
 args=ap.parse_args();need(not args.root.is_symlink() and args.root==args.root.resolve(),'ROOT_CANONICAL_REQUIRED')
 need(not args.plan.is_symlink() and digest(args.plan)==args.plan_sha256,'PLAN_HASH_MISMATCH');document=json.loads(args.plan.read_bytes())
 if args.execute_reviewed_compression:
  need(args.review is not None and args.review_sha256 and args.transaction_relative,'REVIEW_ARGUMENTS_REQUIRED')
  need(not args.review.is_symlink() and digest(args.review)==args.review_sha256,'REVIEW_HASH_MISMATCH');review=json.loads(args.review.read_bytes())
  apply(args.root,document,review,args.transaction_relative,review['protected_refs'])
 else:print(json.dumps({'status':'INSPECT_ONLY_NO_COMPRESSION','schema':document.get('schema'),'files':len(document.get('rows',[]))},sort_keys=True))
