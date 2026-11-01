"""Finite standalone archive qualification. Default help; root reviews every external stage."""
import argparse,base64,contextlib,hashlib,importlib.util,io,json,os,sys,time,uuid,zipfile
from pathlib import Path
HERE=Path(__file__).resolve().parent;ROOT=HERE.parents[2]
ACCOUNT='356764711652';REGION='us-west-1';ROLE='arn:aws:iam::356764711652:role/LambdaBasicExecutionRole-harsh'
PURPOSE='STANDALONE_ARCHIVE_RESTORE_QUALIFICATION_NOT_QUERY_OR_MODEL'
CONFIG_BASE={'Runtime':'python3.13','Role':ROLE,'Handler':'handler.lambda_handler','Architectures':['x86_64'],'MemorySize':1024,'Timeout':900,'EphemeralStorage':{'Size':3072}}
LEDGER_KEYS=('session_ledger_path','job_ledger_path','job_registry_path','job_status_path')
def need(v,c):
 if not v:raise ValueError(c)
def sha(raw):return hashlib.sha256(raw).hexdigest()
def enc(v):return (json.dumps(v,sort_keys=True,indent=2,allow_nan=False)+'\n').encode()
def canonical(v):return json.dumps(v,sort_keys=True,separators=(',',':'),allow_nan=False).encode()
def safe(root,name):
 p=Path(name);need(not p.is_absolute()and '..'not in p.parts and p.parts,'SAFE_RELATIVE_REQUIRED');q=Path(root)
 for x in p.parts:q/=x;need(not q.is_symlink(),'SYMLINK_REFUSED')
 return q
def ref(root,path):
 path=Path(path);safe(root,str(path.relative_to(root)));raw=path.read_bytes();return {'path':str(path.relative_to(root)),'bytes':len(raw),'sha256':sha(raw)}
def checked(root,r,cap=32*1024**2):
 need(type(r['bytes'])is int and 0<=r['bytes']<=cap,'REFERENCE_CAP');p=safe(root,r['path'])
 with p.open('rb')as f:raw=f.read(r['bytes']+1)
 need(len(raw)==r['bytes']and sha(raw)==r['sha256'],'REFERENCE_CHANGED');return raw
def create(path,v):
 raw=enc(v);need(len(raw)<=4*1024**2,'METADATA_CAP');path.parent.mkdir(parents=True,exist_ok=True)
 with path.open('xb')as f:f.write(raw);f.flush();os.fsync(f.fileno())
 fd=os.open(path.parent,os.O_RDONLY)
 try:os.fsync(fd)
 finally:os.close(fd)
def raw_create(path,raw):
 path.parent.mkdir(parents=True,exist_ok=True)
 with path.open('xb')as f:f.write(raw);f.flush();os.fsync(f.fileno())
def module(name,path):
 s=importlib.util.spec_from_file_location(name,path);m=importlib.util.module_from_spec(s);s.loader.exec_module(m);return m
def verify_packet(root):
 inventory=json.loads((HERE/'inventory.json').read_bytes())
 for r in inventory['files']:
  need(Path(r['path']).is_relative_to(HERE.relative_to(root)),'LOCAL_INVENTORY_SCOPE');checked(root,r)
 return ref(root,HERE/'inventory.json')

def native(root):
 need(Path(root).resolve()==ROOT,'EXACT_ROOT');verify_packet(root);pins=json.loads((HERE/'source-pins.json').read_bytes())
 for r in pins['references']:checked(root,r)
 sys.path.insert(0,str(root/'python'));import campaign,controller,archive_auditor_session
 for m in (campaign,controller,archive_auditor_session):need(Path(m.__file__).resolve()==root/'python'/(m.__name__+'.py'),'NATIVE_MODULE_ORIGIN')
 guard=module('qualification_countonly_guard',root/pins['reserve_guard_ref']['path']);need(sha((root/pins['reserve_guard_ref']['path']).read_bytes())==pins['reserve_guard_ref']['sha256'],'RESERVE_GUARD_CHANGED')
 admission=module('actual_analysis_terminal',root/pins['admission_ref']['path']);policy=json.loads((root/'python/archive_auditor_binding.json').read_bytes());need(Path(admission.ROOT).resolve()==root,'TERMINAL_ROOT')
 paths={k:safe(root,policy[k])for k in LEDGER_KEYS};need(Path(admission.LEDGER).resolve()==paths['session_ledger_path'],'TERMINAL_LEDGER');need(controller.shared_governance_root(root,campaign.configuration(root))==root,'GOVERNANCE_ROOT')
 return campaign,controller,guard,admission,paths

def bundle(handler_raw):
 out=io.BytesIO()
 with zipfile.ZipFile(out,'w',compression=zipfile.ZIP_DEFLATED,compresslevel=9)as z:
  info=zipfile.ZipInfo('handler.py',(1980,1,1,0,0,0));info.compress_type=zipfile.ZIP_DEFLATED;info.external_attr=0o100644<<16;z.writestr(info,handler_raw,compress_type=zipfile.ZIP_DEFLATED,compresslevel=9)
 return out.getvalue()
def expected_config(package_sha,config):
 env={'VM_ARCHIVE_VERIFIER_CONFIG':enc(config).decode(),'VM_ARCHIVE_VERIFIER_CONFIG_SHA256':sha(enc(config)),'VM_VERIFIER_PACKAGE_SHA256':package_sha}
 need(sum(len(k.encode())+len(v.encode())for k,v in env.items())<=4096,'LAMBDA_ENVIRONMENT_4K_CAP');return dict(CONFIG_BASE,Environment={'Variables':env})
