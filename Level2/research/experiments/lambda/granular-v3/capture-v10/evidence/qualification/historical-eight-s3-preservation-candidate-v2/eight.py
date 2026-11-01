"""Exact eight historical compiler intermediates: preserve all, separately reclaim."""
from pathlib import Path
import argparse,base64,hashlib,importlib.util,json,os,sys
HERE=Path(__file__).resolve().parent;ROOT=HERE.parents[2]
BASE='evidence/qualification/compiler-cache-s3-preservation-candidate-v3/cache_s3.py'
BASE_SHA='f208a9fad9c9410d207e1a649ad895d3cddf31cbffedd933c5d073c4d03fca01'
ELIGIBILITY='evidence/qualification/historical-eight-intermediate-eligibility-v1/manifest.json'
ELIGIBILITY_SHA='a6468f13a3a0f6179549feeeacf6945deb4f5c51f813057a9a66c70c846088a1'
ELIGIBILITY_ACTION='4f467817957d4247acd5e4e1b60010fb'
TX='evidence/qualification/historical-eight-s3-transactions'
def need(v,c):
 if not v:raise ValueError(c)
def enc(v):return(json.dumps(v,sort_keys=True,separators=(',',':'),allow_nan=False)+'\n').encode()
def digest(p):
 h=hashlib.sha256()
 with p.open('rb')as f:
  for b in iter(lambda:f.read(1024**2),b''):h.update(b)
 return h.hexdigest()
def base(root):
 p=root/BASE;need(digest(p)==BASE_SHA,'BASE_TOOL_CHANGED');s=importlib.util.spec_from_file_location('frozen_cache_s3_v3',p);m=importlib.util.module_from_spec(s);s.loader.exec_module(m);return m
def expected_stat(row):
 old=dict(row['stat']);need(old.pop('nlink',None)==1,'EXPECTED_SINGLE_LINK');old['mode'] &= 0o7777;return old
def expected_remote(m,row):return {'bucket':m.BUCKET,'key':m.PREFIX+row['sha256'],'bytes':row['stat']['bytes'],'sha256':row['sha256']}
def action_file(root,m,d,name):return m.safe(root,str((d/name).relative_to(root)))
def native_action(root,m,terminal_ref):
 t=json.loads(m.checked(root,terminal_ref));aid=t.get('action_id','');need(len(aid)==32 and all(x in '0123456789abcdef'for x in aid)and terminal_ref['path']=='evidence/actions/'+aid+'/terminal.json','ACTION_SCOPE');d=root/'evidence/actions'/aid;s=json.loads(action_file(root,m,d,'started.json').read_bytes());need(t.get('schema_version')==3 and t.get('status')=='SUCCEEDED'and t.get('exit_code')==0 and t.get('operation')=='engineering-command'and t.get('cwd')==str(root),'ACTUAL_ACTION_SUCCESS');need(all(s.get(k)==t.get(k)for k in ('schema_version','action_id','operation','argv','cwd','started_utc_ns','inputs'))and s.get('status')=='STARTED'and type(t.get('completed_utc_ns'))is int and t['completed_utc_ns']>=t['started_utc_ns'],'ACTION_STARTED_JOIN');return t,d
def manifest(root,m):
 p=m.safe(root,ELIGIBILITY);need(digest(p)==ELIGIBILITY_SHA,'EXACT_ELIGIBILITY_CHANGED');v=json.loads(p.read_bytes());need(v['status']=='EXACT_EIGHT_DIRECT_ACTIVE_NATIVE_CLOSURE_NONOVERLAP_VERIFIED_NOT_RECLAIM_APPROVAL'and len(v['selection'])==8,'ELIGIBILITY_SCOPE');t,d=native_action(root,m,m.reference(root,root/'evidence/actions'/ELIGIBILITY_ACTION/'terminal.json'));ce=json.loads(action_file(root,m,d,'command-exit.json').read_bytes());need(t['argv']==json.loads(action_file(root,m,d,'command-started.json').read_bytes())['argv']==ce['argv']and ce['exit_code']==0,'ELIGIBILITY_COMMAND');need(digest(action_file(root,m,d,'command.stdout.log'))==ce['stdout_sha256']and digest(action_file(root,m,d,'command.stderr.log'))==ce['stderr_sha256'],'ELIGIBILITY_LOG_CHANGED');need(json.loads(action_file(root,m,d,'command.stdout.log').read_bytes())['manifest_ref']==m.reference(root,p),'ELIGIBILITY_OUTPUT_JOIN');return v

