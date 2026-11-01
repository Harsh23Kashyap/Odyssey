"""Exact failed VM-offload read recovery. No PUT, invoke, delete or reclaim."""
import argparse,hashlib,importlib.util,json,os,sys,time
from pathlib import Path
HERE=Path(__file__).resolve().parent;ROOT=HERE.parents[2]
V3='evidence/qualification/vm-three-body-lossless-candidate-v3'
PLAN='evidence/qualification/vm-three-body-subjects-v1/after-v5-cap2-1/plan.json'
PLAN_SHA='92d2b4ee0548bc1df0a32800ac07796ee1d41d30de20521b330ee1ffa23a5c59'
OLD='evidence/qualification/vm-three-body-preservation/after-v5-offload-1'
ARCHIVE='evidence/qualification/vm-three-body-preservation/after-v5-archive-2'
FAILED='6183f0f31c544eb8baa8528178825fc4';HEAD='4849ab91312d4a409075ad098f91683b'
PREFIX='a2aaa4e456db430698112fa06bd60530';FIRST_PREFIX_FAILURE='caad4899971c47ee9237347f5dac59fd'
PARTIAL_SHA='c4cf781081cfac4d34a2fd735f996f718bf7c7c4a82f645b6e55a77fedb1a976';PARTIAL_BYTES=1311878320
TOTAL_SPOOLS=4275704870;ACCOUNT='356764711652'
RANGES_SHA='6c133ed1595cf724159ce8cfba4b6134659fd3925e9af00c09476b2e868a2114'
def need(v,c):
 if not v:raise ValueError(c)
def module(name,path):
 s=importlib.util.spec_from_file_location(name,path);m=importlib.util.module_from_spec(s);s.loader.exec_module(m);return m
def bootstrap(root):
 need(root==ROOT.resolve(),'EXACT_CAPTURE_ROOT_REQUIRED');base=root/V3;need(hashlib.sha256((base/'operations.py').read_bytes()).hexdigest()=='c2d17593bc4c3144d9cd3c82b41ea746d1fe37ef5c18b57885c8af03cbeb9f56','V3_OPERATIONS_CHANGED');o=module('range_original_operations',base/'operations.py');need(o.p.digest(base/'preserve.py')=='cb179c1f9b000cddb000da3a08043916467b3e71932885872ea4b4ebf8e0825d','V3_CORE_CHANGED');need(o.p.digest(HERE/'ranges.py')==RANGES_SHA,'RANGE_SOURCE_CHANGED');z=module('fresh_vm_ranges',HERE/'ranges.py');return o,z
def action(root,p,identity,status):
 d=root/'evidence/actions'/identity;t=json.loads((d/'terminal.json').read_bytes());s=json.loads((d/'started.json').read_bytes());cs=json.loads((d/'command-started.json').read_bytes());ce=json.loads((d/'command-exit.json').read_bytes());need(t.get('schema_version')==3 and t.get('action_id')==identity==s.get('action_id')and t['status']==status and t['argv']==s['argv']==cs['argv']==ce['argv']and t['exit_code']==ce['exit_code']and t['cwd']==str(root),'ACTION_PROVENANCE');need((ce['exit_code']==0)==(status=='SUCCEEDED'),'ACTION_EXIT_STATUS');need(p.digest(d/'command.stdout.log')==ce['stdout_sha256']and p.digest(d/'command.stderr.log')==ce['stderr_sha256'],'ACTION_LOG_SHA');return d,t

