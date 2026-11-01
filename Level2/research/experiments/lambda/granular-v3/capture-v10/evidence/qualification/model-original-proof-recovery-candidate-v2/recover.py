"""Finite inventory-driven original model-proof recovery; never reconstructs JSON."""
import argparse,hashlib,json,os,re,stat,sys,uuid
from pathlib import Path
CHUNK=1024**2;MAX_OBJECT=64*CHUNK;MAX_TOTAL=256*CHUNK;RESERVE=160*CHUNK
ROLES={'job','result','terminal'}
def need(v,c):
 if not v:raise ValueError(c)
def encoded(v):return(json.dumps(v,sort_keys=True,separators=(',',':'),allow_nan=False)+'\n').encode()
def sha(b):return hashlib.sha256(b).hexdigest()
def safe(root,relative):
 p=Path(relative);need(not p.is_absolute()and p.parts and '..'not in p.parts,'RELATIVE_PATH');parts=tuple(x.casefold()for x in p.parts);need(not any(any(w in x for w in ('reserve','sealed','credential','secret'))for x in parts),'PROTECTED_PATH');q=root/p;need(not any(x.is_symlink()for x in(q,*q.parents)),'SYMLINK');return q
def read(root,ref):
 need(set(ref)=={'path','bytes','sha256'}and type(ref['bytes'])is int and 0<=ref['bytes']<=MAX_OBJECT,'REF_BOUND');p=safe(root,ref['path']);before=p.stat();need(stat.S_ISREG(before.st_mode),'REGULAR_INPUT')
 with p.open('rb')as f:raw=f.read(ref['bytes']+1)
 end=p.stat();ident=lambda x:(x.st_dev,x.st_ino,x.st_size,x.st_mtime_ns,x.st_ctime_ns);need(ident(before)==ident(end)and len(raw)==ref['bytes']and sha(raw)==ref['sha256'],'REF_CHANGED');return raw
def ref(root,p):
 relative=str(p.relative_to(root));p=safe(root,relative);need(p.stat().st_size<=MAX_OBJECT,'REF_BOUND')
 with p.open('rb')as f:raw=f.read(MAX_OBJECT+1)
 need(len(raw)<=MAX_OBJECT,'REF_BOUND');r={'path':relative,'bytes':len(raw),'sha256':sha(raw)};read(root,r);return r
def fsync(path):
 fd=os.open(path,os.O_RDONLY)
 try:os.fsync(fd)
 finally:os.close(fd)
def create(path,value):
 with path.open('xb')as f:f.write(encoded(value));f.flush();os.fsync(f.fileno())
 fsync(path.parent)
def free(path):
 s=os.statvfs(path);return s.f_bavail*s.f_frsize