def validate_context(root,m,v,protected_refs):
 # Preserve exact source exclusions: current + retained4e/8e freezes/builds,
 # original111 protected refs, and every actual active gate input/output.
 names={r['path']for r in v['selection']};hashes={r['sha256']for r in v['selection']};ids={(r['stat']['dev'],r['stat']['inode'])for r in v['selection']}
 for item in v['source_freeze_checks']:
  doc=json.loads(m.checked(root,item['ref']));need(not any(r['path']in names or r.get('archived_path')in names or r['sha256']in hashes for r in doc['artifacts']),'FROZEN_NATIVE_OVERLAP')
 for reference in v['build_refs']:
  text=m.checked(root,reference).decode();need(not any(x in text for x in names|hashes),'BUILD_ARTIFACT_OVERLAP')
 for item in v['active_gate_checks']:
  m.checked(root,item['gate_ref']);receipt=json.loads(m.checked(root,item['receipt_ref']))
  for ref in receipt.get('inputs',[])+receipt.get('outputs',[]):
   path=Path(ref['path']);path=path if path.is_absolute()else root/path
   need(path not in {root/n for n in names}and ref.get('sha256')not in hashes,'ACTIVE_GATE_BODY_OVERLAP')
 original=json.loads(m.checked(root,v['protected_review_ref']))['protected_refs'];need(len(original)==111 and protected_refs==original,'EXACT_PROTECTED111_REQUIRED');pn,pi=m.protected(root,protected_refs,'evidence/control/stop-resumed.json');need(not{root/n for n in names}&pn and not ids&pi,'PROTECTED_INODE_OR_PATH_OVERLAP')

def validate(root,m,document,bodies=True):
 v=manifest(root,m);need(document.get('schema')=='EXACT_EIGHT_HISTORICAL_INTERMEDIATES_S3_V1'and document.get('eligibility_ref')==m.reference(root,root/ELIGIBILITY)and document.get('base_tool_ref')==m.reference(root,root/BASE)and document.get('tool_ref')==m.reference(root,Path(__file__).resolve()),'PLAN_TOOL_MANIFEST_BINDING');need(document.get('source_freeze_sha256')==v['source_freeze_checks'][0]['ref']['sha256'],'PLAN_SOURCE_IDENTITY');need(document.get('rows')==[dict(row,remote=expected_remote(m,row))for row in v['selection']],'ONLY_EXACT_EIGHT_LITERAL_ROWS');validate_context(root,m,v,document['protected_refs'])
 for row in document['rows']:
  p=m.safe(root,row['path']);st=m.metadata(p);old=row['stat'];need(p.suffix in('.rlib','.rmeta','.o')and p.name!='libsqlparser-2db30e10802f9fb4.rlib'and st['flags']==0,'NONEXEC_LITERAL_SCOPE');need(st==expected_stat(row),'EXACT_FILE_STAT')
  if bodies:need(digest(p)==row['sha256']and m.metadata(p)==st,'EXACT_FILE_BYTES')
 return document['rows']
