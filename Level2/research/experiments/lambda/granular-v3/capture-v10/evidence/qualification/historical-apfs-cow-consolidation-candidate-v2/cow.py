"""Exact53 BASE historical payload copies: APFS private COW, no hardlinks/fallback."""
import argparse,ctypes,fcntl,hashlib,json,os,stat,subprocess,sys,uuid
from contextlib import contextmanager
from pathlib import Path
HERE=Path(__file__).resolve().parent;CAPTURE=HERE.parents[2];BASE=CAPTURE.parent
CENSUS='evidence/qualification/historical-bundle-pair-census-v1/census.json';CENSUS_SHA='4542c39c3a3a8c52e5cd21fc32ea1e33231ea760ee428f9fabef9bb8be0e4f0f';SOURCE_PREFIX='evidence/historical/v2';DEST_PREFIX='evidence/historical-import/v2';CLONE_FLAGS=13

def need(v,c):
 if not v:raise ValueError(c)
def enc(v):return(json.dumps(v,sort_keys=True,separators=(',',':'),allow_nan=False)+'\n').encode()
def digest(p):
 h=hashlib.sha256()
 with p.open('rb')as f:
  while b:=f.read(1024**2):h.update(b)
 return h.hexdigest()
def safe(root,relative):
 p=Path(relative);need(not p.is_absolute()and p.parts and '..'not in p.parts,'RELATIVE_SCOPE');need(not any(x.casefold()in ('reserve','reserve.jsonl','sealed-reserve','sealed-confirmation')for x in p.parts),'RESERVE_SCOPE');q=root/p;need(not any(x.is_symlink()for x in(q,*q.parents)),'SYMLINK');return q
def read(root,ref):
 p=safe(root,ref['path']);need(p.stat().st_size==ref['bytes']and ref['bytes']<=32*1024**2,'METADATA_BOUND');b=p.read_bytes();need(len(b)==ref['bytes']and hashlib.sha256(b).hexdigest()==ref['sha256'],'REF_CHANGED');return b
def verify_ref(root,ref):
 p=safe(root,ref['path']);before=p.stat();need(stat.S_ISREG(before.st_mode)and before.st_size==ref['bytes']and 0<=ref['bytes']<=16*1024**3,'PROTECTED_REF_BOUND');need(digest(p)==ref['sha256'],'PROTECTED_REF_SHA');after=p.stat();need((before.st_dev,before.st_ino,before.st_size,before.st_mtime_ns,before.st_ctime_ns)==(after.st_dev,after.st_ino,after.st_size,after.st_mtime_ns,after.st_ctime_ns),'PROTECTED_CHANGED_DURING_HASH')
def reference(root,p):return {'path':str(p.relative_to(root)),'bytes':p.stat().st_size,'sha256':digest(p)}
def sync(directory):
 fd=os.open(directory,os.O_RDONLY|getattr(os,'O_DIRECTORY',0)|getattr(os,'O_NOFOLLOW',0))
 try:os.fsync(fd)
 finally:os.close(fd)
def create(path,value):
 with path.open('xb')as f:f.write(enc(value));f.flush();os.fsync(f.fileno())
 sync(path.parent)
def xattrs(path):
 need(sys.platform=='darwin','DARWIN_XATTR_REQUIRED');lib=ctypes.CDLL('/usr/lib/libSystem.B.dylib',use_errno=True);ls=lib.listxattr;ls.argtypes=[ctypes.c_char_p,ctypes.c_void_p,ctypes.c_size_t,ctypes.c_int];ls.restype=ctypes.c_ssize_t;get=lib.getxattr;get.argtypes=[ctypes.c_char_p,ctypes.c_char_p,ctypes.c_void_p,ctypes.c_size_t,ctypes.c_uint32,ctypes.c_int];get.restype=ctypes.c_ssize_t;flags=0x41;p=os.fsencode(path);size=ls(p,None,0,flags);need(0<=size<=65536,'XATTR_NAME_BOUND');buf=ctypes.create_string_buffer(max(1,size));need(ls(p,buf,size,flags)==size,'XATTR_NAMES_CHANGED');result={}
 for name in buf.raw[:size].split(b'\0'):
  if not name:continue
  n=get(p,name,None,0,0,flags);need(0<=n<=16*1024**2,'XATTR_VALUE_BOUND');value=ctypes.create_string_buffer(max(1,n));need(get(p,name,value,n,0,flags)==n,'XATTR_VALUE_CHANGED');result[os.fsdecode(name)]=hashlib.sha256(value.raw[:n]).hexdigest()
 return dict(sorted(result.items()))