def verify_config(actual,subject):
 need(actual.get('ResponseMetadata',{}).get('HTTPStatusCode')==200 and bool(actual.get('ResponseMetadata',{}).get('RequestId'))and actual.get('ResponseMetadata',{}).get('RetryAttempts',0)==0,'GETCONFIG_HTTP');need(actual.get('FunctionName')==subject['function_name']and actual.get('FunctionArn')==subject['function_arn']and actual.get('Version')==subject['version'],'QUALIFIED_FUNCTION_IDENTITY');need(actual.get('State')=='Active'and actual.get('LastUpdateStatus')=='Successful','QUALIFIED_FUNCTION_NOT_ACTIVE')
 need(actual.get('CodeSha256')==base64.b64encode(bytes.fromhex(subject['package_sha256'])).decode(),'QUALIFIED_CODE_CHANGED')
 for key,value in subject['function_config'].items():need(actual.get(key)==value,'QUALIFIED_CONFIG_CHANGED:'+key)
 need(not actual.get('Layers')and not actual.get('VpcConfig',{}).get('VpcId')and not actual.get('FileSystemConfigs'),'UNEXPECTED_FUNCTION_ATTACHMENT')
 return True

def sdk(root,read_timeout=930):
 import boto3
 from botocore.config import Config
 cfg=json.loads((root/'config/campaign.json').read_bytes());need(cfg['aws']['account']==ACCOUNT and cfg['aws']['region']==REGION,'AWS_CONFIG_SCOPE');session=boto3.Session(profile_name=cfg['aws']['profile'],region_name=REGION);options=Config(retries={'total_max_attempts':1},connect_timeout=10,read_timeout=read_timeout);sts=session.client('sts',config=options).get_caller_identity();need(sts['Account']==ACCOUNT,'WRONG_ACCOUNT');return session.client('lambda',config=options),session.client('s3',config=options)
def review(root,subject,review_ref,stage,output=None):
 r=json.loads(checked(root,review_ref));need(r.get('status')=='ROOT_APPROVED_EXACT_'+stage+'_ARCHIVE_QUALIFICATION'and r.get('subject_sha256')==sha(enc(subject))and r.get('operator_ref')==ref(root,HERE/'operator.py')and r.get('purpose')==PURPOSE,'EXACT_STAGE_ROOT_REVIEW');need(output is None or r.get('output_directory')==output,'EXACT_REVIEWED_OUTPUT');return r

def protect_transition(root,original_plan,original_operations,paths,before,appended):
 """108 static identities plus FOUR explicit append-only accounting transitions."""
 a=module('operator_accounting',HERE/'accounting.py');current=original_operations.snapshot();account_names={str(p.relative_to(root))for p in paths.values()};need(len(account_names)==4,'FOUR_ACCOUNTING_PATHS')
 for name,value in original_plan['protected_before'].items():
  if name not in account_names:need(current.get(name)==value,'NON_ACCOUNTING_PROTECTED_CHANGED:'+name)
 after={}
 for key,path in paths.items():after[key]=a.transition(path,before[key],appended.get(key,[]))
 return {'non_accounting_protected_unchanged':True,'accounting_prefix_transitions':after,'original_112_protected_unchanged_claimed':False}

def no_pending(root,controller,paths):
 for block in ('readiness','stress','calibration','overhead','faults','auxiliary','discovery'):
  records=controller.read_records(controller.ledger_path(root,block));ds={x['attempt_id']for x in records if x['record_type']=='DISPATCH'};ts={x['attempt_id']for x in records if x['record_type']in('OUTCOME','RESOLUTION')};need(ds==ts,'PENDING_QUERY:'+block)
 raw=paths['session_ledger_path'].read_bytes()if paths['session_ledger_path'].exists()else b'';need(not raw or raw.endswith(b'\n'),'SESSION_TORN');rows=[json.loads(x)for x in raw.splitlines()];need({x['attempt_id']for x in rows if x['record_type']=='DISPATCH'}=={x['attempt_id']for x in rows if x['record_type']in('OUTCOME','RESOLUTION')},'PENDING_ANALYSIS_SESSION')

def pending_result(path,error):
 create(path,{'status':'AMBIGUOUS_OR_FAILED_AFTER_CHARGE_REQUIRES_RECONCILIATION_NOT_RETRY','type':type(error).__name__,'message':str(error)[:2048],'charge_refunded':False,'invoke_retry_authorized':False})

HANDLER_PACKET='evidence/qualification/vm-archive-in-region-verifier-candidate-v2'
V3='evidence/qualification/vm-three-body-lossless-candidate-v3'
PLAN='evidence/qualification/vm-three-body-subjects-v1/after-v5-cap2-1/plan.json'
INDEX_ACTION='5e87f9e08fc744c8937425fd9c637a63'
ROLE_ACTION='22ae01dfa8e6403cb24ba3e7aae29d3d'
RESTORE_ACTION='8d2f33c0584448939459d56bdd28aef1'
BUILD_ACTION='39da176ddcc343f49de2c3dc1c6172b8'
EXISTING_BUNDLE='evidence/qualification/vm-archive-in-region-verifier-build-v2/bundle.zip'
def action_provenance(root,aid):
 d=root/'evidence/actions'/aid;t=json.loads((d/'terminal.json').read_bytes());s=json.loads((d/'command-started.json').read_bytes());e=json.loads((d/'command-exit.json').read_bytes());need(t['status']=='SUCCEEDED'and t['exit_code']==e['exit_code']==0 and t['argv']==s['argv']==e['argv'],'NATIVE_ACTION_PROVENANCE')
 need(ref(root,d/'command.stdout.log')['sha256']==e['stdout_sha256']and ref(root,d/'command.stderr.log')['sha256']==e['stderr_sha256'],'ACTION_LOG_CHANGED');return json.loads((d/'command.stdout.log').read_bytes())
