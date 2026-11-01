"""Finite lossless gzip1 S3 backup of the exact reviewed main compiler-cache plan."""
import argparse,base64,hashlib,importlib.util,json,os,re,subprocess,sys,time,zlib
from pathlib import Path
HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[2]
BASE='evidence/qualification/compiler-cache-s3-preservation-candidate-v3/cache_s3.py'
BASE_SHA='f208a9fad9c9410d207e1a649ad895d3cddf31cbffedd933c5d073c4d03fca01'
SOURCE_PLAN='evidence/qualification/compiler-cache-s3-actual-plan-v2/plan.json'
SOURCE_SHA='22d491b681e6db738b108faade57fb15ded3672de9378e246bbd3e27c834f281'
TX='evidence/qualification/compiler-cache-gzip-s3-transactions'
B=1024**2
FORMAT={'version':1,'codec':'gzip','level':1,'mtime':0,'members':1,'content_type':'application/gzip','content_encoding':None}
SUCCESS='ALL_1643_GZIP_OBJECTS_FULL_GET_ENCODED_AND_ORIGINAL_SHA_VERIFIED_NO_RECLAIM'
def need(v,c):
 if not v:raise ValueError(c)
def encode(v):return (json.dumps(v,sort_keys=True,separators=(',',':'),allow_nan=False)+'\n').encode()
def digest(p):
 h=hashlib.sha256()
 with p.open('rb')as f:
  while b:=f.read(B):h.update(b)
 return h.hexdigest()
def load_base(root):
 p=root/BASE
 for a in [p,*p.parents]:need(not a.is_symlink(),'BASE_PATH_SYMLINK')
 need(digest(p)==BASE_SHA,'BASE_SOURCE_PIN');s=importlib.util.spec_from_file_location('pinned_raw_cache_v3',p);m=importlib.util.module_from_spec(s);s.loader.exec_module(m);return m
def checked_json(root,m,ref):return json.loads(m.checked(root,ref))
def outer(root,m):
 p=m.safe(root,SOURCE_PLAN);need(digest(p)==SOURCE_SHA,'EXACT_SOURCE_PLAN_PIN');source=json.loads(p.read_bytes());need(len(source['rows'])==1643,'EXACT_MAIN_COUNT')
 return {'schema':'EXACT_MAIN_GZIP1_S3_OUTER_PLAN_V1','source_plan_ref':m.reference(root,p),'base_ref':m.reference(root,root/BASE),'tool_ref':m.reference(root,Path(__file__).resolve()),'gzip_format':FORMAT,'not_preservation_or_reclaim_authority':True}
def source_document(root,m,doc,full):
 need(doc==outer(root,m),'EXACT_OUTER_PLAN_BINDING');source=checked_json(root,m,doc['source_plan_ref']);need(source['tool_ref']==m.reference(root,root/BASE),'SOURCE_PLAN_TOOL_PIN')
 if full:validate_source_plan(root,m,source)
 return source


def identity_equal(actual,expected):
 # allocated_bytes is an observed filesystem gauge, never a byte/stat identity.
 return {k:v for k,v in actual.items()if k!='allocated_bytes'}=={k:v for k,v in expected.items()if k!='allocated_bytes'}
