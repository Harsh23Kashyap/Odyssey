"""Exact two-failure MAIN continuation, bounded deliberate host S3 recovery."""
import argparse,hashlib,importlib.util,json,os,re,sys
from pathlib import Path
HERE=Path(__file__).resolve().parent;ROOT=HERE.parents[2]
LEGACY='evidence/qualification/compiler-cache-gzip-continuation-candidate-v1/continue_cache.py';LEGACY_SHA='c206647c5b8dad5f1a59ab34119523e535a668509d31f9bc73d05942875dade9'
ED='ed318fa068e946a18b868c20b83ba723';ED_SHA='faa4d8a1d654c495794720f378c107d3e658228bb5fa541e0e1ebb6569e07837';ED_TX='evidence/qualification/compiler-cache-gzip-continuation-transactions/actual-preserve-v1-1';ED_PLAN='evidence/qualification/compiler-cache-gzip-continuation-candidate-v1/actual-outer-plan.json';ED_PLAN_SHA='ba02bc2c6bbec849219b543aa46e141bf7bbff23d86273e191cdd6dd211601b6';ED_REVIEW='evidence/qualification/compiler-cache-gzip-continuation-candidate-v1/root-preserve-review.json';ED_REVIEW_SHA='6c96b6eef82dccb95accfc2aaa4bbced26d4c45b19dce43208d57269773e8076'
AUDIT='evidence/qualification/main-continuation-ed318-partial-independent-audit-v1/audit.json';AUDIT_SHA='d789f87066ed70c912a40433fc1139370998d1205f77e8af66f751a786940743';SPOOL={'path':ED_TX+'/1049.gz','bytes':12503174,'sha256':'06fc38968fc3403419b6a78011d3180fbefbbcfd1d1e44f349b63b69a6d007d9'}
TX='evidence/qualification/compiler-cache-gzip-bounded-continuation-transactions';SUCCESS='ALL1643_ORIGIN_BOUND_GZIP_PROOFS_1049_HISTORICAL_594_BOUNDED_FRESH'
MAX_OPERATIONS=3564
OPS_SHA='563d32c60d73471e52caba53250252de9c836d87c13a0ee127b8968df520c099'
def need(v,c):
 if not v:raise ValueError(c)
def enc(v):return(json.dumps(v,sort_keys=True,separators=(',',':'),allow_nan=False)+'\n').encode()
def digest(p):
 h=hashlib.sha256()
 with p.open('rb')as f:
  while b:=f.read(1024**2):h.update(b)
 return h.hexdigest()
def deps(root):
 p=root/LEGACY
 for x in(p,*p.parents):need(not x.is_symlink(),'LEGACY_SYMLINK')
 need(digest(p)==LEGACY_SHA,'LEGACY_PIN');s=importlib.util.spec_from_file_location('exact_continuation_v1',p);old=importlib.util.module_from_spec(s);s.loader.exec_module(old);m,g=old.deps(root);p=HERE/'operations.py';m.safe(root,str(p.relative_to(root)));need(digest(p)==OPS_SHA,'OPERATIONS_PIN');s=importlib.util.spec_from_file_location('bounded_s3_operations',p);ops=importlib.util.module_from_spec(s);s.loader.exec_module(ops);return m,g,old,ops
