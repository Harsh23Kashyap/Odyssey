"""Confirmation-only derived analysis admission; no dispatch, fit or evaluation."""
import hashlib,importlib.util,json,os,stat,sys
from pathlib import Path
BRIDGE='evidence/qualification/confirmation-population-bridge-candidate-v1/bridge.py'
BRIDGE_SHA='35aa1cec3271b710e7329d801894b856ee5b8e06c0d3747988b278a7c84d2ba4'
GATES=('references','verify-local','freeze-source','build','inputs','input-heads','forecast','deploy','readiness','stress','platform-readiness','platform-stress','operator-mapping','calibration','platform-calibration','overhead','platform-overhead','faults','platform-faults','qualification','discovery','platform-discovery','auxiliary','platform-auxiliary','freeze','confirmation','platform-confirmation')
def need(v,c):
 if not v:raise ValueError(c)
def encoded(v):return(json.dumps(v,sort_keys=True,separators=(',',':'),allow_nan=False)+'\n').encode()
def sha(b):return hashlib.sha256(b).hexdigest()
class Reader:
 """Explicit confirmation data permission, never changes discovery Reader policy."""
 def __init__(self,root):self.root=Path(root).absolute();self.refs={};self.source_refs={};need(not any(p.is_symlink()for p in(self.root,*self.root.parents)),'ROOT_SYMLINK')
 def path(self,relative):
  p=Path(relative);need(not p.is_absolute()and p.parts and '..'not in p.parts,'REFERENCE_SCOPE');parts=tuple(x.casefold()for x in p.parts)
  need(not any('sealed'in x for x in parts)or str(p)in self.source_refs,'SEALED_DENIED');need(not any('reserve'in x for x in parts if x.endswith('.jsonl'))and not ('attempts'in parts and any('reserve'in x for x in parts)),'RESERVE_DENIED')
  if parts[:2]==('evidence','raw'):need(len(parts)==3 and parts[2]in tuple(x+'.jsonl'for x in ('smoke','readiness','stress','calibration','overhead','faults','auxiliary','discovery','confirmation','analysis')),'ORDINARY_PREREQUISITE_OR_CONFIRMATION_LEDGER')
  if parts[:2]==('evidence','attempts'):need(len(parts)>3 and parts[2]=='confirmation','ONLY_CONFIRMATION_ATTEMPTS')
  q=self.root/p;need(not any(x.is_symlink()for x in(q,*q.parents)),'SYMLINK_DENIED');return q
 def register_sources(self,freeze):
  for row in freeze['artifacts']:
   logical=Path(row['path']);archive=row.get('archived_path');source_root=logical.parts and logical.parts[0]in ('python','vendor','src','crates','config','workloads','sql')
   if not source_root:continue
   need(not logical.is_absolute()and '..'not in logical.parts,'SOURCE_LOGICAL_SCOPE');need(isinstance(archive,str)and archive=='evidence/source/objects/'+row['sha256'],'SOURCE_ARCHIVE_CONTENT_ADDRESS');need(type(row['bytes'])is int and 0<=row['bytes']<=192*1024**2,'SOURCE_BYTES');need(len(row['sha256'])==64 and all(c in '0123456789abcdef'for c in row['sha256']),'SOURCE_SHA')
   expected={'path':str(logical),'bytes':row['bytes'],'sha256':row['sha256']};old=self.source_refs.setdefault(str(logical),expected);need(old==expected,'AMBIGUOUS_SOURCE_REFERENCE')
 def read(self,ref):
  need(ref['path']not in self.source_refs or ref==self.source_refs[ref['path']],'EXACT_SOURCE_REFERENCE');need(set(ref)=={'path','bytes','sha256'}and type(ref['bytes'])is int and 0<=ref['bytes']<=192*1024**2,'REFERENCE_BOUND');p=self.path(ref['path']);st=p.stat();need(stat.S_ISREG(st.st_mode),'REGULAR_FILE')
  with p.open('rb')as f:raw=f.read(ref['bytes']+1)
  en=p.stat();ident=lambda s:(s.st_dev,s.st_ino,s.st_size,s.st_mtime_ns,s.st_ctime_ns,s.st_mode);need(ident(st)==ident(en)and len(raw)==ref['bytes']and sha(raw)==ref['sha256'],'REFERENCE_CHANGED');self.refs[ref['path']]=dict(ref);return raw
 def doc(self,r):return json.loads(self.read(r))
 def ref(self,path):
  p=self.path(path);s=p.stat();need(s.st_size<=192*1024**2,'REFERENCE_BOUND')
  with p.open('rb')as f:raw=f.read(192*1024**2+1)
  need(len(raw)<=192*1024**2,'REFERENCE_BOUND');r={'path':path,'bytes':len(raw),'sha256':sha(raw)};self.read(r);return r
 def claimed(self,path,expected):
  ref=self.ref(path);need(ref['sha256']==expected,'CLAIMED_SHA');return ref
 def optional(self,path):return self.ref(path)if self.path(path).exists()else None
 def recheck(self):
  for r in list(self.refs.values()):self.read(r)

