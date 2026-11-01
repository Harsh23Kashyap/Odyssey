"""Finite retained calibration deploy adoption. No AWS on import or preparation."""
import argparse,contextlib,hashlib,importlib.util,json,os,sys
from pathlib import Path
from unittest.mock import patch
HERE=Path(__file__).resolve().parent;ROOT=HERE.parents[2]
IDENTITIES={'evidence/source/freeze.json':'03ce4d2a44da9deacdf8cd571a3658bcfddbd048f5ce1e9b3a5c1ca77835ab25','evidence/build/manifest.json':'e313a4ba2363b743d478412d5ebf9c637243aaf7d29c3616ff4b3e3a1bddf7b5','evidence/qualification/telemetry-allocation-x86.json':'797973fc7578ad735a3450904db1cd9a34ef6538b2f3c4eb8f09f712c0e4acbe','python/controller.py':'e97ca026ee87909d97aa46e12c317d2f3439a56b85a9e34fd3dfafdf61db819a'}
CAL='4e8948db357c6e29fa2fbd9aa475eb16279c967c7cf1ee48d98bcabcc3b2df74';BUILD='227b0c339735577ad80aeee187f54f04adf05dbfa7d442afd5715105976b382e'
GUARD='evidence/qualification/calibration-epoch-zero-dispatch-renewal-v2/renew_zero.py';GUARD_SHA='fe7ca888dd4f3c881771d1b3be5d28c718c17bc79b986a70bcc76d5a19045f24'
BLOCKS=('readiness','stress','calibration','overhead','faults','auxiliary','discovery');KEYS=('session_ledger_path','job_ledger_path','job_registry_path','job_status_path')
def need(v,c):
 if not v:raise ValueError(c)
def encoded(v):return(json.dumps(v,sort_keys=True,indent=2)+'\n').encode()
def safe(root,name):
 p=Path(name);need(not p.is_absolute()and '..'not in p.parts and not set(p.parts)&{'reserve','sealed-reserve','confirmation'},'PATH_SCOPE');q=root
 for part in p.parts:q/=part;need(not q.is_symlink(),'SYMLINK')
 return q
def ref(root,name):
 p=safe(root,name);raw=p.read_bytes();return{'path':name,'bytes':len(raw),'sha256':hashlib.sha256(raw).hexdigest()}
def checked(root,r):
 need(ref(root,r['path'])==r,'REFERENCE_CHANGED');return safe(root,r['path']).read_bytes()
def create(root,name,v):
 p=safe(root,name);p.parent.mkdir(parents=True,exist_ok=True)
 with p.open('xb')as f:f.write(encoded(v));f.flush();os.fsync(f.fileno())
 return ref(root,name)
def require_no_ack(root):
 p=root/'evidence/control/stop-resumed.json';need(not p.exists()and not p.is_symlink(),'ACK_PRESENT')
def snapshot(root,paths):
 require_no_ack(root);out={}
 for name in paths:
  p=safe(root,name);out[name]=ref(root,name)if p.exists()else None
 return out
def guard(root,cfg):
 r=ref(root,GUARD);need(r['sha256']==GUARD_SHA,'RESERVE_GUARD_CHANGED');spec=importlib.util.spec_from_file_location('cal_adoption_reserve_guard',root/GUARD);m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m);need(m.ROOT==root,'GUARD_ROOT');return m.reserve_guards(cfg)
def native(root):
 sys.path.insert(0,str(root/'python'));import campaign,controller,calibration_epoch_runtime,deployment_generation
 for m in(campaign,controller,calibration_epoch_runtime,deployment_generation):need(Path(m.__file__).resolve()==root/'python'/(m.__name__+'.py'),'NATIVE_MODULE_ORIGIN')
 return campaign,controller,calibration_epoch_runtime,deployment_generation