def ref(root,m,path):return m.reference(root,m.safe(root,path))
def doc(root,m,r):return json.loads(m.checked(root,r))
def ed_action(root,m,old,pr,rr):
 tr=ref(root,m,f'evidence/actions/{ED}/terminal.json');need(tr['sha256']==ED_SHA,'EXACT_ED_FAILURE');t=doc(root,m,tr);sref=ref(root,m,f'evidence/actions/{ED}/started.json');s=doc(root,m,sref);need(t.get('schema_version')==3 and t.get('action_id')==ED and t.get('operation')=='engineering-command'and t.get('cwd')==str(root)and t.get('status')=='FAILED'and t.get('exit_code')is None and t.get('error')=={'type':'ContinuationFailure','message':'ConnectionClosedError'},'ED_FAILED_SHAPE');need(s.get('status')=='STARTED'and all(t[k]==s[k]for k in ('schema_version','action_id','operation','cwd','argv','inputs','started_utc_ns'))and type(t.get('completed_utc_ns'))is int and t['completed_utc_ns']>=t['started_utc_ns'],'ED_STARTED_TIME');plan=doc(root,m,pr);need(t['argv']==old.command(root,pr,rr,ED_TX,t['argv'][0])and t['inputs']==old.action_inputs(root,plan,pr,rr),'ED_INPUT_ARGV');need(doc(root,m,rr)=={'status':'ROOT_APPROVED_EXACT_MAIN38CA_CONTINUATION_PRESERVE','outer_plan_sha256':m.sha(enc(plan)),'tool_ref':ref(root,m,LEGACY)},'ED_ROOT_REVIEW');return tr,sref

def historical(root,m,old,legacy_plan,source):
 d=m.safe(root,ED_TX);need({p.name for p in d.glob('*.CARRY.json')}=={f'{i}.CARRY.json'for i in range(928)},'ED_CARRY_VECTOR');need({p.name for p in d.glob('*.STARTED.json')}=={f'{i}.STARTED.json'for i in range(928,1050)}and {p.name for p in d.glob('*.DONE.json')}=={f'{i}.DONE.json'for i in range(928,1049)}and {p.name for p in d.glob('*.SPOOL_REMOVED.json')}=={f'{i}.SPOOL_REMOVED.json'for i in range(928,1049)},'ED_PREFIX_VECTOR');need(not(d/'TERMINAL.json').exists()and {p.name for p in d.glob('*.gz')}=={'1049.gz'},'ED_UNFINISHED_ONLY');out=[]
 for i,row in enumerate(source['rows'][:1049]):
  er=ref(root,m,ED_TX+f'/{i}.CARRY.json'if i<928 else ED_TX+f'/{i}.DONE.json');e=doc(root,m,er);need(e.get('index')==i,'ED_INDEX');old.proof_valid(m,row,e['proof'])
  if i<928:
   original=legacy_plan['carry'][i];need(e['proof']==doc(root,m,original['done_ref'])and e['proof_origin']==old.origin(legacy_plan,original),'ED_OLD_ORIGIN');origin={'kind':'HISTORICAL_FAILED_ACTION_PROOF','original_action_ref':legacy_plan['failed_action_ref'],'intermediate_failed_action_ref':ref(root,m,f'evidence/actions/{ED}/terminal.json'),'history_record_ref':er,'original_refs':original,'fresh_transfer_performed':False,'original_action_output_membership_claimed':False,'timing_origin':'38CA_HISTORICAL_NOT_CURRENT_TRANSFER'}
  else:
   sr=ref(root,m,ED_TX+f'/{i}.STARTED.json');rr=ref(root,m,ED_TX+f'/{i}.SPOOL_REMOVED.json');need(doc(root,m,sr)==row and doc(root,m,rr)=={'encoded_sha256':e['proof']['verified_encoded_sha256']}and e['proof_origin']=={'kind':'FRESH_CURRENT_ACTION_TRANSFER','fresh_transfer_performed':True,'timing_origin':'CURRENT_ACTION_TRANSFER_ONLY'},'ED_FRESH_HISTORY_JOIN');origin={'kind':'HISTORICAL_FAILED_ACTION_PROOF','original_action_ref':ref(root,m,f'evidence/actions/{ED}/terminal.json'),'history_record_ref':er,'original_refs':{'started_ref':sr,'done_ref':er,'spool_removed_ref':rr},'fresh_transfer_performed':False,'original_action_output_membership_claimed':False,'timing_origin':'ED318_HISTORICAL_NOT_CURRENT_TRANSFER'}
  out.append({'index':i,'proof_ref':er,'origin':origin})
 need(doc(root,m,ref(root,m,ED_TX+'/1049.STARTED.json'))==source['rows'][1049],'ED_UNRESOLVED_ROW');return out

