"""Finite MAIN38ca gzip continuation:928 historical proofs+715 fresh transfers."""
import argparse,base64,hashlib,importlib.util,json,os,re,sys,time
from pathlib import Path
HERE=Path(__file__).resolve().parent;ROOT=HERE.parents[2]
CODEC='evidence/qualification/compiler-cache-gzip-s3-preservation-candidate-v3/gzip_cache.py';CODEC_SHA='3457956a55993642e443ecf59bf96400d8c07d8cf9562baeeccec4fc599e6ede'
SOURCE='evidence/qualification/compiler-cache-s3-actual-plan-v2/plan.json';SOURCE_SHA='22d491b681e6db738b108faade57fb15ded3672de9378e246bbd3e27c834f281'
OLD='evidence/qualification/compiler-cache-gzip-s3-transactions/actual-preserve-v3-1';AID='38ca657f7112491593afa7d4948e2d67';FAILED_SHA='71bef4614bf0a172148dd8aba20b258a9ff2658bc4535102488a53350ed1a6e4';OLD_OUTER='evidence/qualification/compiler-cache-gzip-s3-preservation-candidate-v3/actual-outer-plan.json';OLD_OUTER_SHA='d78b3e0d6728266fbd7d3ef8080bc2e7e8c41c621ffea27a1c1e1d8169f4d6d9'
AUDIT='evidence/qualification/host-backup-partial-audit-v1/AUDIT.md';AUDIT_SHA='1f341ade5cda3f828f2e9be201b480d9e8ee9ac7fe2c919f9c8514ae2a4055e7';SPOOL_SHA='795232a014004646f41009a0a678371b7c364b080bfbb8aeb52069d90fbe905f'
TX='evidence/qualification/compiler-cache-gzip-continuation-transactions';SUCCESS='ALL1643_MAIN_GZIP_ORIGIN_BOUND_RESTORATION_PROOFS_NOT_RECLAIM_AUTHORITY'
class ContinuationFailure(RuntimeError):pass
def need(v,c):
 if not v:raise ValueError(c)
def encoded(v):return(json.dumps(v,sort_keys=True,separators=(',',':'),allow_nan=False)+'\n').encode()
def digest(p):
 h=hashlib.sha256()
 with p.open('rb')as f:
  while b:=f.read(1024**2):h.update(b)
 return h.hexdigest()
def deps(root):
 p=root/CODEC
 for q in (p,*p.parents):need(not q.is_symlink(),'CODEC_SYMLINK')
 need(digest(p)==CODEC_SHA,'CODEC_PIN');s=importlib.util.spec_from_file_location('exact_main_gzip_v3',p);g=importlib.util.module_from_spec(s);s.loader.exec_module(g);return g.load_base(root),g
def ref(root,m,rel):return m.reference(root,m.safe(root,rel))
def doc(root,m,r):return json.loads(m.checked(root,r))
def proof_valid(m,row,p):
 need(p.get('status')=='FULL_GET_GZIP_AND_ORIGINAL_SHA256_VERIFIED'and p.get('path')==row['path']and p.get('verified_original_bytes')==row['bytes']and p.get('verified_original_sha256')==row['sha256']and p.get('single_member_eof_crc_valid')is True and p.get('request_id'),'RESTORATION_PROOF');n=p.get('verified_encoded_bytes');h=p.get('verified_encoded_sha256');need(type(n)is int and 0<n<=m.MAX_OBJECT+1024**2 and isinstance(h,str)and re.fullmatch('[0-9a-f]{64}',h),'ENCODED_BOUND');need(p['remote']=={'bucket':m.BUCKET,'key':m.PREFIX+'gzip-v1/'+row['sha256']+'/'+h+'.gz','bytes':n,'sha256':h},'REMOTE_IDENTITY');e=p['encoding'];need(e['bytes']==n and e['sha256']==h and e['original_bytes']==row['bytes']and e['original_sha256']==row['sha256'],'ENCODING_JOIN');need(p['put'].get('request_id')and p['put'].get('status')in ('CONDITIONAL_PUT_HTTP200','EXISTING_OBJECT_412_REQUIRES_FRESH_FULL_GET'),'PUT_IDENTITY')

