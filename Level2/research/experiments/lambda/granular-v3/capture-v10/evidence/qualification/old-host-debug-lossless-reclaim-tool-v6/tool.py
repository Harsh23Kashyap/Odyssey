"""Finite lossless old-host preservation; explicit root execution only."""
import argparse,contextlib,gzip,hashlib,io,json,os,re,stat,subprocess,sys,tarfile,uuid
from pathlib import Path
HERE=Path(__file__).resolve().parent;CAPTURE=HERE.parents[2];REPO=CAPTURE.parents[5]
PLAN=CAPTURE/'evidence/qualification/old-host-debug-headroom-plan-v1';PLAN_SHA='970dbb41e8399c5fa9ee2f48d42b4b60fac4515650838afc9590d4a3782fe96e'
MIN=51539607552;MARGIN=128*1024**2;CAP=384*1024**2;METADATA_CAP=4*1024**2;CENSUS_BYTES_CAP=512*1024**2;CENSUS_FILES_CAP=4096
RESTORE_POLICY_SHA='dbb5c46fa953d9eb6c4d0c7f0ed54e521eedf6b0c287fc8e04d86ee85e0339d9'
RESTORE_POLICY=Path(__file__).with_name('restore-policy.json')
def need(ok,message):
 if not ok:raise ValueError(message)
def encoded(v):return(json.dumps(v,sort_keys=True,indent=2)+'\n').encode()
def safe(root,name):
 rel=Path(name);need(not rel.is_absolute() and '..'not in rel.parts and not any('reserve'in p.lower() or 'confirmation'in p.lower() or 'sealed'in p.lower() for p in rel.parts),'PATH_SCOPE');path=root
 for part in rel.parts:path/=part;need(not path.is_symlink(),'SYMLINK_PATH')
 return path
def sha(path):
 h=hashlib.sha256()
 with path.open('rb')as f:
  for b in iter(lambda:f.read(1024*1024),b''):h.update(b)
 return h.hexdigest()
def ref(root,path):return {'path':str(path.relative_to(root)),'bytes':path.stat().st_size,'sha256':sha(path)}
def state(path):
 s=path.lstat();return {'bytes':s.st_size,'mode':s.st_mode,'dev':s.st_dev,'inode':s.st_ino,'nlink':s.st_nlink,'mtime_ns':s.st_mtime_ns,'ctime_ns':s.st_ctime_ns,'uid':s.st_uid,'gid':s.st_gid,'blocks':s.st_blocks}
def sync(path):
 fd=os.open(path,os.O_RDONLY)
 try:os.fsync(fd)
 finally:os.close(fd)
def create(path,v):
 path.parent.mkdir(parents=True,exist_ok=True)
 with path.open('xb')as f:f.write(encoded(v));f.flush();os.fsync(f.fileno())
 sync(path.parent)
def checked(root,r):
 p=safe(root,r['path']);need(ref(root,p)==r,'REFERENCE_CHANGED');return p
def protected(root,plan):
 for r in plan['current_protected_refs']:checked(root,r)
def selection(plan):
 rows=[r for r in plan['files']if r.get('proposed_pack_selection')];need(len(rows)==8 and len({r['path']for r in rows})==8,'EXACT_EIGHT_SELECTED');need(all(not r['exclusions'] and r['stat']['nlink']==1 for r in rows),'SELECTED_EXCLUSION');return rows
def sources(root,rows,allow_absent=False):
 for row in rows:
  p=safe(root,row['path'])
  if allow_absent and not p.exists():continue
  need(p.is_file() and state(p)==row['stat'],'SOURCE_STAT_CHANGED:'+row['path']);need(sha(p)==row['sha256'],'SOURCE_BYTES_CHANGED:'+row['path']);need(state(p)==row['stat'],'SOURCE_CHANGED_DURING_HASH')
def native_lock(root):
 sys.path.insert(0,str(CAPTURE/'python'));from actions import campaign_lock
 return campaign_lock(CAPTURE if Path(root).resolve()==REPO else Path(root).resolve())
def meta(path,value,free,*,minimum_free=None):
 minimum_free=MIN+MARGIN if minimum_free is None else minimum_free
 raw=encoded(value);existing=sum(p.stat().st_size for p in path.parent.glob('*.json')if p.is_file());need(existing+len(raw)<=METADATA_CAP,'METADATA_BUDGET');need(free()>=minimum_free+len(raw),'METADATA_HEADROOM');create(path,value);need(free()>=minimum_free,'FINAL_METADATA_HEADROOM')