def resolve(root,plan):
 need(set(plan)=={'schema','campaign_id','config_ref','inventory_ref','recovery_ref','source_refs','output','max_total_bytes','minimum_free_bytes'},'PLAN_FIELDS');need(plan['schema']=='ORIGINAL_MODEL_PROOF_RECOVERY_PLAN_V1','PLAN_SCHEMA');config=json.loads(read(root,plan['config_ref']));need(plan['config_ref']['path']=='config/campaign.json'and config['campaign_id']==plan['campaign_id'],'CAMPAIGN_CONFIG');aws=config['aws'];need(aws['account']=='356764711652'and aws['region']=='us-west-1'and aws['profile']=='edinburgh-shyam','FIXED_AWS_CONTEXT')
 need(type(plan['max_total_bytes'])is int and 0<plan['max_total_bytes']<=MAX_TOTAL and type(plan['minimum_free_bytes'])is int and plan['minimum_free_bytes']>=RESERVE,'CAPACITY_POLICY');sources=plan['source_refs'];need(isinstance(sources,list)and len(sources)==3 and {r['path']for r in sources}=={'config/campaign.json','evidence/source/freeze.json','evidence/build/manifest.json'},'EXACT_SOURCE_CONTEXT')
 for r in sources:read(root,r)
 need(next(r for r in sources if r['path']=='config/campaign.json')==plan['config_ref'],'SAME_CONFIG_CONTEXT')
 inv=json.loads(read(root,plan['inventory_ref']));recovery=json.loads(read(root,plan['recovery_ref']));need(set(inv)=={'objects'},'INVENTORY_SCHEMA');need(set(recovery)=={'recovery_objects'}or(recovery.get('status')=='MISSING_ORIGINAL_PROOF'and recovery.get('closure_spec')is None and recovery.get('binding_spec')is None and set(recovery)<={'status','closure_spec','binding_spec','recovery_objects','attempt_count','checked_refs','worker_invocations','auditor_invocations'}),'TYPED_RECOVERY_SOURCE_SCHEMA');bykey={}
 for row in inv['objects']:
  need(set(row)=={'bucket','key','version_id','sha256','bytes','local_ref'},'INVENTORY_ROW');k=(row['bucket'],row['key'],row['version_id']);need(bykey.setdefault(k,row)==row,'AMBIGUOUS_INVENTORY')
 rows=[];seen=set()
 for item in recovery['recovery_objects']:
  need(set(item)=={'bucket','key','version_id','sha256','bytes','role','attempt_id','reason'},'TYPED_RECOVERY_FIELDS');need(item['role']in ROLES and item['reason']in ('ORIGINAL_OBJECT_NOT_IN_DECLARED_INVENTORY','ORIGINAL_LOCAL_BODY_MISSING'),'RECOVERY_ROLE_REASON');need(isinstance(item['attempt_id'],str)and re.fullmatch('[A-Za-z0-9-]{1,64}',item['attempt_id']),'ATTEMPT_ID');need(item['bucket']==aws['bucket']and item['key'].startswith(aws['artifact_prefix'].rstrip('/')+'/')and not any(w in item['key'].lower()for w in ('reserve','sealed')),'REMOTE_SCOPE');need(item['version_id']is None or isinstance(item['version_id'],str)and item['version_id']not in ('','null'),'VERSION_IDENTITY');need(type(item['bytes'])is int and 0<item['bytes']<=MAX_OBJECT and re.fullmatch('[0-9a-f]{64}',item['sha256']),'OBJECT_BOUND_SHA');k=(item['bucket'],item['key'],item['version_id']);need(k not in seen,'DUPLICATE_RECOVERY');seen.add(k);need(k in bykey,'DECLARED_ORIGINAL_INVENTORY_REQUIRED');row=bykey[k];need(all(row[x]==item[x]for x in ('bucket','key','version_id','sha256','bytes')),'ORIGINAL_INVENTORY_CONFLICT');safe(root,row['local_ref']['path']);need(row['local_ref']['sha256']==item['sha256']and row['local_ref']['bytes']==item['bytes'],'ORIGINAL_LOCAL_IDENTITY');rows.append(item)
 need(rows and len(rows)<=4096 and sum(x['bytes']for x in rows)<=plan['max_total_bytes'],'TOTAL_SELECTED_BOUND');out=safe(root,plan['output']);need(Path(plan['output']).is_relative_to('evidence/qualification/model-original-proof-recovery')and not out.exists(),'NEW_OUTPUT_NAMESPACE');return config,rows,out

def transfer(s3,row,path,minimum_free):
 """One fresh full GET, no retries. Failure retains partial staging bytes."""
 request={'Bucket':row['bucket'],'Key':row['key'],'ExpectedBucketOwner':'356764711652'}
 if row['version_id']is not None:request['VersionId']=row['version_id']
 response=s3.get_object(**request);body=response.get('Body');n=0;h=hashlib.sha256()
 try:
  md=response.get('ResponseMetadata',{});need(md.get('HTTPStatusCode')==200 and md.get('RetryAttempts',0)==0 and md.get('RequestId')and response.get('ContentLength')==row['bytes'],'FULL_GET_HEADERS');need(response.get('VersionId')==row['version_id'],'VERSION_MISMATCH')
  with path.open('xb')as f:
   while True:
    b=body.read(min(CHUNK,row['bytes']-n+1))
    if not b:break
    n+=len(b);need(n<=row['bytes'],'BODY_OVERRUN');need(free(path.parent)>=minimum_free+len(b),'STREAM_HEADROOM');f.write(b);h.update(b)
   f.flush();os.fsync(f.fileno())
  fsync(path.parent);need(n==row['bytes']and h.hexdigest()==row['sha256'],'FULL_GET_BODY_IDENTITY');return {'status':'ORIGINAL_FULL_GET_SHA_LENGTH_VERIFIED','bucket':row['bucket'],'key':row['key'],'version_id':response.get('VersionId'),'bytes':n,'sha256':h.hexdigest(),'request_id':md['RequestId'],'automatic_retries':0}
 finally:
  if body is not None:body.close()

