"""Terminal-dependent local147 review, no SDK/lease/body rehash or review fabrication."""
import hashlib,importlib.util,json,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[3]
AID='41a4b7aabc7743c880c967c97376ce7e'
TX='evidence/qualification/additional-147-gzip-s3-transactions/actual-preserve-v2-1'
TOOL='evidence/qualification/additional-147-gzip-s3-preservation-candidate-v2/additional.py'
SHA='de0cc37e9f86c9fe2d4769cdb014bed9bc67490fc048f5ac3026954085172f02'
def need(v,c):
 if not v:raise ValueError(c)
def main():
 terminal=ROOT/f'evidence/actions/{AID}/terminal.json';need(terminal.is_file()and not terminal.is_symlink(),'AWAIT_GENUINE_NATIVE_TERMINAL')
 p=ROOT/TOOL;need(hashlib.sha256(p.read_bytes()).hexdigest()==SHA,'FROZEN_TOOL_PIN');s=importlib.util.spec_from_file_location('exact_additional147_review',p);a=importlib.util.module_from_spec(s);s.loader.exec_module(a);m,g=a.deps(ROOT)
 t=a.native_action(ROOT,m,a.file_ref(ROOT,m,str(terminal.relative_to(ROOT))));need(t['action_id']==AID,'EXACT_ACTION');pr=json.loads(t['argv'][t['argv'].index('--plan-ref')+1]);outer=a.checked(ROOT,m,pr);need(outer==a.outer(ROOT,m,g),'EXACT_OUTER')
 need(t['argv']==a.argv(ROOT,pr,TX,t['argv'][0])and t['inputs']==[{'path':str(p),'sha256':SHA},{'path':str(ROOT/pr['path']),'sha256':pr['sha256']}],'EXACT_ARGV_INPUTS')
 need(len({x['path']for x in t['outputs']})==len(t['outputs']),'DUPLICATE_OUTPUT')
 for ref in t['outputs']:m.checked(ROOT,ref)
 def output(name):
  ref=a.file_ref(ROOT,m,TX+'/'+name);need(ref in t['outputs'],'NATIVE_OUTPUT_MEMBERSHIP');return a.checked(ROOT,m,ref)
 proof=output('TERMINAL.json');need(proof['status']==a.SUCCESS and proof['files']==147 and len(proof['proofs'])==147 and proof['outer_plan_sha256']==m.sha(a.encode(outer)),'FULL_SUCCESS_PROOF')
 need(output('INTENT.json')=={'operation':'EXACT147_PRESERVE_ONLY_ORIGINALS_NEVER_UNLINK','outer_plan':outer},'INTENT')
 need(output('AWS_IDENTITY.json')==proof['aws_identity']and proof['aws_identity']['account']==m.ACCOUNT,'ACCOUNT_IDENTITY')
 need(not(ROOT/TX/'FAILED.json').exists(),'FAILED_MARKER')
 v=a.eligibility(ROOT,m);rows=a.rows_from_manifest(v);protected=a.validate_context(ROOT,m,v,rows)
 for i,(row,q)in enumerate(zip(rows,proof['proofs'])):
  need(output(f'{i}.STARTED.json')==v['selection'][i]and output(f'{i}.DONE.json')==q,'ROW_JOIN')
  need(q['status']=='FULL_GET_GZIP_AND_ORIGINAL_SHA256_VERIFIED'and q['path']==row['path']and q['verified_original_bytes']==row['bytes']and q['verified_original_sha256']==row['sha256']and q['single_member_eof_crc_valid']is True and q['request_id'],'ORIGINAL_GET')
  need(q['remote']=={'bucket':m.BUCKET,'key':m.PREFIX+'gzip-v1/'+row['sha256']+'/'+q['verified_encoded_sha256']+'.gz','bytes':q['verified_encoded_bytes'],'sha256':q['verified_encoded_sha256']}and 0<q['verified_encoded_bytes']<=m.MAX_OBJECT+1024**2,'ENCODED_GET')
  need(q['encoding']['sha256']==q['verified_encoded_sha256']and q['encoding']['bytes']==q['verified_encoded_bytes']and q['encoding']['original_sha256']==row['sha256']and q['encoding']['original_bytes']==row['bytes'],'ENCODING')
  need(q['put']['status']in ('CONDITIONAL_PUT_HTTP200','EXISTING_OBJECT_412_REQUIRES_FRESH_FULL_GET')and q['put']['request_id'],'PUT')
  need(output(f'{i}.SPOOL_REMOVED.json')=={'status':'OWN_SPOOL_REMOVED_AFTER_DURABLE_FULL_GET_PROOF','encoded_sha256':q['verified_encoded_sha256']}and not(ROOT/TX/f'{i}.gz').exists(),'SPOOL_CLEANUP')
  need(g.identity_equal(m.metadata(m.safe(ROOT,row['path'])),row['stat']),'CURRENT_ORIGINAL_STAT')
 print(json.dumps({'status':'BOUNDED147_LOCAL_PROOF_REVIEW_PASS_NOT_RECLAIM_APPROVAL','files':147,'protected_refs':len(protected),'selected_body_rehash':False,'duplicate_get':False,'source_full_kernel_repeated':False},sort_keys=True))
if __name__=='__main__':main()