def strings(value):
 if isinstance(value,str):yield value
 elif isinstance(value,dict):
  for key,item in value.items():yield from strings(key);yield from strings(item)
 elif isinstance(value,list):
  for item in value:yield from strings(item)
def matches_selected_reference(root,metadata_path,value,selected_paths):
    """Exact lexical path normalization in the original declared owner contexts."""
    if not isinstance(value,str) or 'target/debug'not in value:return False
    q=Path(value)
    if q.is_absolute():choices=[q]
    else:
        owners=[root]
        if root==REPO:
            owners.append(CAPTURE.parent)
            if metadata_path.is_relative_to(CAPTURE.parent):
                parts=metadata_path.relative_to(CAPTURE.parent).parts
                if parts and parts[0].startswith(('capture-v','cloudwatch-only-v')):owners.append(CAPTURE.parent/parts[0])
        choices=[owner/q for owner in owners]
    for candidate in choices:
        normalized=Path(os.path.normpath(str(candidate)))
        if normalized.is_relative_to(root) and normalized in selected_paths:return True
    return False

def fresh_inspection(root,plan,self_refs):
 rows=selection(plan)
 if root==REPO:need(load_plan()==plan,'PINNED_PLAN_DOCUMENT_CHANGED')
 live=subprocess.run(['/bin/ps','-axo','pid=,comm='],capture_output=True,text=True);need(live.returncode==0 and not live.stderr.strip(),'PS_INSPECTION_FAILED');need(not any(re.search(r'(^|/)(cargo|rustc|rust-lld|lld|ld|ld64|clang|clang\+\+|gcc|g\+\+|cc|c\+\+|zig)(?:$| )',line)for line in live.stdout.splitlines()),'COMPILER_OR_LINKER_LIVE');no_open_files(root,rows)
 tracked=subprocess.run(['git','-C',str(root),'ls-files','--',*[r['path']for r in rows]],capture_output=True,text=True);need(tracked.returncode==0 and not tracked.stderr.strip() and not tracked.stdout.strip(),'SELECTED_FILE_TRACKED_OR_GIT_FAILED')
 allowed={r['path']:r for r in [*plan.get('current_protected_refs',[]),*[x['metadata_ref']for x in plan.get('reference_matches',[])],*[x['metadata_ref']for x in plan.get('supplemental_reference_matches',[])],*self_refs]}
 # Plan artifacts are known finite self references; no directory-wide exemption.
 if root==REPO:
  for row in json.loads((PLAN/'inventory.json').read_bytes())['files']:
   path=CAPTURE/row['path'];allowed[str(path.relative_to(root))]=ref(root,path)
 scopes=[str(safe(root,name))for name in plan.get('reference_scan_scopes',[])];hits=[]
 if scopes:
  command=['rg','-l','--glob','*.json','--glob','!**/candidate/**','--glob','!**/reserve/**','--glob','!**/sealed-reserve/**','--glob','!**/confirmation/**','--max-filesize','32M','target/debug|'+'|'.join(r['sha256']for r in rows),*scopes];scan=subprocess.run(command,capture_output=True,text=True);need(scan.returncode in (0,1) and not scan.stderr.strip(),'REFERENCE_CENSUS_FAILED');total=0
  names=scan.stdout.splitlines();need(len(names)<=CENSUS_FILES_CAP,'REFERENCE_CENSUS_FILE_BOUND')
  for name in names:
   path=Path(name);need(path.is_relative_to(root),'REFERENCE_CENSUS_ROOT');relative=str(path.relative_to(root));raw=safe(root,relative).read_bytes();total+=len(raw);need(total<=CENSUS_BYTES_CAP,'REFERENCE_CENSUS_BOUND');values=set(strings(json.loads(raw)))
   if any(r['sha256']in values for r in rows) or any(matches_selected_reference(root,path,value,{root/r['path']for r in rows})for value in values):
    need(relative in allowed and ref(root,path)==allowed[relative],'NEW_OR_CHANGED_REFERENCE_HIT:'+relative)
    if relative not in {r['path']for r in self_refs}:hits.append(allowed[relative])
 return {'reference_hits':sorted(hits,key=lambda r:r['path']),'compiler_or_linker_live':False,'selected_open_files':0,'git_tracked_selected_files':0}