def context(root,o,z):
 p=o.p;planp=p.safe(root,PLAN);need(p.digest(planp)==PLAN_SHA,'EXACT_ORIGINAL_PLAN_CHANGED');plan=json.loads(planp.read_bytes());receiptp=root/ARCHIVE/'archive-receipt.json';receipt=json.loads(receiptp.read_bytes());archive=p.checked(root,receipt['archive_ref']);idx=p.checked(root,receipt['index_ref']);need(json.loads(idx.read_bytes())==p.index(plan),'EXACT_ORIGINAL_INDEX');intentp=root/OLD/'upload-intent.json';intent=json.loads(intentp.read_bytes());need(intent['archive_ref']==receipt['archive_ref']and intent['plan_sha256']==PLAN_SHA and intent['bucket']==p.BUCKET and intent['key']==p.REMOTE+'/'+PLAN_SHA+'/'+receipt['archive_ref']['sha256']+'/archive.tar.gz','EXACT_CONDITIONAL_KEY');need(intent['authorization']['plan_ref']==p.ref(root,planp),'UPLOAD_PLAN_JOIN')
 failed,ft=action(root,p,FAILED,'FAILED');need('offload'in ft['argv']and str(Path(V3)/'operations.py')in ft['argv']and PLAN in ft['argv']and PLAN_SHA in ft['argv'],'FAILED_EXACT_COMMAND');need(b'IncompleteRead'in(failed/'command.stderr.log').read_bytes()and not(failed/'command.stdout.log').read_bytes(),'FAILED_STREAM_NO_SUCCESS');head,ht=action(root,p,HEAD,'SUCCEEDED');headvalue=json.loads((head/'command.stdout.log').read_bytes());need(headvalue['status']=='READ_ONLY_HEAD_RECONCILIATION_NOT_FULL_BODY_PROOF'and headvalue['account']==ACCOUNT and headvalue['bucket']==intent['bucket']and headvalue['key']==intent['key'],'EXACT_HEAD_ORIGIN');expected_head=z.head_identity(headvalue['head'],receipt['archive_ref'])
 partial=root/OLD/'remote-fullget.tar.gz';need(p.identity(partial)['bytes']==PARTIAL_BYTES and p.digest(partial)==PARTIAL_SHA,'FAILED_PARTIAL_CHANGED');prefix,_=action(root,p,PREFIX,'SUCCEEDED');prior,_=action(root,p,FIRST_PREFIX_FAILURE,'FAILED')
 refs=[p.ref(root,x)for x in [planp,receiptp,idx,root/ARCHIVE/'pack-intent.json',intentp,failed/'terminal.json',failed/'command-started.json',failed/'command-exit.json',failed/'command.stdout.log',failed/'command.stderr.log',head/'terminal.json',head/'command-started.json',head/'command-exit.json',head/'command.stdout.log',head/'command.stderr.log',prefix/'terminal.json',prefix/'command.stdout.log',prior/'terminal.json']]
 known=refs+[receipt['authorization']['root_review_ref'],intent['authorization']['root_review_ref']]
 p.assert_sources(root,plan);inspection=o.validate_plan(plan,known);need(archive.stat().st_size+partial.stat().st_size+receipt['archive_ref']['bytes']==TOTAL_SPOOLS and TOTAL_SPOOLS<=z.TOTAL_CAP,'EXACT_THREE_SPOOL_BYTES');need(archive.stat().st_blocks*512+partial.stat().st_blocks*512+((receipt['archive_ref']['bytes']+4095)//4096)*4096<=z.TOTAL_CAP,'THREE_SPOOL_ALLOCATED_CAP');return {'plan':plan,'archive_receipt':receipt,'request':{'Bucket':intent['bucket'],'Key':intent['key'],'ExpectedBucketOwner':ACCOUNT},'expected_head':expected_head,'failed_partial_ref':p.ref(root,partial),'failed_partial_stat':p.identity(partial),'archive_ref':receipt['archive_ref'],'refs':refs,'inspection':inspection,'known':known}

def subject_document(root,o,z,c):
 return {'schema_version':1,'status':'UNAPPROVED_EXACT_FRESH_RANGE_READ_RECOVERY','tool_ref':o.p.ref(root,HERE/'recover.py'),'range_tool_ref':o.p.ref(root,HERE/'ranges.py'),'refs':c['refs'],'request':c['request'],'expected_head':c['expected_head'],'archive_ref':c['archive_ref'],'failed_partial_ref':c['failed_partial_ref'],'failed_partial_stat':c['failed_partial_stat'],'inspection':c['inspection'],'three_spool_total_bytes':TOTAL_SPOOLS,'three_spool_cap_bytes':z.TOTAL_CAP,'per_file_cap_bytes':z.FILE_CAP,'metadata_reserve_bytes':z.META,'receipt_cap_bytes':z.RECEIPT_CAP,'workers':4,'range_bytes':z.RANGE,'read_bytes':z.READ,'worker_floor_bytes':o.p.WORKER_MIN,'single_full_get':False,'reuse_failed_partial':False,'automatic_retries':0}

def prepare(output):
 root=ROOT.resolve();o,z=bootstrap(root);path=o.p.safe(root,output);need(Path(output).is_relative_to('evidence/qualification/vm-three-body-range-subjects-v1')and not path.exists(),'NEW_SUBJECT_NAMESPACE');lock,*_=o.tools()
 with lock(root):
  c=context(root,o,z);subject=subject_document(root,o,z,c);o.p.publish(path,subject);return {'status':subject['status'],'subject_ref':o.p.ref(root,path)}

def recover(subject_path,subject_sha,review_path,output):
 root=ROOT.resolve();o,z=bootstrap(root);p=o.p;sp=p.safe(root,subject_path);need(p.digest(sp)==subject_sha,'SUBJECT_CHANGED');subject=json.loads(sp.read_bytes());rp=p.safe(root,review_path);review=json.loads(rp.read_bytes());out=p.safe(root,output);need(Path(output).is_relative_to('evidence/qualification/vm-three-body-preservation')and not out.exists(),'NEW_RECOVERY_OUTPUT');need(review.get('status')=='ROOT_APPROVED_EXACT_FRESH_RANGE_VM_READ_RECOVERY_NOT_UNLINK'and review.get('subject_ref')==p.ref(root,sp)and review.get('tool_ref')==p.ref(root,HERE/'recover.py')and review.get('range_tool_ref')==p.ref(root,HERE/'ranges.py')and review.get('three_spool_total_bytes')==TOTAL_SPOOLS and review.get('three_spool_cap_bytes')==z.TOTAL_CAP and review.get('metadata_reserve_bytes')==z.META and review.get('temporary_spool_below_worker_floor')is True and review.get('worker_floor_bytes')==p.WORKER_MIN,'EXACT_ROOT_REVIEW_REQUIRED');lock,*_=o.tools()
 with lock(root):
  c=context(root,o,z);need(subject_document(root,o,z,c)==subject,'ACTUAL_CONTEXT_CHANGED');p.old_verifier(root)(p.checked(root,c['archive_ref']),p.index(c['plan']));cfg=json.loads((root/'config/campaign.json').read_bytes());need(cfg['aws']['account']==ACCOUNT and cfg['aws']['region']=='us-west-1'and cfg['aws']['bucket']==p.BUCKET,'AWS_SCOPE_CHANGED')
  import boto3
  from botocore.config import Config
  session=boto3.Session(profile_name=cfg['aws']['profile'],region_name='us-west-1');sdk=Config(retries={'total_max_attempts':1},connect_timeout=10,read_timeout=90,max_pool_connections=4);sts=session.client('sts',config=sdk).get_caller_identity();need(sts['Account']==ACCOUNT,'AWS_ACCOUNT_CHANGED');client=session.client('s3',config=sdk)
  try:
   proof=z.verify(client,c['request'],c['archive_ref'],out,lambda:__import__('shutil').disk_usage(root).free,[c['archive_ref']['bytes'],c['failed_partial_ref']['bytes']],c['expected_head']);fresh=out/'fresh-object.tar.gz';p.old_verifier(root)(fresh,p.index(c['plan']));p.assert_sources(root,c['plan']);need(p.identity(p.safe(root,c['failed_partial_ref']['path']))==c['failed_partial_stat']and p.digest(p.safe(root,c['failed_partial_ref']['path']))==c['failed_partial_ref']['sha256'],'OLD_PARTIAL_CHANGED');need(o.validate_plan(c['plan'],c['known']+[p.ref(root,sp),p.ref(root,rp)])==c['inspection'],'FINAL_PROTECTED_SOURCE_CHANGED');need(p.checked(root,c['archive_ref']).stat().st_size+c['failed_partial_ref']['bytes']+fresh.stat().st_size==TOTAL_SPOOLS,'FINAL_THREE_SPOOL_BYTES');need(sum(p.safe(root,x).stat().st_blocks*512 for x in (c['archive_ref']['path'],c['failed_partial_ref']['path'],str(fresh.relative_to(root))))<=z.TOTAL_CAP,'FINAL_ALLOCATED_SPOOL_CAP')
   result={'status':'FRESH_RANGED_REMOTE_FULL_BYTE_SHA_AND_DECODE_VERIFIED_ORIGINALS_PRESERVED_NOT_RECLAIM','subject_ref':p.ref(root,sp),'root_review_ref':p.ref(root,rp),'tool_ref':p.ref(root,HERE/'recover.py'),'range_tool_ref':p.ref(root,HERE/'ranges.py'),'plan_ref':c['refs'][0],'archive_receipt_ref':c['refs'][1],'index_ref':c['refs'][2],'failed_action_terminal_ref':p.ref(root,root/'evidence/actions'/FAILED/'terminal.json'),'head_origin_terminal_ref':p.ref(root,root/'evidence/actions'/HEAD/'terminal.json'),'fresh_archive_ref':p.ref(root,fresh),'range_proof_ref':p.ref(root,out/'range-proof.json'),'fresh_every_remote_byte':True,'single_full_get':False,'old_partial_reused':False,'three_spool_refs':[c['archive_ref'],c['failed_partial_ref'],p.ref(root,fresh)],'three_spool_total_bytes':TOTAL_SPOOLS,'decoded_original_count':3,'decoded_original_bytes':sum(x['stat']['bytes']for x in c['plan']['files']),'originals_preserved':True,'source_protected_unchanged':True,'dispatch_admitted':False,'unlink_authorized':False};p.publish(out/'recovery-receipt.json',result);return result
  except BaseException as e:
   if out.exists():p.publish(out/'wrapper-failure.json',{'status':'FAILED_RECOVERY_NO_UNLINK','type':type(e).__name__,'message':str(e)[:2048]})
   raise

if __name__=='__main__':
 a=argparse.ArgumentParser();a.add_argument('--prepare-subject',action='store_true');a.add_argument('--output',required=True);a.add_argument('--subject');a.add_argument('--subject-sha256');a.add_argument('--review');v=a.parse_args()
 if v.prepare_subject:need(not any([v.subject,v.subject_sha256,v.review]),'PREPARE_ONLY');answer=prepare(v.output)
 else:need(v.subject and v.subject_sha256 and v.review,'SUBJECT_REVIEW_REQUIRED');answer=recover(v.subject,v.subject_sha256,v.review,v.output)
 print(json.dumps(answer,sort_keys=True,indent=2))