def helpers(root):
 verify_packet(root);pins=json.loads((HERE/'source-pins.json').read_bytes())
 for r in pins['references']:checked(root,r)
 o=module('qualification_preservation_guard',root/V3/'operations.py');h=module('qualification_handler_builder',root/HANDLER_PACKET/'builder.py');return o,h

def prepared_guard(root,subject,appended=None):
 campaign,controller,guard,admission,paths=native(root);o,h=helpers(root);plan=json.loads(checked(root,subject['original_plan_ref']));before=subject['accounting_before'];a=module('operator_accounting',HERE/'accounting.py')
 # Body/header/liveness/source checks stay genuine. ONLY four explicit accounting
 # prefixes may differ; original plan is never written or relabelled unchanged.
 o.p.live(root);o.git_untracked();o.p.backing(root,plan);o.p.assert_sources(root,plan);need(o.tools()[1](root)==plan['source_freeze_sha256'],'SOURCE_CHANGED');need(not(root/'evidence/control/stop-resumed.json').exists()and not(root/'evidence/control/stop-resumed.json').is_symlink(),'ACK_PRESENT')
 need(o.references(plan)==subject['reference_snapshot'],'REFERENCE_SET_CHANGED')
 transition=protect_transition(root,plan,o,paths,before,appended or {})
 cfg=campaign.configuration(root)
 with guard.reserve_guards(cfg):budget=controller.shared_budget_summary(root,cfg)
 return campaign,controller,guard,admission,paths,cfg,budget,transition

def prepare(root,job_id,source_review_ref,output):
 root=Path(root).resolve();need(str(uuid.UUID(job_id))==job_id,'JOB_UUID');campaign,controller,guard,admission,paths=native(root);o,h=helpers(root);cfg=campaign.configuration(root);target=safe(root,output);need(Path(output).is_relative_to('evidence/qualification/vm-archive-operator-subjects-v1')and not target.parent.exists(),'NEW_SUBJECT_NAMESPACE')
 with campaign.campaign_lock(root):
  source_review=json.loads(checked(root,source_review_ref));need(source_review.get('status')=='GO_SOURCE_ONLY'and source_review.get('handler_inventory_ref')==ref(root,root/HANDLER_PACKET/'inventory.json')and source_review.get('operator_inventory_ref')==ref(root,HERE/'inventory.json'),'INDEPENDENT_SOURCE_REVIEW_REQUIRED')
  index=action_provenance(root,INDEX_ACTION);restoration=action_provenance(root,RESTORE_ACTION);need(restoration['status']=='FAILED_ARTIFACT_RESTORE_MANIFEST_REMOTE_FULL_GET_SHA_VERIFIED','ACTUAL_RESTORE_MANIFEST_PROOF');manifest={k:restoration['remote_manifest'][k]for k in ('bucket','key','bytes','sha256')};need(index['status']=='RESTORE_INDEX_REMOTE_FULL_GET_SHA_VERIFIED'and index['remote_index']['bytes']==2171,'ACTUAL_INDEX_UPLOAD_PROOF');role=action_provenance(root,ROLE_ACTION);need(ROLE in json.dumps(role),'ACTUAL_EXISTING_ROLE_PROVENANCE')
  plan=json.loads((root/PLAN).read_bytes());reference_snapshot=o.references(plan);need(all(x in reference_snapshot for x in plan['historical_reference_refs']),'HISTORICAL_REFERENCE_LOST');projected=dict(plan,historical_reference_refs=reference_snapshot);o.validate_plan(projected);no_pending(root,controller,paths)
  with guard.reserve_guards(cfg):budget=controller.assert_combined_dispatch_budget(root,cfg)
  config=h.config_for_job(job_id,index['remote_index']['key'],restore_manifest_ref=manifest);raw=checked(root,ref(root,root/HANDLER_PACKET/'verifier.py'));package=h.bundle_bytes();need(package==bundle(raw),'DETERMINISTIC_BUILDER_PARITY');package_sha=sha(package);need(len(package)<4*1024**2,'BUNDLE_CAP')
  subject={'schema_version':1,'status':'UNAPPROVED_STANDALONE_ARCHIVE_QUALIFICATION','purpose':PURPOSE,'job_id':job_id,'session_id':str(uuid.uuid4()),'attempt_id':str(uuid.uuid4()),'operator_ref':ref(root,HERE/'operator.py'),'accounting_tool_ref':ref(root,HERE/'accounting.py'),'source_review_ref':source_review_ref,'handler_inventory_ref':ref(root,root/HANDLER_PACKET/'inventory.json'),'config':config,'config_sha256':sha(enc(config)),'package_sha256':package_sha,'package_bytes':len(package),'function_name':'harsh-lambda-granular-v3-r10-preserve-'+package_sha[:12],'function_config':expected_config(package_sha,config),'index_upload_action_ref':ref(root,root/'evidence/actions'/INDEX_ACTION/'terminal.json'),'index_locator':index['remote_index'],'original_plan_ref':ref(root,root/PLAN),'reference_snapshot':reference_snapshot,'accounting_before':{k:a.prefix(p)for k,p in paths.items()}if(a:=module('prepare_accounting',HERE/'accounting.py'))else{},'preparation_budget':budget,'query_admission':False}
  built=action_provenance(root,BUILD_ACTION);package_ref=ref(root,root/EXISTING_BUNDLE);need(built['zip_sha256']==package_sha==package_ref['sha256']and checked(root,package_ref,4*1024**2)==package,'ACTUAL_EXISTING_BUILD_JOIN');subject['package_ref']=package_ref;subject['build_action_ref']=ref(root,root/'evidence/actions'/BUILD_ACTION/'terminal.json');create(target,subject);return {'subject_ref':ref(root,target),'package_ref':package_ref,'status':subject['status'],'cloud_calls':0}