def pack(root,plan,out,free,*,inspection=fresh_inspection):
 with native_lock(root):return _pack(root,plan,out,free,inspection)
def load_plan():
 need(sha(PLAN/'inventory.json')==PLAN_SHA,'PINNED_PLAN_CHANGED')
 for r in json.loads((PLAN/'inventory.json').read_bytes())['files']:checked(CAPTURE,r)
 plan=json.loads((PLAN/'files.json').read_bytes());selection(plan);return plan
def index_for(plan):return {'schema_version':1,'rows':[{'path':r['path'],'bytes':r['stat']['bytes'],'mode':stat.S_IMODE(r['stat']['mode']),'sha256':r['sha256'],'original_stat':r['stat']}for r in selection(plan)]}
class BoundedWriter:
 def __init__(self,out,free,cap=CAP):self.out=out;self.free=free;self.cap=cap;self.total=0
 def write(self,b):
  need(self.total+len(b)<=self.cap,'COMPRESSED_CAP_EXCEEDED');need(self.free()>=MIN+MARGIN+len(b),'ARCHIVE_HEADROOM_GUARD');n=self.out.write(b);self.total+=n;return n
 def flush(self):self.out.flush()
def verify_archive(path,index):
 expected={r['sha256']:r for r in index['rows']};seen=set();got_index=False
 with tarfile.open(path,mode='r|gz')as archive:
  for member in archive:
   need(member.isfile(),'ARCHIVE_NONREGULAR_MEMBER')
   if member.name=='index.json':
    need(not got_index and member.size==len(encoded(index)),'ARCHIVE_INDEX_DUPLICATE_OR_SIZE');need(archive.extractfile(member).read()==encoded(index),'ARCHIVE_INDEX_BYTES_CHANGED');got_index=True;continue
   need(member.name.startswith('objects/'),'ARCHIVE_MEMBER_PATH');key=member.name[len('objects/'):];need(key in expected and key not in seen,'ARCHIVE_MEMBER_SET');row=expected[key];need(member.size==row['bytes'] and member.mode==0o444,'ARCHIVE_MEMBER_METADATA');h=hashlib.sha256();size=0
   stream=archive.extractfile(member)
   for b in iter(lambda:stream.read(1024*1024),b''):size+=len(b);need(size<=row['bytes'],'DECODE_SIZE_EXCEEDED');h.update(b)
   need(size==row['bytes'] and h.hexdigest()==key,'ARCHIVE_BODY_SHA_SIZE');seen.add(key)
 need(got_index and seen==set(expected),'ARCHIVE_INCOMPLETE');return True
def _pack(root,plan,out,free,inspection):
 root=Path(root).resolve();out=Path(out);need(out.is_relative_to(root) and '..'not in out.parts,'OUTPUT_SCOPE');safe(root,str(out.relative_to(root)));need(not out.exists(),'NEW_ARCHIVE_DIRECTORY_REQUIRED');need(free()>=MIN+MARGIN+1024*1024,'INITIAL_HEADROOM_GUARD');rows=selection(plan);protected(root,plan);sources(root,rows);baseline=inspection(root,plan,[]);index=index_for(plan);out.mkdir(parents=True);meta(out/'pack-intent.json',{'status':'PACK_STARTED_NO_DELETION','plan_index':index,'inspection':baseline},free);partial=out/'archive.partial.tar.gz'
 try:
  with partial.open('xb')as raw:
   writer=BoundedWriter(raw,free)
   with gzip.GzipFile(fileobj=writer,mode='wb',mtime=0,filename='')as zipped:
    with tarfile.open(fileobj=zipped,mode='w|')as archive:
     content=encoded(index);item=tarfile.TarInfo('index.json');item.size=len(content);item.mode=0o444;archive.addfile(item,io.BytesIO(content));seen=set()
     for row in rows:
      if row['sha256']in seen:continue
      path=safe(root,row['path']);item=tarfile.TarInfo('objects/'+row['sha256']);item.size=row['stat']['bytes'];item.mode=0o444
      with path.open('rb')as body:archive.addfile(item,body)
      seen.add(row['sha256'])
   raw.flush();os.fsync(raw.fileno())
  sources(root,rows);protected(root,plan);need(inspection(root,plan,[ref(root,out/'pack-intent.json')])==baseline,'REFERENCE_OR_LIVENESS_CHANGED');verify_archive(partial,index);need(free()>=MIN+MARGIN,'FINAL_HEADROOM_GUARD');archive=out/'archive.tar.gz';os.link(partial,archive);partial.unlink();meta(out/'index.json',index,free);receipt={'status':'LOSSLESS_ARCHIVE_FULL_STREAM_VERIFIED_NO_DELETION','archive_ref':ref(root,archive),'index_ref':ref(root,out/'index.json'),'selected_paths':[r['path']for r in rows],'unique_objects':len(seen),'full_decode_verified':True};meta(out/'archive-receipt.json',receipt,free);need(free()>=MIN+MARGIN,'FINAL_METADATA_HEADROOM');return receipt
 except BaseException as error:
  meta(out/'archive-failure.json',{'status':'ARCHIVE_FAILED_PARTIAL_PRESERVED_NO_DELETION','error':{'type':type(error).__name__,'message':str(error)[:4096]},'partial_ref':ref(root,partial)if partial.exists()else None},free);raise
