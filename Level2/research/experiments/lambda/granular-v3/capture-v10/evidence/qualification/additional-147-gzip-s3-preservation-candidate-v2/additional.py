"""Exact additional147 historical compiler intermediates, lossless gzip S3 backup."""
from pathlib import Path
import argparse,base64,hashlib,importlib.util,json,os,re,sys,time
HERE=Path(__file__).resolve().parent;ROOT=HERE.parents[2]
BASE='evidence/qualification/compiler-cache-s3-preservation-candidate-v3/cache_s3.py';BASE_SHA='f208a9fad9c9410d207e1a649ad895d3cddf31cbffedd933c5d073c4d03fca01'
MAIN='evidence/qualification/compiler-cache-gzip-s3-preservation-candidate-v3/gzip_cache.py';MAIN_SHA='3457956a55993642e443ecf59bf96400d8c07d8cf9562baeeccec4fc599e6ede'
MANIFEST='evidence/qualification/historical-additional-intermediate-eligibility-v1/manifest.json';MANIFEST_SHA='1a51e88fd817c8ef3787289c5c741a7d8f527e10160d95a64f0fdbb7edcd95ae';PROVENANCE='evidence/qualification/historical-additional-intermediate-eligibility-v1/source-provenance.json';PROVENANCE_SHA='2215ca229dfdffb020cfb46d05a05c01f52d370b76bb61460ea360d0834e05dd';ACTION='44eef29ec0734915950722f776feb7f5'
PRIOR8='evidence/qualification/historical-eight-intermediate-eligibility-v1/manifest.json';PRIOR8_SHA='a6468f13a3a0f6179549feeeacf6945deb4f5c51f813057a9a66c70c846088a1'
PREFIX='evidence/build/output-role-candidate/a796dff3405a03e1bb96571604716621f306135f97da89aa98d93b5a7c4b1482/attempt-1/cargo-target'
TX='evidence/qualification/additional-147-gzip-s3-transactions';SUCCESS='ALL_ADDITIONAL_147_GZIP_FULL_GET_AND_ORIGINAL_SHA_RESTORE_PROOFS_NO_RECLAIM'
def need(v,c):
 if not v:raise ValueError(c)
def encode(v):return(json.dumps(v,sort_keys=True,separators=(',',':'),allow_nan=False)+'\n').encode()
def digest(p):
 h=hashlib.sha256()
 with p.open('rb')as f:
  while b:=f.read(1024**2):h.update(b)
 return h.hexdigest()
def deps(root):
 modules=[]
 for name,rel,sha in [('base147',BASE,BASE_SHA),('gzip147',MAIN,MAIN_SHA)]:
  p=root/rel
  for a in [p,*p.parents]:need(not a.is_symlink(),'DEPENDENCY_SYMLINK')
  need(digest(p)==sha,'DEPENDENCY_PIN');s=importlib.util.spec_from_file_location(name,p);m=importlib.util.module_from_spec(s);s.loader.exec_module(m);modules.append(m)
 return tuple(modules)
def checked(root,m,ref):return json.loads(m.checked(root,ref))
def file_ref(root,m,rel):return m.reference(root,m.safe(root,rel))
def native_action(root,m,ref):
 t=checked(root,m,ref);aid=t.get('action_id','');need(re.fullmatch('[0-9a-f]{32}',aid)and ref['path']==f'evidence/actions/{aid}/terminal.json','ACTION_SCOPE');started=checked(root,m,file_ref(root,m,f'evidence/actions/{aid}/started.json'));need(t.get('schema_version')==3 and t.get('status')=='SUCCEEDED'and t.get('exit_code')==0 and t.get('operation')=='engineering-command'and t.get('cwd')==str(root)and started.get('status')=='STARTED'and all(t.get(k)==started.get(k)for k in ('schema_version','action_id','operation','argv','cwd','started_utc_ns','inputs'))and type(t.get('completed_utc_ns'))is int and t['completed_utc_ns']>=t['started_utc_ns'],'NATIVE_STARTED_SUCCESS_JOIN');return t


