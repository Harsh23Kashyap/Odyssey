"""Finite operational envelope. Actual plans, reviews and remote proofs are future inputs."""
import posixpath
import argparse,hashlib,importlib.util,json,os,shutil,subprocess,sys,uuid
from pathlib import Path
HERE=Path(__file__).resolve().parent;ROOT=HERE.parents[2]
PRESERVE_SHA='cb179c1f9b000cddb000da3a08043916467b3e71932885872ea4b4ebf8e0825d'
s=importlib.util.spec_from_file_location('finite_vm_preservation',HERE/'preserve.py');p=importlib.util.module_from_spec(s);s.loader.exec_module(p)
def need(ok,why):p.need(ok,why)
def json_ref(v):return json.loads(p.checked(ROOT,v).read_bytes())
def tools():
 need(p.digest(HERE/'preserve.py')==PRESERVE_SHA,'PRESERVATION_SOURCE_CHANGED')
 sys.path.insert(0,str(ROOT/'python'))
 from actions import campaign_lock
 from archive import verify_sources
 from controller import _source_map_from_freeze,_worker_input_map_from_source_map
 return campaign_lock,verify_sources,_source_map_from_freeze,_worker_input_map_from_source_map

def snapshot():
 # Reuse exact reviewed protected-source/accounting snapshot, add all current gates.
 path=ROOT/'evidence/qualification/future-dev-intermediate-reclaim-v3/reclaim.py';need(p.digest(path)=='e1e66143f0fcf80fcd89e329ea93fc3dc43062420310749c71a8424e3bbbb5f3','SNAPSHOT_SOURCE_CHANGED');sp=importlib.util.spec_from_file_location('vm_snapshot_source',path);m=importlib.util.module_from_spec(sp);sp.loader.exec_module(m);value=m.current_protected(ROOT)
 for gp in sorted((ROOT/'evidence/gates').glob('*.json')):
  need(gp.stem not in ('reserve','platform-reserve','confirmation','platform-confirmation'),'LATER_PROTECTED_PHASE_GATES_UNSUPPORTED');need(not gp.is_symlink(),'GATE_SYMLINK');name=str(gp.relative_to(ROOT));value[name]={'exists':True,'bytes':gp.stat().st_size,'sha256':p.digest(gp)};gate=json.loads(gp.read_bytes());rp=p.safe(ROOT,gate['receipt_path']);value[gate['receipt_path']]={'exists':True,'bytes':rp.stat().st_size,'sha256':p.digest(rp)}
 return value

def lexical_path(value,base):
 # No resolve/stat: candidate paths are metadata strings, not data accesses.
 if not isinstance(value,str)or not value or '\x00'in value or '\\'in value:return None
 if value.startswith(('file:','http:','https:')):return None
 return Path(posixpath.normpath(value if value.startswith('/')else str(base/value)))

def owner_contexts(document,root,owner):
 # Only explicit directory fields establish additional owner contexts. Unknown
 # fields remain ordinary strings and cannot silently declare a working root.
 contexts={root,root.parent,owner.parent}
 def walk(value):
  if isinstance(value,dict):
   for key,item in value.items():
    if key in ('root','cwd','workdir','working_directory','capture_root','project_root')and isinstance(item,str):
     directory=lexical_path(item,root)
     if directory is not None and (directory==root or directory.is_relative_to(root)or root.is_relative_to(directory)):contexts.add(directory)
    elif isinstance(item,(dict,list)):walk(item)
  elif isinstance(value,list):
   for item in value:walk(item)
 walk(document);return contexts

def matches_vm_reference(root,owner,value,document):
 selected={root/name for name in p.PATHS}
 return any(lexical_path(value,context)in selected for context in owner_contexts(document,root,owner))