def no_open_files(root,rows):
 result=subprocess.run(['/usr/sbin/lsof','-n','-P','-Fpn','--',*[str(safe(root,r['path']))for r in rows if safe(root,r['path']).exists()]],capture_output=True,text=True);need(result.returncode in (0,1) and not result.stdout.strip() and not result.stderr.strip(),'SELECTED_EXECUTABLE_IS_LIVE_OR_LSOF_FAILED');return {'returncode':result.returncode,'selected_open_files':0}
def progress_refs(root,transaction,rows):
 refs=[]
 for number,row in enumerate(rows):
  path=transaction/('progress-'+str(number)+'.json')
  if path.exists():
   need(not path.is_symlink(),'PROGRESS_SYMLINK');value=json.loads(path.read_bytes());need(value.get('path')==row['path'] and value.get('sha256')==row['sha256'] and value.get('status')in ('UNLINKED_EXACT_SELECTED_CACHE_FILE','ABSENT_AFTER_DURABLE_INTENT_NOT_ATTRIBUTED'),'PROGRESS_CHANGED');refs.append(ref(root,path))
 return refs
def verified_pack_intent(root,plan,archive_receipt_ref,receipt,index):
    receipt_path=checked(root,archive_receipt_ref);archive_path=safe(root,receipt['archive_ref']['path']);index_path=checked(root,receipt['index_ref'])
    need(receipt_path.name=='archive-receipt.json' and archive_path.name=='archive.tar.gz' and index_path.name=='index.json' and receipt_path.parent==archive_path.parent==index_path.parent,'ARCHIVE_SIBLING_PATH_BINDING')
    need(index_path.read_bytes()==encoded(index),'ARCHIVE_INDEX_PLAN_BINDING')
    path=safe(root,str((receipt_path.parent/'pack-intent.json').relative_to(root)));document=json.loads(path.read_bytes())
    need(set(document)=={'status','plan_index','inspection'} and document['status']=='PACK_STARTED_NO_DELETION' and document['plan_index']==index,'PACK_INTENT_PLAN_BINDING')
    inspection=document['inspection'];need(set(inspection)=={'reference_hits','compiler_or_linker_live','selected_open_files','git_tracked_selected_files'} and inspection['compiler_or_linker_live']is False and inspection['selected_open_files']==0 and inspection['git_tracked_selected_files']==0,'PACK_INTENT_INSPECTION_SCOPE')
    known={r['path']:r for r in [*plan.get('current_protected_refs',[]),*[x['metadata_ref']for x in plan.get('reference_matches',[])],*[x['metadata_ref']for x in plan.get('supplemental_reference_matches',[])]]}
    if root==REPO:
        for row in json.loads((PLAN/'inventory.json').read_bytes())['files']:
            actual=ref(root,CAPTURE/row['path']);known[actual['path']]=actual
    for reference in inspection['reference_hits']:need(known.get(reference['path'])==reference,'PACK_INTENT_UNEXPECTED_REFERENCE');checked(root,reference)
    return ref(root,path)