def allocation_observation(row,actual):return {'path':row['path'],'archived_plan_allocated_bytes':row['stat']['allocated_bytes'],'current_observed_allocated_bytes':actual['allocated_bytes'],'classification':'OBSERVED_ALLOCATION_GAUGE_NOT_FILE_IDENTITY'}
def validate_source_plan(root,m,plan):
 """Explicit base-equivalent row validation; ONLY allocation equality differs.
 Does not call/mock base.validate_plan or claim its stricter check passed.
 """
 need(plan.get('schema')=='FINITE_COMPILER_CACHE_S3_PLAN_V1'and plan.get('aws')=={'profile':m.PROFILE,'account':m.ACCOUNT,'region':m.REGION,'bucket':m.BUCKET,'prefix':m.PREFIX},'PLAN_IDENTITY')
 rows=plan.get('rows');need(isinstance(rows,list)and 0<len(rows)<=m.MAX_FILES and sum(r['bytes']for r in rows)<=m.MAX_TOTAL,'PLAN_BOUND');need(len({r['path']for r in rows})==len(rows),'DUPLICATE_PATH');original=m.origin(root,plan['provenance']);expaths,exinodes=m.excluded_metadata(root,plan['protected_refs']);bypath={r['path']:r for r in original['rows']if isinstance(r['path'],str)};observations=[]
 for r in rows:
  need(r.get('remote')=={'bucket':m.BUCKET,'key':m.PREFIX+r['sha256'],'bytes':r['bytes'],'sha256':r['sha256']},'EXACT_REMOTE_REFERENCE');need(m.scope(r['path'])and re.fullmatch('[0-9a-f]{64}',r['sha256'])is not None,'CACHE_SCOPE');need(r['path']in bypath and r['sha256']==bypath[r['path']]['sha256'],'ORIGINAL_ROW_JOIN');done=checked_json(root,m,r['done_ref']);need(done['before']==bypath[r['path']]and done['sha256']==r['sha256']and (r['stat']['inode'],r['stat']['ctime_ns'],r['stat']['flags'])==(done['after']['inode'],done['after']['ctime_ns'],32),'DONE_ROW_JOIN');p=m.safe(root,r['path']);need(p not in expaths and (r['stat']['dev'],r['stat']['inode'])not in exinodes,'PROTECTED_CACHE_SELECTION');actual=m.metadata(p);need(identity_equal(actual,r['stat']),'SOURCE_STAT_CHANGED');need(digest(p)==r['sha256']and identity_equal(m.metadata(p),r['stat']),'SOURCE_HASH_OR_IDENTITY_CHANGED');observations.append(allocation_observation(r,m.metadata(p)))
 return observations

def compress_one(root,m,row,spool):
 p=m.safe(root,row['path']);before=m.metadata(p);need(identity_equal(before,row['stat']),'SOURCE_STAT_BEFORE_ENCODE');h=hashlib.sha256();ch=hashlib.sha256();n=cn=0;c=zlib.compressobj(1,zlib.DEFLATED,31);start=time.monotonic_ns()
 space=os.statvfs(spool.parent);need(space.f_bavail*space.f_frsize>=m.MAX_OBJECT+B+160*B,'ENCODE_SPOOL_FREE_RESERVE')
 with p.open('rb')as f,spool.open('xb')as out:
  def write(b):
   nonlocal cn
   cn+=len(b);need(cn<=m.MAX_OBJECT+B,'ENCODED_SPOOL_BOUND');space=os.statvfs(spool.parent);need(space.f_bavail*space.f_frsize>=160*B+len(b),'ENCODE_WRITE_FREE_RESERVE');out.write(b);ch.update(b)
  while b:=f.read(B):
   n+=len(b);need(n<=row['bytes'],'SOURCE_OVERRUN');h.update(b);write(c.compress(b))
  write(c.flush());out.flush();os.fsync(out.fileno())
 m.fsync(spool.parent);need(n==row['bytes']and h.hexdigest()==row['sha256']and identity_equal(m.metadata(p),row['stat']),'SOURCE_ENCODE_IDENTITY')
 return {'bytes':cn,'sha256':ch.hexdigest(),'original_bytes':n,'original_sha256':h.hexdigest(),'encode_elapsed_ns':time.monotonic_ns()-start,'allocation_before_encode':allocation_observation(row,before),'allocation_after_encode':allocation_observation(row,m.metadata(p))}