def outer(root,m,g,old):
 pr=ref(root,m,ED_PLAN);rr=ref(root,m,ED_REVIEW);need(pr['sha256']==ED_PLAN_SHA and rr['sha256']==ED_REVIEW_SHA,'ED_PLAN_REVIEW_PIN');legacy=doc(root,m,pr);need(legacy==old.outer(root,m,g),'LEGACY_OUTER_UNCHANGED');tr,sr=ed_action(root,m,old,pr,rr);source=doc(root,m,legacy['source_plan_ref']);audit=ref(root,m,AUDIT);need(audit['sha256']==AUDIT_SHA,'AUDIT_PIN');failure=ref(root,m,ED_TX+'/FAILED.json');need(doc(root,m,failure)=={'status':'FAILED_KEEP_OLD_AND_NEW_SPOOLS_ALL_ORIGINALS_NO_RETRY','error_type':'ConnectionClosedError'},'ED_TX_FAILED');need(doc(root,m,ref(root,m,ED_TX+'/INTENT.json'))=={'operation':'EXACT_MAIN38CA_CONTINUATION_ONLY','outer_plan':legacy,'review':doc(root,m,rr)},'ED_INTENT');need(m.safe(root,SPOOL['path']).stat().st_size==SPOOL['bytes'],'ED_SPOOL_SIZE')
 return {'schema':'EXACT_TWO_FAILURE_MAIN_BOUNDED_OUTER_V2','tool_ref':m.reference(root,Path(__file__).resolve()),'operations_ref':ref(root,m,str((HERE/'operations.py').relative_to(root))),'legacy_ref':ref(root,m,LEGACY),'legacy_plan_ref':pr,'legacy_review_ref':rr,'ed_failed_ref':tr,'ed_started_ref':sr,'ed_failure_ref':failure,'audit_ref':audit,'preserved_ed_spool_ref':SPOOL,'source_plan_ref':legacy['source_plan_ref'],'historical':historical(root,m,old,legacy,source),'historical_count':1049,'fresh_count':594,'total':1643,'limits':{'put_per_object':3,'get_per_object':3,'total_s3_object_operations':MAX_OPERATIONS,'sdk_retries':0},'not_approval':True}

def check(root,m,g,old,plan,full):
 need(plan==outer(root,m,g,old),'EXACT_V2_OUTER');legacy=doc(root,m,plan['legacy_plan_ref']);m.checked(root,plan['preserved_ed_spool_ref']);old.check(root,m,g,legacy,False);source=doc(root,m,plan['source_plan_ref'])
 if full:g.validate_source_plan(root,m,source);need(m.source_authority(root)==source['source_freeze_sha256'],'CURRENT_SOURCE');m.protected(root,source['protected_refs'],source['ack_relative']);g.quiet_batched([m.safe(root,r['path'])for r in source['rows']])
 return source

def new_tx(root,m,name):
 need(str(Path(name).parent)==TX,'NEW_TX_NAMESPACE');p=m.safe(root,name);p.mkdir(parents=True,exist_ok=False);m.fsync(p.parent);return p