def provenance_refs(root,plan,receipt_ref,receipt,pack_ref,review):
    paths=[r['path']for r in selection(plan)];refs=[]
    assessment_ref=review.get('independent_assessment_ref');need(isinstance(assessment_ref,dict),'EXACT_INDEPENDENT_ASSESSMENT_REQUIRED');assessment=json.loads(checked(root,assessment_ref).read_bytes());refs.append(assessment_ref)
    need(assessment.get('status')=='INDEPENDENTLY_VERIFIED_COMPLETE_LOSSLESS_ARCHIVE_ORIGINALS_PRESERVED_NO_RECLAIM_APPROVAL' and assessment.get('archive_ref')==receipt['archive_ref'] and assessment.get('index_ref')==receipt['index_ref'] and assessment.get('receipt_ref')==receipt_ref and assessment.get('pack_intent_ref')==pack_ref and assessment.get('selected_paths')==paths,'INDEPENDENT_ARCHIVE_SUBJECT_JOIN')
    unique={r['sha256']:r for r in selection(plan)};decoded=assessment.get('decoded',{});preserved=assessment.get('preservation',{})
    need(decoded=={'unique_payloads':len(unique),'decoded_payload_bytes':sum(r['stat']['bytes']for r in unique.values()),'unexpected_members':0,'stream_only_no_extraction':True},'INDEPENDENT_FULL_STREAM_JOIN')
    need(preserved.get('all_eight_original_bytes_modes_stats_preserved')is True and preserved.get('protected_refs_verified')==plan['current_protected_refs'] and preserved.get('files_removed')==0 and preserved.get('excluded_exporter_still_present')is True and assessment.get('full_compressed_hash_verified')is True,'INDEPENDENT_PRESERVATION_JOIN')
    action_ref=assessment['original_action_terminal_ref'];action=json.loads(checked(root,action_ref).read_bytes());refs.append(action_ref);argv=action.get('argv',[])
    need(action.get('status')=='SUCCEEDED' and action.get('exit_code')==0 and len(argv)==6 and argv[1]=='-B' and argv[3]=='archive' and argv[4]=='--output' and Path(argv[5])==(root/receipt['archive_ref']['path']).parent,'ORIGINAL_ARCHIVE_ACTION_JOIN')
    historical=review.get('superseded_review_refs',[]);need(isinstance(historical,list) and len(historical)<=8,'FINITE_SUPERSEDED_REVIEWS');oldreviews={}
    allowed_tools={sha(Path(__file__))}
    if root==REPO:
        for version in ('v3','v4','v5'):
            path=CAPTURE/'evidence/qualification'/('old-host-debug-lossless-reclaim-tool-'+version)/'tool.py';expected={'v5':'655dd2b00376f4d566192a088c898f8452ee5d0c5a520ad3da5caa3263c4f75d','v3':'a1232e222a3bb6db96b042b931b900f325ff4e0b057f6f26576192eea64dfdf5','v4':'a7177773f2c70a720b389dece28d8c3a3535a1b5457dc71eaf97547b212b3413'}[version];need(sha(path)==expected,'FROZEN_HISTORICAL_TOOL_CHANGED');allowed_tools.add(expected);refs.append(ref(root,path))
    archive_tool=Path(action['argv'][2]);archive_tool=archive_tool if archive_tool.is_absolute()else Path(action['cwd'])/archive_tool;need(archive_tool.is_relative_to(root) and sha(safe(root,str(archive_tool.relative_to(root))))in allowed_tools,'ORIGINAL_ARCHIVE_TOOL_JOIN');refs.append(ref(root,archive_tool))
    for oldref in historical:
        old=json.loads(checked(root,oldref).read_bytes());need(old.get('status')=='ROOT_APPROVED_EXACT_EIGHT_OLD_HOST_RECLAIM' and old.get('archive_receipt_ref')==receipt_ref and old.get('selected_paths')==paths and old.get('independent_assessment_ref')==assessment_ref and old.get('tool_sha256')in allowed_tools,'SUPERSEDED_REVIEW_ARCHIVE_SCOPE');oldreviews[oldref['sha256']]=(oldref,old);refs.append(oldref)
        if old.get('source_independent_review_ref')is not None:checked(root,old['source_independent_review_ref']);refs.append(old['source_independent_review_ref'])
    failed_ref=review.get('failed_action_terminal_ref')
    if historical:
        need(isinstance(failed_ref,dict),'EXACT_FAILED_ACTION_REQUIRED');failed=json.loads(checked(root,failed_ref).read_bytes());refs.append(failed_ref);argv=failed.get('argv',[])
        need(failed.get('status')=='FAILED' and len(argv)==10 and argv[1]=='-B' and argv[3]=='reclaim' and argv[4::2]==['--archive-receipt-ref','--root-review-ref','--transaction'],'FAILED_ACTION_COMMAND_SCOPE')
        def argument(flag):need(argv.count(flag)==1 and argv.index(flag)+1<len(argv),'FAILED_ACTION_ARGUMENT');return argv[argv.index(flag)+1]
        cwd=Path(failed['cwd']);need(cwd.is_relative_to(root),'FAILED_ACTION_CWD_SCOPE')
        for _,old in oldreviews.values():
            if old.get('supersedes_failed_tool_execution')is not None:need(old['supersedes_failed_tool_execution']==failed.get('action_id'),'SUPERSEDED_FAILED_ACTION_ID_JOIN')
        def argpath(flag):
            path=Path(argument(flag));path=path if path.is_absolute()else cwd/path;return safe(root,str(path.relative_to(root)))
        actual_receipt=json.loads(argpath('--archive-receipt-ref').read_bytes());oldref=json.loads(argpath('--root-review-ref').read_bytes());need(actual_receipt==receipt_ref and oldref['sha256']in oldreviews and oldreviews[oldref['sha256']][0]==oldref,'FAILED_ACTION_HISTORICAL_REVIEW_JOIN')
        tool=Path(argv[2]);tool=tool if tool.is_absolute()else cwd/tool;need(sha(safe(root,str(tool.relative_to(root))))==oldreviews[oldref['sha256']][1]['tool_sha256'],'FAILED_ACTION_TOOL_JOIN')
        transaction=argpath('--transaction');need(not(transaction/'intent.json').exists(),'FAILED_ACTION_ALREADY_HAS_INTENT_REVIEW_REQUIRED')
        refs.extend([ref(root,argpath('--archive-receipt-ref')),ref(root,argpath('--root-review-ref'))]);directory=(root/failed_ref['path']).parent
        records={}
        for name in ('started.json','command-started.json','command-exit.json'):
            reference=ref(root,directory/name);records[name]=json.loads(checked(root,reference).read_bytes());refs.append(reference)
        need(records['started.json'].get('argv')==records['command-started.json'].get('argv')==records['command-exit.json'].get('argv')==argv and records['started.json'].get('status')=='STARTED' and records['command-started.json'].get('status')=='STARTED' and records['command-exit.json'].get('exit_code')==failed.get('exit_code') and failed.get('exit_code')not in (None,0),'FAILED_NATIVE_ACTION_RECORD_JOIN')
        for stream in ('stdout','stderr'):
            reference=ref(root,directory/('command.'+stream+'.log'));need(reference['sha256']==records['command-exit.json'][stream+'_sha256'],'FAILED_ACTION_LOG_CHANGED');refs.append(reference)
    if review.get('source_independent_review_ref')is not None:checked(root,review['source_independent_review_ref']);refs.append(review['source_independent_review_ref'])
    return refs