def snapshot(path):
 s=path.lstat();need(stat.S_ISREG(s.st_mode),'REGULAR_FILE');attrs=xattrs(path);acl=subprocess.run(['/bin/ls','-lde',str(path)],capture_output=True,text=True);need(acl.returncode==0 and not acl.stderr,'ACL_READ');return {'bytes':s.st_size,'mode':stat.S_IMODE(s.st_mode),'uid':s.st_uid,'gid':s.st_gid,'dev':s.st_dev,'inode':s.st_ino,'nlink':s.st_nlink,'atime_ns':s.st_atime_ns,'mtime_ns':s.st_mtime_ns,'ctime_ns':s.st_ctime_ns,'birthtime_ns':getattr(s,'st_birthtime_ns',int(getattr(s,'st_birthtime',0)*10**9)),'allocated_bytes':s.st_blocks*512,'flags':getattr(s,'st_flags',0),'xattrs':attrs,'acl_entries':acl.stdout.splitlines()[1:]}
def source_identity(a,b):return {k:v for k,v in a.items()if k!='atime_ns'}=={k:v for k,v in b.items()if k!='atime_ns'}
def preserved_destination(a,b):
 changes={'inode','ctime_ns','birthtime_ns','allocated_bytes'};return {k:v for k,v in a.items()if k not in changes}=={k:v for k,v in b.items()if k not in changes}
def quiet(paths):
 ps=subprocess.run(['ps','-axo','comm='],capture_output=True,text=True);need(ps.returncode==0 and not ps.stderr,'PS_FAILED');need(not any(Path(x.strip()).name in ('cargo','rustc','ld','rust-lld','clang','clang++','cc','gcc')for x in ps.stdout.splitlines()),'COMPILER_ACTIVE')
 for i in range(0,len(paths),32):
  r=subprocess.run(['/usr/sbin/lsof','-nP',*[str(p)for p in paths[i:i+32]]],capture_output=True,text=True);need(r.returncode==1 and not r.stdout and not r.stderr,'PAIR_OPEN_OR_LSOF_FAILED')
def clone(source,dest):
 need(sys.platform=='darwin','APFS_DARWIN_REQUIRED');lib=ctypes.CDLL('/usr/lib/libSystem.B.dylib',use_errno=True);fn=lib.clonefile;fn.argtypes=[ctypes.c_char_p,ctypes.c_char_p,ctypes.c_uint32];fn.restype=ctypes.c_int
 if fn(os.fsencode(source),os.fsencode(dest),CLONE_FLAGS)!=0:
  error=ctypes.get_errno();raise OSError(error,os.strerror(error))
@contextmanager
def resource_lock(capture):
 p=safe(capture,'evidence/control/historical-cow-resource.lock');p.parent.mkdir(parents=True,exist_ok=True);fd=os.open(p,os.O_RDWR|os.O_CREAT|getattr(os,'O_NOFOLLOW',0),0o600)
 try:fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB);yield
 finally:fcntl.flock(fd,fcntl.LOCK_UN);os.close(fd)