def fresh_valid(m,row,p):
 need(p.get('status')in ('PUT_UNKNOWN_OBJECT_FULL_GET_VERIFIED','CONDITIONAL_PUT_OR_EXISTING_OBJECT_FULL_GET_VERIFIED'),'BOUNDED_PROOF_STATUS');r=p['restore'];need(r.get('status')=='FULL_GET_GZIP_AND_ORIGINAL_SHA256_VERIFIED'and r.get('verified_original_bytes')==row['bytes']and r.get('verified_original_sha256')==row['sha256']and r.get('single_member_eof_crc_valid')is True and r.get('request_id'),'FRESH_GET_RESTORE');n=r.get('verified_encoded_bytes');h=r.get('verified_encoded_sha256');need(type(n)is int and 0<n<=m.MAX_OBJECT+1024**2 and isinstance(h,str)and re.fullmatch('[0-9a-f]{64}',h),'ENCODED_PROOF_IDENTITY');need(r['remote']=={'bucket':m.BUCKET,'key':m.PREFIX+'gzip-v1/'+row['sha256']+'/'+h+'.gz','bytes':n,'sha256':h},'FRESH_REMOTE');need(p['path']==row['path']and p['encoding']['bytes']==n and p['encoding']['sha256']==h and p['encoding']['original_bytes']==row['bytes']and p['encoding']['original_sha256']==row['sha256'],'FRESH_ENCODING');need(1<=p['put_attempts']<=3 and 1<=p['get_attempts']<=3 and p.get('sdk_retry_policy')=='DISABLED_DELIBERATE_HOST_RECOVERY_ONLY','PER_OBJECT_LIMITS')
 if p['status']=='PUT_UNKNOWN_OBJECT_FULL_GET_VERIFIED':need(p['put'].get('status')=='PUT_EXECUTION_UNKNOWN'and p['put'].get('request_id')is None,'UNKNOWN_PUT_NO_FABRICATED_ID')
 else:need(p['put'].get('request_id')and p['put'].get('status')in ('CONDITIONAL_PUT_HTTP200','EXISTING_OBJECT_412_REQUIRES_FRESH_FULL_GET'),'KNOWN_PUT_BRANCH')

def preserve(root,plan,review,txname):
 m,g,old,ops=deps(root);need(review=={'status':'ROOT_APPROVED_EXACT_MAIN_TWO_FAILURE_BOUNDED_PRESERVE','outer_plan_sha256':m.sha(enc(plan)),'tool_ref':m.reference(root,Path(__file__).resolve())},'NEW_V2_PRESERVE_REVIEW')
 with m.native_lock(root):
  source=check(root,m,g,old,plan,True);tx=new_tx(root,m,txname);m.create(tx/'INTENT.json',{'operation':'BOUNDED_TWO_FAILURE_MAIN_PRESERVE','outer_plan':plan,'review':review});proofs=[];budget=ops.Budget(MAX_OPERATIONS)
  try:
   for item in plan['historical']:
    historical_entry=doc(root,m,item['proof_ref']);e={'index':item['index'],'proof':historical_entry['proof'],'proof_origin':item['origin']};m.create(tx/f"{item['index']}.CARRY.json",e);proofs.append(e)
   m.create(tx/'IDENTITY.STARTED.json',{'operation':'NATIVE_CLIENTS_AND_STS_ACCOUNT_CHECK','s3_object_budget_consumed':False});s3,identity=m.clients();need(identity.get('account')==m.ACCOUNT,'ACCOUNT');m.create(tx/'IDENTITY.OUTCOME.json',{'status':'SUCCEEDED','identity':identity,'request_id_available':bool(identity.get('request_id')),'s3_object_budget_consumed':False})
   for i in range(1049,1643):
    row=source['rows'][i];p=m.safe(root,row['path']);m.protected(root,source['protected_refs'],source['ack_relative']);m.quiet([p]);need(g.identity_equal(m.metadata(p),row['stat']),'ORIGINAL_STAT');m.create(tx/f'{i}.STARTED.json',row);spool=tx/f'{i}.gz';encoding=g.compress_one(root,m,row,spool);remote={'bucket':m.BUCKET,'key':m.PREFIX+'gzip-v1/'+row['sha256']+'/'+encoding['sha256']+'.gz','bytes':encoding['bytes'],'sha256':encoding['sha256']};proof=ops.transfer(s3,m,g,old,row,spool,remote,i,tx,root,budget);need(g.identity_equal(m.metadata(p),row['stat'])and digest(p)==row['sha256']and g.identity_equal(m.metadata(p),row['stat']),'POST_GET_ORIGINAL');need(spool.stat().st_size==encoding['bytes']and digest(spool)==encoding['sha256'],'POST_GET_SPOOL');proof.update(path=row['path'],encoding=encoding,metric_scope='CURRENT_HOST_BACKUP_NOT_QUERY_TIMING');fresh_valid(m,row,proof);entry={'index':i,'proof':proof,'proof_origin':{'kind':'FRESH_BOUNDED_HOST_TRANSFER','fresh_transfer_performed':True,'timing_origin':'CURRENT_EXPLICIT_S3_ATTEMPTS_ONLY'}};m.create(tx/f'{i}.DONE.json',entry);proofs.append(entry);spool.unlink();m.fsync(tx);m.create(tx/f'{i}.SPOOL_REMOVED.json',{'encoded_sha256':encoding['sha256']})
   check(root,m,g,old,plan,False);m.protected(root,source['protected_refs'],source['ack_relative']);need(m.source_authority(root)==source['source_freeze_sha256'],'POST_SOURCE');m.create(tx/'TERMINAL.json',{'status':SUCCESS,'total':1643,'historical_count':1049,'fresh_count':594,'s3_object_operations':budget.used,'maximum_s3_object_operations':MAX_OPERATIONS,'outer_plan_sha256':m.sha(enc(plan)),'proofs':proofs,'aws_identity':identity});return SUCCESS
  except BaseException as error:
   m.create(tx/'FAILED.json',{'status':'FAILED_ALL_PRIOR_PROOFS_AND_SPOOLS_ORIGINALS_RETAINED','error_type':type(error).__name__,'s3_object_operations':budget.used})
   if not(tx/'IDENTITY.OUTCOME.json').exists()and(tx/'IDENTITY.STARTED.json').exists():m.create(tx/'IDENTITY.OUTCOME.json',{'status':'FAILED','error_type':type(error).__name__,'request_id':None,'request_id_available':False})
   if isinstance(error,Exception):raise old.ContinuationFailure(type(error).__name__)from None
   raise

