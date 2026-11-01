"""External confirmation closure assembly. No fitting, dispatch or admission issuance."""
import hashlib,json,os,stat
from pathlib import Path
CAP=192*1024**2

def need(v,code):
 if not v:raise ValueError(code)
def encoded(v):return (json.dumps(v,sort_keys=True,separators=(',',':'),allow_nan=False)+'\n').encode()
def sha(raw):return hashlib.sha256(raw).hexdigest()

class Reader:
 def __init__(self,root):
  self.root=Path(root).absolute();need(not any(p.is_symlink()for p in(self.root,*self.root.parents)),'ROOT_SYMLINK');self.seen={}
 def path(self,relative):
  p=Path(relative);need(not p.is_absolute()and p.parts and '..'not in p.parts,'RELATIVE_REFERENCE')
  parts=tuple(s.casefold()for s in p.parts)
  need(not any('reserve'in s or 'sealed'in s or s=='confirmation_current'for s in parts),'RESERVE_OR_UNKNOWN_CONFIRMATION_SCOPE')
  if 'confirmation'in parts:
   need(parts[:3]==('evidence','attempts','confirmation')or parts==('evidence','raw','confirmation.jsonl')or parts==('evidence','predictions','confirmation.jsonl'),'EXPLICIT_CONFIRMATION_SCOPE')
  q=self.root/p;need(not any(x.is_symlink()for x in(q,*q.parents)),'REFERENCE_SYMLINK');return q
 def read(self,ref):
  need(set(ref)=={'path','bytes','sha256'}and type(ref['bytes'])is int and 0<=ref['bytes']<=CAP,'REFERENCE_SHAPE_OR_BOUND');p=self.path(ref['path']);before=p.stat(follow_symlinks=False);need(stat.S_ISREG(before.st_mode),'REGULAR_REFERENCE')
  with p.open('rb')as f:raw=f.read(CAP+1)
  after=p.stat(follow_symlinks=False);identity=lambda s:(s.st_dev,s.st_ino,s.st_size,s.st_mtime_ns,s.st_ctime_ns,s.st_mode)
  need(identity(before)==identity(after)and len(raw)==ref['bytes']and sha(raw)==ref['sha256'],'REFERENCE_CHANGED');self.seen[ref['path']]=dict(ref);return raw
 def doc(self,ref):return json.loads(self.read(ref))
 def ref(self,path):
  p=self.path(path);before=p.stat(follow_symlinks=False);need(stat.S_ISREG(before.st_mode)and before.st_size<=CAP,'REFERENCE_SHAPE_OR_BOUND')
  with p.open('rb')as f:raw=f.read(CAP+1)
  need(len(raw)<=CAP,'REFERENCE_SHAPE_OR_BOUND');ref={'path':path,'bytes':len(raw),'sha256':sha(raw)};self.read(ref);return ref
 def recheck(self):
  for ref in list(self.seen.values()):self.read(ref)

def parse_rows(raw):
 return [json.loads(line)for line in raw.splitlines()if line.strip()]