def validate_subject(root,subject):
 o,h=helpers(root);index=action_provenance(root,INDEX_ACTION);restoration=action_provenance(root,RESTORE_ACTION);manifest={k:restoration['remote_manifest'][k]for k in ('bucket','key','bytes','sha256')};need(subject.get('status')=='UNAPPROVED_STANDALONE_ARCHIVE_QUALIFICATION'and subject.get('purpose')==PURPOSE and subject.get('query_admission')is False,'SUBJECT_SCOPE')
 for key in ('job_id','session_id','attempt_id'):need(str(uuid.UUID(subject[key]))==subject[key],'SUBJECT_UUID')
 need(len({subject[k]for k in ('job_id','session_id','attempt_id')})==3,'DISTINCT_JOB_SESSION_ATTEMPT')
 need(subject['operator_ref']==ref(root,HERE/'operator.py')and subject['accounting_tool_ref']==ref(root,HERE/'accounting.py')and subject['handler_inventory_ref']==ref(root,root/HANDLER_PACKET/'inventory.json'),'SUBJECT_SOURCES_CHANGED')
 source_review=json.loads(checked(root,subject['source_review_ref']));need(source_review.get('status')=='GO_SOURCE_ONLY'and source_review.get('handler_inventory_ref')==subject['handler_inventory_ref']and source_review.get('operator_inventory_ref')==ref(root,HERE/'inventory.json'),'SOURCE_REVIEW_CHANGED')
 need(subject['index_locator']==index['remote_index']and subject['index_upload_action_ref']==ref(root,root/'evidence/actions'/INDEX_ACTION/'terminal.json'),'INDEX_ORIGIN_CHANGED')
 config=h.config_for_job(subject['job_id'],index['remote_index']['key'],restore_manifest_ref=manifest);need(subject['config']==config and subject['config_sha256']==sha(enc(config)),'EXACT_HANDLER_CONFIG')
 package=h.bundle_bytes();need(package==bundle(checked(root,ref(root,root/HANDLER_PACKET/'verifier.py'))),'DETERMINISTIC_BUILDER_PARITY');need(subject['package_sha256']==sha(package)and subject['package_bytes']==len(package)and subject['function_name']=='harsh-lambda-granular-v3-r10-preserve-'+sha(package)[:12]and subject['function_config']==expected_config(sha(package),config),'EXACT_BUNDLE_FUNCTION_CONFIG')
 need(subject['original_plan_ref']==ref(root,root/PLAN),'EXACT_ORIGINAL_PLAN');built=action_provenance(root,BUILD_ACTION);need(subject['package_ref']==ref(root,root/EXISTING_BUNDLE)and built['zip_sha256']==subject['package_sha256']and subject['build_action_ref']==ref(root,root/'evidence/actions'/BUILD_ACTION/'terminal.json'),'ACTUAL_BUILD_CHANGED')
 return subject

def deploy(root,subject_ref,package_ref,review_ref,output):
 root=Path(root).resolve();subject=validate_subject(root,json.loads(checked(root,subject_ref)));review(root,subject,review_ref,'DEPLOY',output);raw=checked(root,package_ref,4*1024**2);need(package_ref==subject['package_ref']and sha(raw)==subject['package_sha256']and len(raw)==subject['package_bytes'],'PACKAGE_CHANGED');campaign,*_=native(root);out=safe(root,output);need(Path(output).is_relative_to('evidence/qualification/vm-archive-operator-executions-v1')and not out.exists(),'NEW_DEPLOY_OUTPUT')
 with campaign.campaign_lock(root):
  prepared_guard(root,subject);global_intent=safe(root,'evidence/control/archive-preservation-helper-create/'+subject['function_name']+'.json');need(not global_intent.exists(),'CREATE_ALREADY_INTENDED_READONLY_RECONCILIATION_REQUIRED');out.mkdir(parents=True);create(global_intent,{'subject_ref':subject_ref,'root_review_ref':review_ref,'output_directory':output,'one_create_only':True});create(out/'create-intent.json',{'subject_ref':subject_ref,'review_ref':review_ref,'package_ref':package_ref,'function_name':subject['function_name'],'create_once':True,'retry_allowed':False});lam,s3=sdk(root,120)
  try:
   # Single request, Publish=True. Any failure/ambiguity prohibits a second Create.
   response=lam.create_function(FunctionName=subject['function_name'],Code={'ZipFile':raw},Publish=True,**subject['function_config']);raw_create(out/'create-response.bin',enc(response));need(response.get('ResponseMetadata',{}).get('HTTPStatusCode')==201,'CREATE_HTTP');version=response.get('Version');need(isinstance(version,str)and version.isdecimal()and int(version)>0,'PUBLISHED_VERSION_REQUIRED');arn=f"arn:aws:lambda:{REGION}:{ACCOUNT}:function:{subject['function_name']}:{version}";need(response['FunctionArn'].removesuffix(':'+version)==arn.removesuffix(':'+version),'CREATE_FUNCTION_ARN');create(out/'deployment.json',{'status':'CREATED_ONCE_REQUIRES_FRESH_QUALIFIED_READBACK','subject_ref':subject_ref,'create_response_ref':ref(root,out/'create-response.bin'),'function_name':subject['function_name'],'function_arn':arn,'version':version,'package_sha256':subject['package_sha256']});return ref(root,out/'deployment.json')
  except BaseException as error:create(out/'failure.json',{'status':'CONTROL_PLANE_AMBIGUITY_OR_FAILURE_NO_RETRY','type':type(error).__name__,'message':str(error)[:2048],'invoke_performed':False});raise