def command(root,pr,rr,tx,python):return[python,str(Path(__file__).resolve()),'--root',str(root),'--plan-ref',enc(pr).decode().strip(),'--review-ref',enc(rr).decode().strip(),'--preserve','--transaction-relative',tx]
def inputs(root,plan,pr,rr):return[{'path':str(Path(__file__).resolve()),'sha256':digest(Path(__file__))},{'path':str(HERE/'operations.py'),'sha256':OPS_SHA},{'path':str(root/pr['path']),'sha256':pr['sha256']},{'path':str(root/rr['path']),'sha256':rr['sha256']},{'path':str(root/plan['source_plan_ref']['path']),'sha256':plan['source_plan_ref']['sha256']}]

def validate_operations(root,m,entry,outputs,transaction=None):
 p=entry['proof'];records=[];counts={'PUT':0,'GET':0};globals=[]
 for pair in p['operation_refs']:
  need(set(pair)=={'started_ref','outcome_ref'},'OP_PAIR');need(pair['started_ref']in outputs and pair['outcome_ref']in outputs,'GENUINE_OP_OUTPUTS');s=doc(root,m,pair['started_ref']);o=doc(root,m,pair['outcome_ref']);op=s['operation'];
  if transaction is not None:
   need(pair['started_ref']['path']==transaction+f"/{entry['index']}.{op}.{s['attempt']}.STARTED.json"and pair['outcome_ref']['path']==transaction+f"/{entry['index']}.{op}.{s['attempt']}.OUTCOME.json",'EXACT_OPERATION_PATH')
  need(op in counts and o['operation']==op and s['index']==o['index']==entry['index']and s['attempt']==o['attempt']==counts[op]+1 and s['global_operation']==o['global_operation']and s['remote']==p['restore']['remote']and s['sdk_automatic_retries_allowed']==0 and type(s['started_utc_ns'])is int and s['started_utc_ns']>0,'OP_STARTED_JOIN');counts[op]+=1;need(counts[op]<=3 and type(o.get('elapsed_ns'))is int and o['elapsed_ns']>=0 and o.get('status')in ('SUCCEEDED','FAILED')and o.get('request_id_available')==bool(o.get('request_id')),'OP_OUTCOME');need(o.get('sdk_retry_attempts')in(None,0),'NO_OBSERVED_SDK_RETRY');
  if op=='GET':need(o.get('get_observation',{}).get('sdk_retry_attempts')in(None,0),'NO_OBSERVED_GET_SDK_RETRY')
  globals.append(o['global_operation']);records.append(o)
 need(records and records[0]['operation']=='PUT','FIRST_OPERATION_PUT')
 for position,record in enumerate(records):
  if record['operation']=='PUT'and position:
   previous=records[position-1];need(previous['operation']=='GET'and previous['status']=='FAILED'and previous['http_status']==404,'REPEATED_PUT_ONLY_AFTER404')
  if record['operation']=='GET'and position<len(records)-1:need(record['status']=='FAILED','NO_OPERATIONS_AFTER_GET_SUCCESS')
 need(counts=={'PUT':p['put_attempts'],'GET':p['get_attempts']}and records and records[-1]['operation']=='GET'and records[-1]['status']=='SUCCEEDED','COMPLETE_OP_VECTOR');gets=[x for x in records if x['operation']=='GET'];puts=[x for x in records if x['operation']=='PUT'];last=gets[-1];obs=last.get('get_observation',{});need(last['request_id']==p['restore']['request_id']and obs.get('request_id')==last['request_id']and obs.get('http_status')==200 and obs.get('sdk_retry_attempts')==0 and obs.get('bytes_returned')==p['restore']['verified_encoded_bytes']and obs.get('close_attempted')is True and obs.get('close_completed')is True and obs.get('close_error_type')is None,'FINAL_GET_OBSERVATION');put=puts[-1]
 if p['status']=='PUT_UNKNOWN_OBJECT_FULL_GET_VERIFIED':need(put['status']=='FAILED'and p['put']=={'status':'PUT_EXECUTION_UNKNOWN','request_id':None,'error_type':put['error_type']},'UNKNOWN_PUT_OPERATION')
 else:
  po=put.get('put_observation',{});need(put['status']=='SUCCEEDED'and put['put_result']==p['put']and put['request_id']==p['put']['request_id']and po.get('request_id')==put['request_id']and po.get('http_status')==put.get('http_status')and po.get('http_status')in(200,412)and po.get('sdk_retry_attempts')==put.get('sdk_retry_attempts')==0,'KNOWN_PUT_OPERATION')
 return globals

