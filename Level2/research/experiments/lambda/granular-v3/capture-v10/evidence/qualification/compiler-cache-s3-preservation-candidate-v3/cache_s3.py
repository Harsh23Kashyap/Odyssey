"""Source candidate: finite host compiler cache preservation, then exact reclaim."""
from pathlib import Path
import base64,hashlib,json,os,re,stat,subprocess,uuid
ACCOUNT='356764711652';REGION='us-west-1';PROFILE='edinburgh-shyam'
BUCKET='harsh-lambda-full-v1-356764711652'
PREFIX='campaigns/lambda-granular-v3-capture-r10/qualification/host-compiler-cache/sha256/'
SCOPES=('target/debug','crates/telemetry-fixed-heap/target/debug','crates/telemetry-shared-ring/target/debug','crates/granular-trace/target/debug')
MAX_OBJECT=256*1024**2;MAX_FILES=10000;MAX_TOTAL=16*1024**3;BUFFER=1024**2
TX='evidence/qualification/compiler-cache-s3-transactions'

def need(v,c):
 if not v:raise ValueError(c)
def encode(x):return(json.dumps(x,sort_keys=True,separators=(',',':'),allow_nan=False)+'\n').encode()
def sha(x):return hashlib.sha256(x).hexdigest()
def digest(p):
 h=hashlib.sha256()
 with p.open('rb')as f:
  while b:=f.read(BUFFER):h.update(b)
 return h.hexdigest()
def safe(root,rel):
 r=Path(rel);need(not r.is_absolute()and r.parts and '..'not in r.parts,'RELATIVE_PATH')
 need(not any(x in ('reserve','confirmation','sealed-reserve')for x in r.parts),'PROTECTED_DATA')
 p=root
 for n in r.parts:p/=n;need(not p.is_symlink(),'SYMLINK')
 need(p.resolve().is_relative_to(root),'PATH_ESCAPE');return p
def rootpath(root):
 root=Path(root);need(root==root.resolve()and not root.is_symlink(),'CANONICAL_ROOT');return root

def scope(rel):
 p=Path(rel)
 return 'release'not in p.parts and any(p!=Path(s)and p.is_relative_to(s)for s in SCOPES)and(p.suffix in ('.rlib','.rmeta','.o')or p.name in ('dep-graph.bin','query-cache.bin','work-products.bin')and 'incremental'in p.parts)
def metadata(p):
 s=p.lstat();need(stat.S_ISREG(s.st_mode)and s.st_uid==os.getuid()and s.st_nlink==1 and not s.st_mode&0o111,'OWN_NONEXEC_SINGLE_FILE')
 need(getattr(s,'st_flags',0)in (0,32),'FILE_FLAGS');need(0<s.st_size<MAX_OBJECT,'OBJECT_SIZE')
 return {'bytes':s.st_size,'mode':stat.S_IMODE(s.st_mode),'uid':s.st_uid,'gid':s.st_gid,'mtime_ns':s.st_mtime_ns,'ctime_ns':s.st_ctime_ns,'inode':s.st_ino,'dev':s.st_dev,'flags':getattr(s,'st_flags',0),'allocated_bytes':s.st_blocks*512}
def checked(root,ref):
 p=safe(root,ref['path']);b=p.read_bytes();need(len(b)==ref['bytes']and sha(b)==ref['sha256'],'REFERENCE_CHANGED');return b
def reference(root,p):return {'path':str(p.relative_to(root)),'bytes':p.stat().st_size,'sha256':digest(p)}
def fsync(p):
 fd=os.open(p,os.O_RDONLY)
 try:os.fsync(fd)
 finally:os.close(fd)
def create(p,value):
 with p.open('xb')as f:f.write(encode(value));f.flush();os.fsync(f.fileno())
 fsync(p.parent)
def quiet(paths):
 ps=subprocess.run(['ps','-axo','pid=,comm='],capture_output=True,text=True);need(ps.returncode==0 and not ps.stderr,'PS_FAILURE')
 need(not any(Path(line.split()[-1]).name in {'cargo','rustc','rust-lld','ld','clang','clang++','cc','gcc'}for line in ps.stdout.splitlines()if line.split()),'ACTIVE_COMPILER')
 for p in paths:
  r=subprocess.run(['/usr/sbin/lsof','-nP',str(p)],capture_output=True,text=True);need(r.returncode==1 and not r.stdout and not r.stderr,'ACTIVE_FILE_OR_LSOF_FAILURE')
