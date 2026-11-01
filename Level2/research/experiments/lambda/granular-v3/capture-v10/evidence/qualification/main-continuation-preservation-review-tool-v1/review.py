"""Terminal-dependent local MAIN continuation review; no fabricated reclaim review."""
import hashlib,importlib.util,json,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[3]
AID='ed318fa068e946a18b868c20b83ba723'
TX='evidence/qualification/compiler-cache-gzip-continuation-transactions/actual-preserve-v1-1'
TOOL='evidence/qualification/compiler-cache-gzip-continuation-candidate-v1/continue_cache.py'
SHA='c206647c5b8dad5f1a59ab34119523e535a668509d31f9bc73d05942875dade9'
def need(v,c):
 if not v:raise ValueError(c)
def main():
 terminal=ROOT/f'evidence/actions/{AID}/terminal.json';need(terminal.is_file()and not terminal.is_symlink(),'AWAIT_GENUINE_NATIVE_TERMINAL')
 p=ROOT/TOOL;need(hashlib.sha256(p.read_bytes()).hexdigest()==SHA,'TOOL_PIN');sys.dont_write_bytecode=True;s=importlib.util.spec_from_file_location('exact_main_continuation_review',p);c=importlib.util.module_from_spec(s);s.loader.exec_module(c);m,g=c.deps(ROOT)
 def doc(path):return c.doc(ROOT,m,c.ref(ROOT,m,path))
 t=doc(f'evidence/actions/{AID}/terminal.json');started=doc(f'evidence/actions/{AID}/started.json')
 need(t['action_id']==AID and t['schema_version']==3 and t['operation']=='engineering-command'and t['cwd']==str(ROOT)and t['status']=='SUCCEEDED'and t['exit_code']==0,'NATIVE_SUCCESS')
 need(started['status']=='STARTED'and all(t[k]==started[k]for k in ('action_id','schema_version','operation','cwd','argv','inputs','started_utc_ns'))and type(t['completed_utc_ns'])is int and t['completed_utc_ns']>=t['started_utc_ns'],'STARTED_JOIN')
 pr=json.loads(t['argv'][t['argv'].index('--plan-ref')+1]);rr=json.loads(t['argv'][t['argv'].index('--review-ref')+1]);need(pr['sha256']=='ba02bc2c6bbec849219b543aa46e141bf7bbff23d86273e191cdd6dd211601b6','EXACT_ACTUAL_OUTER')
 need(rr['sha256']=='6c96b6eef82dccb95accfc2aaa4bbced26d4c45b19dce43208d57269773e8076','EXACT_ACTUAL_PRESERVE_REVIEW');plan=c.doc(ROOT,m,pr);review=c.doc(ROOT,m,rr);need(review=={'status':'ROOT_APPROVED_EXACT_MAIN38CA_CONTINUATION_PRESERVE','outer_plan_sha256':m.sha(c.encoded(plan)),'tool_ref':m.reference(ROOT,p)},'ACTUAL_PRESERVE_REVIEW')
 need(t['argv']==c.command(ROOT,pr,rr,TX,t['argv'][0])and t['inputs']==c.action_inputs(ROOT,plan,pr,rr),'EXACT_COMMAND_INPUTS')
 source=c.check(ROOT,m,g,plan,False) # Includes FULL443974B old-spool SHA, not selected original bodies.
 need(len({x['path']for x in t['outputs']})==len(t['outputs']),'DUPLICATE_OUTPUT')
 for ref in t['outputs']:m.checked(ROOT,ref)
 def output(name):
  ref=c.ref(ROOT,m,TX+'/'+name);need(ref in t['outputs'],'OUTPUT_MEMBERSHIP');return c.doc(ROOT,m,ref)
 terminal=output('TERMINAL.json');need(terminal['status']==c.SUCCESS and terminal['total']==1643 and terminal['historical_count']==928 and terminal['fresh_count']==715 and len(terminal['proofs'])==1643 and terminal['outer_plan_sha256']==m.sha(c.encoded(plan)),'FULL_VECTOR')
 need(output('INTENT.json')=={'operation':'EXACT_MAIN38CA_CONTINUATION_ONLY','outer_plan':plan,'review':review},'INTENT')
 need(output('AWS_IDENTITY.json')==terminal['aws_identity']and terminal['aws_identity']['account']==m.ACCOUNT,'ACCOUNT')
 need(not(ROOT/TX/'FAILED.json').exists(),'FAILED_MARKER')
 for i,(row,entry)in enumerate(zip(source['rows'],terminal['proofs'])):
  need(entry['index']==i,'INDEX');c.proof_valid(m,row,entry['proof'])
  if i<928:
   carry=plan['carry'][i];need(entry['proof_origin']==c.origin(plan,carry)and entry['proof']==c.doc(ROOT,m,carry['done_ref'])and output(f'{i}.CARRY.json')==entry,'HISTORICAL_ORIGIN')
  else:
   need(entry['proof_origin']=={'kind':'FRESH_CURRENT_ACTION_TRANSFER','fresh_transfer_performed':True,'timing_origin':'CURRENT_ACTION_TRANSFER_ONLY'},'FRESH_ORIGIN')
   need(output(f'{i}.STARTED.json')==row and output(f'{i}.DONE.json')==entry and output(f'{i}.SPOOL_REMOVED.json')=={'encoded_sha256':entry['proof']['verified_encoded_sha256']}and not(ROOT/TX/f'{i}.gz').exists(),'FRESH_OUTPUTS')
  need(g.identity_equal(m.metadata(m.safe(ROOT,row['path'])),row['stat']),'CURRENT_ORIGINAL_STAT')
 m.protected(ROOT,source['protected_refs'],source['ack_relative'])
 print(json.dumps({'status':'BOUNDED_MAIN_CONTINUATION_REVIEW_PASS_NOT_RECLAIM_APPROVAL','total':1643,'historical':928,'fresh':715,'protected_refs':len(source['protected_refs']),'old_spool_sha_checked':True,'selected_original_body_rehash':False,'duplicate_get':False,'source_full_kernel_repeated':False},sort_keys=True))
if __name__=='__main__':main()