def prepare(root):
 m=base(root);v=manifest(root,m);refs=json.loads(m.checked(root,v['protected_review_ref']))['protected_refs'];d={'schema':'EXACT_EIGHT_HISTORICAL_INTERMEDIATES_S3_V1','eligibility_ref':m.reference(root,root/ELIGIBILITY),'base_tool_ref':m.reference(root,root/BASE),'tool_ref':m.reference(root,Path(__file__).resolve()),'source_freeze_sha256':v['source_freeze_checks'][0]['ref']['sha256'],'protected_refs':refs,'rows':[dict(row,remote=expected_remote(m,row))for row in v['selection']],'not_reclaim_authority':True};validate(root,m,d);m.quiet([m.safe(root,r['path'])for r in d['rows']]);return d

def transaction(root,m,name):
 need(str(Path(name).parent)==TX,'EXACT_TX_NAMESPACE');p=m.safe(root,name);p.mkdir(parents=True,exist_ok=False);m.fsync(p.parent);return p

def preserve(root,document,txname):
 m=base(root)
 with m.native_lock(root):
  need(m.source_authority(root)==document['source_freeze_sha256'],'SOURCE_CHANGED');rows=validate(root,m,document);m.quiet([m.safe(root,r['path'])for r in rows]);tx=transaction(root,m,txname);m.create(tx/'INTENT.json',{'operation':'EXACT_EIGHT_PRESERVE_ONLY_NEVER_UNLINK','plan':document});proofs=[]
  try:
   s3,identity=m.clients();need(identity.get('account')==m.ACCOUNT,'WRONG_ACCOUNT');m.create(tx/'AWS_IDENTITY.json',identity)
   for i,row in enumerate(rows):
    m.protected(root,document['protected_refs'],'evidence/control/stop-resumed.json');p=m.safe(root,row['path']);m.quiet([p]);before=m.metadata(p);need(before==expected_stat(row)and digest(p)==row['sha256'],'SOURCE_CHANGED_BEFORE_PUT');m.create(tx/f'{i}.STARTED.json',row);checksum=base64.b64encode(bytes.fromhex(row['sha256'])).decode()
    try:
     with p.open('rb')as f:put=s3.put_object(Bucket=m.BUCKET,Key=row['remote']['key'],Body=m.BoundedReader(f),ContentLength=row['stat']['bytes'],ChecksumSHA256=checksum,IfNoneMatch='*',ExpectedBucketOwner=m.ACCOUNT,Metadata={'sha256':row['sha256']})
     need(put.get('ResponseMetadata',{}).get('HTTPStatusCode')==200 and put.get('ResponseMetadata',{}).get('RetryAttempts',0)==0,'PUT_NOT_HTTP200_OR_RETRIED');need(put.get('ChecksumSHA256',checksum)==checksum,'PUT_CHECKSUM')
    except Exception as e:
     response=getattr(e,'response',{});need(response.get('ResponseMetadata',{}).get('HTTPStatusCode')==412,'PUT_FAILURE_OR_AMBIGUITY_NO_RETRY');put={'existing_object_412':True,'request_id':response.get('ResponseMetadata',{}).get('RequestId')}
    proof=m.readback(s3,row['remote']);need(proof.get('request_id'),'GET_REQUEST_ID_REQUIRED');need(m.metadata(p)==before and digest(p)==row['sha256'],'SOURCE_CHANGED_AFTER_GET');proof.update(path=row['path'],put_result=put);m.create(tx/f'{i}.DONE.json',proof);proofs.append(proof)
   m.protected(root,document['protected_refs'],'evidence/control/stop-resumed.json');need(m.source_authority(root)==document['source_freeze_sha256'],'SOURCE_CHANGED');terminal={'status':'EXACT_ALL_EIGHT_PUT_OR_EXISTING_FULL_GET_SHA_VERIFIED_NO_RECLAIM','plan_sha256':m.sha(enc(document)),'proofs':proofs,'files':8,'aws_identity':identity};m.create(tx/'TERMINAL.json',terminal);return terminal
  except BaseException as e:m.create(tx/'FAILED.json',{'status':'PRESERVE_FAILED_NO_RECLAIM_NO_RETRY','error_type':type(e).__name__});raise