def producer_script_matches(root,m,t,tool_ref):
 """Resolve ONLY script identity against genuine recorded cwd; preserve raw argv."""
 need(t.get('cwd')==str(root),'PRODUCER_CWD');need(isinstance(t.get('argv'),list)and t['argv']and isinstance(t['argv'][-1],str),'PRODUCER_SCRIPT_ARG');script=Path(t['argv'][-1]);script=script if script.is_absolute()else Path(t['cwd'])/script
 need(script.is_relative_to(root),'PRODUCER_SCRIPT_ESCAPE');safe_script=m.safe(root,str(script.relative_to(root)));expected=m.safe(root,tool_ref['path']);m.checked(root,tool_ref);return safe_script==expected

def eligibility(root,m):
 p=m.safe(root,MANIFEST);need(digest(p)==MANIFEST_SHA,'EXACT_147_MANIFEST_PIN');v=json.loads(p.read_bytes());need(v.get('schema_version')==1 and v.get('status')=='ADDITIONAL_FINITE_OLD_COMPILER_SUBSET_ELIGIBLE_NOT_PRESERVATION_OR_RECLAIM_AUTHORITY'and v.get('files')==147 and len(v['selection'])==147 and len({r['path']for r in v['selection']})==147,'EXACT147_COUNT');provenance=m.safe(root,PROVENANCE);need(digest(provenance)==PROVENANCE_SHA,'PRODUCER_PROVENANCE_PIN');pr=json.loads(provenance.read_bytes());need(pr['manifest_ref']==m.reference(root,p),'PRODUCER_MANIFEST_JOIN');m.checked(root,pr['tool_ref']);t=native_action(root,m,pr['native_terminal_ref']);need(t['action_id']==ACTION,'EXACT_PRODUCER_ACTION');base=f'evidence/actions/{ACTION}/';cs=checked(root,m,file_ref(root,m,base+'command-started.json'));ce=checked(root,m,file_ref(root,m,base+'command-exit.json'));need(ce['exit_code']==0 and t['argv']==cs['argv']==ce['argv']and producer_script_matches(root,m,t,pr['tool_ref']),'PRODUCER_COMMAND_JOIN');out=m.safe(root,base+'command.stdout.log');err=m.safe(root,base+'command.stderr.log');need(digest(out)==ce['stdout_sha256']and digest(err)==ce['stderr_sha256']and json.loads(out.read_bytes())['manifest_ref']==m.reference(root,p),'PRODUCER_LOG_MANIFEST_JOIN');return v

def outer(root,m,g):
 v=eligibility(root,m);return {'schema':'EXACT_ADDITIONAL_147_GZIP1_OUTER_PLAN_V1','manifest_ref':file_ref(root,m,MANIFEST),'producer_provenance_ref':file_ref(root,m,PROVENANCE),'tool_ref':m.reference(root,Path(__file__).resolve()),'base_ref':file_ref(root,m,BASE),'codec_ref':file_ref(root,m,MAIN),'gzip_format':g.FORMAT,'not_preservation_or_reclaim_authority':True}
def rows_from_manifest(v):
 rows=[]
 for r in v['selection']:
  st=dict(r['stat']);need(st.pop('nlink',None)==1,'ARCHIVED_SINGLE_LINK_REQUIRED');st['mode'] &= 0o7777;rows.append({'path':r['path'],'sha256':r['sha256'],'bytes':st['bytes'],'stat':st})
 return rows

