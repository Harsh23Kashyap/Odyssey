"""Future complete320d local proof audit; no SDK, lease or reclaim approval."""
import hashlib,importlib.util,json,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[3]
AID='320d64309df042f198873228762ec6a9'
TOOL='evidence/qualification/compiler-cache-gzip-continuation-candidate-v4/continue_cache.py'
SHA='cc736c847db24c2abec551d4beb84768587f182c0f22feaa289c40e36a3c9b80'
def need(v,c):
 if not v:raise ValueError(c)
def vector(terminal,total=1643,historical=1049):
 need(terminal.get('total')==total and terminal.get('historical_count')==historical and terminal.get('fresh_count')==total-historical and len(terminal.get('proofs',[]))==total,'COMPLETE_VECTOR')
 need([x.get('index')for x in terminal['proofs']]==list(range(total)),'ORDERED_VECTOR')
def native(t,s):
 need(t.get('schema_version')==3 and t.get('status')=='SUCCEEDED'and t.get('exit_code')==0 and s.get('status')=='STARTED'and t.get('operation')=='engineering-command','GENUINE_SUCCESS')
 need(all(t[k]==s[k]for k in ('action_id','operation','schema_version','argv','cwd','inputs','started_utc_ns'))and type(t.get('completed_utc_ns'))is int and t['completed_utc_ns']>=t['started_utc_ns'],'STARTED_JOIN')
def main():
 tp=ROOT/f'evidence/actions/{AID}/terminal.json';need(tp.is_file()and not tp.is_symlink(),'AWAIT_GENUINE_TERMINAL')
 # Refuse failure before importing any producer or operational helper.
 t=json.loads(tp.read_bytes());s=json.loads((tp.parent/'started.json').read_bytes());native(t,s)
 p=ROOT/TOOL;need(hashlib.sha256(p.read_bytes()).hexdigest()==SHA,'SOURCE_PIN');sys.dont_write_bytecode=True;spec=importlib.util.spec_from_file_location('bounded_review_v4',p);c=importlib.util.module_from_spec(spec);spec.loader.exec_module(c);m,g,old,ops=c.deps(ROOT)
 def doc(path):return c.doc(ROOT,m,c.ref(ROOT,m,path))
 argv=t['argv'];pr=json.loads(argv[argv.index('--plan-ref')+1]);rr=json.loads(argv[argv.index('--review-ref')+1]);tx=argv[argv.index('--transaction-relative')+1];need(str(Path(tx).parent)==c.TX and t['cwd']==str(ROOT)and t['action_id']==AID,'ACTION_SCOPE')
 need(pr['sha256']=='dc73cce8ed20152cbeb97eb59795e047228ef7c9a231b58a94410f5dce343d37','EXACT_PLAN');plan=c.doc(ROOT,m,pr);review=c.doc(ROOT,m,rr)
 need(review=={'status':'ROOT_APPROVED_EXACT_MAIN_TWO_FAILURE_BOUNDED_PRESERVE','outer_plan_sha256':m.sha(c.enc(plan)),'tool_ref':m.reference(ROOT,p)},'GENUINE_PRESERVE_REVIEW')
 need(argv==c.command(ROOT,pr,rr,tx,argv[0])and t['inputs']==c.inputs(ROOT,plan,pr,rr),'EXACT_ACTION_AUTHORITY')
 source=c.check(ROOT,m,g,old,plan,False) # Explicit old-spool SHA checks; not original-body/source full kernel.
 need(len({r['path']for r in t['outputs']})==len(t['outputs']),'DUPLICATE_OUTPUT')
 for ref in t['outputs']:m.checked(ROOT,ref)
 def output(name):
  ref=c.ref(ROOT,m,tx+'/'+name);need(ref in t['outputs'],'GENUINE_OUTPUT');return c.doc(ROOT,m,ref)
 terminal=output('TERMINAL.json');need(terminal['status']==c.SUCCESS and terminal['outer_plan_sha256']==m.sha(c.enc(plan))and terminal['maximum_s3_object_operations']==c.MAX_OPERATIONS,'TERMINAL_IDENTITY');vector(terminal)
 need(not(ROOT/tx/'FAILED.json').exists(),'FAILED_TRANSACTION')
 need(output('INTENT.json')=={'operation':'BOUNDED_TWO_FAILURE_MAIN_PRESERVE','outer_plan':plan,'review':review},'INTENT')
 need(output('IDENTITY.STARTED.json')=={'operation':'NATIVE_CLIENTS_AND_STS_ACCOUNT_CHECK','s3_object_budget_consumed':False},'IDENTITY_START')
 need(output('IDENTITY.OUTCOME.json')=={'status':'SUCCEEDED','identity':terminal['aws_identity'],'request_id_available':bool(terminal['aws_identity'].get('request_id')),'s3_object_budget_consumed':False}and terminal['aws_identity']['account']==m.ACCOUNT,'IDENTITY_OUTCOME')
 globals=[];unknown=0
 for i,(row,e)in enumerate(zip(source['rows'],terminal['proofs'])):
  if i<1049:
   item=plan['historical'][i];need(e['proof_origin']==item['origin']and e['proof']==c.doc(ROOT,m,item['proof_ref'])['proof']and output(f'{i}.CARRY.json')==e,'HISTORICAL_ORIGIN');old.proof_valid(m,row,e['proof'])
  else:
   need(e['proof_origin']=={'kind':'FRESH_BOUNDED_HOST_TRANSFER','fresh_transfer_performed':True,'timing_origin':'CURRENT_EXPLICIT_S3_ATTEMPTS_ONLY'},'FRESH_ORIGIN');c.fresh_valid(m,row,e['proof']);globals.extend(c.validate_operations(ROOT,m,e,t['outputs'],tx));need(output(f'{i}.STARTED.json')==row and output(f'{i}.DONE.json')==e and output(f'{i}.SPOOL_REMOVED.json')=={'encoded_sha256':e['proof']['encoding']['sha256']}and not(ROOT/tx/f'{i}.gz').exists(),'FRESH_OUTPUTS');unknown+=e['proof']['status']=='PUT_UNKNOWN_OBJECT_FULL_GET_VERIFIED'
  need(g.identity_equal(m.metadata(m.safe(ROOT,row['path'])),row['stat']),'CURRENT_ORIGINAL_STAT')
 need(globals==list(range(1,len(globals)+1))and len(globals)==terminal['s3_object_operations']<=c.MAX_OPERATIONS,'GLOBAL_OPERATION_VECTOR');m.protected(ROOT,source['protected_refs'],source['ack_relative'])
 print(json.dumps({'status':'BOUNDED_COMPLETE_LOCAL_PROOF_AUDIT_NOT_RECLAIM_APPROVAL','total':1643,'historical':1049,'fresh':594,'operations':len(globals),'unknown_put_reconciled':unknown,'protected_refs':len(source['protected_refs']),'old_spool_sha_checked':True,'selected_body_rehash':False,'source_full_kernel_repeated':False,'duplicate_get':False},sort_keys=True))
if __name__=='__main__':main()