def _reclaim(root,plan,archive_receipt_ref,review_ref,transaction,*,liveness=no_open_files,inspection=None,after_unlink=lambda path:None,restore_headroom_only=False):
 root=Path(root).resolve();transaction=Path(transaction);need(transaction.is_relative_to(root) and '..'not in transaction.parts,'TRANSACTION_SCOPE');safe(root,str(transaction.relative_to(root)));receipt=json.loads(checked(root,archive_receipt_ref).read_bytes());review=json.loads(checked(root,review_ref).read_bytes());rows=selection(plan);index=index_for(plan)
 need(type(restore_headroom_only)is bool,'RESTORE_MODE_BOOL')
 free_now=lambda:os.statvfs(root).f_bavail*os.statvfs(root).f_frsize
 if restore_headroom_only:
  need(sha(RESTORE_POLICY)==RESTORE_POLICY_SHA and review.get('restore_headroom_policy_sha256')==RESTORE_POLICY_SHA,'EXACT_ROOT_RESTORE_POLICY_REQUIRED')
  need(free_now()>=MARGIN+METADATA_CAP,'RESTORE_METADATA_RESERVATION_REQUIRED')
  projected=sum(r['stat']['blocks']*512 for r in rows if safe(root,r['path']).exists())
  need((transaction/'intent.json').exists() or free_now()+projected>=MIN+MARGIN+METADATA_CAP,'PROJECTED_RECLAIM_CANNOT_RESTORE_HEADROOM')
 else:need(review.get('restore_headroom_policy_sha256')is None,'RESTORE_FLAG_REQUIRED')
 def reclaim_meta(path,value,free):return meta(path,value,free,minimum_free=MARGIN+METADATA_CAP if restore_headroom_only else None)
 need(review.get('status')=='ROOT_APPROVED_EXACT_EIGHT_OLD_HOST_RECLAIM' and review.get('archive_receipt_ref')==archive_receipt_ref and review.get('selected_paths')==[r['path']for r in rows] and review.get('tool_sha256')==sha(Path(__file__)),'EXACT_ROOT_REVIEW_REQUIRED');need(receipt['status']=='LOSSLESS_ARCHIVE_FULL_STREAM_VERIFIED_NO_DELETION' and receipt['selected_paths']==review['selected_paths'],'VERIFIED_ARCHIVE_REQUIRED');archive=checked(root,receipt['archive_ref']);checked(root,receipt['index_ref']);verify_archive(archive,index);protected(root,plan);pack_intent_ref=verified_pack_intent(root,plan,archive_receipt_ref,receipt,index);historical_refs=provenance_refs(root,plan,archive_receipt_ref,receipt,pack_intent_ref,review);inspection=inspection or fresh_inspection;initial=inspection(root,plan,[archive_receipt_ref,receipt['index_ref'],review_ref,pack_intent_ref,*historical_refs,*progress_refs(root,transaction,rows),*([ref(root,transaction/'intent.json')]if(transaction/'intent.json').exists()else[])])
 need(not (transaction/'terminal.json').exists(),'TERMINAL_TRANSACTION_REFUSED');intent=transaction/'intent.json';expected={'archive_receipt_ref':archive_receipt_ref,'review_ref':review_ref,'rows':rows,'protected_refs':plan['current_protected_refs'],'inspection':initial}
 if restore_headroom_only:expected.update(restore_headroom_only=True,restore_headroom_policy_sha256=RESTORE_POLICY_SHA)
 if intent.exists():need(json.loads(intent.read_bytes())==expected,'RECLAIM_INTENT_CHANGED')
 else:
  need(not transaction.exists(),'FOREIGN_TRANSACTION_DIRECTORY');sources(root,rows);liveness(root,rows);reclaim_meta(intent,expected,lambda:os.statvfs(root).f_bavail*os.statvfs(root).f_frsize)
 # All remaining BEFORE bytes/stat and protected refs are checked before any unlink.
 sources(root,rows,allow_absent=True);liveness(root,rows);protected(root,plan)
 for number,row in enumerate(rows):
  path=safe(root,row['path']);progress=transaction/('progress-'+str(number)+'.json')
  if progress.exists():
   need(not progress.is_symlink(),'PROGRESS_SYMLINK');record=json.loads(progress.read_bytes());need(record.get('path')==row['path'] and record.get('sha256')==row['sha256'] and record.get('status')in ('UNLINKED_EXACT_SELECTED_CACHE_FILE','ABSENT_AFTER_DURABLE_INTENT_NOT_ATTRIBUTED'),'PROGRESS_CHANGED');need(not path.exists(),'RECREATED_PATH_PRESERVED');continue
  if path.exists():
   if restore_headroom_only:need(sha(RESTORE_POLICY)==RESTORE_POLICY_SHA,'RESTORE_POLICY_CHANGED')
   protected(root,plan);checked(root,pack_intent_ref)
   for historical_ref in historical_refs:checked(root,historical_ref)
   liveness(root,rows);need(inspection(root,plan,[archive_receipt_ref,receipt['index_ref'],review_ref,pack_intent_ref,*historical_refs,ref(root,intent),*progress_refs(root,transaction,rows)])==initial,'REFERENCE_OR_LIVENESS_CHANGED');sources(root,[row]);path.unlink();sync(path.parent);after_unlink(path);status='UNLINKED_EXACT_SELECTED_CACHE_FILE'
  else:status='ABSENT_AFTER_DURABLE_INTENT_NOT_ATTRIBUTED'
  reclaim_meta(progress,{'path':row['path'],'sha256':row['sha256'],'status':status},lambda:os.statvfs(root).f_bavail*os.statvfs(root).f_frsize)
 protected(root,plan);terminal={'status':'EXACT_EIGHT_SELECTED_PATHS_ABSENT_ARCHIVE_RETAINED','selected_paths':review['selected_paths'],'archive_ref':receipt['archive_ref'],'directories_removed':0}
 if restore_headroom_only:
  observed=free_now();terminal.update(status='EXACT_EIGHT_ABSENT_HEADROOM_RESTORED' if observed>=MIN+MARGIN+METADATA_CAP else 'EXACT_EIGHT_ABSENT_HEADROOM_RESTORE_INCOMPLETE',restore_headroom_policy_sha256=RESTORE_POLICY_SHA,actual_free_before_terminal_bytes=observed,required_floor_plus_margin_bytes=MIN+MARGIN,dispatch_authorized=False,headroom_measurement_scope='BEFORE_TERMINAL_WRITE_NOT_A_SPACE_RESERVATION')
 reclaim_meta(transaction/'terminal.json',terminal,free_now)
 if restore_headroom_only and terminal['status']=='EXACT_EIGHT_ABSENT_HEADROOM_RESTORED':need(free_now()>=MIN+MARGIN,'RESTORE_TERMINAL_HEADROOM_CHANGED')
 return terminal