def validate_context(root,m,v,rows):
 names={r['path']for r in rows};absolute={str(root/n)for n in names};hashes={r['sha256']for r in rows};ids={(r['stat']['dev'],r['stat']['inode'])for r in rows};freezes=v['source_freeze_checks'];need(len(freezes)==3 and len(v['build_refs'])==3,'CURRENT_4E_8E_CONTEXT')
 for item in freezes:
  freeze=checked(root,m,item['ref']);need(len(freeze['artifacts'])==item['artifact_count'],'FREEZE_ARTIFACT_COUNT')
  for artifact in freeze['artifacts']:
   need(artifact['sha256']not in hashes,'FROZEN_SOURCE_HASH_OVERLAP')
   for name in [artifact['path'],artifact.get('archived_path')]:
    if not name:continue
    p=Path(name);p=p if p.is_absolute()else root/p;need(str(p)not in absolute,'FROZEN_SOURCE_PATH_OVERLAP')
    if p.exists():st=p.lstat();need((st.st_dev,st.st_ino)not in ids,'FROZEN_SOURCE_INODE_OVERLAP')
 for ref in v['build_refs']:
  text=m.checked(root,ref).decode();need(not any(x in text for x in names|hashes),'CURRENT_RETAINED_BUILD_OVERLAP')
 protected=checked(root,m,v['protected_review_ref'])['protected_refs'];need(len(protected)==111,'EXACT_PROTECTED111');pn,pi=m.protected(root,protected,'evidence/control/stop-resumed.json');need(not {root/n for n in names}&pn and not ids&pi,'PROTECTED_PATH_INODE_OVERLAP');need(not hashes&{r['sha256']for r in protected},'PROTECTED_HASH_OVERLAP')
 current_gate_refs=[]
 for p in sorted((root/'evidence/gates').glob('*.json')):
  if any(word in p.name.lower()for word in ('reserve','confirmation')):continue
  gate=json.loads(m.safe(root,str(p.relative_to(root))).read_bytes())
  if gate.get('receipt_path'):current_gate_refs.append(m.reference(root,p))
 need(current_gate_refs==[r['gate_ref']for r in v['active_gate_checks']],'ACTIVE_GATE_NAMESPACE_CHANGED')
 for entry in v['active_gate_checks']:
  gate=checked(root,m,entry['gate_ref']);receipt=checked(root,m,entry['receipt_ref']);need(gate['receipt_path']==entry['receipt_ref']['path']and gate['receipt_sha256']==entry['receipt_ref']['sha256']and not receipt.get('sealed_receipt')and receipt.get('sensitivity')!='SEALED_RESERVE','ORDINARY_GATE_RECEIPT_JOIN')
  for ref in receipt.get('inputs',[])+receipt.get('outputs',[]):
   p=Path(ref['path']);p=p if p.is_absolute()else root/p;need(str(p)not in absolute and ref['sha256']not in hashes,'ACTIVE_GATE_INPUT_OUTPUT_OVERLAP')
   if p.exists():st=p.lstat();need((st.st_dev,st.st_ino)not in ids,'ACTIVE_GATE_INODE_OVERLAP')
 return protected

def validate_rows(root,m,g,v,rows,full):
 prior=m.safe(root,PRIOR8);need(digest(prior)==PRIOR8_SHA,'PRIOR8_PIN');old={r['path']for r in json.loads(prior.read_bytes())['selection']};need(len(rows)==147 and len({r['path']for r in rows})==147,'EXACT147_ROWS');need(sum(r['bytes']for r in rows)<=m.MAX_TOTAL,'TOTAL_BODY_BOUND');observations=[]
 for r in rows:
  rel=Path(r['path']);need(rel!=Path(PREFIX)and rel.is_relative_to(PREFIX)and rel.suffix in('.rlib','.rmeta','.o')and rel.name!='libsqlparser-2db30e10802f9fb4.rlib'and r['path']not in old,'EXACT_HISTORICAL_COMPILER_SCOPE');p=m.safe(root,r['path']);actual=m.metadata(p);need(actual['flags']==0 and g.identity_equal(actual,r['stat'])and r['bytes']==r['stat']['bytes']and re.fullmatch('[0-9a-f]{64}',r['sha256']),'SOURCE_IDENTITY_OR_FORMAT')
  if full:need(digest(p)==r['sha256']and g.identity_equal(m.metadata(p),r['stat']),'SOURCE_BODY_CHANGED')
  observations.append(g.allocation_observation(r,m.metadata(p)))
 return observations

def validate(root,m,g,doc,full):
 need(doc==outer(root,m,g),'EXACT_OUTER_BINDING');v=eligibility(root,m);rows=rows_from_manifest(v);protected=validate_context(root,m,v,rows);obs=validate_rows(root,m,g,v,rows,full);return v,rows,protected,obs

def transaction(root,m,name):
 need(str(Path(name).parent)==TX,'EXACT_TX_NAMESPACE');p=m.safe(root,name);p.mkdir(parents=True,exist_ok=False);m.fsync(p.parent);return p