def decoded_get(s3,m,remote,row):
 """Single fresh GET; verify both compressed bytes and a single complete gzip member."""
 start=time.monotonic_ns();response=s3.get_object(Bucket=m.BUCKET,Key=remote['key'],ExpectedBucketOwner=m.ACCOUNT)
 body=response.get('Body');n=dn=0;h=hashlib.sha256();dh=hashlib.sha256();d=zlib.decompressobj(31)
 try:
  meta=response.get('ResponseMetadata',{});need(meta.get('HTTPStatusCode')==200 and meta.get('RetryAttempts',0)==0 and meta.get('RequestId')and response.get('ContentLength')==remote['bytes'],'GET_HEADERS_OR_RETRY')
  while b:=body.read(B):
   need(len(b)<=B,'SDK_READ_BUFFER');n+=len(b);need(n<=remote['bytes'],'ENCODED_OVERRUN');h.update(b)
   while b:
    out=d.decompress(b,B);dn+=len(out);need(dn<=row['bytes'],'DECODED_OVERRUN');dh.update(out);need(not d.unused_data,'TRAILING_OR_CONCATENATED_GZIP');b=d.unconsumed_tail
  need(n==remote['bytes']and h.hexdigest()==remote['sha256'],'ENCODED_GET_SHA_OR_LENGTH');need(d.eof and not d.unused_data and not d.unconsumed_tail and dn==row['bytes']and dh.hexdigest()==row['sha256'],'DECODED_SHA_LENGTH_OR_EOF')
 finally:
  if body is not None:body.close()
 return {'status':'FULL_GET_GZIP_AND_ORIGINAL_SHA256_VERIFIED','remote':remote,'verified_encoded_bytes':n,'verified_encoded_sha256':h.hexdigest(),'verified_original_bytes':dn,'verified_original_sha256':dh.hexdigest(),'single_member_eof_crc_valid':True,'request_id':meta['RequestId'],'version_id':response.get('VersionId'),'etag_documentary':response.get('ETag'),'get_decode_elapsed_ns':time.monotonic_ns()-start}


def quiet_batched(paths):
 """Same compiler/lsof refusal semantics, all paths in batches of at most32."""
 ps=subprocess.run(['ps','-axo','pid=,comm='],capture_output=True,text=True);need(ps.returncode==0 and not ps.stderr,'PS_FAILURE');need(not any(Path(line.split()[-1]).name in {'cargo','rustc','rust-lld','ld','clang','clang++','cc','gcc'}for line in ps.stdout.splitlines()if line.split()),'ACTIVE_COMPILER')
 for start in range(0,len(paths),32):
  result=subprocess.run(['/usr/sbin/lsof','-nP',*[str(p)for p in paths[start:start+32]]],capture_output=True,text=True);need(result.returncode==1 and not result.stdout and not result.stderr,'ACTIVE_FILE_OR_LSOF_FAILURE')

def new_tx(root,m,name):
 need(str(Path(name).parent)==TX,'EXACT_TRANSACTION_NAMESPACE');p=m.safe(root,name);p.mkdir(parents=True,exist_ok=False);m.fsync(p.parent);return p