def native_lock(root):
 import sys
 sys.path.insert(0,str(root/'python'))
 from actions import campaign_lock
 return campaign_lock(root)

def protected(root,refs,ack):
 need(refs and len(refs)<=100000,'PROTECTION_REQUIRED');need(not safe(root,ack).exists(),'ACK_PRESENT')
 names=set();inodes=set()
 for ref in refs:
  p=safe(root,ref['path']);checked(root,ref);s=p.stat();names.add(p);inodes.add((s.st_dev,s.st_ino))
 return names,inodes

def source_authority(root):
 import sys
 sys.path.insert(0,str(root/'python'))
 from archive import verify_sources
 return verify_sources(root)
LAMBDA_DESTINATIONS={'extension_install_path':'/opt/extensions/granular-telemetry','extension_payload_install_path':'/opt/granular-telemetry/telemetry-extension'}
def build_host_paths(root,document):
 paths=[]
 for key,value in document.items():
  if key in LAMBDA_DESTINATIONS:
   need(value==LAMBDA_DESTINATIONS[key],'LAMBDA_LOGICAL_DESTINATION_CHANGED');continue
  if key.endswith('_path')and isinstance(value,str):
   need(not Path(value).is_absolute(),'ABSOLUTE_BUILD_ARTIFACT_UNSUPPORTED');paths.append(safe(root,value))
 return paths
def public_gate_receipt(root,path):
 need(not any(w in path.name.lower()for w in ('reserve','confirmation')),'PROTECTED_GATE_PRESENT_UNSUPPORTED_NO_READ')
 gate=json.loads(safe(root,str(path.relative_to(root))).read_bytes());relative=Path(gate['receipt_path'])
 need(not any(w in str(relative).lower()for w in ('sealed','reserve','confirmation','private')),'SEALED_GATE_RECEIPT_REFUSED_BEFORE_READ')
 receipt_path=safe(root,str(relative));receipt=json.loads(checked(root,{'path':str(relative),'bytes':receipt_path.stat().st_size,'sha256':gate['receipt_sha256']}))
 need(not receipt.get('sealed_receipt')and not receipt.get('sensitivity'),'SEALED_GATE_NOT_UNSEALED')
 return gate,receipt

def authority_metadata_refs(root):
 paths=[safe(root,n)for n in ('evidence/source/freeze.json','evidence/build/manifest.json','python/calibration_epoch_runtime_binding.json')]
 for p in safe(root,'evidence/gates').glob('*.json'):
  need(not any(w in p.name.lower()for w in ('reserve','confirmation')),'PROTECTED_GATE_PRESENT_UNSUPPORTED_NO_READ')
  gate,_=public_gate_receipt(root,p);paths.append(p);paths.append(safe(root,gate['receipt_path']))
 return [reference(root,p)for p in sorted(set(paths))]

def excluded_metadata(root,refs):
 names,ids=protected(root,refs,'evidence/control/stop-resumed.json')
 binding=json.loads(safe(root,'python/calibration_epoch_runtime_binding.json').read_bytes())
 freezes=[safe(root,'evidence/source/freeze.json')]+[safe(root,r['snapshot']['path'])for r in binding['reference_map']if r['original']['path'].endswith('evidence/source/freeze.json')]
 for path in freezes:
  document=json.loads(path.read_bytes())
  for row in document['artifacts']:
   for key in ('path','archived_path'):names.add(safe(root,row[key]))
 builds=[safe(root,'evidence/build/manifest.json')]+[safe(root,r['snapshot']['path'])for r in binding['reference_map']if r['original']['path'].endswith('evidence/build/manifest.json')]
 for path in builds:names.update(build_host_paths(root,json.loads(path.read_bytes())))
 gates=safe(root,'evidence/gates')
 for path in gates.glob('*.json'):
  need(not any(w in path.name.lower()for w in ('reserve','confirmation')),'PROTECTED_GATE_PRESENT_UNSUPPORTED_NO_READ')
  gate,receipt=public_gate_receipt(root,path)
  for row in receipt.get('inputs',[])+receipt.get('outputs',[]):
   p=Path(row['path']);p=p if p.is_absolute()else root/p;need(p.is_relative_to(root),'EXTERNAL_GATE_INPUT_UNSUPPORTED');names.add(safe(root,str(p.relative_to(root))))
 for p in names:
  if p.exists():st=p.stat();ids.add((st.st_dev,st.st_ino))
 return names,ids