def assemble(root,spec,backend):
 """Backend is trusted native adapter; synthetic backend must label SYNTHETIC_ONLY.
 No publication occurs here. Caller may save only after complete verification.
 """
 reader=Reader(root);need(spec.get('schema')=='CONFIRMATION_CLOSURE_SPEC_V1'and spec.get('block')=='confirmation_current','CONFIRMATION_CURRENT_ONLY')
 need(spec.get('evidence_mode')==backend.mode,'EVIDENCE_MODE');need(set(spec)=={'schema','block','evidence_mode','campaign_id','model','artifacts','attempt_inputs','repetitions','target_boundary','report_path'},'SPEC_FIELDS')
 bundle=reader.doc(spec['model']);backend.validate_model(bundle);need(bundle.get('schema_version')==4 and bundle.get('campaign_id')==spec['campaign_id'],'FROZEN_MODEL_CAMPAIGN')
 reader.path(spec['report_path']);need(type(spec['repetitions'])is int and spec['repetitions']>0,'REPETITIONS');artifacts=spec['artifacts'];need(artifacts.get('ledger',{}).get('path')=='evidence/raw/confirmation.jsonl','CANONICAL_CONFIRMATION_LEDGER');need({'ledger','records','feasibility','mapping','admission','source_freeze','protocol'}<=set(artifacts),'CLOSURE_ROLES')
 for ref in artifacts.values():reader.read(ref)
 admission=reader.doc(artifacts['admission']);need(admission.get('status')=='ADMITTED'and admission.get('block')=='confirmation_current'and admission.get('campaign_id')==spec['campaign_id']and admission.get('source_freeze_sha256')==artifacts['source_freeze']['sha256']and admission.get('model_sha256')==bundle['model_sha256'],'GENUINE_CONFIRMATION_ADMISSION_REQUIRED')
 ledger=parse_rows(reader.read(artifacts['ledger']));dispatch={};terminal={}
 for row in ledger:
  need(row.get('block')=='confirmation','NATIVE_CONFIRMATION_BLOCK');kind=row.get('record_type');need(kind in ('DISPATCH','OUTCOME','RESOLUTION'),'LEDGER_KIND');dest=dispatch if kind=='DISPATCH'else terminal;aid=row['attempt_id'];need(aid not in dest,'DUPLICATE_ATTEMPT');dest[aid]=row
 need(dispatch and set(dispatch)==set(terminal)==set(spec['attempt_inputs']),'EVERY_SETTLED_ATTEMPT')
 records=parse_rows(reader.read(artifacts['records']));need(len(records)==len(dispatch)and len({x['attempt_id']for x in records})==len(records)and {x['attempt_id']for x in records}==set(dispatch),'EVERY_EXPORTED_ATTEMPT')
 proofs={};receipts=[];sidecars={}
 for record in records:
  aid=record['attempt_id'];d=dispatch[aid];t=terminal[aid];inputs=spec['attempt_inputs'][aid];need(set(inputs)=={'request','prediction','archive_index','identity_artifacts','issuer_inputs'},'ATTEMPT_FIELDS')
  need(record.get('block')=='confirmation'and record.get('campaign_id')==spec['campaign_id']and record['cell_id']==d['cell_id']==t['cell_id'],'RECORD_IDENTITY');request=reader.doc(inputs['request']);need(inputs['request']['path']==d['request_path']and inputs['request']['sha256']==d['request_sha256'],'ORIGINAL_REQUEST')
  need(all(request[k]==record[k]for k in ('campaign_id','block','cell_id','attempt_id')),'REQUEST_SUBJECT')
  def read_tree(value):
   if isinstance(value,dict):
    if {'path','bytes','sha256'}<=set(value):reader.read(value)
    else:
     for x in value.values():read_tree(x)
   elif isinstance(value,list):
    for x in value:read_tree(x)
  read_tree(inputs)
  prediction=reader.doc(inputs['prediction']);need(all(prediction.get(k)==request[k]for k in ('campaign_id','block','cell_id','attempt_id'))and prediction.get('model_sha256')==bundle['model_sha256']and prediction.get('request_sha256')==inputs['request']['sha256'],'PREDICTION_SUBJECT')
  issued=prediction.get('issued_utc_ns');sent=d.get('dispatch_started_utc_ns');need(type(issued)is int and type(sent)is int and 0<issued<sent,'PREDICTION_NOT_BEFORE_DISPATCH');backend.replay(bundle,prediction)
  sidecar=backend.issue(record,inputs['issuer_inputs']);need(sidecar.get('record_sha256')==backend.record_digest(record),'SIDECAR_RECORD');sidecars[aid]=sidecar
  proofs[aid]={'record_sha256':sidecar['record_sha256'],'request':inputs['request'],'qualification':None,'archive_index':inputs['archive_index'],'identity_artifacts':inputs['identity_artifacts']};receipts.append(inputs['prediction'])
 manifest={'schema':'STAGED_MODEL_INPUT_CLOSURE_V1','evidence_mode':backend.mode,'block':'confirmation_current','campaign_id':spec['campaign_id'],'catalog_sha256':backend.catalog_sha,'target_boundary':spec['target_boundary'],'repetitions':spec['repetitions'],'artifacts':artifacts,'attempts':proofs}
 reader.recheck();return {'manifest':manifest,'sidecars':sidecars,'prediction_refs':receipts,'bundle':bundle,'report_path':spec['report_path'],'reader':reader,'native_admission_issued':False}