def preserve(root,doc,txname):
 m=load_base(root)
 with m.native_lock(root):
  source=source_document(root,m,doc,False);observations=validate_source_plan(root,m,source);need(m.source_authority(root)==source['source_freeze_sha256'],'SOURCE_CHANGED');rows=source['rows'];m.protected(root,source['protected_refs'],source['ack_relative']);quiet_batched([m.safe(root,r['path'])for r in rows]);tx=new_tx(root,m,txname);m.create(tx/'INTENT.json',{'operation':'EXACT_MAIN_GZIP_PRESERVE_ONLY_NEVER_UNLINK_ORIGINAL','outer_plan':doc});m.create(tx/'INITIAL_ALLOCATION_OBSERVATIONS.json',observations);proofs=[]
  try:
   s3,identity=m.clients();need(identity.get('account')==m.ACCOUNT,'WRONG_ACCOUNT');m.create(tx/'AWS_IDENTITY.json',identity)
   for i,row in enumerate(rows):
    p=m.safe(root,row['path']);m.protected(root,source['protected_refs'],source['ack_relative']);m.quiet([p]);need(identity_equal(m.metadata(p),row['stat']),'SOURCE_STAT_DRIFT');m.create(tx/f'{i}.STARTED.json',row);spool=m.safe(root,str(Path(txname)/f'{i}.gz'));encoded=compress_one(root,m,row,spool);remote={'bucket':m.BUCKET,'key':m.PREFIX+'gzip-v1/'+row['sha256']+'/'+encoded['sha256']+'.gz','bytes':encoded['bytes'],'sha256':encoded['sha256']};start=time.monotonic_ns()
    try:
     with spool.open('rb')as body:put=s3.put_object(Bucket=m.BUCKET,Key=remote['key'],Body=m.BoundedReader(body),ContentLength=remote['bytes'],ChecksumSHA256=base64.b64encode(bytes.fromhex(remote['sha256'])).decode(),IfNoneMatch='*',ExpectedBucketOwner=m.ACCOUNT,ContentType='application/gzip',Metadata={'sha256':remote['sha256'],'original-sha256':row['sha256'],'gzip-format':'v1-level1-mtime0'})
     md=put.get('ResponseMetadata',{});need(md.get('HTTPStatusCode')==200 and md.get('RetryAttempts',0)==0 and md.get('RequestId'),'PUT_HEADERS_OR_RETRY');need(put.get('ChecksumSHA256',base64.b64encode(bytes.fromhex(remote['sha256'])).decode())==base64.b64encode(bytes.fromhex(remote['sha256'])).decode(),'PUT_CHECKSUM');putproof={'status':'CONDITIONAL_PUT_HTTP200','request_id':md['RequestId'],'version_id':put.get('VersionId')}
    except Exception as e:
     response=getattr(e,'response',{});md=response.get('ResponseMetadata',{});need(md.get('HTTPStatusCode')==412 and md.get('RequestId')and md.get('RetryAttempts',0)==0,'PUT_FAILURE_OR_AMBIGUITY_NO_RETRY');putproof={'status':'EXISTING_OBJECT_412_REQUIRES_FRESH_FULL_GET','request_id':md['RequestId']}
    put_ns=time.monotonic_ns()-start;proof=decoded_get(s3,m,remote,row);need(identity_equal(m.metadata(p),row['stat'])and digest(p)==row['sha256']and identity_equal(m.metadata(p),row['stat']),'ORIGINAL_CHANGED_AFTER_GET');need(spool.stat().st_size==encoded['bytes']and digest(spool)==encoded['sha256'],'ENCODED_SPOOL_CHANGED');proof.update(path=row['path'],encoding=encoded,put=putproof,put_elapsed_ns=put_ns,metric_scope='HOST_BACKUP_MAINTENANCE_NOT_QUERY_TIMING',allocation_after_get=allocation_observation(row,m.metadata(p)));m.create(tx/f'{i}.DONE.json',proof);proofs.append(proof)
    # Only our encoded spool is removed, after durable full remote restore proof.
    spool.unlink();m.fsync(tx);m.create(tx/f'{i}.SPOOL_REMOVED.json',{'status':'OWN_ENCODED_SPOOL_REMOVED_AFTER_FULL_GET_PROOF','encoded_sha256':encoded['sha256']})
   m.protected(root,source['protected_refs'],source['ack_relative']);need(m.source_authority(root)==source['source_freeze_sha256'],'SOURCE_CHANGED');m.create(tx/'TERMINAL.json',{'status':SUCCESS,'files':len(rows),'outer_plan_sha256':m.sha(encode(doc)),'proofs':proofs,'aws_identity':identity});return SUCCESS
  except BaseException as e:m.create(tx/'FAILED.json',{'status':'PRESERVE_FAILED_KEEP_CURRENT_SPOOL_AND_ALL_ORIGINALS_NO_RETRY','error_type':type(e).__name__});raise