def preserve(root,doc,txname):
 m,g=deps(root)
 with m.native_lock(root):
  v,rows,protected,obs=validate(root,m,g,doc,True);need(m.source_authority(root)==v['source_freeze_checks'][0]['ref']['sha256'],'CURRENT_SOURCE_CHANGED');g.quiet_batched([m.safe(root,r['path'])for r in rows]);tx=transaction(root,m,txname);m.create(tx/'INTENT.json',{'operation':'EXACT147_PRESERVE_ONLY_ORIGINALS_NEVER_UNLINK','outer_plan':doc});m.create(tx/'INITIAL_ALLOCATION_OBSERVATIONS.json',obs);proofs=[]
  try:
   s3,identity=m.clients();need(identity.get('account')==m.ACCOUNT,'WRONG_ACCOUNT');m.create(tx/'AWS_IDENTITY.json',identity)
   for i,row in enumerate(rows):
    p=m.safe(root,row['path']);m.protected(root,protected,'evidence/control/stop-resumed.json');m.quiet([p]);need(g.identity_equal(m.metadata(p),row['stat']),'PER_FILE_IDENTITY_CHANGED');m.create(tx/f'{i}.STARTED.json',v['selection'][i]);spool=m.safe(root,str(Path(txname)/f'{i}.gz'));encoded=g.compress_one(root,m,row,spool);remote={'bucket':m.BUCKET,'key':m.PREFIX+'gzip-v1/'+row['sha256']+'/'+encoded['sha256']+'.gz','bytes':encoded['bytes'],'sha256':encoded['sha256']};start=time.monotonic_ns()
    try:
     with spool.open('rb')as body:put=s3.put_object(Bucket=m.BUCKET,Key=remote['key'],Body=m.BoundedReader(body),ContentLength=remote['bytes'],ChecksumSHA256=base64.b64encode(bytes.fromhex(remote['sha256'])).decode(),IfNoneMatch='*',ExpectedBucketOwner=m.ACCOUNT,ContentType='application/gzip',Metadata={'sha256':remote['sha256'],'original-sha256':row['sha256'],'gzip-format':'v1-level1-mtime0'})
     md=put.get('ResponseMetadata',{});need(md.get('HTTPStatusCode')==200 and md.get('RetryAttempts',0)==0 and md.get('RequestId'),'PUT_HEADERS_RETRY');need(put.get('ChecksumSHA256',base64.b64encode(bytes.fromhex(remote['sha256'])).decode())==base64.b64encode(bytes.fromhex(remote['sha256'])).decode(),'PUT_CHECKSUM');putproof={'status':'CONDITIONAL_PUT_HTTP200','request_id':md['RequestId'],'version_id':put.get('VersionId')}
    except Exception as error:
     md=getattr(error,'response',{}).get('ResponseMetadata',{});need(md.get('HTTPStatusCode')==412 and md.get('RetryAttempts',0)==0 and md.get('RequestId'),'PUT_FAILED_OR_AMBIGUOUS_NO_RETRY');putproof={'status':'EXISTING_OBJECT_412_REQUIRES_FRESH_FULL_GET','request_id':md['RequestId']}
    put_elapsed=time.monotonic_ns()-start;proof=g.decoded_get(s3,m,remote,row);need(g.identity_equal(m.metadata(p),row['stat'])and digest(p)==row['sha256']and g.identity_equal(m.metadata(p),row['stat']),'ORIGINAL_CHANGED_AFTER_GET');need(spool.stat().st_size==encoded['bytes']and digest(spool)==encoded['sha256'],'ENCODED_SPOOL_CHANGED');proof.update(path=row['path'],encoding=encoded,put=putproof,put_elapsed_ns=put_elapsed,metric_scope='HOST_BACKUP_MAINTENANCE_NOT_QUERY_TIMING',allocation_after_get=g.allocation_observation(row,m.metadata(p)));m.create(tx/f'{i}.DONE.json',proof);proofs.append(proof);spool.unlink();m.fsync(tx);m.create(tx/f'{i}.SPOOL_REMOVED.json',{'status':'OWN_SPOOL_REMOVED_AFTER_DURABLE_FULL_GET_PROOF','encoded_sha256':encoded['sha256']})
   validate_context(root,m,v,rows);need(m.source_authority(root)==v['source_freeze_checks'][0]['ref']['sha256'],'CURRENT_SOURCE_CHANGED');terminal={'status':SUCCESS,'files':147,'outer_plan_sha256':m.sha(encode(doc)),'proofs':proofs,'aws_identity':identity};m.create(tx/'TERMINAL.json',terminal);return SUCCESS
  except BaseException as error:m.create(tx/'FAILED.json',{'status':'PRESERVE_FAILED_KEEP_SPOOL_AND_ALL_ORIGINALS_NO_RETRY','error_type':type(error).__name__});raise