def validate_complete(root,m,g,old,plan,pref,review):
 need(review.get('status')=='ROOT_APPROVED_EXACT_MAIN_TWO_FAILURE_BOUNDED_RECLAIM'and review.get('tool_ref')==m.reference(root,Path(__file__).resolve())and review.get('outer_plan_sha256')==m.sha(enc(plan))and review.get('preservation_terminal_ref')==pref,'NEW_V2_RECLAIM_REVIEW');pr=review['plan_ref'];rr=review['preserve_review_ref'];need(doc(root,m,pr)==plan,'PLAN_REF');source=check(root,m,g,old,plan,False);preserve_review=doc(root,m,rr);need(preserve_review=={'status':'ROOT_APPROVED_EXACT_MAIN_TWO_FAILURE_BOUNDED_PRESERVE','outer_plan_sha256':m.sha(enc(plan)),'tool_ref':m.reference(root,Path(__file__).resolve())},'PRESERVE_ROOT_REVIEW');ar=review['preservation_action_terminal_ref'];t=doc(root,m,ar);aid=t.get('action_id','');need(re.fullmatch('[0-9a-f]{32}',aid)and ar['path']==f'evidence/actions/{aid}/terminal.json','CURRENT_ACTION_PATH');s=doc(root,m,ref(root,m,f'evidence/actions/{aid}/started.json'));need(t.get('status')=='SUCCEEDED'and t.get('exit_code')==0 and t.get('schema_version')==3 and t.get('operation')=='engineering-command'and t.get('cwd')==str(root)and s.get('status')=='STARTED'and all(s[k]==t[k]for k in ('schema_version','action_id','operation','cwd','argv','inputs','started_utc_ns'))and type(t.get('completed_utc_ns'))is int and t['completed_utc_ns']>=t['started_utc_ns'],'CURRENT_NATIVE_ACTION');tx=str(Path(pref['path']).parent);need(str(Path(tx).parent)==TX and t['argv']==command(root,pr,rr,tx,t['argv'][0])and t['inputs']==inputs(root,plan,pr,rr)and pref in t.get('outputs',[]),'CURRENT_EXACT_AUTHORITY');terminal=doc(root,m,pref);need(terminal.get('status')==SUCCESS and terminal.get('total')==1643 and terminal.get('historical_count')==1049 and terminal.get('fresh_count')==594 and terminal.get('maximum_s3_object_operations')==MAX_OPERATIONS and len(terminal.get('proofs',[]))==1643 and terminal.get('outer_plan_sha256')==m.sha(enc(plan))and terminal.get('aws_identity',{}).get('account')==m.ACCOUNT,'COMPLETE_VECTOR');need(doc(root,m,ref(root,m,tx+'/INTENT.json'))=={'operation':'BOUNDED_TWO_FAILURE_MAIN_PRESERVE','outer_plan':plan,'review':preserve_review},'CURRENT_INTENT');globals=[]
 for i,(row,e)in enumerate(zip(source['rows'],terminal['proofs'])):
  need(e.get('index')==i,'ORDERED_ENTRY')
  if i<1049:
   item=plan['historical'][i];need(e['proof_origin']==item['origin']and e['proof']==doc(root,m,item['proof_ref'])['proof'],'HISTORICAL_ORIGIN_PROOF');old.proof_valid(m,row,e['proof']);values=[(f'{i}.CARRY.json',e)]
  else:
   need(e['proof_origin']=={'kind':'FRESH_BOUNDED_HOST_TRANSFER','fresh_transfer_performed':True,'timing_origin':'CURRENT_EXPLICIT_S3_ATTEMPTS_ONLY'},'CURRENT_FRESH_ORIGIN');fresh_valid(m,row,e['proof']);globals.extend(validate_operations(root,m,e,t['outputs'],tx));values=[(f'{i}.STARTED.json',row),(f'{i}.DONE.json',e),(f'{i}.SPOOL_REMOVED.json',{'encoded_sha256':e['proof']['encoding']['sha256']})]
  for name,value in values:
   r=ref(root,m,tx+'/'+name);need(r in t['outputs']and doc(root,m,r)==value,'CURRENT_PERFILE_OUTPUT')
 need(globals==list(range(1,len(globals)+1))and len(globals)==terminal['s3_object_operations']<=MAX_OPERATIONS,'GLOBAL_S3_OPERATION_VECTOR')
 for name in ('IDENTITY.STARTED.json','IDENTITY.OUTCOME.json'):
  r=ref(root,m,tx+'/'+name);need(r in t['outputs'],'IDENTITY_ACTION_OUTPUT')
 need(doc(root,m,ref(root,m,tx+'/IDENTITY.OUTCOME.json'))=={'status':'SUCCEEDED','identity':terminal['aws_identity'],'request_id_available':bool(terminal['aws_identity'].get('request_id')),'s3_object_budget_consumed':False},'IDENTITY_JOIN');return source