def prefix(root,m,source,count=928,total=1643):
 """Only production caller fixes928/1643; smaller synthetic fixtures test same logic."""
 directory=m.safe(root,OLD);need({p.name for p in directory.glob('*.STARTED.json')}=={f'{i}.STARTED.json'for i in range(count+1)},'EXACT_STARTED_PREFIX');need({p.name for p in directory.glob('*.DONE.json')}=={f'{i}.DONE.json'for i in range(count)}and {p.name for p in directory.glob('*.SPOOL_REMOVED.json')}=={f'{i}.SPOOL_REMOVED.json'for i in range(count)},'EXACT_COMPLETE_PREFIX');need(not(directory/'TERMINAL.json').exists()and len(source['rows'])==total,'FAILED_PREFIX_ONLY');need({p.name for p in directory.glob('*.gz')}=={f'{count}.gz'},'EXACT_RETAINED_SPOOL');carry=[]
 for i,row in enumerate(source['rows'][:count]):
  sr=ref(root,m,f'{OLD}/{i}.STARTED.json');dr=ref(root,m,f'{OLD}/{i}.DONE.json');rr=ref(root,m,f'{OLD}/{i}.SPOOL_REMOVED.json');need(doc(root,m,sr)==row,'HISTORICAL_STARTED_JOIN');p=doc(root,m,dr);proof_valid(m,row,p);removed=doc(root,m,rr);need(removed=={'status':'OWN_ENCODED_SPOOL_REMOVED_AFTER_FULL_GET_PROOF','encoded_sha256':p['verified_encoded_sha256']},'HISTORICAL_SPOOL_REMOVED');carry.append({'index':i,'started_ref':sr,'done_ref':dr,'spool_removed_ref':rr})
 unresolved=ref(root,m,f'{OLD}/{count}.STARTED.json');need(doc(root,m,unresolved)==source['rows'][count],'UNRESOLVED_STARTED_JOIN');return carry,unresolved

def failed_action(root,m,terminal_ref,old_outer_ref):
 t=doc(root,m,terminal_ref);s=doc(root,m,ref(root,m,f'evidence/actions/{AID}/started.json'));need(t.get('action_id')==AID and t.get('schema_version')==3 and t.get('operation')=='engineering-command'and t.get('cwd')==str(root)and t.get('status')=='FAILED'and t.get('exit_code')is None and t.get('error',{}).get('type')=='AttributeError','EXACT_FAILED_ACTION');need(s.get('status')=='STARTED'and all(t[k]==s[k]for k in ('action_id','schema_version','operation','cwd','argv','inputs','started_utc_ns'))and type(t.get('completed_utc_ns'))is int and t['completed_utc_ns']>=t['started_utc_ns'],'FAILED_STARTED_JOIN');need(t['inputs']==[{'path':str(root/CODEC),'sha256':CODEC_SHA},{'path':str(root/OLD_OUTER),'sha256':old_outer_ref['sha256']}],'FAILED_EXACT_INPUTS');need(t['argv']==[t['argv'][0],str(root/CODEC),'--root',str(root),'--plan-ref',encoded(old_outer_ref).decode().strip(),'--execute-preserve','--transaction-relative',OLD],'FAILED_EXACT_ARGV');return t