def revised_inventory(root,plan,proofs):
 """Derive resolver metadata; remote original bodies are never reconstructed."""
 original=json.loads(read(root,plan['inventory_ref']));wanted_rows=json.loads(read(root,plan['recovery_ref']))['recovery_objects'];wanted={tuple(x[k]for k in ('bucket','key','version_id')):x for x in wanted_rows};need(len(wanted)==len(wanted_rows),'DUPLICATE_RECOVERY');pending={}
 for proof in proofs:
  key=tuple(proof[k]for k in ('bucket','key','version_id'))
  need(key not in pending and proof.get('status')=='ORIGINAL_FULL_GET_SHA_LENGTH_VERIFIED','RECOVERED_PROOF_IDENTITY')
  need(key in wanted and all(proof[k]==wanted[key][k]for k in ('bytes','sha256','role','attempt_id')),'RECOVERED_REQUEST_IDENTITY')
  local=proof['local_ref'];need(local['bytes']==proof['bytes']and local['sha256']==proof['sha256'],'RECOVERED_LOCAL_IDENTITY');read(root,local);pending[key]=proof
 replacements=set();rows=[]
 for row in original['objects']:
  key=tuple(row[k]for k in ('bucket','key','version_id'));updated=dict(row)
  if key in pending:
   proof=pending[key];need(all(row[k]==proof[k]for k in ('bucket','key','version_id','sha256','bytes')),'RECOVERED_INVENTORY_IDENTITY');updated['local_ref']=dict(proof['local_ref']);replacements.add(key)
  rows.append(updated)
 need(replacements==set(pending)==set(wanted),'COMPLETE_RECOVERY_INVENTORY_REQUIRED')
 return {'objects':rows}

def recover_locked(root,plan,s3,identity):
 config,rows,out=resolve(root,plan);need(identity['Account']==config['aws']['account'],'ACCOUNT_MISMATCH');need(free(root)>=plan['minimum_free_bytes']+sum(x['bytes']for x in rows),'INITIAL_HEADROOM');out.mkdir(parents=True,exist_ok=False);fsync(out.parent);create(out/'INTENT.json',{'plan_sha256':sha(encoded(plan)),'selected_objects':len(rows),'selected_bytes':sum(x['bytes']for x in rows),'operation':'GET_ORIGINALS_ONLY_NO_JSON_RECONSTRUCTION'});proofs=[]
 try:
  for number,row in enumerate(rows):
   # Revalidate all authority refs before each GET; output directory is now expected.
   for r in [plan['config_ref'],plan['inventory_ref'],plan['recovery_ref'],*plan['source_refs']]:read(root,r)
   create(out/f'{number}.STARTED.json',row);stage=out/f'{number}.partial';proof=transfer(s3,row,stage,plan['minimum_free_bytes']);target=out/(str(number)+'-'+row['sha256']+'.original');need(not target.exists()and not target.is_symlink(),'EXCLUSIVE_ORIGINAL_DESTINATION');stage_ref=ref(root,stage);need(stage_ref['sha256']==row['sha256']and stage_ref['bytes']==row['bytes'],'STAGE_CHANGED');os.link(stage,target,follow_symlinks=False);local=ref(root,target);need(local['sha256']==row['sha256']and local['bytes']==row['bytes'],'PROMOTED_BODY_CHANGED');stage.unlink();fsync(out);proof['local_ref']=local;proof.update(role=row['role'],attempt_id=row['attempt_id']);create(out/f'{number}.DONE.json',proof);proofs.append(proof)
  for r in [plan['config_ref'],plan['inventory_ref'],plan['recovery_ref'],*plan['source_refs']]:read(root,r)
  inventory=revised_inventory(root,plan,proofs);inventory_path=out/'UPDATED_ORIGINAL_INVENTORY.json';create(inventory_path,inventory);inventory_ref=ref(root,inventory_path)
  create(out/'INVENTORY_UPDATE_PROVENANCE.json',{'source_inventory_ref':plan['inventory_ref'],'recovery_request_ref':plan['recovery_ref'],'updated_inventory_ref':inventory_ref,'updated_objects':len(proofs),'semantics':'Only local_ref changes for fully verified exact remote identities; all unselected rows remain unchanged.'})
  create(out/'TERMINAL.json',{'status':'ALL_SELECTED_ORIGINAL_PROOFS_RECOVERED_NOT_NATIVE_QUALIFICATION','proofs':proofs,'updated_inventory_ref':inventory_ref,'source_inventory_ref':plan['inventory_ref'],'remote_deletion':False,'worker_invocations':0});return proofs
 except BaseException as error:create(out/'FAILED.json',{'status':'FAILED_KEEP_ALL_STAGING_AND_ORIGINALS_NO_RETRY','error_type':type(error).__name__});raise