def references(plan,known=()):
 # Exact fixed-three VM paths; inherited target/debug matcher is NOT used.
 g=p.old_verifier(ROOT).__globals__;selected={ROOT/x for x in p.PATHS};expected={x['path']:x for x in known};cmd=['rg','-l','--glob','*.json','--glob','!**/reserve/**','--glob','!**/sealed-reserve/**','--glob','!**/confirmation/**','--glob','!**/sealed-confirmation/**','--max-filesize','32M','guest\\.qcow2|noble-server-cloudimg-amd64\\.img|'+'|'.join(x['sha256']for x in plan['files']),str(ROOT/'evidence/qualification'),str(ROOT/'evidence/source'),str(ROOT/'evidence/build')];run=subprocess.run(cmd,capture_output=True,text=True);need(run.returncode in(0,1)and not run.stderr.strip(),'REFERENCE_CENSUS_FAILED');names=run.stdout.splitlines();need(len(names)<=4096,'REFERENCE_FILE_CAP');total=0;hits=[]
 for name in names:
  path=Path(name);need(path.is_relative_to(ROOT),'REFERENCE_OUTSIDE_ROOT');relative=str(path.relative_to(ROOT));path=p.safe(ROOT,relative);raw=path.read_bytes();total+=len(raw);need(total<=512*1024**2,'REFERENCE_BYTE_CAP');document=json.loads(raw);values=set(g['strings'](document))
  if any(row['sha256']in values for row in plan['files'])or any(matches_vm_reference(ROOT,path,v,document)for v in values):
   actual=p.ref(ROOT,path)
   if relative in expected:need(actual==expected[relative],'KNOWN_METADATA_CHANGED')
   else:hits.append(actual)
 return sorted(hits,key=lambda v:v['path'])

def git_untracked():
 run=subprocess.run(['git','-C',str(ROOT),'ls-files','--',*p.PATHS],capture_output=True,text=True);need(run.returncode==0 and not run.stderr.strip()and not run.stdout.strip(),'SELECTED_IMAGE_TRACKED_OR_GIT_FAILED')

def headers():
 result={}
 for name in p.PATHS:
  run=subprocess.run(['/opt/homebrew/bin/qemu-img','info','--output=json',str(p.safe(ROOT,name))],capture_output=True,text=True);need(run.returncode==0 and not run.stderr.strip(),'HEADER_READ_FAILED');result[name]=json.loads(run.stdout)
 return result

def validate_plan(plan,known=(),*,verify_source=True):
 p.rows(plan);p.live(ROOT);git_untracked();need(not(ROOT/'evidence/control/stop-resumed.json').exists()and not(ROOT/'evidence/control/stop-resumed.json').is_symlink(),'LIVE_ACK');need(snapshot()==plan['protected_before'],'PROTECTED_CONTEXT_CHANGED');p.backing(ROOT,plan)
 if verify_source:
  _,verify,_,_=tools();need(verify(ROOT)==plan['source_freeze_sha256'],'ACTUAL_SOURCE_CHANGED')
 for name in ['evidence/source/freeze.json','evidence/qualification/telemetry-allocation-x86.json']:
  value=json.loads((ROOT/name).read_bytes());fields=value['artifacts']if name.startswith('evidence/source')else value['evidence'];need(not any(x.get('path')in p.PATHS for x in fields),'CURRENT_SOURCE_OR_QUALIFICATION_BODY_REQUIRED')
 for gate_path in (ROOT/'evidence/gates').glob('*.json'):
  gate=json.loads(gate_path.read_bytes());receipt=json.loads(p.safe(ROOT,gate['receipt_path']).read_bytes())
  for item in receipt.get('inputs',[])+receipt.get('outputs',[]):
   name=item.get('path','');need(name not in p.PATHS and name not in {str(ROOT/x)for x in p.PATHS},'CURRENT_GATE_REQUIRES_SELECTED_BODY')
 need(references(plan,known)==plan['historical_reference_refs'],'HISTORICAL_REFERENCE_SET_CHANGED');return {'protected_before':plan['protected_before'],'historical_reference_refs':plan['historical_reference_refs'],'live_qemu':False,'open_handles':False}