def origin(root,provenance):
 need(provenance['original_plan_ref']['sha256']=='87799b144986867fda43385b3a869a02a049900ded315322b9f3c52d00b75067','EXACT_ORIGINAL_V4_PLAN')
 need(provenance['full_reconciliation_ref']['sha256']=='af26f5561de3e6dd675226701bf727e271cd0ccd2772fb3134761e3008575b5b','EXACT_FULL_RECONCILIATION')
 original=json.loads(checked(root,provenance['original_plan_ref']));intent=json.loads(checked(root,provenance['compression_intent_ref']));terminal=json.loads(checked(root,provenance['compression_terminal_ref']));recon=json.loads(checked(root,provenance['full_reconciliation_ref']));a=provenance['full_reconciliation_action_ref'];action=json.loads(checked(root,a))
 need(intent['plan']==original and terminal['status']=='COMPLETE_SAME_BYTES_AND_PATHS'and recon['status']=='COMPLETE_TRANSACTION_ALL_FILES_FULLY_RECONCILED'and recon['files_verified']==len(original['rows'])and recon['all_payload_hashes_and_mode_uid_gid_mtime_preserved']is True,'V4_RECONCILIATION_REQUIRED')
 need(action['schema_version']==3 and action['status']=='SUCCEEDED'and action['exit_code']==0 and action['operation']=='engineering-command'and action['action_id']=='4065b8f7a3b74c7bb973a7c432eda587','EXACT_RECONCILIATION_ACTION')
 directory=safe(root,str(Path(a['path']).parent));started=json.loads(safe(root,str((directory/'started.json').relative_to(root))).read_bytes());child=json.loads(safe(root,str((directory/'command-exit.json').relative_to(root))).read_bytes())
 need(action['argv']==started['argv']==child['argv']and child['exit_code']==0 and child['stdout_sha256']==digest(safe(root,str((directory/'command.stdout.log').relative_to(root))))and json.loads(safe(root,str((directory/'command.stdout.log').relative_to(root))).read_bytes())==recon,'FULL_RECONCILIATION_ACTION_JOIN')
 return original

class BoundedReader:
 def __init__(self,body):self.body=body
 def read(self,n=-1):return self.body.read(BUFFER if n<0 else min(n,BUFFER))
 def seek(self,*args):return self.body.seek(*args)
 def tell(self):return self.body.tell()
def validate_plan(root,plan):
 need(plan.get('schema')=='FINITE_COMPILER_CACHE_S3_PLAN_V1'and plan.get('aws')=={'profile':PROFILE,'account':ACCOUNT,'region':REGION,'bucket':BUCKET,'prefix':PREFIX},'PLAN_IDENTITY')
 rows=plan.get('rows');need(isinstance(rows,list)and 0<len(rows)<=MAX_FILES and sum(r['bytes']for r in rows)<=MAX_TOTAL,'PLAN_BOUND')
 need(len({r['path']for r in rows})==len(rows),'DUPLICATE_PATH')
 original=origin(root,plan['provenance']);expaths,exinodes=excluded_metadata(root,plan['protected_refs'])
 bypath={r['path']:r for r in original['rows']if isinstance(r['path'],str)}
 for r in rows:
  need(r.get('remote')=={'bucket':BUCKET,'key':PREFIX+r['sha256'],'bytes':r['bytes'],'sha256':r['sha256']},'EXACT_REMOTE_REFERENCE')
  need(scope(r['path'])and re.fullmatch('[0-9a-f]{64}',r['sha256'])is not None,'CACHE_SCOPE')
  need(r['path']in bypath and r['sha256']==bypath[r['path']]['sha256'],'ORIGINAL_ROW_JOIN')
  done=json.loads(checked(root,r['done_ref']));need(done['before']==bypath[r['path']]and done['sha256']==r['sha256']and (r['stat']['inode'],r['stat']['ctime_ns'],r['stat']['flags'])==(done['after']['inode'],done['after']['ctime_ns'],32),'DONE_ROW_JOIN')
  p=safe(root,r['path']);need(p not in expaths and (r['stat']['dev'],r['stat']['inode'])not in exinodes,'PROTECTED_CACHE_SELECTION')
  need(metadata(p)==r['stat'],'SOURCE_STAT_CHANGED');need(digest(p)==r['sha256'],'SOURCE_HASH_CHANGED')
 return rows