def outer(root,m,g):
 source_ref=ref(root,m,SOURCE);need(source_ref['sha256']==SOURCE_SHA,'EXACT_SOURCE_PLAN');source=doc(root,m,source_ref);old_outer_ref=ref(root,m,OLD_OUTER);need(old_outer_ref['sha256']==OLD_OUTER_SHA,'OLD_OUTER_PIN');need(doc(root,m,old_outer_ref)==g.outer(root,m),'OLD_CODEC_OUTER_JOIN');tr=ref(root,m,f'evidence/actions/{AID}/terminal.json');need(tr['sha256']==FAILED_SHA,'EXACT_FAILED_TERMINAL_PIN');failed_action(root,m,tr,old_outer_ref);audit=ref(root,m,AUDIT);need(audit['sha256']==AUDIT_SHA,'AUDIT_PIN');carry,unresolved=prefix(root,m,source);spool={'path':OLD+'/928.gz','bytes':443974,'sha256':SPOOL_SHA};need(m.safe(root,spool['path']).stat().st_size==spool['bytes'],'OLD_SPOOL_SIZE');intent=ref(root,m,OLD+'/INTENT.json');need(doc(root,m,intent)=={'operation':'EXACT_MAIN_GZIP_PRESERVE_ONLY_NEVER_UNLINK_ORIGINAL','outer_plan':doc(root,m,old_outer_ref)},'OLD_INTENT_JOIN');fr=ref(root,m,OLD+'/FAILED.json');need(doc(root,m,fr)=={'status':'PRESERVE_FAILED_KEEP_CURRENT_SPOOL_AND_ALL_ORIGINALS_NO_RETRY','error_type':'AttributeError'},'OLD_FAILURE_JOIN')
 return {'schema':'EXACT_MAIN38CA_GZIP_CONTINUATION_OUTER_V1','tool_ref':m.reference(root,Path(__file__).resolve()),'codec_ref':ref(root,m,CODEC),'base_ref':ref(root,m,g.BASE),'source_plan_ref':source_ref,'old_outer_ref':old_outer_ref,'failed_action_ref':tr,'failed_started_ref':ref(root,m,f'evidence/actions/{AID}/started.json'),'old_intent_ref':intent,'old_failure_ref':fr,'audit_ref':audit,'carry':carry,'unresolved_started_ref':unresolved,'preserved_old_spool_ref':spool,'historical_count':928,'fresh_count':715,'total':1643,'not_execution_or_reclaim_authority':True}

def check(root,m,g,plan,full):
 need(plan==outer(root,m,g),'EXACT_CONTINUATION_OUTER');m.checked(root,plan['preserved_old_spool_ref']);source=doc(root,m,plan['source_plan_ref'])
 if full:g.validate_source_plan(root,m,source);need(m.source_authority(root)==source['source_freeze_sha256'],'CURRENT_SOURCE');m.protected(root,source['protected_refs'],source['ack_relative']);g.quiet_batched([m.safe(root,r['path'])for r in source['rows']])
 return source

def origin(plan,item):return {'kind':'HISTORICAL_VERIFIED_PER_FILE_FROM_FAILED_ACTION','failed_action_ref':plan['failed_action_ref'],'original_started_ref':item['started_ref'],'original_done_ref':item['done_ref'],'original_spool_removed_ref':item['spool_removed_ref'],'original_action_output_membership_claimed':False,'fresh_transfer_performed':False,'timing_origin':'ORIGINAL_FAILED_ACTION_PER_FILE_MEASUREMENTS_NOT_CURRENT_TRANSFER'}
def conditional_put(s3,m,spool,remote,row):
 try:
  with spool.open('rb')as body:r=s3.put_object(Bucket=m.BUCKET,Key=remote['key'],Body=m.BoundedReader(body),ContentLength=remote['bytes'],ChecksumSHA256=base64.b64encode(bytes.fromhex(remote['sha256'])).decode(),IfNoneMatch='*',ExpectedBucketOwner=m.ACCOUNT,ContentType='application/gzip',Metadata={'sha256':remote['sha256'],'original-sha256':row['sha256'],'gzip-format':'v1-level1-mtime0'})
 except Exception as error:
  response=getattr(error,'response',None);md=response.get('ResponseMetadata',{})if isinstance(response,dict)else{};md=md if isinstance(md,dict)else{}
  if md.get('HTTPStatusCode')==412 and md.get('RetryAttempts',0)==0 and md.get('RequestId'):return {'status':'EXISTING_OBJECT_412_REQUIRES_FRESH_FULL_GET','request_id':md['RequestId']}
  raise # retain original transport exception type; never dereference responseNone
 md=r.get('ResponseMetadata',{});need(md.get('HTTPStatusCode')==200 and md.get('RetryAttempts',0)==0 and md.get('RequestId'),'PUT_HEADERS');need(r.get('ChecksumSHA256',base64.b64encode(bytes.fromhex(remote['sha256'])).decode())==base64.b64encode(bytes.fromhex(remote['sha256'])).decode(),'PUT_CHECKSUM');return {'status':'CONDITIONAL_PUT_HTTP200','request_id':md['RequestId'],'version_id':r.get('VersionId')}

def new_tx(root,m,name):
 need(str(Path(name).parent)==TX,'TRANSACTION_NAMESPACE');p=m.safe(root,name);p.mkdir(parents=True,exist_ok=False);m.fsync(p.parent);return p

