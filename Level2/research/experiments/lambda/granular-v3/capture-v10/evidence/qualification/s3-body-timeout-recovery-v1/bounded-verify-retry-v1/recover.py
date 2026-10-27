"""Exact original-response recovery with process-scoped full-verifier retries."""
import argparse,hashlib,importlib,json,pathlib,sys
from retry_verifier import need,Journal,wrap,explicit_backend
HERE=pathlib.Path(__file__).resolve().parent
ATTEMPT='777b21a0-ee55-475d-8f53-07f8cb675e5f'
BASE='evidence/attempts/readiness/Q18-sf1-m10240-n1/'+ATTEMPT
PROOF='evidence/qualification/s3-body-timeout-recovery-v1/original-response-proof.json'
ANALYSIS='evidence/qualification/in-region-archive-auditor-v1/deploy-stage-v1/analysis-ledger.jsonl'

def sha(p):return hashlib.sha256(pathlib.Path(p).read_bytes()).hexdigest()
def regular(root,rel):
 p=pathlib.Path(rel);need(not p.is_absolute()and'..'not in p.parts and not any('reserve'in x.lower()or'confirmation'in x.lower()for x in p.parts),'RECOVERY_PATH_SCOPE');cursor=pathlib.Path(root).resolve()
 for part in p.parts:cursor=cursor/part;need(not cursor.is_symlink(),'RECOVERY_SYMLINK')
 need(cursor.is_file(),'RECOVERY_FILE_MISSING:'+rel);return cursor
def rows(path):return [json.loads(x)for x in path.read_bytes().splitlines()]if path.exists()else[]
def snapshot(root,manifest):
 root=pathlib.Path(root).resolve();need(manifest.get('attempt_id')==ATTEMPT and manifest.get('proof_path')==PROOF and manifest.get('max_full_verifications')==3,'RECOVERY_MANIFEST_SCOPE')
 for rel,h in manifest['files'].items():need(sha(regular(root,rel))==h,'RECOVERY_PIN_CHANGED:'+rel)
 cfg=json.loads(regular(root,'config/campaign.json').read_bytes());request=json.loads(regular(root,BASE+'/request.json').read_bytes());proof=json.loads(regular(root,PROOF).read_bytes())
 need(request.get('attempt_id')==ATTEMPT and request.get('block')=='readiness'and request.get('cell_id')=='Q18-sf1-m10240-n1'and request.get('campaign_id')==cfg['campaign_id'],'ORIGINAL_REQUEST_SCOPE')
 need(proof=={'attempt_id':ATTEMPT,'kind':'FINAL_INVOKE_RESPONSE','metadata_sha256':sha(regular(root,BASE+'/invoke-metadata.json')),'response_sha256':sha(regular(root,BASE+'/invoke-response.bin'))},'ORIGINAL_RESPONSE_PROOF_MISMATCH')
 for rel in ('artifact-index.json','recovered-response.bin'):
  p=root/BASE/rel;need(not p.exists()and not p.is_symlink(),'RECOVERY_ALREADY_HAS_INDEX_OR_RESPONSE')
 ledger=root/'evidence/raw/readiness.jsonl';rr=rows(ledger);ds=[r for r in rr if r.get('record_type')=='DISPATCH'and r.get('attempt_id')==ATTEMPT];ts=[r for r in rr if r.get('record_type')in('OUTCOME','RESOLUTION')and r.get('attempt_id')==ATTEMPT];need(len(ds)==1 and not ts,'ORIGINAL_NOT_SOLE_PENDING_DISPATCH');d=ds[0];need(d.get('request_path')==BASE+'/request.json'and d.get('request_sha256')==sha(root/BASE/'request.json'),'DISPATCH_REQUEST_BINDING')
 pending=[]
 for block in cfg['blocks']:
  if block in('reserve','confirmation'):
   protected=root/('evidence/sealed-reserve/reserve.jsonl'if block=='reserve'else'evidence/raw/confirmation.jsonl');need(not protected.exists()and not protected.is_symlink(),'PROTECTED_LEDGER_EXISTS_RECOVERY_REVIEW_REQUIRED');continue
  for_read=root/'evidence/raw'/(block+'.jsonl');
  if for_read.exists():regular(root,str(for_read.relative_to(root)))
  rs=rows(for_read);dispatch={r['attempt_id']for r in rs if r.get('record_type')=='DISPATCH'};terminal={r['attempt_id']for r in rs if r.get('record_type')in('OUTCOME','RESOLUTION')};pending.extend((block,aid)for aid in dispatch-terminal)
 need(pending==[('readiness',ATTEMPT)],'OTHER_UNRESOLVED_WORKER')
 need(manifest['analysis_ledger_path']==ANALYSIS,'ANALYSIS_PATH_CHANGED');analysis=regular(root,ANALYSIS);ar=rows(analysis);ad={r['attempt_id']for r in ar if r.get('record_type')=='DISPATCH'};at={r.get('session_id',r.get('attempt_id'))for r in ar if r.get('record_type')in('OUTCOME','RESOLUTION')};need(ad==at,'UNRESOLVED_AUDITOR_SESSION')
 need(sha(ledger)==manifest['readiness_ledger_sha256']and sha(analysis)==manifest['analysis_ledger_sha256'],'RECOVERY_LEDGER_BASELINE_CHANGED')
 return cfg,request