def plan(root,provenance,protected_refs,ack_relative,selected_paths=None):
 """Future read-only full-byte plan. Inputs are genuine immutable refs, not flags."""
 root=rootpath(root)
 original=origin(root,provenance)
 if selected_paths is not None:need(isinstance(selected_paths,list)and selected_paths and len(selected_paths)==len(set(selected_paths)),'EXPLICIT_SELECTION');selected_paths=set(selected_paths)
 source_sha=source_authority(root)
 protected_refs=protected_refs+authority_metadata_refs(root)
 excluded_paths,excluded_inodes=excluded_metadata(root,protected_refs);rows=[];excluded=[]
 for i,old in enumerate(original['rows']):
  rel=old['path']
  if not isinstance(rel,str)or not scope(rel)or selected_paths is not None and rel not in selected_paths:continue
  p=safe(root,rel);st=metadata(p);done_ref=provenance['done_refs'].get(str(i))
  if done_ref is None:continue
  done=json.loads(checked(root,done_ref));need(done['before']==old and done['sha256']==old['sha256']and done['path']==rel,'V4_DONE_JOIN')
  need(st['inode']==done['after']['inode']and st['ctime_ns']==done['after']['ctime_ns']and st['flags']==done['after']['flags']==32,'V4_DONE_CURRENT_IDENTITY')
  if p in excluded_paths or(st['dev'],st['inode'])in excluded_inodes:excluded.append(rel);continue
  quiet([p]);need(digest(p)==old['sha256'],'SOURCE_BODY_CHANGED');need(metadata(p)==st,'SOURCE_DRIFT_DURING_PLAN')
  rows.append({'path':rel,'bytes':st['bytes'],'sha256':old['sha256'],'stat':st,'done_ref':done_ref,'remote':{'bucket':BUCKET,'key':PREFIX+old['sha256'],'bytes':st['bytes'],'sha256':old['sha256']}})
 need(0<len(rows)<=MAX_FILES and sum(r['bytes']for r in rows)<=MAX_TOTAL,'PLAN_BOUND')
 if selected_paths is not None:need({r['path']for r in rows}==selected_paths,'SELECTION_NOT_ELIGIBLE')
 return {'schema':'FINITE_COMPILER_CACHE_S3_PLAN_V1','aws':{'profile':PROFILE,'account':ACCOUNT,'region':REGION,'bucket':BUCKET,'prefix':PREFIX},'rows':rows,'excluded_protected':excluded,'protected_refs':protected_refs,'ack_relative':ack_relative,'provenance':provenance,'not_reclaim_authority':True,'source_freeze_sha256':source_sha}

def clients():
 """No SDK imported or called before future explicit preserve execution."""
 import boto3
 from botocore.config import Config
 session=boto3.Session(profile_name=PROFILE,region_name=REGION);cfg=Config(retries={'total_max_attempts':1,'mode':'standard'},connect_timeout=10,read_timeout=120)
 sts=session.client('sts',config=cfg);identity=sts.get_caller_identity();need(identity['Account']==ACCOUNT,'WRONG_AWS_OWNER')
 return session.client('s3',config=cfg),{'account':identity['Account'],'arn':identity['Arn'],'request_id':identity.get('ResponseMetadata',{}).get('RequestId')}