def preserve(root,plan,review,txname):
 m,g=deps(root);need(review=={'status':'ROOT_APPROVED_EXACT_MAIN38CA_CONTINUATION_PRESERVE','outer_plan_sha256':m.sha(encoded(plan)),'tool_ref':m.reference(root,Path(__file__).resolve())},'NEW_ROOT_PRESERVE_REVIEW')
 with m.native_lock(root):
  source=check(root,m,g,plan,True);tx=new_tx(root,m,txname);m.create(tx/'INTENT.json',{'operation':'EXACT_MAIN38CA_CONTINUATION_ONLY','outer_plan':plan,'review':review});proofs=[]
  try:
   for item in plan['carry']:
    p=doc(root,m,item['done_ref']);entry={'index':item['index'],'proof':p,'proof_origin':origin(plan,item)};m.create(tx/f"{item['index']}.CARRY.json",entry);proofs.append(entry)
   s3,identity=m.clients();need(identity.get('account')==m.ACCOUNT,'ACCOUNT');m.create(tx/'AWS_IDENTITY.json',identity)
   for i in range(928,1643):
    row=source['rows'][i];p=m.safe(root,row['path']);m.protected(root,source['protected_refs'],source['ack_relative']);m.quiet([p]);need(g.identity_equal(m.metadata(p),row['stat']),'FRESH_ORIGINAL_STAT');m.create(tx/f'{i}.STARTED.json',row);spool=tx/f'{i}.gz';e=g.compress_one(root,m,row,spool);remote={'bucket':m.BUCKET,'key':m.PREFIX+'gzip-v1/'+row['sha256']+'/'+e['sha256']+'.gz','bytes':e['bytes'],'sha256':e['sha256']};start=time.monotonic_ns();put=conditional_put(s3,m,spool,remote,row);elapsed=time.monotonic_ns()-start;proof=g.decoded_get(s3,m,remote,row);need(g.identity_equal(m.metadata(p),row['stat'])and digest(p)==row['sha256']and g.identity_equal(m.metadata(p),row['stat']),'ORIGINAL_CHANGED');need(spool.stat().st_size==e['bytes']and digest(spool)==e['sha256'],'NEW_SPOOL_CHANGED');proof.update(path=row['path'],encoding=e,put=put,put_elapsed_ns=elapsed,metric_scope='HOST_BACKUP_MAINTENANCE_NOT_QUERY_TIMING');proof_valid(m,row,proof);entry={'index':i,'proof':proof,'proof_origin':{'kind':'FRESH_CURRENT_ACTION_TRANSFER','fresh_transfer_performed':True,'timing_origin':'CURRENT_ACTION_TRANSFER_ONLY'}};m.create(tx/f'{i}.DONE.json',entry);proofs.append(entry);spool.unlink();m.fsync(tx);m.create(tx/f'{i}.SPOOL_REMOVED.json',{'encoded_sha256':e['sha256']})
   check(root,m,g,plan,False);m.protected(root,source['protected_refs'],source['ack_relative']);need(m.source_authority(root)==source['source_freeze_sha256'],'POST_SOURCE');m.create(tx/'TERMINAL.json',{'status':SUCCESS,'total':1643,'historical_count':928,'fresh_count':715,'outer_plan_sha256':m.sha(encoded(plan)),'proofs':proofs,'aws_identity':identity});return SUCCESS
  except BaseException as error:
   m.create(tx/'FAILED.json',{'status':'FAILED_KEEP_OLD_AND_NEW_SPOOLS_ALL_ORIGINALS_NO_RETRY','error_type':type(error).__name__})
   if isinstance(error,Exception):raise ContinuationFailure(type(error).__name__)from None
   raise

def command(root,pr,rr,txname,python):return[python,str(Path(__file__).resolve()),'--root',str(root),'--plan-ref',encoded(pr).decode().strip(),'--review-ref',encoded(rr).decode().strip(),'--preserve','--transaction-relative',txname]
def action_inputs(root,plan,pr,rr):return[{'path':str(Path(__file__).resolve()),'sha256':digest(Path(__file__))},{'path':str(root/pr['path']),'sha256':pr['sha256']},{'path':str(root/rr['path']),'sha256':rr['sha256']},{'path':str(root/plan['source_plan_ref']['path']),'sha256':plan['source_plan_ref']['sha256']},{'path':str(root/plan['failed_action_ref']['path']),'sha256':plan['failed_action_ref']['sha256']}]