def readback(root,subject_ref,deployment_ref,review_ref,output):
 root=Path(root).resolve();subject=validate_subject(root,json.loads(checked(root,subject_ref)));review(root,subject,review_ref,'READBACK',output);deployment=json.loads(checked(root,deployment_ref));need(deployment['subject_ref']==subject_ref and deployment['package_sha256']==subject['package_sha256'],'DEPLOY_SUBJECT_JOIN');full=dict(subject,version=deployment['version'],function_arn=deployment['function_arn']);campaign,*_=native(root);out=safe(root,output);need(Path(output).is_relative_to('evidence/qualification/vm-archive-operator-executions-v1')and not out.exists(),'NEW_READBACK_OUTPUT')
 with campaign.campaign_lock(root):
  prepared_guard(root,subject);lam,s3=sdk(root,120);actual=lam.get_function_configuration(FunctionName=subject['function_name'],Qualifier=deployment['version']);verify_config(actual,full)
  # Revalidate existing small uploaded index, never PUT a second time.
  idx=subject['index_locator'];request={'Bucket':idx['bucket'],'Key':idx['key'],'IfMatch':idx['etag'],'ExpectedBucketOwner':ACCOUNT}
  if idx.get('version_id')is not None:request['VersionId']=idx['version_id']
  response=s3.get_object(**request);body=response['Body']
  try:raw=body.read(idx['bytes']+1);need(len(raw)==idx['bytes']and sha(raw)==idx['sha256']and body.read(1)==b'','INDEX_FULL_GET_CHANGED')
  finally:body.close()
  need(response.get('ContentLength')==idx['bytes']and response.get('ETag')==idx['etag']and response.get('ResponseMetadata',{}).get('HTTPStatusCode')==200 and bool(response.get('ResponseMetadata',{}).get('RequestId'))and response.get('ResponseMetadata',{}).get('RetryAttempts',0)==0,'INDEX_RESPONSE_CHANGED');out.mkdir(parents=True);raw_create(out/'qualified-config.bin',enc(actual));raw_create(out/'index-full-get.bin',raw);create(out/'readback.json',{'status':'ACTUAL_QUALIFIED_CONFIG_AND_INDEX_GET_VERIFIED_NOT_INVOKED','subject_ref':subject_ref,'deployment_ref':deployment_ref,'qualified_config_ref':ref(root,out/'qualified-config.bin'),'index_local_ref':ref(root,out/'index-full-get.bin'),'function_arn':deployment['function_arn'],'version':deployment['version'],'package_sha256':subject['package_sha256']});return ref(root,out/'readback.json')

def get_small_proof(s3,subject,result):
 need(result.get('schema_version')==1 and result.get('status')=='REMOTE_IN_REGION_FULL_GET_SHA_AND_TAR_RESTORE_PROOF_NOT_UNLINK'and result.get('job_id')==subject['job_id']and result.get('config_sha256')==subject['config_sha256']and result.get('unlink_authorized')is False,'HELPER_RESULT_SCOPE')
 locator=result['proof_ref'];need(locator['bucket']==subject['config']['archive']['bucket']and locator['key']==subject['config']['proof_prefix']+'/proof.json'and type(locator['bytes'])is int and 0<locator['bytes']<=65536,'EXACT_SMALL_PROOF_LOCATOR');request={'Bucket':locator['bucket'],'Key':locator['key'],'ExpectedBucketOwner':ACCOUNT}
 if locator.get('version_id')is not None:request['VersionId']=locator['version_id']
 if locator.get('etag'):request['IfMatch']=locator['etag']
 response=s3.get_object(**request);body=response['Body']
 try:raw=body.read(locator['bytes']+1);need(len(raw)==locator['bytes']and body.read(1)==b''and sha(raw)==locator['sha256'],'SMALL_PROOF_FULL_GET_SHA')
 finally:body.close()
 need(response.get('ContentLength')==locator['bytes']and response.get('ResponseMetadata',{}).get('HTTPStatusCode')==200 and response.get('ResponseMetadata',{}).get('RetryAttempts',0)==0,'SMALL_PROOF_RESPONSE')
 if locator.get('version_id')is not None:need(response.get('VersionId')==locator['version_id'],'PROOF_VERSION')
 if locator.get('etag'):need(response.get('ETag')==locator['etag'],'PROOF_ETAG')
 proof=json.loads(raw);identity=proof.get('identity',{});need(identity==result.get('identity')and identity.get('package_sha256')==subject['package_sha256']and identity.get('qualified_function_arn')==subject['qualified_function_arn']and identity.get('function_version')==subject['qualified_version'],'REMOTE_QUALIFIED_IDENTITY');need(proof.get('status')==result['status']and proof.get('job_id')==subject['job_id']and proof.get('config_sha256')==subject['config_sha256'],'REMOTE_PROOF_JOB_JOIN')
 decode=proof.get('decode',{});need(decode==result['decode']and decode.get('decoded_original_count')==3 and decode.get('exact_index_members_modes_sizes_sha')is True and decode.get('gzip_fully_drained_eof')is True and decode.get('filesystem_extraction')is False,'REMOTE_DECODE_NOT_COMPLETE')
 full=proof.get('full_get',{});need(full.get('bytes')==subject['config']['archive']['bytes']and full.get('sha256')==subject['config']['archive']['sha256']and full.get('single_full_get')is True and full.get('all_bytes_drained')is True and full.get('automatic_retries')==0,'REMOTE_ARCHIVE_FULL_GET_PROOF')
 restored=proof.get('virtual_restoration');need(restored==result.get('virtual_restoration')and isinstance(restored,dict)and restored.get('count')==3 and restored.get('manifest_sha256')==subject['config']['restore_manifest_ref']['sha256']and len(restored.get('plans',[]))==3 and all(x.get('recreated_file_written')is False for x in restored['plans']),'ALL_THREE_VIRTUAL_RESTORATIONS_REQUIRED');need(proof.get('restore_manifest_ref')==subject['config']['restore_manifest_ref']and proof.get('query_invocations')==0 and proof.get('unlink_authorized')is False,'PROOF_PRESERVATION_SCOPE');return raw,proof