def prepare(output):
 lock,verify,source_map,native_map=tools()
 with lock(ROOT):
  out=p.safe(ROOT,output);need(Path(output).is_relative_to('evidence/qualification/vm-three-body-subjects-v1')and not out.exists(),'NEW_SUBJECT_NAMESPACE');p.live(ROOT);git_untracked();before=snapshot();source=verify(ROOT);mapping,_=source_map(ROOT,ROOT/'evidence/source/freeze.json',previous=False);native=native_map(ROOT,mapping);need(len(native)==24413 and not set(p.PATHS)&set(native),'NATIVE_INPUT_SCOPE_CHANGED')
  files=[]
  for name in p.PATHS:
   path=p.safe(ROOT,name);state=p.identity(path);sha=p.digest(path);need(p.identity(path)==state,'BODY_CHANGED_DURING_HASH');files.append({'path':name,'stat':state,'sha256':sha})
  plan={'schema_version':1,'status':'PROPOSED_THREE_VM_ORIGINAL_PRESERVATION_NOT_APPROVED','files':files,'qemu_headers':headers(),'protected_before':before,'protected_refs':[{'path':n,'bytes':v['bytes'],'sha256':v['sha256']}for n,v in before.items()if v['exists']],'source_freeze_sha256':source,'native_input_files':len(native),'native_input_map_sha256':hashlib.sha256(p.encoded(native)).hexdigest(),'historical_reference_refs':[],'worker_floor_bytes':p.WORKER_MIN,'compressed_spool_cap':p.SPOOL_CAP,'metadata_reserve_bytes':p.META_RESERVE};p.backing(ROOT,plan);plan['historical_reference_refs']=references(plan);need(snapshot()==before,'PREPARATION_CONTEXT_CHANGED');p.publish(out,plan);return {'status':plan['status'],'plan_ref':p.ref(ROOT,out)}

def reviewed(plan_path,plan_sha,review_path,status):
 tools();path=p.safe(ROOT,plan_path);need(p.digest(path)==plan_sha,'PLAN_CHANGED');plan=json.loads(path.read_bytes());need(plan.get('compressed_spool_cap')==p.SPOOL_CAP and plan.get('metadata_reserve_bytes')==p.META_RESERVE and plan.get('worker_floor_bytes')==p.WORKER_MIN,'FRESH_PLAN_STORAGE_LIMITS_REQUIRED');review=json.loads(p.safe(ROOT,review_path).read_bytes());need(review.get('status')==status and review.get('plan_ref')==p.ref(ROOT,path)and review.get('preserve_tool_ref')==p.ref(ROOT,HERE/'preserve.py')and review.get('operations_tool_ref')==p.ref(ROOT,Path(__file__).resolve())and review.get('temporary_spool_below_worker_floor')is True and review.get('compressed_spool_cap')==p.SPOOL_CAP and review.get('metadata_reserve_bytes')==p.META_RESERVE and review.get('worker_floor_bytes')==p.WORKER_MIN,'EXACT_ROOT_REVIEW_REQUIRED');return plan,review,p.ref(ROOT,path),p.ref(ROOT,p.safe(ROOT,review_path))

def archive(plan_path,plan_sha,review_path,output):
 plan,review,plan_ref,review_ref=reviewed(plan_path,plan_sha,review_path,'ROOT_APPROVED_EXACT_THREE_VM_ARCHIVE_ONLY');lock,*_=tools();out=p.safe(ROOT,output);need(Path(output).is_relative_to('evidence/qualification/vm-three-body-preservation'),'ARCHIVE_OUTPUT_SCOPE')
 with lock(ROOT):
  authorization={'plan_ref':plan_ref,'root_review_ref':review_ref,'operations_tool_ref':p.ref(ROOT,Path(__file__).resolve()),'preserve_tool_ref':p.ref(ROOT,HERE/'preserve.py')};known=[plan_ref,review_ref];baseline=[None]
  def inspect(root,value):
   refs=list(known);intent=out/'pack-intent.json'
   if intent.exists():
    expected={'status':'PACK_STARTED_ORIGINALS_PRESERVED','plan':plan,'index':p.index(plan),'inspection':baseline[0],'authorization':authorization};need(intent.read_bytes()==p.encoded(expected),'EXACT_PACK_INTENT_CHANGED');refs.append(p.ref(ROOT,intent))
   result=validate_plan(value,refs)
   if baseline[0]is None:baseline[0]=result
   return result
  return p.pack(ROOT,plan,out,lambda:shutil.disk_usage(ROOT).free,inspect=inspect,authorization=authorization)