def preservation_argv(root,plan_ref,txname,python):return[python,str(Path(__file__).resolve()),'--root',str(root),'--plan-ref',enc(plan_ref).decode().strip(),'--execute-preserve','--transaction-relative',txname]
def proof_authority(root,m,document,pref,review):
 need(review.get('status')=='ROOT_APPROVED_EXACT_EIGHT_S3_PRESERVED_INTERMEDIATE_RECLAIM'and review.get('plan_sha256')==m.sha(enc(document))and review.get('tool_ref')==m.reference(root,Path(__file__).resolve())and review.get('preservation_terminal_ref')==pref,'DISTINCT_EXACT_ROOT_RECLAIM_REVIEW');planref=review['plan_ref'];need(json.loads(m.checked(root,planref))==document,'PLAN_BODY_CHANGED');action,d=native_action(root,m,review['preservation_action_terminal_ref']);need(pref in action.get('outputs',[]),'PRESERVATION_NOT_GENUINE_OUTPUT');need(action.get('inputs')==[{'path':str(Path(__file__).resolve()),'sha256':digest(Path(__file__))},{'path':str(root/planref['path']),'sha256':planref['sha256']}],'PRESERVATION_TOOL_PLAN_INPUTS');txname=str(Path(pref['path']).parent);need(str(Path(txname).parent)==TX and action['argv']==preservation_argv(root,planref,txname,action['argv'][0]),'EXACT_PRESERVE_COMMAND');intent=json.loads(m.checked(root,m.reference(root,root/txname/'INTENT.json')));need(intent=={'operation':'EXACT_EIGHT_PRESERVE_ONLY_NEVER_UNLINK','plan':document},'PRESERVE_INTENT_JOIN');proof=json.loads(m.checked(root,pref));need(proof.get('status')=='EXACT_ALL_EIGHT_PUT_OR_EXISTING_FULL_GET_SHA_VERIFIED_NO_RECLAIM'and proof.get('files')==8 and proof.get('plan_sha256')==m.sha(enc(document))and proof.get('aws_identity',{}).get('account')==m.ACCOUNT and len(proof.get('proofs',[]))==8,'ALL_EIGHT_REMOTE_PROOFS_REQUIRED')
 for i,(row,p)in enumerate(zip(document['rows'],proof['proofs'])):
  for name in (f'{i}.STARTED.json',f'{i}.DONE.json'):
   ref=m.reference(root,m.safe(root,str(Path(txname)/name)));need(ref in action.get('outputs',[]),'PER_FILE_NOT_ACTION_OUTPUT')
  need(p.get('path')==row['path']and p.get('remote')==row['remote']and p.get('status')=='FULL_GET_SHA256_VERIFIED'and p.get('verified_sha256')==row['sha256']and p.get('verified_bytes')==row['stat']['bytes']and p.get('request_id'),'FULL_GET_PROOF_JOIN');need(json.loads(m.safe(root,str(Path(txname)/f'{i}.DONE.json')).read_bytes())==p and json.loads(m.safe(root,str(Path(txname)/f'{i}.STARTED.json')).read_bytes())==row,'DURABLE_PER_FILE_PROOF_JOIN')
 return proof