def subject(root):
 campaign,controller,runtime,generation=native(root);cfg=campaign.configuration(root);require_no_ack(root)
 with guard(root,cfg):
  campaign.launch_preconditions(root)
  for name,wanted in IDENTITIES.items():need(ref(root,name)['sha256']==wanted,'CURRENT_IDENTITY_CHANGED:'+name)
  ctx=runtime.load_context(root);need(ctx is not None,'PINNED_RUNTIME_REQUIRED');ctx.verify_current(cfg);g=ctx.generation();need(g.source_freeze_sha256==CAL and g.build_manifest_sha256==BUILD,'EXACT_CAL_RUNTIME')
  worker=controller.build_artifact_path(root,'worker_package_path','worker.zip');layer=controller.build_artifact_path(root,'telemetry_layer_path','telemetry-layer.zip');resolved,bridge=controller.resolve_controller_generation(root,cfg,worker,layer,purpose='calibration');need(resolved==g and bridge is not None,'RETAINED_BRIDGE_REQUIRED')
  index_path=generation.generation_index_path(g);index=generation.load_generation_index(g,cfg);need(len(index['functions'])==4,'FOUR_FUNCTIONS_REQUIRED')
  prior_gate=campaign.require_gate(root,'deploy');terminal_ref={'path':prior_gate['receipt_path'],'bytes':(root/prior_gate['receipt_path']).stat().st_size,'sha256':prior_gate['receipt_sha256']};prior=json.loads(checked(root,terminal_ref));prior_bridge=prior.get('result',{}).get('controller_generation_bridge')or{}
  need(prior_bridge.get('deployed_source_freeze_sha256')=='8e9c080bdedb0feed15c9400cd94d2e94f19cda382f839e90c15acccd2489f4f','PRIOR_GENERIC_DEPLOY_REQUIRED')
  indexes=[x for x in prior.get('outputs',[])if x['path'].endswith('/index.json')];need(len(indexes)==1,'PRIOR_GENERIC_INDEX_REQUIRED');checked(root,indexes[0])
  policy=controller.load_archive_auditor_policy(root);shared=controller.shared_governance_root(root,cfg);need(shared==root,'FINITE_LOCAL_ACCOUNTING_ROOT_REQUIRED')
  paths=['evidence/raw/'+b+'.jsonl'for b in BLOCKS]+[policy[k]for k in KEYS]+['evidence/control/stop-request.json',str(index_path.relative_to(root)),indexes[0]['path']]
  refs=[ref(root,n)for n in [*IDENTITIES,'config/campaign.json','python/calibration_epoch_runtime_binding.json','python/calibration_epoch_binding.json','python/archive_auditor_binding.json','python/calibration_epoch_auditor_contract.json','python/calibration_epoch_auditor_review.json']]
  return{'schema_version':1,'status':'PREPARED_RETAINED_CALIBRATION_ADOPTION_NOT_APPROVED','tool_ref':ref(root,str(Path(__file__).resolve().relative_to(root))),'context_refs':refs,'prior_generic_gate_ref':ref(root,'evidence/gates/deploy.json'),'prior_generic_terminal_ref':terminal_ref,'prior_generic_index_ref':indexes[0],'runtime_binding_ref':ref(root,'python/calibration_epoch_runtime_binding.json'),'calibration_index_ref':ref(root,str(index_path.relative_to(root))),'generation':index['generation'],'controller_bridge':bridge,'index':index,'protected':snapshot(root,paths),'api_scope':'STS_ACCOUNT_IDENTITY_PLUS_EXACT_READONLY_RETAINED_LAMBDA_CALLS_NO_QUERY'}

def allowed_calls(cfg,index):
 rows=[('sts','GetCallerIdentity',{})];layer=index.get('telemetry_layer')
 if layer:rows.append(('lambda','GetLayerVersion',{'LayerName':layer['layer_name'],'VersionNumber':layer['version']}))
 for f in index['functions']:
  rows.append(('lambda','GetFunctionConfiguration',{'FunctionName':f['function_name'],'Qualifier':f['version']}));rows.append(('lambda','ListTags',{'Resource':f"arn:aws:lambda:{cfg['aws']['region']}:{cfg['aws']['account']}:function:{f['function_name']}"}))
 return rows
@contextlib.contextmanager
def read_api_guard(cfg,index,directory,baseclient):
 allowed=allowed_calls(cfg,index);pending=list(allowed);proof=[];auth=[];old=baseclient._make_api_call
 def api(client,operation,params):
  service=client.meta.service_model.service_name
  if service=='signin'and operation=='CreateOAuth2Token':
   need(not auth and (pending==allowed or pending==allowed[1:])and not proof,'AUTH_REFRESH_ONCE_BEFORE_STS_ONLY')
   need(isinstance(params,dict)and set(params)=={'tokenInput'}and isinstance(params['tokenInput'],dict)and set(params['tokenInput'])=={'clientId','refreshToken','grantType'},'AUTH_REFRESH_REQUEST_SHAPE')
   token=params['tokenInput'];need(token['grantType']=='refresh_token'and all(isinstance(token[k],str)and bool(token[k])for k in ('clientId','refreshToken')),'AUTH_REFRESH_GRANT_OR_FIELDS')
   # Native credential provider owns profile/DPoP/endpoint context. Never read,
   # serialize or hash its request, credentials or token response here.
   auth.append(None);response=old(client,operation,params);metadata=response.get('ResponseMetadata',{});need(metadata.get('HTTPStatusCode')==200,'AUTH_REFRESH_NOT_HTTP200')
   safe_auth={'service':service,'operation':operation,'http_status':metadata['HTTPStatusCode'],'request_id':metadata.get('RequestId'),'retry_attempts':metadata.get('RetryAttempts'),'redacted_fields':['tokenInput.clientId','tokenInput.refreshToken','tokenInput.grantType','tokenOutput','DPoP','access_keys','credentials'],'scope':'NATIVE_CREDENTIAL_REFRESH_ONLY_NOT_RESOURCE_OR_QUERY_READ'}
   path=directory/'auth-refresh.json'
   with path.open('xb')as f:f.write(encoded(safe_auth));f.flush();os.fsync(f.fileno())
   auth[0]=path;return response
  key=(service,operation,params);need(key in pending,'AWS_CALL_OUTSIDE_EXACT_READ_SCOPE');pending.remove(key)
  result=old(client,operation,params);need(result.get('ResponseMetadata',{}).get('HTTPStatusCode')==200,'AWS_READ_NOT_HTTP200')
  if service=='sts':need(result.get('Account')==cfg['aws']['account'],'AWS_ACCOUNT_CHANGED')
  saved=result;redactions=[]
  if service=='lambda'and operation=='GetLayerVersion'and isinstance(result.get('Content'),dict)and 'Location'in result['Content']:
   saved=dict(result,Content=dict(result['Content']));saved['Content']['Location']='REDACTED_PRESIGNED_DOWNLOAD_LOCATOR';redactions=[{'field':'response.Content.Location','reason':'TEMPORARY_AUTHENTICATED_DOWNLOAD_URL_NOT_NEEDED_FOR_NATIVE_CONFIG_VALIDATION'}]
  path=directory/f'read-api-{len(proof):02}.json';raw=encoded({'service':service,'operation':operation,'request':params,'response':saved,'redactions':redactions})
  with path.open('xb')as f:f.write(raw);f.flush();os.fsync(f.fileno())
  proof.append(path);return result
 with patch.object(baseclient,'_make_api_call',api):yield proof
 need(not pending and len(proof)==len(allowed),'REQUIRED_READ_API_EVIDENCE_MISSING')