def authorities(base):
 cr=reference(base,safe(base,CENSUS));need(cr['sha256']==CENSUS_SHA,'EXACT_CENSUS');c=json.loads(read(base,cr));need(c['root']==str(base)and c['metadata_pairs']==53 and c['manifest_payload_count']==53 and len(c['pairs'])==53,'EXACT_BASE53');refs=c['inputs'];docs={k:json.loads(read(base,r))for k,r in refs.items()};manifest=docs['manifest'];receipt=docs['receipt'];need(manifest['payload_file_count']==53 and len(manifest['payload_files'])==53 and receipt['schema_version']==3 and receipt['cwd']==str(base)and receipt['action_id']=='27d85f3f15b848c1bd985867c9a34f9b'and receipt['status']=='SUCCEEDED'and receipt['exit_code']==0 and receipt['operation']=='export-historical-import','ORIGINAL_EXPORT_SUCCESS');started=json.loads(read(base,reference(base,safe(base,'evidence/actions/'+receipt['action_id']+'/started.json'))));need(started['status']=='STARTED'and all(started[k]==receipt[k]for k in ('action_id','operation','argv','cwd','started_utc_ns','inputs'))and receipt['completed_utc_ns']>=receipt['started_utc_ns'],'ORIGINAL_EXPORT_STARTED');need(manifest['source_index']==refs['source_index']and manifest['exported_index']==refs['destination_index'],'EXPORT_INDEX_JOINS');payload={r['path']:r for r in manifest['payload_files']};need(len(payload)==53,'UNIQUE_PAYLOADS');pairs=[]
 for pair in c['pairs']:
  relative=Path(pair['relative_path']);need(not relative.is_absolute()and '..'not in relative.parts,'PAIR_RELATIVE');sr=str(Path(SOURCE_PREFIX)/relative);dr=str(Path(DEST_PREFIX)/relative);need(dr in payload and pair['manifest']==payload[dr]and pair['receipt_output']=={k:payload[dr][k]for k in ('bytes','sha256')}and payload[dr]in receipt['outputs'],'EXACT_DECLARED_PAYLOAD');need(dr not in ('evidence/historical-import/EXPORT-MANIFEST.json',refs['destination_index']['path']),'REWRITTEN_METADATA_EXCLUDED');safe(base,sr);safe(base,dr);pairs.append({'source':sr,'destination':dr,'bytes':payload[dr]['bytes'],'sha256':payload[dr]['sha256']})
 need(len({r['source']for r in pairs})==len({r['destination']for r in pairs})==53,'EXACT_UNIQUE_PAIRS');return {'census_ref':cr,'input_refs':refs},pairs

CROSS='evidence/qualification/historical-crosscapture-duplicate-census-v1/census.json';CROSS_SHA='c038567249e2316fbd87d876d7c2ec29d10c66987c200deb34a636c849352ab3'
def index_payloads(index):
 found={}
 def add(path,sha):
  need(isinstance(path,str)and path.startswith(SOURCE_PREFIX+'/')and isinstance(sha,str)and len(sha)==64 and all(c in '0123456789abcdef'for c in sha),'INDEX_PAYLOAD_REF');old=found.setdefault(path,sha);need(old==sha,'AMBIGUOUS_INDEX_PAYLOAD')
 def walk(value):
  if isinstance(value,dict):
   if isinstance(value.get('path'),str)and value['path'].startswith(SOURCE_PREFIX+'/')and isinstance(value.get('sha256'),str):
    add(value['path'],value['sha256'])
   if value.get('current_preserved_path')is not None:
    add(value['current_preserved_path'],value['current_sha256'])
    if value.get('original_recovered')is True:add(SOURCE_PREFIX+'/source-objects/'+value['expected_sha256'],value['expected_sha256'])
   for v in value.values():walk(v)
  elif isinstance(value,list):
   for v in value:walk(v)
 walk(index);return found