def derive(root,context,native):
 reader=Reader(root);need(set(context)=={'schema','block','campaign_id','evidence_mode','artifacts','predictions'},'CONTEXT_FIELDS');need(context['schema']=='CONFIRMATION_ADMISSION_CONTEXT_V1'and context['block']=='confirmation_current','CONFIRMATION_ONLY');need(context['evidence_mode']==native.mode,'EVIDENCE_MODE')
 refs=context['artifacts'];paths={'config':'config/campaign.json','source_freeze':'evidence/source/freeze.json','build':'evidence/build/manifest.json','protocol':'python/model_production_adapter/analysis/model-protocol.json','catalog':'config/preinvoke-catalog.json','mapping':'evidence/validation/operator-mapping.json','ledger':'evidence/raw/confirmation.jsonl','order':'evidence/orders/confirmation.json','model':'evidence/models/frozen.json'};need(set(refs)==set(paths),'EXACT_ARTIFACT_ROLES')
 for k,path in paths.items():need(refs[k]['path']==path,'CANONICAL_ARTIFACT_PATH');reader.read(refs[k])
 config=reader.doc(refs['config']);need(config['campaign_id']==context['campaign_id'],'CAMPAIGN');ack=reader.root/'evidence/control/stop-resumed.json';need(not ack.exists()and not ack.is_symlink(),'NO_ACK');stop_path=reader.root/'evidence/control/stop-request.json';stop=reader.ref('evidence/control/stop-request.json')if stop_path.exists()else None
 source=native.verify_sources(reader.root);need(source==refs['source_freeze']['sha256'],'CURRENT_SOURCE');freeze=reader.doc(refs['source_freeze']);rows={x['path']:x for x in freeze['artifacts']};reader.register_sources(freeze);need(len(rows)==len(freeze['artifacts']),'SOURCE_DUPLICATE')
 for item in rows.values():reader.read({'path':item.get('archived_path',item['path']),'bytes':item['bytes'],'sha256':item['sha256']})
 for k in ('config','protocol','catalog'):need(refs[k]['path']in rows and rows[refs[k]['path']]['sha256']==refs[k]['sha256'],'FROZEN_STATIC_IDENTITY')
 build=reader.doc(refs['build']);need(build['source_freeze_sha256']==source,'BUILD_SOURCE');bundle=reader.doc(refs['model']);native.validate_model(bundle);need(bundle['campaign_id']==context['campaign_id']and bundle['protocol_sha256']==refs['protocol']['sha256'],'FROZEN_MODEL_PROTOCOL_CAMPAIGN');need(bundle['static_identity']['source_sha256']==refs['catalog']['sha256'],'FROZEN_MODEL_CATALOG')
 receipts={};gate_refs=[]
 for name in GATES:
  gr=reader.ref('evidence/gates/'+name+'.json');gate=reader.doc(gr);rr=reader.ref(gate['receipt_path']);need(rr['sha256']==gate['receipt_sha256'],'GATE_RECEIPT_SHA');receipt=reader.doc(rr);need(not receipt.get('sealed_receipt')and receipt.get('sensitivity')!='SEALED_RESERVE'and receipt.get('status')=='SUCCEEDED','ORDINARY_SUCCESSFUL_GATE');native.require_gate(reader.root,name)
  for x in receipt.get('outputs',[]):reader.read(x)
  for x in receipt.get('inputs',[]):
   p=Path(x['path']);rel=str(p.relative_to(reader.root))if p.is_absolute()else str(p);ir=reader.ref(rel);need(ir['sha256']==x['sha256'],'GATE_INPUT_SHA')
  gate_refs.append({'name':name,'gate_ref':gr,'receipt_ref':rr});receipts[name]=receipt
 for name,key in [('freeze-source','source_freeze'),('build','build'),('freeze','model'),('operator-mapping','mapping')]:need(refs[key]in receipts[name].get('outputs',[]),'CANONICAL_GATE_OUTPUT')
 need(receipts['qualification']['result'].get('status')=='QUALIFIED_INSTRUMENTED_TIMINGS','NATIVE_QUALIFICATION_STATUS');need(receipts['confirmation']['result'].get('state')=='CAPTURE_COMPLETE'and receipts['platform-confirmation']['result'].get('platform_gate_eligible')is True,'COMPLETED_CONFIRMATION_PLATFORM')
 mapping=reader.doc(refs['mapping']);native.validate_mapping(reader.root,mapping,build,rows)
 records=[json.loads(x)for x in reader.read(refs['ledger']).splitlines()if x.strip()];dispatch={};terminals={}
 for position,row in enumerate(records):
  need(row.get('block')=='confirmation'and row.get('record_type')in ('DISPATCH','OUTCOME','RESOLUTION'),'LEDGER_SCOPE');dest=dispatch if row['record_type']=='DISPATCH'else terminals;need(row['attempt_id']not in dest,'DUPLICATE_ATTEMPT');dest[row['attempt_id']]=row
  if row['record_type']!='DISPATCH':need(row['attempt_id']in dispatch,'TERMINAL_BEFORE_DISPATCH')
 need(dispatch and set(dispatch)==set(terminals)==set(context['predictions']),'COMPLETE_SETTLED_PREDICTED_POPULATION')
 cohort,platform,identity,identity_provenance=native.runtime(reader,config,reader.doc(refs['order']),records,dispatch)
 need(platform.get('terminal_full_block')is True and receipts['platform-confirmation']['result'].get('ledger_binding')==platform,'PLATFORM_FULL_LEDGER_JOIN');need(identity['worker_package_sha256']==build['package_sha256']==mapping['build_sha256'],'WORKER_BUILD_MAPPING');need(identity_provenance['validated_generation_index_ref']in receipts['deploy'].get('outputs',[]),'DEPLOY_INDEX_JOIN')
 for aid,d in dispatch.items():
  terminal=terminals[aid];native.validate_terminal(reader.root,terminal,d);need(d.get('deployment_identity',{}).get('package_sha256')==identity['worker_package_sha256'],'DISPATCH_RUNTIME_WORKER');request=reader.doc(reader.ref(d['request_path']));need(reader.refs[d['request_path']]['sha256']==d['request_sha256'],'REQUEST_SHA');prediction=reader.doc(context['predictions'][aid]);need(all(request[k]==prediction.get(k)for k in ('campaign_id','cell_id','attempt_id','block'))and request['block']=='confirmation'and request['campaign_id']==context['campaign_id']and request['attempt_id']==aid and request['cell_id']==d['cell_id']==terminal['cell_id'],'PREDICTION_SUBJECT');need(prediction['request_sha256']==d['request_sha256']and prediction['model_sha256']==bundle['model_sha256'],'FROZEN_PREDICTION_REQUEST');need(type(prediction.get('issued_utc_ns'))is int and type(d.get('dispatch_started_utc_ns'))is int and 0<prediction['issued_utc_ns']<d['dispatch_started_utc_ns'],'PREDISPATCH_PREDICTION_TIME');native.replay(bundle,prediction)
 reader.recheck();need(native.verify_sources(reader.root)==source,'SOURCE_CHANGED')
 for name in GATES:native.require_gate(reader.root,name)
 reader.recheck();need(not ack.exists()and not ack.is_symlink(),'ACK_CHANGED');need((reader.ref('evidence/control/stop-request.json')if stop_path.exists()else None)==stop,'STOP_CHANGED')
 return {'schema':'NATIVE_CONFIRMATION_INPUT_ADMISSION_DERIVATION_V1','status':'ADMITTED','block':'confirmation_current','evidence_mode':native.mode,'campaign_id':context['campaign_id'],'source_freeze_sha256':source,'model_sha256':bundle['model_sha256'],'main_identity':identity,'main_identity_provenance':identity_provenance,'native_qualification_status':receipts['qualification']['result']['status'],'gate_provenance':gate_refs,'selected_ledger_ref':refs['ledger'],'prediction_refs':context['predictions'],'selected_platform_binding':platform,'charged':len(dispatch),'settled':len(terminals),'excluded':sum(x.get('qualification',{}).get('benchmark_eligible')is False for x in terminals.values()),'checked_refs':list(reader.refs.values()),'original_stop_ref':stop,'ack_absent':True,'semantics':'DERIVED_ANALYSIS_INPUT_CLOSURE_NOT_CAMPAIGN_GATE_PERMISSION_OR_WARM_PROOF','permissions_granted':[],'worker_invocations':0,'auditor_invocations':0}