def validate_complete(root,m,g,plan,pref,review):
 need(review.get('status')=='ROOT_APPROVED_EXACT_MAIN38CA_CONTINUATION_RECLAIM'and review.get('tool_ref')==m.reference(root,Path(__file__).resolve())and review.get('outer_plan_sha256')==m.sha(encoded(plan))and review.get('preservation_terminal_ref')==pref,'DISTINCT_ROOT_RECLAIM_REVIEW');pr=review['plan_ref'];need(doc(root,m,pr)==plan,'RECLAIM_PLAN_REF');source=check(root,m,g,plan,False);ar=review['preservation_action_terminal_ref'];t=doc(root,m,ar);aid=t.get('action_id','');need(re.fullmatch('[0-9a-f]{32}',aid)and ar['path']==f'evidence/actions/{aid}/terminal.json','NEW_ACTION_SCOPE');s=doc(root,m,ref(root,m,f'evidence/actions/{aid}/started.json'));need(t.get('status')=='SUCCEEDED'and t.get('exit_code')==0 and t.get('schema_version')==3 and t.get('operation')=='engineering-command'and t.get('cwd')==str(root)and s.get('status')=='STARTED'and all(t[k]==s[k]for k in ('action_id','schema_version','operation','cwd','argv','inputs','started_utc_ns'))and type(t.get('completed_utc_ns'))is int and t['completed_utc_ns']>=t['started_utc_ns'],'NEW_GENUINE_ACTION');rr=review['preserve_review_ref'];preserve_review=doc(root,m,rr);need(preserve_review=={'status':'ROOT_APPROVED_EXACT_MAIN38CA_CONTINUATION_PRESERVE','outer_plan_sha256':m.sha(encoded(plan)),'tool_ref':m.reference(root,Path(__file__).resolve())},'ORIGINAL_PRESERVE_REVIEW');txname=str(Path(pref['path']).parent);need(str(Path(txname).parent)==TX and t['argv']==command(root,pr,rr,txname,t['argv'][0])and t['inputs']==action_inputs(root,plan,pr,rr)and pref in t.get('outputs',[]),'NEW_ACTION_EXACT_AUTHORITY');terminal=doc(root,m,pref);need(terminal.get('status')==SUCCESS and terminal.get('total')==1643 and terminal.get('historical_count')==928 and terminal.get('fresh_count')==715 and len(terminal.get('proofs',[]))==1643 and terminal.get('outer_plan_sha256')==m.sha(encoded(plan))and terminal.get('aws_identity',{}).get('account')==m.ACCOUNT,'ALL1643_COMPLETE_REQUIRED');need(doc(root,m,ref(root,m,txname+'/INTENT.json'))=={'operation':'EXACT_MAIN38CA_CONTINUATION_ONLY','outer_plan':plan,'review':preserve_review},'NEW_INTENT_JOIN')
 for i,(row,entry)in enumerate(zip(source['rows'],terminal['proofs'])):
  need(entry.get('index')==i,'EXACT_PROOF_VECTOR');proof_valid(m,row,entry['proof'])
  if i<928:
   item=plan['carry'][i];need(entry['proof_origin']==origin(plan,item)and entry['proof']==doc(root,m,item['done_ref']),'HISTORICAL_ORIGIN_CHANGED');values=[(f'{i}.CARRY.json',entry)]
  else:
   need(entry['proof_origin']=={'kind':'FRESH_CURRENT_ACTION_TRANSFER','fresh_transfer_performed':True,'timing_origin':'CURRENT_ACTION_TRANSFER_ONLY'},'FRESH_ORIGIN');values=[(f'{i}.STARTED.json',row),(f'{i}.DONE.json',entry),(f'{i}.SPOOL_REMOVED.json',{'encoded_sha256':entry['proof']['verified_encoded_sha256']})]
  for name,value in values:
   r=ref(root,m,txname+'/'+name);need(r in t['outputs']and doc(root,m,r)==value,'NEW_PERFILE_OUTPUT_JOIN')
 return source