def all_authorities(base,include_capture):
 authority,pairs=authorities(base)
 if not include_capture:return authority,pairs
 r=reference(base,safe(base,CROSS));need(r['sha256']==CROSS_SHA,'EXACT_CROSS_CENSUS');c=json.loads(read(base,r));ir=c['scanned_capture_versions']['capture_v10_index'];need(ir['path']=='capture-v10/evidence/historical/v2/index.json'and ir['sha256']==authority['input_refs']['source_index']['sha256'],'CAPTURE_INDEX_PIN');capture_index=json.loads(read(base,ir));base_index=json.loads(read(base,authority['input_refs']['source_index']));left=index_payloads(base_index);right=index_payloads(capture_index);need(left==right and len(left)==42 and len(c['path_rows'])==42,'EXACT_CROSS42');exports={p['source']:p for p in pairs}
 for row in c['path_rows']:
  rel=Path(row['relative_path']);need(not rel.is_absolute()and '..'not in rel.parts,'CROSS_PATH');source=str(Path(SOURCE_PREFIX)/rel);destination=str(Path('capture-v10')/SOURCE_PREFIX/rel);need(source in left and source in exports and row['instances']['base']['path']==source and row['instances']['capture_v10']['path']==destination,'CROSS_ROOT_PATHS');p=exports[source];need(left[source]==p['sha256']==row['capture_index_reference']['sha256']==row['base_index_reference']['sha256']==row['export_manifest_reference']['sha256']and row['export_manifest_reference']['path']==p['destination']and row['export_manifest_reference']['bytes']==p['bytes'],'CROSS_DECLARE_SHA');safe(base,destination);pairs.append({'source':source,'destination':destination,'bytes':p['bytes'],'sha256':p['sha256']})
 need(len(pairs)==len({p['destination']for p in pairs})==95,'EXACT95_DESTINATIONS');authority.update(cross_census_ref=r,capture_index_ref=ir);return authority,pairs

def protected(capture,base,context):
 need(set(context)=={'semantics','refs','absent'}and context['semantics']=='BYTE_IDENTITY_ONLY','PROTECTED_CONTEXT_SCHEMA');seen=set()
 for item in context['refs']:
  need(item['root']in ('capture','base'),'PROTECTED_ROOT');root=capture if item['root']=='capture'else base;verify_ref(root,item['ref']);seen.add((item['root'],item['ref']['path']))
 need({('capture','config/campaign.json'),('capture','evidence/source/freeze.json'),('capture','evidence/build/manifest.json')}<=seen,'CURRENT_PROTECTED_IDENTITIES')
 for item in context['absent']:
  root=capture if item['root']=='capture'else base;need(item['root']in ('capture','base'),'ABSENCE_ROOT');p=safe(root,item['path']);need(not p.exists()and not p.is_symlink(),'PROTECTED_ABSENCE_CHANGED')
 need({'root':'capture','path':'evidence/control/stop-resumed.json'}in context['absent'],'ACK_ABSENCE_REQUIRED')
 stop=safe(capture,'evidence/control/stop-request.json');need(('capture','evidence/control/stop-request.json')in seen if stop.exists()else {'root':'capture','path':'evidence/control/stop-request.json'}in context['absent'],'STOP_PROTECTED_REQUIRED')
 for gate in safe(capture,'evidence/gates').glob('*.json'):
  need(not any(word in gate.name.casefold()for word in ('reserve','confirmation')),'SEALED_OR_CONFIRMATION_GATE_UNSUPPORTED');relative=str(gate.relative_to(capture));need(('capture',relative)in seen,'ACTIVE_GATE_PROTECTED_REQUIRED');g=json.loads(gate.read_bytes());need(('capture',g['receipt_path'])in seen,'ACTIVE_RECEIPT_PROTECTED_REQUIRED')

def checked_pair(base,pair):
 source=safe(base,pair['source']);dest=safe(base,pair['destination']);before_s=snapshot(source);before_d=snapshot(dest);need(before_d['nlink']==1 and before_s['nlink']>=1 and before_s['dev']==before_d['dev']and before_s['inode']!=before_d['inode'],'PRIVATE_SAME_DEVICE_DEST');need(before_s['bytes']==before_d['bytes']==pair['bytes']and digest(source)==digest(dest)==pair['sha256'],'BOTH_ORIGINAL_SHA');after_s=snapshot(source);after_d=snapshot(dest);need(source_identity(before_s,after_s)and source_identity(before_d,after_d),'PAIR_CHANGED_DURING_HASH');need(all(after_s[k]==after_d[k]for k in ('mode','uid','gid','flags','xattrs','acl_entries')),'CLONE_METADATA_WOULD_DIFFER');return {'source':after_s,'destination':after_d,'preserve_destination_atime_ns':before_d['atime_ns'],'preserve_destination_mtime_ns':before_d['mtime_ns'],'source_read_atime_before':before_s['atime_ns'],'source_read_atime_after':after_s['atime_ns']}