def reclaim(root,plan,pref,review,txname):
 m,g,old,ops=deps(root);validate_complete(root,m,g,old,plan,pref,review)
 with m.native_lock(root):
  source=check(root,m,g,old,plan,True);tx=new_tx(root,m,txname);m.create(tx/'INTENT.json',{'operation':'ROOT_REVIEWED_BOUNDED_MAIN1643_RECLAIM','review':review,'preservation_terminal_ref':pref})
  try:
   for i,row in enumerate(source['rows']):
    p=m.safe(root,row['path']);m.protected(root,source['protected_refs'],source['ack_relative']);m.quiet([p]);need(g.identity_equal(m.metadata(p),row['stat'])and digest(p)==row['sha256']and g.identity_equal(m.metadata(p),row['stat']),'RECLAIM_ORIGINAL');m.create(tx/f'{i}.STARTED.json',row);m.quiet([p]);need(g.identity_equal(m.metadata(p),row['stat']),'IMMEDIATE_RECLAIM_STAT');p.unlink();m.fsync(p.parent);m.create(tx/f'{i}.DONE.json',{'path':row['path'],'status':'COMPLETE_ORIGIN_AND_OPERATION_PROVEN_CACHE_RECLAIMED'})
   check(root,m,g,old,plan,False);m.protected(root,source['protected_refs'],source['ack_relative']);need(m.source_authority(root)==source['source_freeze_sha256'],'POST_SOURCE');m.create(tx/'TERMINAL.json',{'status':'ALL1643_CACHE_RECLAIMED_OLD_SPOOLS_RETAINED'})
  except BaseException as error:m.create(tx/'FAILED.json',{'status':'PARTIAL_RECLAIM_MANUAL_RECONCILIATION','error_type':type(error).__name__});raise