def argv(root,planref,txname,python):return [python,str(Path(__file__).resolve()),'--root',str(root),'--plan-ref',encode(planref).decode().strip(),'--execute-preserve','--transaction-relative',txname]
def validate_proof(root,m,g,doc,pref,review):
 need(review.get('status')=='ROOT_APPROVED_ADDITIONAL_147_GZIP_PRESERVED_RECLAIM'and review.get('tool_ref')==m.reference(root,Path(__file__).resolve())and review.get('outer_plan_sha256')==m.sha(encode(doc))and review.get('preservation_terminal_ref')==pref,'DISTINCT_ROOT_RECLAIM_REVIEW');planref=review['plan_ref'];need(checked(root,m,planref)==doc and doc==outer(root,m,g),'ROOT_OUTER_PLAN_JOIN');t=native_action(root,m,review['preservation_action_terminal_ref']);need(t['inputs']==[{'path':str(Path(__file__).resolve()),'sha256':digest(Path(__file__))},{'path':str(root/planref['path']),'sha256':planref['sha256']}],'GENUINE_WRAPPER_PLAN_INPUTS');txname=str(Path(pref['path']).parent);need(str(Path(txname).parent)==TX and t['argv']==argv(root,planref,txname,t['argv'][0])and pref in t.get('outputs',[]),'GENUINE_ARGV_OUTPUT');proof=checked(root,m,pref);need(proof.get('status')==SUCCESS and proof.get('files')==147 and len(proof.get('proofs',[]))==147 and proof.get('outer_plan_sha256')==m.sha(encode(doc))and proof.get('aws_identity',{}).get('account')==m.ACCOUNT,'ALL147_FULL_PROOFS');need(checked(root,m,file_ref(root,m,txname+'/INTENT.json'))=={'operation':'EXACT147_PRESERVE_ONLY_ORIGINALS_NEVER_UNLINK','outer_plan':doc},'PRESERVE_INTENT_JOIN');v=eligibility(root,m);rows=rows_from_manifest(v)
 for i,(row,p)in enumerate(zip(rows,proof['proofs'])):
  need(p.get('status')=='FULL_GET_GZIP_AND_ORIGINAL_SHA256_VERIFIED'and p.get('path')==row['path']and p.get('verified_original_bytes')==row['bytes']and p.get('verified_original_sha256')==row['sha256']and p.get('single_member_eof_crc_valid')is True and p.get('request_id'),'ENCODED_AND_DECODED_PROOF_JOIN');need(p['remote']=={'bucket':m.BUCKET,'key':m.PREFIX+'gzip-v1/'+row['sha256']+'/'+p['verified_encoded_sha256']+'.gz','bytes':p['verified_encoded_bytes'],'sha256':p['verified_encoded_sha256']}and 0<p['verified_encoded_bytes']<=m.MAX_OBJECT+1024**2,'ENCODED_REMOTE_JOIN')
  for name,value in [(f'{i}.STARTED.json',v['selection'][i]),(f'{i}.DONE.json',p)]:
   ref=file_ref(root,m,str(Path(txname)/name));need(ref in t['outputs']and checked(root,m,ref)==value,'GENUINE_PERFILE_OUTPUT')
 return v,rows