def invoke(root,subject_ref,deployment_ref,readback_ref,review_ref,output):
 root=Path(root).resolve();subject=validate_subject(root,json.loads(checked(root,subject_ref)));approval=review(root,subject,review_ref,'INVOKE_ONCE',output);need(approval.get('deployment_ref')==deployment_ref and approval.get('readback_ref')==readback_ref and approval.get('global_attempt_ceiling')==15584 and approval.get('analysis_session_ceiling')==1536 and approval.get('analysis_jobs_charged')==1,'ACTUAL_PUBLISHED_READBACK_AND_CAP_REVIEW');deployment=json.loads(checked(root,deployment_ref));rb=json.loads(checked(root,readback_ref));need(rb['status']=='ACTUAL_QUALIFIED_CONFIG_AND_INDEX_GET_VERIFIED_NOT_INVOKED'and rb['subject_ref']==deployment['subject_ref']==subject_ref and rb['deployment_ref']==deployment_ref,'READBACK_DEPLOYMENT_JOIN');checked(root,rb['qualified_config_ref']);checked(root,rb['index_local_ref'],65536)
 campaign,controller,guard,admission,paths=native(root);cfg=campaign.configuration(root);out=safe(root,output);need(Path(output).is_relative_to('evidence/qualification/vm-archive-operator-executions-v1')and not out.exists(),'NEW_INVOKE_OUTPUT');a=module('invoke_accounting',HERE/'accounting.py');appended={k:[]for k in LEDGER_KEYS};full=dict(subject,version=deployment['version'],function_arn=deployment['function_arn'])
 with campaign.campaign_lock(root):
  prepared_guard(root,subject);no_pending(root,controller,paths);lam,s3=sdk(root);actual=lam.get_function_configuration(FunctionName=subject['function_name'],Qualifier=deployment['version']);verify_config(actual,full)
  event={'schema_version':1,'job_id':subject['job_id'],'config_sha256':subject['config_sha256']};payload=enc(event);out.mkdir(parents=True);raw_create(out/'qualified-before-invoke.bin',enc(actual));raw_create(out/'request.bin',payload);create(out/'invoke-intent.json',{'status':'INTENT_BEFORE_ANY_LEDGER_APPEND','subject_ref':subject_ref,'review_ref':review_ref,'deployment_ref':deployment_ref,'readback_ref':readback_ref,'session_id':subject['session_id'],'attempt_id':subject['attempt_id'],'request_sha256':sha(payload),'function_arn':deployment['function_arn'],'qualifier':deployment['version'],'exact_one_invoke':True,'retry_allowed':False,'accounting_before':subject['accounting_before']})
  try:
   with guard.reserve_guards(cfg):charge=a.charge(root,cfg,controller,paths,subject['session_id'],subject['attempt_id'],subject['package_sha256'],subject['handler_inventory_ref']['sha256'],deployment['function_arn'],deployment['version'],sha(payload))
   appended['session_ledger_path']=[charge['session_dispatch']];appended['job_ledger_path']=[charge['job_assignment']];appended['job_registry_path']=[charge['job_assignment']];create(out/'charge.json',charge);prepared_guard(root,subject,appended)
   # The only invoke. Crash/transport exception leaves durable charges/pending state;
   # never automatically invoke again or invent a failed-definite/nonexecution result.
   response=lam.invoke(FunctionName=subject['function_name'],Qualifier=deployment['version'],InvocationType='RequestResponse',Payload=payload);body=response['Payload']
   try:raw=body.read(65537);need(len(raw)<=65536 and body.read(1)==b'','INVOKE_RESPONSE_CAP')
   finally:body.close()
   raw_create(out/'invoke-response.bin',raw);metadata={k:v for k,v in response.items()if k!='Payload'};raw_create(out/'invoke-metadata.bin',enc(metadata));need(response.get('StatusCode')==200 and response.get('ExecutedVersion')==deployment['version']and not response.get('FunctionError'),'HELPER_RESPONSE_REQUIRES_REVIEW')
   result=json.loads(raw);proof_subject=dict(subject,qualified_function_arn=deployment['function_arn'],qualified_version=deployment['version']);proof_raw,proof=get_small_proof(s3,proof_subject,result);raw_create(out/'remote-proof.bin',proof_raw);prepared_guard(root,subject,appended)
   event_row=a.job_status(paths,charge['job_assignment'],True);appended['job_status_path']=[event_row]
   evidence={'schema_version':1,'session_id':subject['session_id'],'terminal_status':'COMPLETED','qualification_purpose':PURPOSE,'function_arn':deployment['function_arn'],'package_sha256':subject['package_sha256'],'qualified_version':deployment['version'],'invocation_response_ref':ref(root,out/'invoke-response.bin'),'small_remote_proof_ref':ref(root,out/'remote-proof.bin'),'archive_byte_verification_complete':True,'model_or_query_admission':False,'invocation_response_observed':True};raw_create(out/'session-terminal.bin',enc(evidence));terminal=admission._record_terminal(subject['session_id'],'OUTCOME','COMPLETED',out/'session-terminal.bin');appended['session_ledger_path'].append(terminal['record']);post=prepared_guard(root,subject,appended)
   receipt={'status':'STANDALONE_ARCHIVE_QUALIFICATION_SETTLED_NOT_UNLINK_OR_QUERY_ADMISSION','subject_ref':subject_ref,'root_review_ref':review_ref,'analysis_dispatch_charged':1,'analysis_job_charged':1,'charge_refunded':False,'terminal_result':terminal,'accounting_rows':appended,'four_ledger_prefix_transition':post[-1],'request_ref':ref(root,out/'request.bin'),'response_ref':ref(root,out/'invoke-response.bin'),'proof_local_ref':ref(root,out/'remote-proof.bin'),'remote_proof_ref':result['proof_ref'],'decoded_original_count':3,'unlink_authorized':False,'query_admission':False};create(out/'receipt.json',receipt);return ref(root,out/'receipt.json')
  except BaseException as error:pending_result(out/'failure.json',error);raise