def reclaim(root,plan,archive_receipt_ref,review_ref,transaction,**kwargs):
 if kwargs.get('restore_headroom_only'):need(os.statvfs(root).f_bavail*os.statvfs(root).f_frsize>=MARGIN+METADATA_CAP,'RESTORE_METADATA_RESERVATION_REQUIRED')
 try:
  with native_lock(root):return _reclaim(root,plan,archive_receipt_ref,review_ref,transaction,**kwargs)
 except BaseException as error:
  transaction=Path(transaction)
  if transaction.is_relative_to(Path(root).resolve()) and '..'not in transaction.parts and (transaction/'intent.json').is_file() and not (transaction/'terminal.json').exists():
   safe(Path(root).resolve(),str(transaction.relative_to(Path(root).resolve())));meta(transaction/('failure-'+uuid.uuid4().hex+'.json'),{'status':'RECLAIM_INTERRUPTED_OR_FAILED_ORIGINAL_ARCHIVE_RETAINED','error':{'type':type(error).__name__,'message':str(error)[:4096]}},lambda:os.statvfs(root).f_bavail*os.statvfs(root).f_frsize,minimum_free=MARGIN+METADATA_CAP if kwargs.get('restore_headroom_only')else None)
  raise
if __name__=='__main__':
 parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('stage',choices=['inspect','archive','reclaim']);parser.add_argument('--output',type=Path);parser.add_argument('--archive-receipt-ref',type=Path);parser.add_argument('--root-review-ref',type=Path);parser.add_argument('--transaction',type=Path);parser.add_argument('--restore-headroom-only',action='store_true');args=parser.parse_args();need(not args.restore_headroom_only or args.stage=='reclaim','RESTORE_RECLAIM_ONLY');plan=load_plan()
 if args.stage=='inspect':print(json.dumps({'status':'SOURCE_ONLY_PLAN_INSPECTED_NO_ARCHIVE_OR_DELETE','selected_paths':[r['path']for r in selection(plan)]},indent=2))
 elif args.stage=='archive':
  need(args.output is not None,'OUTPUT_REQUIRED');print(json.dumps(pack(REPO,plan,args.output.resolve(),lambda:os.statvfs(CAPTURE).f_bavail*os.statvfs(CAPTURE).f_frsize),indent=2))
 else:
  need(args.archive_receipt_ref and args.root_review_ref and args.transaction,'ACTUAL_ARCHIVE_REVIEW_TRANSACTION_REQUIRED');print(json.dumps(reclaim(REPO,plan,json.loads(args.archive_receipt_ref.read_bytes()),json.loads(args.root_review_ref.read_bytes()),args.transaction.resolve(),restore_headroom_only=args.restore_headroom_only),indent=2))