def reclaim(root,plan,pref,review,txname):
 m,g=deps(root);validate_complete(root,m,g,plan,pref,review)
 with m.native_lock(root):
  source=check(root,m,g,plan,True);tx=new_tx(root,m,txname);m.create(tx/'INTENT.json',{'operation':'EXACT_MAIN38CA_RECLAIM_ALL1643_AFTER_COMPLETE_ORIGIN_PROOFS','review':review,'preservation_terminal_ref':pref})
  try:
   for i,row in enumerate(source['rows']):
    m.protected(root,source['protected_refs'],source['ack_relative']);p=m.safe(root,row['path']);m.quiet([p]);need(g.identity_equal(m.metadata(p),row['stat'])and digest(p)==row['sha256']and g.identity_equal(m.metadata(p),row['stat']),'FRESH_ORIGINAL_BEFORE_UNLINK');m.create(tx/f'{i}.STARTED.json',row);m.quiet([p]);need(g.identity_equal(m.metadata(p),row['stat']),'IMMEDIATE_UNLINK_IDENTITY');p.unlink();m.fsync(p.parent);m.create(tx/f'{i}.DONE.json',{'path':row['path'],'status':'EXACT_ORIGIN_PROVEN_REMOTE_RESTORABLE_CACHE_RECLAIMED'})
   check(root,m,g,plan,False);m.protected(root,source['protected_refs'],source['ack_relative']);need(m.source_authority(root)==source['source_freeze_sha256'],'POST_SOURCE');m.create(tx/'TERMINAL.json',{'status':'ALL1643_ORIGIN_PROVEN_CACHE_ORIGINALS_RECLAIMED','old_spool_unchanged':True})
  except BaseException as error:m.create(tx/'FAILED.json',{'status':'PARTIAL_RECLAIM_MANUAL_RECONCILIATION_NO_RESUME','error_type':type(error).__name__});raise

def main():
 p=argparse.ArgumentParser(description=__doc__);p.add_argument('--root',type=Path,default=ROOT);p.add_argument('--prepare-plan');p.add_argument('--plan-ref');p.add_argument('--review-ref');p.add_argument('--preservation-ref');p.add_argument('--transaction-relative');flags=p.add_mutually_exclusive_group();flags.add_argument('--preserve',action='store_true');flags.add_argument('--reclaim',action='store_true');args=p.parse_args();m,g=deps(args.root);root=m.rootpath(args.root)
 if args.prepare_plan:
  need(not args.plan_ref and not args.preserve and not args.reclaim,'PREPARE_ONLY');out=m.safe(root,args.prepare_plan);need(out.parent==HERE and not out.exists(),'NEW_OUTER_NAMESPACE');m.create(out,outer(root,m,g));print(json.dumps(m.reference(root,out)));return
 need(args.plan_ref,'PLAN_REF_REQUIRED');pr=json.loads(args.plan_ref);plan=doc(root,m,pr)
 if not args.preserve and not args.reclaim:check(root,m,g,plan,False);print('EXACT_OUTER_AND_PRIOR_PROOFS_CHECKED_NO_SDK');return
 need(args.review_ref and args.transaction_relative,'NEW_REVIEW_AND_TRANSACTION_REQUIRED');rr=json.loads(args.review_ref);review=doc(root,m,rr);sys.path.insert(0,str(root/'python'));from actions import run_action
 if args.preserve:
  argv=command(root,pr,rr,args.transaction_relative,sys.executable)
  def callback(directory):return {'status':preserve(root,plan,review,args.transaction_relative),'artifact_paths':list((root/args.transaction_relative).glob('*.json'))}
  inputs=[Path(x['path'])for x in action_inputs(root,plan,pr,rr)]
 else:
  need(args.preservation_ref,'PRESERVATION_TERMINAL_REQUIRED');pref=json.loads(args.preservation_ref);argv=[sys.executable,str(Path(__file__).resolve()),*sys.argv[1:]];inputs=[Path(__file__).resolve(),root/pr['path'],root/rr['path'],root/pref['path']]
  def callback(directory):
   reclaim(root,plan,pref,review,args.transaction_relative);return {'status':'RECLAIM_COMPLETE','artifact_paths':list((root/args.transaction_relative).glob('*.json'))}
 receipt=run_action(root,'engineering-command',argv,callback,inputs=inputs,why='Exact failed MAIN38ca continuation with928 historical provenance+715 fresh transfers, or separately reviewed full1643 reclaim. No query retry.');print(json.dumps({'action_id':receipt['action_id'],'status':receipt['status']}))
if __name__=='__main__':main()