def inspect_small_proof(root,subject_ref,deployment_ref,review_ref):
 """Genuine native read-only proof producer for explicit partial reconciliation."""
 root=Path(root).resolve();subject=validate_subject(root,json.loads(checked(root,subject_ref)));review(root,subject,review_ref,'INSPECT_SMALL_PROOF');deployment=json.loads(checked(root,deployment_ref));campaign,controller,guard,admission,paths=native(root)
 # No operation asserts unchanged accounting here: this is the specifically
 # reviewed read-only path used while the already charged session is pending.
 from actions import run_action
 with campaign.campaign_lock(root):
  lam,s3=sdk(root,120);actual=lam.get_function_configuration(FunctionName=subject['function_name'],Qualifier=deployment['version']);verify_config(actual,dict(subject,version=deployment['version'],function_arn=deployment['function_arn']))
  def callback(directory):
   key=subject['config']['proof_prefix']+'/proof.json';bucket=subject['config']['archive']['bucket'];request={'Bucket':bucket,'Key':key,'ExpectedBucketOwner':ACCOUNT};head=s3.head_object(**request);size=head.get('ContentLength');need(type(size)is int and 0<size<=65536 and head.get('ResponseMetadata',{}).get('HTTPStatusCode')==200,'SMALL_PROOF_HEAD');request['IfMatch']=head['ETag']
   if head.get('VersionId')is not None:request['VersionId']=head['VersionId']
   response=s3.get_object(**request);body=response['Body']
   try:raw=body.read(size+1);need(len(raw)==size and body.read(1)==b'','SMALL_PROOF_BODY_BOUND')
   finally:body.close()
   proof=json.loads(raw);locator={'bucket':bucket,'key':key,'bytes':len(raw),'sha256':sha(raw),'version_id':response.get('VersionId'),'etag':response.get('ETag')};summary={k:proof[k]for k in ('schema_version','status','job_id','config_sha256','identity','decode','virtual_restoration','unlink_authorized')};summary.update(proof_ref=locator,record_kind='SMALL_S3_PROOF_INSPECTION_NOT_INVOKE_RESPONSE');get_small_proof(s3,dict(subject,qualified_function_arn=deployment['function_arn'],qualified_version=deployment['version']),summary);raw_create(directory/'remote-proof.bin',raw);create(directory/'proof-summary.json',summary);return {'artifact_paths':[directory/'remote-proof.bin',directory/'proof-summary.json'],'query_invocations':0,'new_analysis_dispatches':0,'not_an_invoke_response':True}
  receipt=run_action(root,'standalone-archive-proof-inspection',[str(HERE/'operator.py'),'inspect-small-proof','--subject',subject_ref['path'],'--deployment',deployment_ref['path']],callback,inputs=[root/subject_ref['path'],root/deployment_ref['path'],HERE/'operator.py'],why='Read only small terminal proof; no retry or new invocation')
  need(receipt['status']=='SUCCEEDED','ACTUAL_SMALL_PROOF_INSPECTION_FAILED');return {'action_terminal_ref':ref(root,root/'evidence/actions'/receipt['action_id']/'terminal.json'),'proof_summary_ref':ref(root,root/'evidence/actions'/receipt['action_id']/'proof-summary.json'),'not_an_invoke_response':True}