def offload(plan_path,plan_sha,review_path,archive_ref_path,output):
 plan,review,plan_ref,review_ref=reviewed(plan_path,plan_sha,review_path,'ROOT_APPROVED_EXACT_THREE_VM_OFFLOAD_ONLY');archive_ref=json.loads(p.safe(ROOT,archive_ref_path).read_bytes());need(review.get('archive_receipt_ref')==archive_ref,'EXACT_ARCHIVE_REVIEW_REQUIRED');receipt=json_ref(archive_ref);out=p.safe(ROOT,output);need(Path(output).is_relative_to('evidence/qualification/vm-three-body-preservation'),'OFFLOAD_OUTPUT_SCOPE');lock,*_=tools()
 with lock(ROOT):
  known=[plan_ref,review_ref,archive_ref,receipt['index_ref']];intent=p.checked(ROOT,receipt['pack_intent_ref']);need(json.loads(intent.read_bytes())['plan']==plan,'ORIGINAL_PACK_PLAN_CHANGED');known.append(receipt['pack_intent_ref'])
  import boto3
  from botocore.config import Config
  cfg=json.loads((ROOT/'config/campaign.json').read_bytes());need(cfg['aws']['account']=='356764711652'and cfg['aws']['region']=='us-west-1'and cfg['aws']['bucket']==p.BUCKET,'AWS_SCOPE_CHANGED');session=boto3.Session(profile_name=cfg['aws']['profile'],region_name='us-west-1');identity=session.client('sts',config=Config(retries={'total_max_attempts':1})).get_caller_identity();need(identity['Account']=='356764711652','WRONG_ACCOUNT');client=session.client('s3',config=Config(retries={'total_max_attempts':1}));return p.offload(ROOT,plan,receipt,out,client,lambda:shutil.disk_usage(ROOT).free,inspect=lambda root,value:inspect_offload(value,known,out,receipt,plan_ref,review_ref),authorization={'plan_ref':plan_ref,'root_review_ref':review_ref,'operations_tool_ref':p.ref(ROOT,Path(__file__).resolve()),'preserve_tool_ref':p.ref(ROOT,HERE/'preserve.py')})

def inspect_offload(plan,known,out,receipt,plan_ref,review_ref):
 refs=list(known);intent=out/'upload-intent.json'
 if intent.exists():
  authorization={'plan_ref':plan_ref,'root_review_ref':review_ref,'operations_tool_ref':p.ref(ROOT,Path(__file__).resolve()),'preserve_tool_ref':p.ref(ROOT,HERE/'preserve.py')}
  expected={'bucket':p.BUCKET,'key':p.REMOTE+'/'+hashlib.sha256(p.encoded(plan)).hexdigest()+'/'+receipt['archive_ref']['sha256']+'/archive.tar.gz','archive_ref':receipt['archive_ref'],'plan_sha256':hashlib.sha256(p.encoded(plan)).hexdigest(),'originals_preserved':True,'authorization':authorization}
  need(intent.read_bytes()==p.encoded(expected),'EXACT_UPLOAD_INTENT_CHANGED');refs.append(p.ref(ROOT,intent))
 return validate_plan(plan,refs)