def main():
 p=argparse.ArgumentParser(description=__doc__);p.add_argument('--root',type=Path,default=ROOT);p.add_argument('--prepare-plan');p.add_argument('--plan-ref');p.add_argument('--review-ref');p.add_argument('--preservation-ref');p.add_argument('--transaction-relative');f=p.add_mutually_exclusive_group();f.add_argument('--preserve',action='store_true');f.add_argument('--reclaim',action='store_true');a=p.parse_args();m,g,old,ops=deps(a.root);root=m.rootpath(a.root)
 if a.prepare_plan:
  need(not a.plan_ref and not a.preserve and not a.reclaim,'PREPARE_ONLY');out=m.safe(root,a.prepare_plan);need(out.parent==HERE and not out.exists(),'NEW_OUTER');m.create(out,outer(root,m,g,old));print(json.dumps(m.reference(root,out)));return
 need(a.plan_ref,'PLAN_REQUIRED');pr=json.loads(a.plan_ref);plan=doc(root,m,pr)
 if not a.preserve and not a.reclaim:check(root,m,g,old,plan,False);print('BOUND_HISTORY_AND_SPOOLS_CHECKED_NOT_ADMISSION');return
 need(a.review_ref and a.transaction_relative,'NEW_REVIEW_TX');rr=json.loads(a.review_ref);review=doc(root,m,rr);sys.path.insert(0,str(root/'python'));from actions import run_action
 if a.preserve:
  argv=command(root,pr,rr,a.transaction_relative,sys.executable);ins=[Path(x['path'])for x in inputs(root,plan,pr,rr)]
  def callback(directory):return {'status':preserve(root,plan,review,a.transaction_relative),'artifact_paths':list((root/a.transaction_relative).glob('*.json'))}
 else:
  need(a.preservation_ref,'COMPLETE_PROOF_REQUIRED');pref=json.loads(a.preservation_ref);argv=[sys.executable,str(Path(__file__).resolve()),*sys.argv[1:]];ins=[Path(__file__).resolve(),HERE/'operations.py',root/pr['path'],root/rr['path'],root/pref['path']]
  def callback(directory):
   reclaim(root,plan,pref,review,a.transaction_relative);return {'status':'RECLAIM_COMPLETE','artifact_paths':list((root/a.transaction_relative).glob('*.json'))}
 receipt=run_action(root,'engineering-command',argv,callback,inputs=ins,why='Exact1049 historical/594 bounded fresh S3 maintenance only, no Lambda/query retry.');print(json.dumps({'action_id':receipt['action_id'],'status':receipt['status']}))
if __name__=='__main__':main()