def reclaim(root,doc,pref,review,txname):
 m,g=deps(root);validate_proof(root,m,g,doc,pref,review)
 with m.native_lock(root):
  v,rows,protected,obs=validate(root,m,g,doc,True);need(m.source_authority(root)==v['source_freeze_checks'][0]['ref']['sha256'],'CURRENT_SOURCE_CHANGED');g.quiet_batched([m.safe(root,r['path'])for r in rows]);tx=transaction(root,m,txname);m.create(tx/'INTENT.json',{'operation':'ROOT_REVIEWED_EXACT147_GZIP_RECLAIM','outer_plan':doc,'review':review,'preservation_terminal_ref':pref});m.create(tx/'INITIAL_ALLOCATION_OBSERVATIONS.json',obs)
  try:
   for i,row in enumerate(rows):
    p=m.safe(root,row['path']);m.protected(root,protected,'evidence/control/stop-resumed.json');m.quiet([p]);need(g.identity_equal(m.metadata(p),row['stat'])and digest(p)==row['sha256']and g.identity_equal(m.metadata(p),row['stat']),'FRESH_ORIGINAL_BEFORE_UNLINK');m.create(tx/f'{i}.STARTED.json',v['selection'][i]);m.create(tx/f'{i}.ALLOCATION_BEFORE_UNLINK.json',g.allocation_observation(row,m.metadata(p)));m.quiet([p]);need(g.identity_equal(m.metadata(p),row['stat']),'IMMEDIATE_PREUNLINK_IDENTITY');p.unlink();m.fsync(p.parent);m.create(tx/f'{i}.DONE.json',{'status':'EXACT147_REMOTE_RESTORABLE_COMPILER_BODY_UNLINKED','path':row['path']})
   validate_context(root,m,v,rows);need(m.source_authority(root)==v['source_freeze_checks'][0]['ref']['sha256'],'CURRENT_SOURCE_CHANGED');m.create(tx/'TERMINAL.json',{'status':'ALL_ADDITIONAL147_ORIGINALS_RECLAIMED_REMOTE_GZIP_PROOFS_RETAINED','files':147})
  except BaseException as error:m.create(tx/'FAILED.json',{'status':'PARTIAL_RECLAIM_MANUAL_RECONCILIATION_NO_RESUME','error_type':type(error).__name__});raise

def main():
 p=argparse.ArgumentParser(description=__doc__);p.add_argument('--root',type=Path,default=ROOT);p.add_argument('--prepare-plan');p.add_argument('--plan-ref');p.add_argument('--transaction-relative');p.add_argument('--preservation-ref');p.add_argument('--review-ref');flags=p.add_mutually_exclusive_group();flags.add_argument('--execute-preserve',action='store_true');flags.add_argument('--execute-reclaim',action='store_true');a=p.parse_args();m,g=deps(a.root);root=m.rootpath(a.root)
 if a.prepare_plan:
  need(not a.plan_ref and not a.execute_preserve and not a.execute_reclaim,'PREPARE_ONLY');out=m.safe(root,a.prepare_plan);need(out.parent==HERE and not out.exists(),'EXCLUSIVE_OUTER_PLAN');m.create(out,outer(root,m,g));print(json.dumps(m.reference(root,out)));return
 need(a.plan_ref,'OUTER_PLAN_REQUIRED');pr=json.loads(a.plan_ref);doc=checked(root,m,pr)
 if not a.execute_preserve and not a.execute_reclaim:need(doc==outer(root,m,g),'OUTER_PLAN_BINDING');print('INSPECT_ONLY_NO_SDK');return
 need(a.transaction_relative,'NEW_TRANSACTION_REQUIRED');sys.path.insert(0,str(root/'python'));from actions import run_action
 inputs=[Path(__file__).resolve(),root/pr['path']]
 if a.execute_preserve:
  command=argv(root,pr,a.transaction_relative,sys.executable)
  def callback(directory):return {'status':preserve(root,doc,a.transaction_relative),'artifact_paths':list((root/a.transaction_relative).glob('*.json'))}
 else:
  need(a.preservation_ref and a.review_ref,'SEPARATE_ROOT_REVIEW_AND_PROOF_REQUIRED');pref=json.loads(a.preservation_ref);rr=json.loads(a.review_ref);review=checked(root,m,rr);inputs += [root/pref['path'],root/rr['path']];command=[sys.executable,str(Path(__file__).resolve()),*sys.argv[1:]]
  def callback(directory):
   reclaim(root,doc,pref,review,a.transaction_relative);return {'status':'RECLAIM_COMPLETE','artifact_paths':list((root/a.transaction_relative).glob('*.json'))}
 receipt=run_action(root,'engineering-command',command,callback,inputs=inputs,why='Exact additional147 historical compiler gzip preservation or separately root-reviewed reclaim; host maintenance only.');print(json.dumps({'action_id':receipt['action_id'],'status':receipt['status']}))
if __name__=='__main__':main()