def reclaim(plan_path,plan_sha,review_path):
 plan,review,plan_ref,review_ref=reviewed(plan_path,plan_sha,review_path,'ROOT_APPROVED_EXACT_THREE_VM_RECLAIM');lock,*_=tools();remote_ref=review['remote_receipt_ref'];remote=json_ref(remote_ref);assessment=json_ref(review['independent_restore_assessment_ref']);need(assessment.get('status')=='INDEPENDENTLY_VERIFIED_THREE_VM_REMOTE_FULLGET_DECODE_ORIGINALS_PRESERVED'and assessment.get('remote_receipt_ref')==remote_ref,'ACTUAL_INDEPENDENT_RESTORE_PROOF_REQUIRED');need(remote['status']=='REMOTE_FULL_GET_AND_DECODE_RESTORE_PROOF_ORIGINALS_PRESERVED'and remote['originals_preserved']is True,'REMOTE_PROOF_REQUIRED');need(remote['decoded_exact_index']==p.index(plan),'EXACT_RESTORATION_INDEX_REQUIRED');get=remote['remote_full_get'];need(get['bucket']==p.BUCKET and get['key'].startswith(p.REMOTE+'/')and get['verification']=='DOWNLOADED_FULL_OBJECT_SHA256'and get['sha256']==remote['archive_receipt']['archive_ref']['sha256'],'EXACT_REMOTE_OBJECT_REQUIRED')
 authorization=remote['authorization'];need(authorization['plan_ref']==plan_ref and authorization['operations_tool_ref']==p.ref(ROOT,Path(__file__).resolve())and authorization['preserve_tool_ref']==p.ref(ROOT,HERE/'preserve.py'),'OFFLOAD_AUTHORIZATION_CHANGED');offload_review=json_ref(authorization['root_review_ref']);need(offload_review.get('status')=='ROOT_APPROVED_EXACT_THREE_VM_OFFLOAD_ONLY'and offload_review.get('plan_ref')==plan_ref,'EXACT_OFFLOAD_ROOT_REVIEW_CHANGED')
 action_ref=review['remote_action_terminal_ref'];action=json_ref(action_ref);action_dir=p.safe(ROOT,action_ref['path']).parent;child=json.loads((action_dir/'command-exit.json').read_bytes());started=json.loads((action_dir/'command-started.json').read_bytes());need(action.get('status')=='SUCCEEDED'and child.get('exit_code')==0 and action['argv']==child['argv']==started['argv'],'ACTUAL_OFFLOAD_ACTION_REQUIRED');argv=action['argv'];need(str(Path(__file__).relative_to(ROOT))in argv and 'offload'in argv and plan_path in argv and plan_sha in argv,'OFFLOAD_ACTION_SUBJECT_CHANGED');stdout=action_dir/'command.stdout.log';stderr=action_dir/'command.stderr.log';need(p.digest(stdout)==child['stdout_sha256']and p.digest(stderr)==child['stderr_sha256']and json.loads(stdout.read_bytes())==remote,'GENUINE_REMOTE_RECEIPT_STDOUT_JOIN');need(assessment.get('remote_action_terminal_ref')==action_ref,'INDEPENDENT_ACTION_JOIN')
 need(review.get('local_spool_refs')==[remote['archive_receipt']['archive_ref'],get['local_spool_ref']],'EXACT_TWO_DERIVED_SPOOL_REVIEW_REQUIRED');archive=p.checked(ROOT,remote['archive_receipt']['archive_ref']);idx=p.index(plan);p.old_verifier(ROOT)(archive,idx)
 for spool in review['local_spool_refs']:need(p.checked(ROOT,spool).is_relative_to(ROOT/'evidence/qualification/vm-three-body-preservation')and spool['sha256']==get['sha256']and spool['bytes']==get['bytes'],'EXACT_CURRENT_SPOOL_REQUIRED')
 with lock(ROOT):
  known=[plan_ref,p.ref(ROOT,p.safe(ROOT,review_path)),remote_ref,review['independent_restore_assessment_ref'],remote['archive_receipt']['index_ref']];pack=p.checked(ROOT,remote['archive_receipt']['pack_intent_ref']);need(json.loads(pack.read_bytes())['plan']==plan,'PACK_INTENT_CHANGED');known.append(remote['archive_receipt']['pack_intent_ref']);local_receipt=archive.parent/'archive-receipt.json';need(json.loads(local_receipt.read_bytes())==remote['archive_receipt'],'LOCAL_RECEIPT_CHANGED');known.append(p.ref(ROOT,local_receipt));upload=p.checked(ROOT,remote['upload_intent_ref']);need(upload==p.safe(ROOT,remote_ref['path']).parent/'upload-intent.json','UPLOAD_INTENT_LOCATION_CHANGED');need(json.loads(upload.read_bytes())['archive_ref']==remote['archive_receipt']['archive_ref'],'UPLOAD_INTENT_CHANGED');known.append(p.ref(ROOT,upload));p.assert_sources(ROOT,plan);before=validate_plan(plan,known);area=HERE/'reclaim-transactions';need(not area.exists()or all((x/'terminal.json').is_file()for x in area.iterdir()),'UNFINISHED_TRANSACTION_REFUSED');tx=area/uuid.uuid4().hex;p.publish(tx/'intent.json',{'plan_ref':plan_ref,'review_ref':p.ref(ROOT,p.safe(ROOT,review_path)),'remote_receipt_ref':remote_ref,'files':plan['files'],'protected_before':before});known.append(p.ref(ROOT,tx/'intent.json'))
  try:
   for i,row in enumerate(p.rows(plan)):
    # Every remaining original is stat/SHA checked immediately before unlink.
    p.live(ROOT);need(snapshot()==plan['protected_before'],'PROTECTED_CONTEXT_CHANGED');need(references(plan,known)==plan['historical_reference_refs'],'REFERENCE_CONTEXT_CHANGED');path=p.safe(ROOT,row['path']);need(p.identity(path)==row['stat']and p.digest(path)==row['sha256']and p.identity(path)==row['stat'],'ORIGINAL_BODY_CHANGED');p.publish(tx/f'{i:02d}-started.json',row);known.append(p.ref(ROOT,tx/f'{i:02d}-started.json'));p.live(ROOT);need(p.identity(path)==row['stat'],'FINAL_SOURCE_CHANGED');path.unlink();fd=os.open(path.parent,os.O_RDONLY)
    try:os.fsync(fd)
    finally:os.close(fd)
    p.publish(tx/f'{i:02d}-done.json',{'path':row['path'],'sha256':row['sha256']});known.append(p.ref(ROOT,tx/f'{i:02d}-done.json'))
   need(snapshot()==plan['protected_before'],'PROTECTED_POSTCHECK_CHANGED');need(tools()[1](ROOT)==plan['source_freeze_sha256'],'POST_SOURCE_CHANGED')
   spools=[remote['archive_receipt']['archive_ref'],get['local_spool_ref']];need(review.get('local_spool_refs')==spools,'EXACT_TWO_DERIVED_SPOOL_REVIEW_REQUIRED')
   for i,v in enumerate(spools):
    path=p.checked(ROOT,v);need(path.is_relative_to(ROOT/'evidence/qualification/vm-three-body-preservation')and v['sha256']==get['sha256']and v['bytes']==get['bytes'],'SPOOL_NOT_EXACT_REMOTE_VERIFIED_COPY');p.publish(tx/f'spool-{i}-intent.json',v);path.unlink();fd=os.open(path.parent,os.O_RDONLY)
    try:os.fsync(fd)
    finally:os.close(fd)
    p.publish(tx/f'spool-{i}-done.json',{'local_ref':v,'remote_full_get':get})
   free=shutil.disk_usage(ROOT).free;p.publish(tx/'terminal.json',{'status':'ORIGINALS_REMOTE_PRESERVED_LOCAL_THREE_ABSENT'if free>=p.WORKER_MIN else'LOCAL_RECLAIM_DONE_HEADROOM_INCOMPLETE','free_after':free,'worker_floor_bytes':p.WORKER_MIN,'dispatch_admitted':False,'remote_receipt_ref':remote_ref});need(free>=p.WORKER_MIN,'WORKER_FLOOR_NOT_RESTORED');return {'transaction':str(tx.relative_to(ROOT)),'status':'LOCAL_RECLAIM_NOT_DISPATCH_ADMISSION'}
  except BaseException as e:p.publish(tx/'failure.json',{'status':'PARTIAL_RECLAIM_REQUIRES_MANUAL_REVIEW','type':type(e).__name__,'message':str(e)[:2048]});raise

if __name__=='__main__':
 a=argparse.ArgumentParser();a.add_argument('stage',choices=['prepare','archive','offload','reclaim']);a.add_argument('--output');a.add_argument('--plan');a.add_argument('--plan-sha256');a.add_argument('--review');a.add_argument('--archive-receipt-ref');v=a.parse_args()
 if v.stage=='prepare':need(v.output and not any([v.plan,v.plan_sha256,v.review,v.archive_receipt_ref]),'PREPARE_ONLY');result=prepare(v.output)
 else:
  need(v.plan and v.plan_sha256 and v.review,'EXACT_PLAN_REVIEW_REQUIRED')
  if v.stage=='archive':need(v.output,'OUTPUT_REQUIRED');result=archive(v.plan,v.plan_sha256,v.review,v.output)
  elif v.stage=='offload':need(v.output and v.archive_receipt_ref,'OFFLOAD_REFS_REQUIRED');result=offload(v.plan,v.plan_sha256,v.review,v.archive_receipt_ref,v.output)
  else:need(not v.output and not v.archive_receipt_ref,'RECLAIM_REVIEW_BOUND_ONLY');result=reclaim(v.plan,v.plan_sha256,v.review)
 print(json.dumps(result,sort_keys=True,indent=2))