def reconcile_partial(root,subject_ref,deployment_ref,review_ref,invocation_directory,proof_summary_ref,output):
 """Explicit reviewed PARTIAL settlement from fresh small S3 proof; NEVER invoke."""
 root=Path(root).resolve();subject=validate_subject(root,json.loads(checked(root,subject_ref)));approval=review(root,subject,review_ref,'RECONCILE_PARTIAL',output);deployment=json.loads(checked(root,deployment_ref));prior=safe(root,invocation_directory);need(Path(invocation_directory).is_relative_to('evidence/qualification/vm-archive-operator-executions-v1')and(prior/'failure.json').is_file()and not(prior/'receipt.json').exists(),'EXACT_PENDING_INCIDENT');charge=json.loads((prior/'charge.json').read_bytes());intent=json.loads((prior/'invoke-intent.json').read_bytes());need(intent['subject_ref']==subject_ref and intent['deployment_ref']==deployment_ref and intent['session_id']==subject['session_id']and intent['attempt_id']==subject['attempt_id'],'PENDING_INCIDENT_JOIN');need(approval.get('invocation_intent_ref')==ref(root,prior/'invoke-intent.json')and approval.get('charge_ref')==ref(root,prior/'charge.json')and approval.get('proof_summary_ref')==proof_summary_ref and approval.get('accept_unobserved_lambda_response_partial')is True,'EXACT_PENDING_RECONCILIATION_REVIEW')
 # Summary must come from an actual separately recorded small proof inspection;
 # root review binds that inspector action, not a synthesized Invoke response.
 ar=approval['proof_inspection_action_ref'];action=json.loads(checked(root,ar));need(action.get('schema_version')==3 and action.get('status')=='SUCCEEDED'and action.get('exit_code')==0 and proof_summary_ref in action.get('outputs',[]),'ACTUAL_SMALL_PROOF_INSPECTION_REQUIRED')
 summary=json.loads(checked(root,proof_summary_ref,65536));a=module('reconcile_accounting',HERE/'accounting.py');appended={k:[]for k in LEDGER_KEYS};appended['session_ledger_path']=[charge['session_dispatch']];appended['job_ledger_path']=[charge['job_assignment']];appended['job_registry_path']=[charge['job_assignment']];need(charge['session_dispatch']['attempt_id']==subject['session_id']and charge['session_dispatch']['package_sha256']==subject['package_sha256']and charge['session_dispatch']['function_arn']==deployment['function_arn']and charge['job_assignment']['attempt_id']==subject['attempt_id']and charge['job_assignment']['session_id']==subject['session_id'],'EXACT_EXISTING_CHARGE');campaign,controller,guard,admission,paths=native(root);out=safe(root,output);need(Path(output).is_relative_to('evidence/qualification/vm-archive-operator-executions-v1')and not out.exists(),'NEW_RECONCILIATION_OUTPUT')
 with campaign.campaign_lock(root):
  prepared_guard(root,subject,appended);lam,s3=sdk(root,120);actual=lam.get_function_configuration(FunctionName=subject['function_name'],Qualifier=deployment['version']);verify_config(actual,dict(subject,version=deployment['version'],function_arn=deployment['function_arn']));raw,proof=get_small_proof(s3,dict(subject,qualified_function_arn=deployment['function_arn'],qualified_version=deployment['version']),summary);prepared_guard(root,subject,appended);out.mkdir(parents=True);raw_create(out/'remote-proof.bin',raw);status=a.job_status(paths,charge['job_assignment'],True);appended['job_status_path']=[status];evidence={'schema_version':1,'session_id':subject['session_id'],'terminal_status':'PARTIAL','qualification_purpose':PURPOSE,'function_arn':deployment['function_arn'],'package_sha256':subject['package_sha256'],'small_remote_proof_ref':ref(root,out/'remote-proof.bin'),'archive_byte_verification_complete':True,'invocation_response_observed':False,'residual_runtime_completion_uncertainty_accepted':True,'root_review_ref':review_ref,'model_or_query_admission':False};raw_create(out/'session-terminal.bin',enc(evidence));terminal=admission._record_terminal(subject['session_id'],'OUTCOME','PARTIAL',out/'session-terminal.bin');appended['session_ledger_path'].append(terminal['record']);post=prepared_guard(root,subject,appended);create(out/'receipt.json',{'status':'EXPLICIT_SMALL_PROOF_PARTIAL_SETTLEMENT_NO_RETRY_NO_REFUND','subject_ref':subject_ref,'root_review_ref':review_ref,'prior_invoke_intent_ref':ref(root,prior/'invoke-intent.json'),'terminal_result':terminal,'four_ledger_prefix_transition':post[-1],'archive_proof_local_ref':ref(root,out/'remote-proof.bin'),'new_invocations':0,'query_admission':False,'unlink_authorized':False});return ref(root,out/'receipt.json')

if __name__=='__main__':
 p=argparse.ArgumentParser(description=__doc__);p.add_argument('stage',choices=('prepare','deploy','readback','invoke-once','reconcile-partial','inspect-small-proof'));p.add_argument('--root',default=str(ROOT),type=Path);p.add_argument('--output',required=True);p.add_argument('--job-id');p.add_argument('--source-review-ref',type=Path);p.add_argument('--subject-ref',type=Path);p.add_argument('--package-ref',type=Path);p.add_argument('--deployment-ref',type=Path);p.add_argument('--readback-ref',type=Path);p.add_argument('--review-ref',type=Path);p.add_argument('--invocation-directory');p.add_argument('--proof-summary-ref',type=Path);v=p.parse_args();root=v.root.resolve()
 def doc(file):need(file is not None,'REFERENCE_ARGUMENT_REQUIRED');return json.loads(safe(root,str(file)).read_bytes())
 if v.stage=='prepare':need(v.job_id and v.source_review_ref,'PREPARATION_REVIEW_REQUIRED');answer=prepare(root,v.job_id,doc(v.source_review_ref),v.output)
 elif v.stage=='deploy':answer=deploy(root,doc(v.subject_ref),doc(v.package_ref),doc(v.review_ref),v.output)
 elif v.stage=='readback':answer=readback(root,doc(v.subject_ref),doc(v.deployment_ref),doc(v.review_ref),v.output)
 elif v.stage=='invoke-once':answer=invoke(root,doc(v.subject_ref),doc(v.deployment_ref),doc(v.readback_ref),doc(v.review_ref),v.output)
 elif v.stage=='inspect-small-proof':answer=inspect_small_proof(root,doc(v.subject_ref),doc(v.deployment_ref),doc(v.review_ref))
 else:need(v.invocation_directory and v.proof_summary_ref,'RECONCILIATION_REFS_REQUIRED');answer=reconcile_partial(root,doc(v.subject_ref),doc(v.deployment_ref),doc(v.review_ref),v.invocation_directory,doc(v.proof_summary_ref),v.output)
 print(json.dumps(answer,indent=2,sort_keys=True))