def execute(root,subject_ref,review_ref):
 campaign,controller,runtime,generation=native(root);from actions import run_action;from botocore.client import BaseClient
 with campaign.campaign_lock(root):
  cfg=campaign.configuration(root)
  with guard(root,cfg):
   actual=subject(root);saved=json.loads(checked(root,subject_ref));need(actual==saved,'ACTUAL_SUBJECT_CHANGED');review=json.loads(checked(root,review_ref));need(review.get('status')=='ROOT_APPROVED_EXACT_READONLY_CALIBRATION_RUNTIME_DEPLOY_ADOPTION'and review.get('subject_ref')==subject_ref and review.get('tool_ref')==actual['tool_ref'],'ACTUAL_ROOT_REVIEW_REQUIRED')
   def callback(directory):
    before=snapshot(root,actual['protected']);need(before==actual['protected'],'PROTECTED_CHANGED')
    try:
     with read_api_guard(cfg,actual['index'],directory,BaseClient)as evidence:result=controller.deploy(root,cfg,purpose='calibration')
     need(result.get('controller_generation_bridge')==actual['controller_bridge']and actual['calibration_index_ref']['path']in[str(Path(x).relative_to(root))for x in result['artifact_paths']],'NATIVE_CAL_ADOPTION_RESULT_REQUIRED');checked(root,actual['calibration_index_ref'])
     paths=[root/actual['prior_generic_terminal_ref']['path'],root/actual['prior_generic_index_ref']['path'],*evidence];auth_path=directory/'auth-refresh.json';auth_count=int(auth_path.is_file());paths+=([auth_path]if auth_count else [])
     result['artifact_paths']=[*result['artifact_paths'],*paths];result['retained_calibration_read_api_count']=len(evidence);result['native_auth_refresh_count']=auth_count;result['query_invocations']=0;return result
    finally:need(snapshot(root,actual['protected'])==before,'PROTECTED_LEDGER_STOP_OR_INDEX_CHANGED')
   inputs=[Path(__file__).resolve(),root/subject_ref['path'],root/review_ref['path'],*[root/r['path']for r in actual['context_refs']]]
   receipt=run_action(root,'deploy',[sys.executable,str(Path(__file__).resolve()),'--execute','--subject-ref',subject_ref['path'],'--review-ref',review_ref['path']],callback,inputs=inputs,why='Read-only native adoption of existing qualified4e calibration functions, exactcurrentcontrollerbridge; no invoke/create/update.')
   need(receipt['status']=='SUCCEEDED','DEPLOY_ADOPTION_FAILED');campaign.mark_gate(root,'deploy',receipt);campaign.require_gate(root,'deploy');return{'status':'NATIVE_READONLY_CALIBRATION_DEPLOY_ADOPTION_GATE_RENEWED','action_id':receipt['action_id'],'query_invocations':0}
if __name__=='__main__':
 p=argparse.ArgumentParser(description=__doc__);p.add_argument('--prepare');p.add_argument('--execute',action='store_true');p.add_argument('--subject-ref');p.add_argument('--review-ref');a=p.parse_args()
 if a.prepare:
  need(not a.execute and not a.subject_ref and not a.review_ref,'PREPARE_ONLY');destination=safe(ROOT,a.prepare);need(destination.parent==HERE and destination.suffix=='.json'and not destination.exists(),'EXCLUSIVE_PACKET_SUBJECT_NAMESPACE');campaign,*_=native(ROOT)
  with campaign.campaign_lock(ROOT):v=subject(ROOT);result=create(ROOT,a.prepare,v)
 else:
  need(a.execute and a.subject_ref and a.review_ref,'EXACT_SUBJECT_REVIEW_REQUIRED');result=execute(ROOT,json.loads(safe(ROOT,a.subject_ref).read_bytes()),json.loads(safe(ROOT,a.review_ref).read_bytes()))
 print(json.dumps(result,sort_keys=True,indent=2))