def readback(s3,remote):
 response=s3.get_object(Bucket=BUCKET,Key=remote['key'],ExpectedBucketOwner=ACCOUNT)
 need(response.get('ResponseMetadata',{}).get('HTTPStatusCode')==200 and response.get('ContentLength')==remote['bytes'],'GET_HEADERS_MISMATCH')
 body=response['Body'];h=hashlib.sha256();n=0
 try:
  while b:=body.read(BUFFER):
   need(len(b)<=BUFFER,'READ_BUFFER_BOUND');n+=len(b);need(n<=remote['bytes'],'REMOTE_TOO_LARGE');h.update(b)
 finally:body.close()
 need(n==remote['bytes']and h.hexdigest()==remote['sha256'],'REMOTE_BODY_MISMATCH')
 return {'remote':remote,'verified_bytes':n,'verified_sha256':h.hexdigest(),'request_id':response.get('ResponseMetadata',{}).get('RequestId'),'version_id':response.get('VersionId'),'etag_documentary':response.get('ETag'),'status':'FULL_GET_SHA256_VERIFIED'}
def transaction(root,rel):
 need(str(Path(rel).parent)==TX,'TRANSACTION_NAMESPACE');p=safe(root,rel);p.mkdir(parents=True,exist_ok=False);fsync(p.parent);return p

def preserve(root,document,tx_relative):
 root=rootpath(root)
 with native_lock(root):
  need(source_authority(root)==document['source_freeze_sha256'],'SOURCE_FREEZE_CHANGED');rows=validate_plan(root,document);quiet([safe(root,r['path'])for r in rows]);tx=transaction(root,tx_relative);create(tx/'INTENT.json',{'operation':'PRESERVE_ONLY_NO_RECLAIM','plan':document})
  try:
   s3,identity=clients();need(identity.get('account')==ACCOUNT,'WRONG_AWS_OWNER');create(tx/'AWS_IDENTITY.json',identity);proofs=[]
   for i,r in enumerate(rows):
    protected(root,document['protected_refs'],document['ack_relative']);p=safe(root,r['path']);quiet([p]);need(metadata(p)==r['stat']and digest(p)==r['sha256'],'SOURCE_CHANGED');create(tx/f'{i}.STARTED.json',r)
    encoded_checksum=base64.b64encode(bytes.fromhex(r['sha256'])).decode();put=None
    try:
     with p.open('rb')as body:
      put=s3.put_object(Bucket=BUCKET,Key=r['remote']['key'],Body=BoundedReader(body),ContentLength=r['bytes'],ChecksumSHA256=encoded_checksum,IfNoneMatch='*',ExpectedBucketOwner=ACCOUNT,Metadata={'sha256':r['sha256']})
     need(put.get('ResponseMetadata',{}).get('HTTPStatusCode')==200 and put.get('ResponseMetadata',{}).get('RetryAttempts',0)==0,'PUT_NOT_HTTP200_OR_RETRIED')
     need(put.get('ChecksumSHA256',encoded_checksum)==encoded_checksum,'PUT_CHECKSUM_RESPONSE_MISMATCH')
    except Exception as e:
     response=getattr(e,'response',{});need(response.get('ResponseMetadata',{}).get('HTTPStatusCode')==412,'PUT_FAILED_OR_AMBIGUOUS_NO_RETRY');put={'existing_object_412':True,'request_id':response.get('ResponseMetadata',{}).get('RequestId')}
    proof=readback(s3,r['remote']);need(metadata(p)==r['stat']and digest(p)==r['sha256'],'SOURCE_CHANGED_AFTER_PRESERVATION');proof.update(path=r['path'],put_result=put);create(tx/f'{i}.DONE.json',proof);proofs.append(proof)
   protected(root,document['protected_refs'],document['ack_relative']);need(source_authority(root)==document['source_freeze_sha256'],'SOURCE_FREEZE_CHANGED');terminal={'status':'ALL_SELECTED_ORIGINAL_BODIES_PUT_OR_EXISTING_AND_FULL_GET_VERIFIED_NO_RECLAIM','plan_sha256':sha(encode(document)),'proofs':proofs,'files':len(rows),'aws_identity':identity};create(tx/'TERMINAL.json',terminal);return terminal
  except BaseException as e:
   create(tx/'FAILED.json',{'status':'PRESERVATION_FAILED_NO_RECLAIM_NO_RETRY','error_type':type(e).__name__,'message':str(e)[:1024]});raise

