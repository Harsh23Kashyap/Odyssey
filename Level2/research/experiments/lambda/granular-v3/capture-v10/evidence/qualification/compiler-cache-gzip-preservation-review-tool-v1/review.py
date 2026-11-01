"""Terminal-dependent local receipt review; no SDK, locks, source-body rehash or approval."""
import hashlib,importlib.util,json,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[3]
TOOL='evidence/qualification/compiler-cache-gzip-s3-preservation-candidate-v3/gzip_cache.py'
SHA='3457956a55993642e443ecf59bf96400d8c07d8cf9562baeeccec4fc599e6ede'
AID='38ca657f7112491593afa7d4948e2d67'
TX='evidence/qualification/compiler-cache-gzip-s3-transactions/actual-preserve-v3-1'
def need(v,c):
 if not v:raise ValueError(c)
def main():
 # Fail before importing any operational helper if genuine native terminal is absent.
 terminal=ROOT/f'evidence/actions/{AID}/terminal.json'
 need(terminal.is_file() and not terminal.is_symlink(),'AWAIT_GENUINE_NATIVE_TERMINAL')
 p=ROOT/TOOL;need(hashlib.sha256(p.read_bytes()).hexdigest()==SHA,'FROZEN_TOOL_PIN')
 spec=importlib.util.spec_from_file_location('frozen_gzip_reviewed',p);g=importlib.util.module_from_spec(spec);spec.loader.exec_module(g)
 m=g.load_base(ROOT)
 def read(path):return g.checked_json(ROOT,m,m.reference(ROOT,m.safe(ROOT,path)))
 a=read(f'evidence/actions/{AID}/terminal.json');s=read(f'evidence/actions/{AID}/started.json')
 need(a['status']=='SUCCEEDED' and a['exit_code']==0 and a['schema_version']==3 and a['operation']=='engineering-command' and a['cwd']==str(ROOT),'NATIVE_SUCCESS')
 need(s['status']=='STARTED' and all(a[k]==s[k] for k in ('schema_version','action_id','operation','argv','cwd','inputs','started_utc_ns')) and a['completed_utc_ns']>=a['started_utc_ns'],'STARTED_JOIN')
 pr=json.loads(a['argv'][a['argv'].index('--plan-ref')+1]);doc=g.checked_json(ROOT,m,pr)
 need(a['argv']==g.argv(ROOT,pr,TX,a['argv'][0]),'EXACT_RECORDED_COMMAND')
 need(a['inputs']==[{'path':str(p),'sha256':SHA},{'path':str(ROOT/pr['path']),'sha256':pr['sha256']}],'NATIVE_INPUTS')
 source=g.source_document(ROOT,m,doc,False)
 # Reuse frozen source/outer-plan pin resolver, but do not forge a reclaim review.
 outputs=a['outputs'];need(len({x['path'] for x in outputs})==len(outputs),'DUPLICATE_OUTPUT')
 for ref in outputs:m.checked(ROOT,ref)
 def output(name):
  path=TX+'/'+name;ref=m.reference(ROOT,m.safe(ROOT,path));need(ref in outputs,'MISSING_NATIVE_OUTPUT');return g.checked_json(ROOT,m,ref)
 proof=output('TERMINAL.json');need(proof['status']==g.SUCCESS and proof['files']==1643 and len(proof['proofs'])==1643 and proof['outer_plan_sha256']==m.sha(g.encode(doc)),'FULL_TERMINAL')
 need(output('INTENT.json')=={'operation':'EXACT_MAIN_GZIP_PRESERVE_ONLY_NEVER_UNLINK_ORIGINAL','outer_plan':doc},'INTENT')
 need(output('AWS_IDENTITY.json')==proof['aws_identity'] and proof['aws_identity']['account']==m.ACCOUNT,'OWNER')
 need(not (ROOT/TX/'FAILED.json').exists(),'FAILED_MARKER')
 for i,(row,q) in enumerate(zip(source['rows'],proof['proofs'])):
  need(output(f'{i}.STARTED.json')==row and output(f'{i}.DONE.json')==q,'ROW_OUTPUT_JOIN')
  need(q['path']==row['path'] and q['status']=='FULL_GET_GZIP_AND_ORIGINAL_SHA256_VERIFIED' and q['verified_original_bytes']==row['bytes'] and q['verified_original_sha256']==row['sha256'] and q['single_member_eof_crc_valid'] is True and q['request_id'],'DECODED_GET')
  need(q['remote']=={'bucket':m.BUCKET,'key':m.PREFIX+'gzip-v1/'+row['sha256']+'/'+q['verified_encoded_sha256']+'.gz','bytes':q['verified_encoded_bytes'],'sha256':q['verified_encoded_sha256']} and 0<q['verified_encoded_bytes']<=m.MAX_OBJECT+g.B,'ENCODED_GET')
  need(q['encoding']['sha256']==q['verified_encoded_sha256'] and q['encoding']['bytes']==q['verified_encoded_bytes'] and q['put']['status'] in ('CONDITIONAL_PUT_HTTP200','EXISTING_OBJECT_412_REQUIRES_FRESH_FULL_GET') and q['put']['request_id'],'PUT_ENCODING_JOIN')
  need(output(f'{i}.SPOOL_REMOVED.json')=={'status':'OWN_ENCODED_SPOOL_REMOVED_AFTER_FULL_GET_PROOF','encoded_sha256':q['verified_encoded_sha256']} and not (ROOT/TX/f'{i}.gz').exists(),'SPOOL_CLEANUP')
  need(g.identity_equal(m.metadata(m.safe(ROOT,row['path'])),row['stat']),'CURRENT_LOCAL_STAT')
 m.protected(ROOT,source['protected_refs'],source['ack_relative'])
 print(json.dumps({'status':'BOUNDED_LOCAL_RECEIPT_REVIEW_PASS_NOT_RECLAIM_APPROVAL','action_id':AID,'files':1643,'protected_refs':len(source['protected_refs']),'no_duplicate_get':True,'selected_body_rehash':False,'source_authority_full_revalidation':False},sort_keys=True))
if __name__=='__main__':main()