class Native:
 mode='NATIVE_CAPTURE'
 def __init__(self,root):
  sys.path.insert(0,str(Path(root)/'python'));import campaign,archive,controller
  from model_production_adapter import pipeline
  self.campaign=campaign;self.archive=archive;self.controller=controller;self.p=pipeline;self.old=pipeline.scientific_legacy(root)
 def verify_sources(self,root):return self.archive.verify_sources(root)
 def require_gate(self,root,name):return self.campaign.require_gate(root,name)
 def validate_model(self,bundle):self.p.validate_production(bundle,self.old)
 def replay(self,bundle,prediction):return self.p.m.replay(bundle,prediction,self.old)
 def validate_mapping(self,root,mapping,build,rows):
  from workloads import digest
  need(mapping.get('status')=='VALIDATED_NATIVE_EXTRACTION'and mapping.get('build_sha256')==build['package_sha256'],'NATIVE_MAPPING');self.campaign.require_pinned_operator_mapping_sources(root,mapping);need(mapping.get('mapping_sha256')==digest({k:v for k,v in mapping.items()if k!='mapping_sha256'}),'MAPPING_DIGEST')
  for x in mapping['source_identities']:need(x['path']in rows and rows[x['path']]['sha256']==x['sha256'],'MAPPING_SOURCE')
 def runtime(self,reader,config,order,records,dispatch):
  from deployment_generation import DeploymentGeneration,load_generation_index
  root=reader.root;cohort=self.controller.deployment_generation_cohort(root,config,'confirmation',order,records,require_restart_review=True);need(cohort and isinstance(cohort.get('identity'),dict),'NATIVE_COHORT_REQUIRED');identity=cohort['identity'];platform=self.controller.block_ledger_binding(root,config,'confirmation');need(platform.get('deployment_cohort')==identity,'PLATFORM_COHORT');fields=('source_freeze_sha256','build_manifest_sha256','worker_package_sha256','telemetry_layer_sha256');directory=root/'evidence/deployment/generations'/identity['source_freeze_sha256']/identity['build_manifest_sha256'];iref=reader.ref(str((directory/'index.json').relative_to(root)));index=load_generation_index(DeploymentGeneration(**{k:identity[k]for k in fields},function_prefix=identity['function_prefix'],directory=directory),config);main={k:identity[k]for k in fields};main['telemetry_layer_arn']=(index.get('telemetry_layer')or{}).get('arn');return cohort,platform,main,{'native_cohort_identity':identity,'validated_generation_index_ref':iref,'derivation':'NATIVE_CONFIRMATION_COHORT_AND_VALIDATED_INDEX_NOT_CURRENT_CONTROLLER_LABEL'}
 def validate_terminal(self,root,t,d):
  c=self.controller;need(type(t.get('qualification',{}).get('benchmark_eligible'))is bool,'EXPLICIT_ELIGIBILITY');need(c.unexpected_recorder_failure('confirmation',t)is None,'RECORDER_FATAL')
  if t['record_type']=='RESOLUTION':validate_resolution(root,t,d);return
  obs=t.get('observation',{});fatal=t.get('qualification',{}).get('qualification_errors')or(obs.get('query_success')and t.get('qualification',{}).get('query_correct')is False)or c.terminal_failure_requires_review(obs);need(not fatal or c.is_partial_audit_incomplete_outcome(root,t,d),'FATAL_TERMINAL')

def validate_resolution(root,terminal,dispatch):
 if terminal.get('outcome')=='PROVEN_NONEXECUTION_BEFORE_SEND':
  from presend_resolution import validate
  validate(root,terminal,dispatch)
 else:need(terminal.get('outcome')=='DEFINITE_REJECTION_NO_EXECUTION','UNSUPPORTED_RESOLUTION')