def main():
 p=argparse.ArgumentParser(description=__doc__);p.add_argument('--root',type=Path,required=True);p.add_argument('--plan-ref',required=True);p.add_argument('--review-ref');p.add_argument('--execute',action='store_true');args=p.parse_args();root=args.root.absolute();need(not any(x.is_symlink()for x in(root,*root.parents)),'ROOT_SYMLINK');pr=json.loads(args.plan_ref);plan=json.loads(read(root,pr));config,rows,out=resolve(root,plan)
 if not args.execute:print(json.dumps({'status':'READ_ONLY_PLAN_BOUND_NOT_RECOVERED','objects':len(rows),'bytes':sum(x['bytes']for x in rows)}));return
 need(args.review_ref,'DISTINCT_ROOT_REVIEW_REQUIRED');rr=json.loads(args.review_ref);review=json.loads(read(root,rr));tool=ref(root,Path(__file__).resolve());need(review=={'status':'ROOT_APPROVED_EXACT_ORIGINAL_MODEL_PROOF_RECOVERY','plan_ref':pr,'tool_ref':tool},'EXACT_ROOT_REVIEW');sys.dont_write_bytecode=True;sys.path.insert(0,str(root/'python'));from actions import campaign_lock,run_action
 # SDK is imported/constructed ONLY in this explicitly reviewed execute branch.
 import boto3
 from botocore.config import Config
 inputs=[Path(__file__).resolve(),safe(root,pr['path']),safe(root,rr['path'])]+[safe(root,r['path'])for r in [plan['config_ref'],plan['inventory_ref'],plan['recovery_ref'],*plan['source_refs']]]
 with campaign_lock(root):
  def callback(directory):
   need(json.loads(read(root,pr))==plan,'PLAN_CHANGED');need(json.loads(read(root,rr))==review and ref(root,Path(__file__).resolve())==tool,'REVIEW_OR_TOOL_CHANGED');resolve(root,plan);aws=config['aws'];session=boto3.Session(profile_name=aws['profile'],region_name=aws['region']);settings=Config(connect_timeout=10,read_timeout=60,retries={'total_max_attempts':1});identity=session.client('sts',config=settings).get_caller_identity();need(identity['Account']==aws['account'],'ACCOUNT_MISMATCH');proofs=recover_locked(root,plan,session.client('s3',config=settings),identity);need(json.loads(read(root,pr))==plan and json.loads(read(root,rr))==review,'AUTHORITY_CHANGED');return {'status':'ORIGINAL_PROOFS_RECOVERED_NOT_QUALIFICATION','objects':len(proofs),'artifact_paths':[x for x in out.iterdir()if x.is_file()],'worker_invocations':0,'auditor_invocations':0}
  receipt=run_action(root,'recover-original-model-proof',[sys.executable,str(Path(__file__).resolve()),*sys.argv[1:]],callback,inputs=inputs,why='Root-reviewed exact original proof GET/SHA recovery only; no JSON reconstruction or compute.');print(json.dumps({'action_id':receipt['action_id'],'status':receipt['status']}))
if __name__=='__main__':main()