def preservation_argv(root,plan_ref,tx_relative,python_executable):
 return [python_executable,str(Path(__file__).resolve()),'--root',str(root),'--plan-ref',encode(plan_ref).decode().strip(),'--execute-preserve','--transaction-relative',tx_relative]
def validate_preservation_action(root,document,preservation_ref,review):
 pref=review.get('plan_ref');need(isinstance(pref,dict),'EXACT_PLAN_REF_REQUIRED');need(json.loads(checked(root,pref))==document,'PRESERVATION_PLAN_BODY')
 action_ref=review.get('preservation_action_terminal_ref');need(isinstance(action_ref,dict),'PRESERVATION_ACTION_REQUIRED');action=json.loads(checked(root,action_ref));argv=action.get('argv',[])
 need(action.get('schema_version')==3 and action.get('status')=='SUCCEEDED'and action.get('exit_code')==0 and action.get('operation')=='engineering-command'and preservation_ref in action.get('outputs',[]),'PRESERVATION_NATIVE_OUTPUT_REQUIRED')
 aid=action.get('action_id','');need(re.fullmatch('[0-9a-f]{32}',aid)is not None and action_ref['path']=='evidence/actions/'+aid+'/terminal.json','NATIVE_ACTION_PATH')
 started=json.loads(safe(root,'evidence/actions/'+aid+'/started.json').read_bytes())
 need(started.get('status')=='STARTED'and all(started.get(k)==action.get(k)for k in ('schema_version','action_id','operation','argv','cwd','started_utc_ns','inputs'))and action.get('cwd')==str(root)and type(action.get('completed_utc_ns'))is int and action['completed_utc_ns']>=action['started_utc_ns'],'PRESERVATION_STARTED_TERMINAL_JOIN')
 tool=Path(__file__).resolve();expected=[{'path':str(tool),'sha256':digest(tool)},{'path':str(safe(root,pref['path'])),'sha256':pref['sha256']}]
 need(action.get('inputs')==expected,'PRESERVATION_TOOL_AND_EXACT_PLAN_INPUTS')
 tx_relative=str(Path(preservation_ref['path']).parent);need(str(Path(tx_relative).parent)==TX,'PRESERVATION_TX_SCOPE')
 need(isinstance(argv,list)and argv and argv==preservation_argv(root,pref,tx_relative,argv[0]),'PRESERVATION_EXACT_NATIVE_ARGV')
 # SDK callback executes in-process: native STARTED/terminal/inputs/outputs,
 # not fabricated child-process logs or a requirement for a surviving interpreter.
 return action