def argv(root,planref,txname,python):return[python,str(Path(__file__).resolve()),'--root',str(root),'--plan-ref',encode(planref).decode().strip(),'--execute-preserve','--transaction-relative',txname]
def validate_proof(root,m,doc,pref,review):
 need(review.get('status')=='ROOT_APPROVED_EXACT_MAIN_GZIP_PRESERVED_CACHE_RECLAIM'and review.get('outer_plan_sha256')==m.sha(encode(doc))and review.get('tool_ref')==m.reference(root,Path(__file__).resolve())and review.get('preservation_terminal_ref')==pref,'DISTINCT_ROOT_RECLAIM_REVIEW_REQUIRED');pr=review['plan_ref'];need(checked_json(root,m,pr)==doc,'ROOT_PLAN_REF');source=source_document(root,m,doc,False);ar=review['preservation_action_terminal_ref'];action=checked_json(root,m,ar);aid=action.get('action_id','');need(re.fullmatch('[0-9a-f]{32}',aid)and ar['path']==f'evidence/actions/{aid}/terminal.json','NATIVE_ACTION_PATH');started=checked_json(root,m,m.reference(root,m.safe(root,f'evidence/actions/{aid}/started.json')))
 need(action.get('schema_version')==3 and action.get('operation')=='engineering-command'and action.get('cwd')==str(root)and action.get('status')=='SUCCEEDED'and action.get('exit_code')==0 and started.get('status')=='STARTED'and all(action.get(k)==started.get(k)for k in ('schema_version','action_id','operation','argv','cwd','started_utc_ns','inputs'))and type(action.get('completed_utc_ns'))is int and action['completed_utc_ns']>=action['started_utc_ns'],'GENUINE_SUCCESSFUL_ACTION_JOIN');need(action['inputs']==[{'path':str(Path(__file__).resolve()),'sha256':digest(Path(__file__))},{'path':str(root/pr['path']),'sha256':pr['sha256']}],'NATIVE_TOOL_PLAN_INPUTS');txname=str(Path(pref['path']).parent);need(str(Path(txname).parent)==TX and action['argv']==argv(root,pr,txname,action['argv'][0]),'EXACT_NATIVE_ARGV');need(pref in action.get('outputs',[]),'PROOF_NOT_GENUINE_ACTION_OUTPUT');proof=checked_json(root,m,pref);need(proof.get('status')==SUCCESS and proof.get('files')==1643 and proof.get('outer_plan_sha256')==m.sha(encode(doc))and proof.get('aws_identity',{}).get('account')==m.ACCOUNT and len(proof.get('proofs',[]))==1643,'ALL_1643_PROOFS_REQUIRED');intent=checked_json(root,m,m.reference(root,m.safe(root,txname+'/INTENT.json')));need(intent=={'operation':'EXACT_MAIN_GZIP_PRESERVE_ONLY_NEVER_UNLINK_ORIGINAL','outer_plan':doc},'INTENT_JOIN')
 for i,(row,p)in enumerate(zip(source['rows'],proof['proofs'])):
  need(p.get('status')=='FULL_GET_GZIP_AND_ORIGINAL_SHA256_VERIFIED'and p.get('path')==row['path']and p.get('verified_original_bytes')==row['bytes']and p.get('verified_original_sha256')==row['sha256']and p.get('single_member_eof_crc_valid')is True and p.get('request_id'),'RESTORATION_PROOF_JOIN');remote=p['remote'];need(remote=={'bucket':m.BUCKET,'key':m.PREFIX+'gzip-v1/'+row['sha256']+'/'+p['verified_encoded_sha256']+'.gz','bytes':p['verified_encoded_bytes'],'sha256':p['verified_encoded_sha256']}and 0<remote['bytes']<=m.MAX_OBJECT+B,'COMPRESSED_REMOTE_JOIN')
  for name,value in [(f'{i}.STARTED.json',row),(f'{i}.DONE.json',p)]:
   ref=m.reference(root,m.safe(root,str(Path(txname)/name)));need(ref in action['outputs']and checked_json(root,m,ref)==value,'PER_FILE_GENUINE_OUTPUT_JOIN')
 return source