def replace_pair(base,pair,expected,record,clone_call=clone):
 source=safe(base,pair['source']);dest=safe(base,pair['destination']);live=checked_pair(base,pair);need(source_identity(live['source'],expected['source'])and source_identity(live['destination'],expected['destination']),'PREAPPLY_PAIR_IDENTITY');quiet([source,dest]);stage=dest.parent/('.cow-stage-'+uuid.uuid4().hex);need(not stage.exists()and not stage.is_symlink(),'EXCLUSIVE_STAGE');record('STARTED',{'pair':pair,'expected':expected,'stage':str(stage.relative_to(base))});clone_call(source,stage);need(snapshot(stage)['nlink']==1 and stage.stat().st_ino not in (live['source']['inode'],live['destination']['inode']),'PRIVATE_CLONE_REQUIRED');need(digest(stage)==pair['sha256'],'CLONE_SHA');os.utime(stage,ns=(expected['preserve_destination_atime_ns'],expected['preserve_destination_mtime_ns']),follow_symlinks=False)
 with stage.open('rb')as fd:os.fsync(fd.fileno())
 # Final payload verification may advance atime: restore immediately afterward.
 need(digest(stage)==pair['sha256'],'FINAL_CLONE_SHA');os.utime(stage,ns=(expected['preserve_destination_atime_ns'],expected['preserve_destination_mtime_ns']),follow_symlinks=False);sync(stage.parent);staged=snapshot(stage);target=dict(expected['destination'],atime_ns=expected['preserve_destination_atime_ns'],mtime_ns=expected['preserve_destination_mtime_ns']);need(preserved_destination(target,staged),'DEST_METADATA_NOT_PRESERVED');need(source_identity(snapshot(source),expected['source']),'SOURCE_CHANGED_BY_CLONE');need(source_identity(snapshot(dest),expected['destination']),'DEST_CHANGED_BEFORE_REPLACE');quiet([source,dest,stage]);safe(base,pair['source']);safe(base,pair['destination']);fd=os.open(dest.parent,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
 try:os.replace(stage.name,dest.name,src_dir_fd=fd,dst_dir_fd=fd);os.fsync(fd)
 finally:os.close(fd)
 need(source_identity(snapshot(source),expected['source']),'SOURCE_CHANGED_POSTREPLACE');after=snapshot(dest);need(after['inode']==staged['inode']and after['dev']==staged['dev']and after['nlink']==1 and preserved_destination(target,after),'DEST_POSTREPLACE_METADATA');record('DONE',{'source_after':snapshot(source),'destination_after':after,'expected_changed_fields':['inode','ctime_ns','birthtime_ns','allocated_bytes'],'source_read_atime_may_advance':True});return after

def roots(capture):
 capture=Path(capture).absolute();need(capture==CAPTURE and capture.name=='capture-v10'and capture.parent.name=='granular-v3','FIXED_CAPTURE_BASE_ROOT');need(capture.is_dir()and not any(p.is_symlink()for p in (capture,*capture.parents))and capture.resolve()==capture,'CANONICAL_CAPTURE_DIRECTORY');return capture,capture.parent

def prepare(capture,context_ref,include_capture,producer):
 capture,base=roots(capture);context=json.loads(read(capture,context_ref));need(measured_free(capture)>=160*1024**2,'METADATA_RESERVE');authority,pairs=all_authorities(base,include_capture);destinations={base/p['destination']for p in pairs};need(not any(safe(capture if x['root']=='capture'else base,x['ref']['path'])in destinations for x in context['refs']),'DEST_PAYLOAD_VERIFIED_BY_PAIR_NOT_DUPLICATE_POST_READ');protected(capture,base,context);paths=[safe(base,p[k])for p in pairs for k in ('source','destination')];quiet(paths);observations=[]
 for pair in pairs:observations.append({'pair':pair,'expected':checked_pair(base,pair)})
 quiet(paths);protected(capture,base,context);return {'schema':'EXACT_HISTORICAL_APFS_COW_PLAN_V1','capture_root':str(capture),'base_root':str(base),'tool_ref':reference(capture,Path(__file__).resolve()),'protected_context_ref':context_ref,'authority':authority,'include_capture_duplicates':include_capture,'pairs':observations,'clone_flags':CLONE_FLAGS,'producer_action_id':producer,'not_apply_authority':True}

def validate_plan(capture,plan):
 capture,base=roots(capture);need(plan.get('schema')=='EXACT_HISTORICAL_APFS_COW_PLAN_V1'and plan['capture_root']==str(capture)and plan['base_root']==str(base)and plan['clone_flags']==CLONE_FLAGS and plan['tool_ref']==reference(capture,Path(__file__).resolve()),'EXACT_PLAN_TOOL_ROOT');authority,pairs=all_authorities(base,plan['include_capture_duplicates']);need(authority==plan['authority']and [x['pair']for x in plan['pairs']]==pairs,'EXACT_PLAN_PAIRS');context=json.loads(read(capture,plan['protected_context_ref']));destinations={base/p['destination']for p in pairs};need(not any(safe(capture if x['root']=='capture'else base,x['ref']['path'])in destinations for x in context['refs']),'NO_DEST_POSTHASH_ATIME_READ');protected(capture,base,context)
 for item in plan['pairs']:
  live=checked_pair(base,item['pair']);need(source_identity(live['source'],item['expected']['source'])and source_identity(live['destination'],item['expected']['destination']),'FULL_PREAPPLY_RECHECK')
 quiet([safe(base,p[k])for p in pairs for k in ('source','destination')]);return base,context

def native_action(capture,ref):
 t=json.loads(read(capture,ref));aid=t.get('action_id','');need(len(aid)==32 and all(x in '0123456789abcdef'for x in aid)and ref['path']==f'evidence/actions/{aid}/terminal.json','ACTION_SCOPE');s=json.loads(read(capture,reference(capture,safe(capture,f'evidence/actions/{aid}/started.json'))));need(t['schema_version']==3 and t['operation']=='engineering-command'and t['status']=='SUCCEEDED'and t['exit_code']==0 and t['cwd']==str(capture)and s['status']=='STARTED'and all(t[k]==s[k]for k in ('schema_version','action_id','operation','argv','cwd','inputs','started_utc_ns'))and t['completed_utc_ns']>=t['started_utc_ns'],'GENUINE_PREPARE_ACTION');return t

def measured_free(path):
 s=os.statvfs(path);return s.f_bavail*s.f_frsize

def apply(capture,plan,plan_ref,review,txrelative):
 capture,base=roots(capture);need(review.get('status')=='ROOT_APPROVED_EXACT_HISTORICAL_APFS_COW_REPLACEMENT'and review.get('tool_ref')==reference(capture,Path(__file__).resolve())and review.get('plan_ref')==plan_ref and review.get('no_other_writers_confirmed')is True,'DISTINCT_EXACT_ROOT_REVIEW');action=native_action(capture,review['prepare_action_terminal_ref']);need(action['action_id']==plan['producer_action_id']and plan_ref in action.get('outputs',[]),'PLAN_PREPARE_OUTPUT');expected_command=[action['argv'][0],str(Path(__file__).resolve()),'--capture-root',str(capture),'--protected-context-ref',enc(plan['protected_context_ref']).decode().strip(),'--prepare-plan',plan_ref['path']]+(['--include-capture-duplicates']if plan['include_capture_duplicates']else[]);need(action['argv']==expected_command and action['inputs']==[{'path':str(p),'sha256':digest(p)}for p in preparation_inputs(capture,base,plan['protected_context_ref'],plan['include_capture_duplicates'])],'PREPARE_SOURCE_ARGV');tx=safe(capture,txrelative);need(str(Path(txrelative).parent)=='evidence/qualification/historical-cow-transactions'and not tx.exists(),'NEW_TRANSACTION')
 with resource_lock(capture):
  base,context=validate_plan(capture,plan);need(measured_free(capture)>=160*1024**2,'METADATA_RESERVE');tx.mkdir(parents=True,exist_ok=False);create(tx/'INTENT.json',{'plan_ref':plan_ref,'review':review,'resource_lock':'historical-cow-resource.lock_NOT_CAMPAIGN_LOCK'});before=measured_free(capture)
  try:
   for index,item in enumerate(plan['pairs']):
    def record(name,value):create(tx/f'{index}.{name}.json',value)
    replace_pair(base,item['pair'],item['expected'],record)
   protected(capture,base,context);create(tx/'TERMINAL.json',{'status':'ALL_EXACT_COW_DESTINATIONS_REPLACED_SAME_BYTES_AND_PRESERVED_FIELDS','pairs':len(plan['pairs']),'free_before':before,'free_after':measured_free(capture),'net_free_gain_guaranteed':False,'source_atime_read_effect_only':True,'inode_ctime_birthtime_preserved':False,'source_unlinked_or_linked':False,'hardlink_fallback_used':False})
  except BaseException as error:create(tx/'FAILED.json',{'status':'PARTIAL_COW_MANUAL_RECONCILIATION_NO_BLIND_RESUME','error_type':type(error).__name__});raise

def preparation_inputs(capture,base,context_ref,include_capture):
 paths=[Path(__file__).resolve(),safe(capture,context_ref['path']),safe(base,CENSUS),safe(base,'evidence/historical-import/EXPORT-MANIFEST.json'),safe(base,'evidence/actions/27d85f3f15b848c1bd985867c9a34f9b/terminal.json'),safe(base,'evidence/historical/v2/index.json'),safe(base,'evidence/historical-import/v2/index.json')]+([safe(base,CROSS),safe(capture,'evidence/historical/v2/index.json')]if include_capture else[])
 return paths

def main():
 p=argparse.ArgumentParser(description=__doc__);p.add_argument('--capture-root',type=Path,default=CAPTURE);p.add_argument('--protected-context-ref');p.add_argument('--prepare-plan');p.add_argument('--include-capture-duplicates',action='store_true');p.add_argument('--plan-ref');p.add_argument('--review-ref');p.add_argument('--transaction-relative');a=p.parse_args();capture,base=roots(a.capture_root);sys.path.insert(0,str(capture/'python'));from actions import run_action
 if a.prepare_plan:
  need(a.protected_context_ref and not a.plan_ref,'CONTEXT_PREPARE_ONLY');cr=json.loads(a.protected_context_ref);out=safe(capture,a.prepare_plan);need(out.is_relative_to(capture/'evidence/qualification/historical-cow-plans')and out.name=='plan.json'and not out.parent.exists(),'NEW_PLAN_OUTPUT');argv=[sys.executable,str(Path(__file__).resolve()),'--capture-root',str(capture),'--protected-context-ref',enc(cr).decode().strip(),'--prepare-plan',a.prepare_plan]+(['--include-capture-duplicates']if a.include_capture_duplicates else[]);inputs=preparation_inputs(capture,base,cr,a.include_capture_duplicates)
  def callback(directory):
   with resource_lock(capture):plan=prepare(capture,cr,a.include_capture_duplicates,Path(directory).name);out.parent.mkdir(parents=True,exist_ok=False);create(out,plan)
   return {'artifact_paths':[out],'plan_ref':reference(capture,out)}
 else:
  need(a.plan_ref and a.review_ref and a.transaction_relative,'EXACT_PLAN_REVIEW_TRANSACTION');pr=json.loads(a.plan_ref);rr=json.loads(a.review_ref);plan=json.loads(read(capture,pr));review=json.loads(read(capture,rr));argv=[sys.executable,str(Path(__file__).resolve()),*sys.argv[1:]];inputs=[Path(__file__).resolve(),safe(capture,pr['path']),safe(capture,rr['path']),safe(capture,plan['protected_context_ref']['path'])]
  def callback(directory):
   apply(capture,plan,pr,review,a.transaction_relative);return {'artifact_paths':list(safe(capture,a.transaction_relative).glob('*.json'))}
 receipt=run_action(capture,'engineering-command',argv,callback,inputs=inputs,why='Root-reviewed exact historical APFS COW consolidation with source retained, bytes and destination metadata preserved; no SDK/hardlinks/copy fallback.');print(json.dumps({'action_id':receipt['action_id'],'status':receipt['status']}))
if __name__=='__main__':main()