def reclaim(root,document,preservation_ref,review,tx_relative):
 root=rootpath(root)
 need(review.get('status')=='ROOT_APPROVED_EXACT_PRESERVED_COMPILER_CACHE_RECLAIM'and review.get('plan_sha256')==sha(encode(document))and review.get('preservation_terminal_ref')==preservation_ref and review.get('tool_sha256')==digest(Path(__file__)),'EXACT_ROOT_REVIEW_REQUIRED')
 validate_preservation_action(root,document,preservation_ref,review)
 proof=json.loads(checked(root,preservation_ref));need(proof.get('status')=='ALL_SELECTED_ORIGINAL_BODIES_PUT_OR_EXISTING_AND_FULL_GET_VERIFIED_NO_RECLAIM'and proof.get('plan_sha256')==sha(encode(document))and proof.get('files')==len(document['rows']),'ALL_REMOTE_PROOFS_REQUIRED')
 need(proof.get('aws_identity',{}).get('account')==ACCOUNT,'PRESERVATION_OWNER');need(len(proof.get('proofs',[]))==len(document['rows']),'PROOF_COUNT')
 for r,p in zip(document['rows'],proof['proofs']):need(p.get('status')=='FULL_GET_SHA256_VERIFIED'and p.get('path')==r['path']and p.get('remote')==r['remote']and p.get('verified_bytes')==r['bytes']and p.get('verified_sha256')==r['sha256'],'REMOTE_PROOF_MISMATCH')
 with native_lock(root):
  need(source_authority(root)==document['source_freeze_sha256'],'SOURCE_FREEZE_CHANGED');rows=validate_plan(root,document);quiet([safe(root,r['path'])for r in rows]);tx=transaction(root,tx_relative);create(tx/'INTENT.json',{'operation':'UNLINK_EXACT_S3_PRESERVED_COMPILER_CACHE','plan':document,'preservation_terminal_ref':preservation_ref,'review':review})
  try:
   for i,r in enumerate(rows):
    protected(root,document['protected_refs'],document['ack_relative']);p=safe(root,r['path']);quiet([p]);need(metadata(p)==r['stat']and digest(p)==r['sha256'],'SOURCE_CHANGED_BEFORE_UNLINK');create(tx/f'{i}.STARTED.json',r);p.unlink();fsync(p.parent);create(tx/f'{i}.DONE.json',{'path':r['path'],'remote':r['remote'],'status':'EXACT_COMPILER_CACHE_PATH_UNLINKED_ORIGINAL_FULL_BODY_RETAINED_S3'})
   protected(root,document['protected_refs'],document['ack_relative']);need(source_authority(root)==document['source_freeze_sha256'],'SOURCE_FREEZE_CHANGED');create(tx/'TERMINAL.json',{'status':'EXACT_RECLAIM_COMPLETE_S3_ORIGINALS_RETAINED','files':len(rows)})
  except BaseException as e:
   create(tx/'FAILED.json',{'status':'PARTIAL_RECLAIM_REQUIRES_EXACT_RECONCILIATION_NO_RESUME','error_type':type(e).__name__,'message':str(e)[:1024]});raise

if __name__=='__main__':
 import argparse,sys
 p=argparse.ArgumentParser(description='Inspect by default. Future explicit root preserve/reclaim only; no automatic resume.')
 p.add_argument('--root',type=Path,required=True);p.add_argument('--plan-ref',required=True,help='JSON object path/bytes/sha256, relative under root')
 group=p.add_mutually_exclusive_group();group.add_argument('--execute-preserve',action='store_true');group.add_argument('--execute-reclaim',action='store_true')
 p.add_argument('--transaction-relative');p.add_argument('--preservation-ref');p.add_argument('--review-ref');args=p.parse_args();root=rootpath(args.root)
 document=json.loads(checked(root,json.loads(args.plan_ref)))
 if not args.execute_preserve and not args.execute_reclaim:
  print(json.dumps({'status':'INSPECT_ONLY_NO_SDK_OR_RECLAIM','files':len(document.get('rows',[])),'plan_sha256':sha(encode(document))}));raise SystemExit(0)
 need(args.transaction_relative,'TRANSACTION_REQUIRED');sys.path.insert(0,str(root/'python'));from actions import run_action
 inputs=[Path(__file__).resolve(),safe(root,json.loads(args.plan_ref)['path'])]
 if args.execute_preserve:
  def callback(directory):
   result=preserve(root,document,args.transaction_relative);return {'status':result['status'],'files':result['files'],'artifact_paths':list(safe(root,args.transaction_relative).glob('*.json'))}
 else:
  need(args.preservation_ref and args.review_ref,'RECLAIM_PROVENANCE_ARGUMENTS');pref=json.loads(args.preservation_ref);rref=json.loads(args.review_ref);review=json.loads(checked(root,rref));inputs.extend([safe(root,pref['path']),safe(root,rref['path'])])
  def callback(directory):
   reclaim(root,document,pref,review,args.transaction_relative);return {'status':'EXACT_RECLAIM_COMPLETE_S3_ORIGINALS_RETAINED','artifact_paths':list(safe(root,args.transaction_relative).glob('*.json'))}
 recorded_argv=preservation_argv(root,json.loads(args.plan_ref),args.transaction_relative,sys.executable)if args.execute_preserve else [sys.executable,str(Path(__file__).resolve()),*sys.argv[1:]]
 result=run_action(root,'engineering-command',recorded_argv,callback,inputs=inputs,why='Exact compiler-cache S3 preservation or separately root-reviewed reclaim; no scientific query/raw/source changes.')
 print(json.dumps({'action_id':result['action_id'],'status':result['status']}))