def reclaim(root,doc,pref,review,txname):
 m=load_base(root);validate_proof(root,m,doc,pref,review)
 with m.native_lock(root):
  source=source_document(root,m,doc,False);observations=validate_source_plan(root,m,source);need(m.source_authority(root)==source['source_freeze_sha256'],'SOURCE_CHANGED');rows=source['rows'];m.protected(root,source['protected_refs'],source['ack_relative']);quiet_batched([m.safe(root,r['path'])for r in rows]);tx=new_tx(root,m,txname);m.create(tx/'INTENT.json',{'operation':'ROOT_REVIEWED_GZIP_CACHE_RECLAIM','outer_plan':doc,'review':review,'preservation_terminal_ref':pref});m.create(tx/'INITIAL_ALLOCATION_OBSERVATIONS.json',observations)
  try:
   for i,row in enumerate(rows):
    m.protected(root,source['protected_refs'],source['ack_relative']);p=m.safe(root,row['path']);m.quiet([p]);need(identity_equal(m.metadata(p),row['stat'])and digest(p)==row['sha256']and identity_equal(m.metadata(p),row['stat']),'FRESH_BODY_BEFORE_UNLINK');m.create(tx/f'{i}.STARTED.json',row);m.create(tx/f'{i}.ALLOCATION_BEFORE_UNLINK.json',allocation_observation(row,m.metadata(p)));m.quiet([p]);need(identity_equal(m.metadata(p),row['stat']),'IMMEDIATE_IDENTITY_BEFORE_UNLINK');p.unlink();m.fsync(p.parent);m.create(tx/f'{i}.DONE.json',{'status':'EXACT_REMOTE_RESTORABLE_CACHE_BODY_UNLINKED','path':row['path']})
   m.protected(root,source['protected_refs'],source['ack_relative']);need(m.source_authority(root)==source['source_freeze_sha256'],'SOURCE_CHANGED');m.create(tx/'TERMINAL.json',{'status':'ALL_1643_CACHE_ORIGINALS_RECLAIMED_REMOTE_GZIP_PROOFS_RETAINED','files':len(rows)})
  except BaseException as e:m.create(tx/'FAILED.json',{'status':'PARTIAL_RECLAIM_MANUAL_RECONCILIATION_NO_RESUME','error_type':type(e).__name__});raise

def main():
 p=argparse.ArgumentParser(description=__doc__);p.add_argument('--root',type=Path,default=ROOT);p.add_argument('--prepare-plan');p.add_argument('--plan-ref');p.add_argument('--transaction-relative');p.add_argument('--preservation-ref');p.add_argument('--review-ref');g=p.add_mutually_exclusive_group();g.add_argument('--execute-preserve',action='store_true');g.add_argument('--execute-reclaim',action='store_true');a=p.parse_args();m=load_base(a.root);root=m.rootpath(a.root)
 if a.prepare_plan:
  need(not a.plan_ref and not a.execute_preserve and not a.execute_reclaim,'PREPARE_ONLY');out=m.safe(root,a.prepare_plan);need(out.parent==HERE and not out.exists(),'NEW_OUTER_PLAN_ONLY');m.create(out,outer(root,m));print(json.dumps(m.reference(root,out)));return
 need(a.plan_ref,'EXACT_PLAN_REQUIRED');pr=json.loads(a.plan_ref);doc=checked_json(root,m,pr)
 if not a.execute_preserve and not a.execute_reclaim:source_document(root,m,doc,False);print('INSPECT_ONLY_NO_SDK');return
 need(a.transaction_relative,'NEW_TRANSACTION_REQUIRED');sys.path.insert(0,str(root/'python'));from actions import run_action
 inputs=[Path(__file__).resolve(),root/pr['path']]
 if a.execute_preserve:
  command=argv(root,pr,a.transaction_relative,sys.executable)
  def callback(directory):return {'status':preserve(root,doc,a.transaction_relative),'artifact_paths':list((root/a.transaction_relative).glob('*.json'))}
 else:
  need(a.preservation_ref and a.review_ref,'DISTINCT_ROOT_REVIEW_AND_PROOF_REQUIRED');pref=json.loads(a.preservation_ref);rr=json.loads(a.review_ref);review=checked_json(root,m,rr);inputs += [root/pref['path'],root/rr['path']];command=[sys.executable,str(Path(__file__).resolve()),*sys.argv[1:]]
  def callback(directory):
   reclaim(root,doc,pref,review,a.transaction_relative);return {'status':'RECLAIM_COMPLETE','artifact_paths':list((root/a.transaction_relative).glob('*.json'))}
 result=run_action(root,'engineering-command',command,callback,inputs=inputs,why='Finite lossless gzip compiler-cache backup or separately root-reviewed reclaim; host maintenance only.');print(json.dumps({'action_id':result['action_id'],'status':result['status']}))
if __name__=='__main__':main()