def reclaim(root,document,pref,review,txname):
 m=base(root);proof_authority(root,m,document,pref,review)
 with m.native_lock(root):
  need(m.source_authority(root)==document['source_freeze_sha256'],'SOURCE_CHANGED');rows=validate(root,m,document);m.quiet([m.safe(root,r['path'])for r in rows]);tx=transaction(root,m,txname);m.create(tx/'INTENT.json',{'operation':'EXACT_EIGHT_RECLAIM_AFTER_FULL_S3_PROOF','plan':document,'review':review,'preservation_terminal_ref':pref})
  try:
   for i,row in enumerate(rows):
    m.protected(root,document['protected_refs'],'evidence/control/stop-resumed.json');p=m.safe(root,row['path']);m.quiet([p]);before=m.metadata(p);need(before==expected_stat(row)and digest(p)==row['sha256']and m.metadata(p)==before,'FRESH_BODY_STAT_BEFORE_UNLINK');m.create(tx/f'{i}.STARTED.json',row);m.quiet([p]);need(m.metadata(p)==before,'IDENTITY_CHANGED_IMMEDIATELY_BEFORE_UNLINK');p.unlink();m.fsync(p.parent);m.create(tx/f'{i}.DONE.json',{'path':row['path'],'remote':row['remote'],'status':'EXACT_PRESERVED_INTERMEDIATE_UNLINKED'})
   m.protected(root,document['protected_refs'],'evidence/control/stop-resumed.json');need(m.source_authority(root)==document['source_freeze_sha256'],'SOURCE_CHANGED');m.create(tx/'TERMINAL.json',{'status':'EXACT_EIGHT_RECLAIMED_S3_BODIES_RETAINED','files':8})
  except BaseException as e:m.create(tx/'FAILED.json',{'status':'PARTIAL_RECLAIM_MANUAL_RECONCILIATION_NO_RESUME','error_type':type(e).__name__});raise

def main():
 p=argparse.ArgumentParser(description=__doc__);p.add_argument('--root',type=Path,default=ROOT);p.add_argument('--prepare-plan');p.add_argument('--plan-ref');g=p.add_mutually_exclusive_group();g.add_argument('--execute-preserve',action='store_true');g.add_argument('--execute-reclaim',action='store_true');p.add_argument('--transaction-relative');p.add_argument('--preservation-ref');p.add_argument('--review-ref');a=p.parse_args();m=base(a.root);root=m.rootpath(a.root)
 if a.prepare_plan:
  need(not a.execute_preserve and not a.execute_reclaim and not a.plan_ref,'PREPARE_ONLY');doc=prepare(root);out=m.safe(root,a.prepare_plan);need(out.parent==HERE and not out.exists(),'NEW_PACKET_PLAN_ONLY');m.create(out,doc);print(json.dumps(m.reference(root,out)));return
 need(a.plan_ref,'PLAN_REQUIRED');pr=json.loads(a.plan_ref);doc=json.loads(m.checked(root,pr))
 if not a.execute_preserve and not a.execute_reclaim:validate(root,m,doc,bodies=False);print(json.dumps({'status':'INSPECT_ONLY_NO_SDK_OR_RECLAIM','files':len(doc.get('rows',[]))}));return
 need(a.transaction_relative,'NEW_TRANSACTION_REQUIRED');sys.path.insert(0,str(root/'python'));from actions import run_action
 inputs=[Path(__file__).resolve(),root/pr['path']]
 if a.execute_preserve:
  command=preservation_argv(root,pr,a.transaction_relative,sys.executable)
  def callback(directory):
   result=preserve(root,doc,a.transaction_relative);return{'status':result['status'],'artifact_paths':list((root/a.transaction_relative).glob('*.json'))}
 else:
  need(a.preservation_ref and a.review_ref,'SEPARATE_PROOF_AND_ROOT_REVIEW_REQUIRED');pref=json.loads(a.preservation_ref);rr=json.loads(a.review_ref);review=json.loads(m.checked(root,rr));inputs.extend([root/pref['path'],root/rr['path']]);command=[sys.executable,str(Path(__file__).resolve()),*sys.argv[1:]]
  def callback(directory):
   reclaim(root,doc,pref,review,a.transaction_relative);return{'status':'EXACT_EIGHT_RECLAIMED_S3_BODIES_RETAINED','artifact_paths':list((root/a.transaction_relative).glob('*.json'))}
 result=run_action(root,'engineering-command',command,callback,inputs=inputs,why='Exact8 historical compiler intermediates preserve originals onS3 or separately root-reviewed reclaim; no query/source changes.');print(json.dumps({'action_id':result['action_id'],'status':result['status']}))
if __name__=='__main__':main()