def main():
 p=argparse.ArgumentParser();p.add_argument('--root',type=pathlib.Path,required=True);p.add_argument('--manifest',type=pathlib.Path,default=HERE/'prepared-manifest.json');p.add_argument('--manifest-sha',required=True);p.add_argument('--review',type=pathlib.Path);p.add_argument('--apply',action='store_true');a=p.parse_args();root=a.root.resolve();need(a.manifest.resolve().is_relative_to(HERE)and not a.manifest.is_symlink()and sha(a.manifest)==a.manifest_sha,'MANIFEST_PATH_OR_HASH');m=json.loads(a.manifest.read_bytes());cfg,request=snapshot(root,m)
 if not a.apply:print(json.dumps({'status':'OFFLINE_RECOVERY_PREFLIGHT','attempt_id':ATTEMPT,'source_files':len(m['files']),'max_full_verifications':3,'worker_invocations':0,'aws_calls':0}));return
 need(a.review is not None and a.review.resolve().is_relative_to(HERE)and not a.review.is_symlink(),'ROOT_REVIEW_REQUIRED');review=json.loads(a.review.read_bytes());need(review.get('status')=='ROOT_REVIEWED_BOUNDED_FULLGET_RECOVERY'and review.get('manifest_sha256')==a.manifest_sha and review.get('attempt_id')==ATTEMPT and review.get('max_full_verifications')==3 and review.get('worker_reinvocation_allowed')is False and bool(review.get('reviewer')),'ROOT_REVIEW_SCOPE_OR_HASH')
 run=HERE/'apply-evidence';need(not run.exists(),'RECOVERY_APPLY_ALREADY_ATTEMPTED');run.mkdir();journal=Journal(run/'full-get-retries.jsonl');journal({'event':'RECOVERY_STARTED','manifest_sha256':a.manifest_sha,'review_sha256':sha(a.review),'attempt_id':ATTEMPT})
 sys.path.insert(0,str(root/'python'));remote=importlib.import_module('remote_archive');campaign=importlib.import_module('campaign');original=remote.verify_remote_reference
 try:
  # Only this verifier receives the no-SDK-retry backend. Normal accounting/auditor creation is unchanged.
  backend=explicit_backend(cfg);snapshot(root,m)
  remote.verify_remote_reference=wrap(original,backend,request['artifact_bucket'],request['artifact_prefix'],journal)
  campaign.main(['--root',str(root),'reconcile','--block','readiness','--attempt-id',ATTEMPT,'--proof',PROOF])
 except BaseException as error:
  journal({'event':'RECOVERY_FAILED','exception_type':type(error).__name__});raise
 else:journal({'event':'RECOVERY_FINISHED_NORMAL_COMMAND_RETURN','worker_reinvoked':False})
 finally:remote.verify_remote_reference=original
if __name__=='__main__':main()