class NativeBackend:
 mode='NATIVE_CAPTURE'
 def __init__(self,root):
  import sys
  self.root=Path(root).resolve();sys.path.insert(0,str(self.root/'python'))
  from model_production_adapter import pipeline,native_issuer,excluded
  self.p=pipeline;self.native=native_issuer;self.excluded=excluded;self.old=pipeline.scientific_legacy(root);self.store=None
 def validate_model(self,bundle):
  self.p.validate_production(bundle,self.old);self.store=self.p.m.validate(bundle,self.old);self.catalog_sha=self.store.source_sha
 def replay(self,bundle,prediction):return self.p.m.replay(bundle,prediction,self.old)
 def record_digest(self,r):return self.p.c.digest(r)
 def issue(self,record,inputs):
  reader=Reader(self.root)
  if record.get('benchmark_eligible')is False:
   need(set(inputs)<= {'ledger_ref','attempt_id','source_freeze_ref','evidence_refs','owner_ref','evidence_mode'}and {'ledger_ref','attempt_id','source_freeze_ref','evidence_refs'}<=set(inputs),'EXCLUDED_ISSUER_FIELDS');need(inputs['ledger_ref']['path']=='evidence/raw/confirmation.jsonl'and inputs.get('evidence_mode','NATIVE_CAPTURE')=='NATIVE_CAPTURE','EXCLUDED_CONFIRMATION_LEDGER')
  else:
   need(set(inputs)=={'ledger_relative','attempt_id','block','source_freeze_ref','job_ref','result_ref','terminal_ref'},'NATIVE_ISSUER_FIELDS');need(inputs['ledger_relative']=='evidence/raw/confirmation.jsonl'and inputs['block']=='confirmation','NATIVE_CONFIRMATION_LEDGER')
  need(inputs['attempt_id']==record['attempt_id'],'ISSUER_ATTEMPT')
  return (self.excluded if record.get('benchmark_eligible')is False else self.native).issue(self.root,record=record,**inputs)

def publish(root,spec,output):
 """Production endpoint: genuine native lock/gates/source and existing consumers.
 A genuine supplied confirmation admission is mandatory, never created here.
 """
 root=Path(root).resolve();reader=Reader(root);target=reader.path(output);need(Path(output).is_relative_to('evidence/qualification')and not target.exists(),'EXCLUSIVE_OUTPUT_SCOPE')
 import sys
 sys.path.insert(0,str(root/'python'));from actions import campaign_lock
 from campaign import require_gate,verify_sources
 with campaign_lock(root):
  for gate in ('freeze-source','build','qualification','operator-mapping','freeze','confirmation','platform-confirmation'):require_gate(root,gate)
  verify_sources(root);backend=NativeBackend(root);result=assemble(root,spec,backend);p=backend.p;target.mkdir(parents=True,exist_ok=False)
  def write(name,value):
   path=target/name;raw=encoded(value)
   with path.open('xb')as f:f.write(raw);f.flush();os.fsync(f.fileno())
   return {'path':str(path.relative_to(root)),'bytes':len(raw),'sha256':sha(raw)}
  for aid,sidecar in result['sidecars'].items():result['manifest']['attempts'][aid]['qualification']=write('sidecar-'+sha(aid.encode())+'.json',sidecar)
  manifest=p.m.signed(result['manifest'],'manifest_sha256');catalog=json.loads((root/'config/preinvoke-catalog.json').read_bytes())['cells'];p.verify_authority(root,manifest,backend.store,catalog,True)
  result['reader'].recheck();verify_sources(root);manifest_ref=write('manifest.json',manifest);authority=p.evaluation_manifest(result['bundle'],spec['campaign_id'],manifest_ref,result['prediction_refs'],manifest['artifacts']['feasibility'],spec['report_path']);authority_ref=write('evaluation-authority.json',authority)
  return {'status':'CONFIRMATION_CLOSURE_VERIFIED_NOT_EVALUATED','manifest_ref':manifest_ref,'evaluation_authority_ref':authority_ref,'native_admission_issued':False,'worker_invocations':0}
