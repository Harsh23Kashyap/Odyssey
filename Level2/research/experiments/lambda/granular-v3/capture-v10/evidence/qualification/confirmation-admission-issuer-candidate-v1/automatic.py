"""Automatic complete confirmation export/bindings, no per-attempt manual input rows."""
import importlib.util,json,sys
from pathlib import Path
import issuer as a
GEN='evidence/qualification/model-input-binding-generator-candidate-v2/prepare_binding.py'
GEN_SHA='49833fc421d24d432edb333dd441af08e14132ee4168ce50149d1a6a0ccfa135'
def generator(reader):
 ref=reader.ref(GEN);a.need(ref['sha256']==GEN_SHA,'RESOLVER_SOURCE_PIN');s=importlib.util.spec_from_file_location('pinned_discovery_resolver_primitives',reader.path(GEN));m=importlib.util.module_from_spec(s);s.loader.exec_module(m);return m
class Objects:
 """Explicit confirmation-reader adapter; does not modify old Objects/safe globals."""
 def __init__(self,reader,doc):
  self.reader=reader;self.rows={};a.need(set(doc)=={'objects'},'OBJECT_INVENTORY')
  for row in doc['objects']:
   a.need(set(row)=={'bucket','key','version_id','sha256','bytes','local_ref'},'OBJECT_ROW');k=(row['bucket'],row['key'],row['version_id']);a.need(self.rows.setdefault(k,row)==row,'AMBIGUOUS_ORIGINAL_OBJECT')
 def resolve(self,bucket,key,proof,aid,role):
  identity={'bucket':bucket,'key':key,'version_id':proof.get('version_id'),'sha256':proof['sha256'],'bytes':proof['bytes']};row=self.rows.get((bucket,key,proof.get('version_id')))
  if row is None:return None,dict(identity,attempt_id=aid,role=role,reason='ORIGINAL_OBJECT_NOT_IN_DECLARED_INVENTORY')
  a.need(all(row[k]==v for k,v in identity.items()),'ORIGINAL_IDENTITY_CONFLICT');ref=row['local_ref'];a.need(ref['sha256']==proof['sha256']and ref['bytes']==proof['bytes'],'ORIGINAL_REF_CONFLICT')
  if not self.reader.path(ref['path']).exists():return None,dict(identity,attempt_id=aid,role=role,reason='ORIGINAL_LOCAL_BODY_MISSING')
  self.reader.read(ref);return ref,None

def bind(reader,context,resolver,admission_ref,exports,primitives=None):
 """Read-only automatic original resolution; missing body returns typed recovery, no spec."""
 a.need(set(resolver)=={'identity_inventory_ref','original_object_inventory_ref','analysis_ledger_ref','auditor_policy_ref','repetitions','target_boundary','report_path'},'RESOLVER_FIELDS');g=primitives or generator(reader);refs=context['artifacts'];policy=reader.doc(resolver['auditor_policy_ref']);a.need(resolver['analysis_ledger_ref']['path']==policy['session_ledger_path'],'DECLARED_ANALYSIS_LEDGER');analysis=g.analysis_index(reader.read(resolver['analysis_ledger_ref']));objects=Objects(reader,reader.doc(resolver['original_object_inventory_ref']));identities=g.identity_index(reader,reader.doc(resolver['identity_inventory_ref']));dispatch,terminals,order=g.pairs(reader.read(refs['ledger']),'confirmation');inputs={};missing=[]
 for aid in order:
  d=dispatch[aid][2];t=terminals[aid][2];rr=reader.claimed(d['request_path'],d['request_sha256']);request=reader.doc(rr);a.need(all(request[k]==d[k]==t[k]for k in ('attempt_id','cell_id','block'))and request['campaign_id']==context['campaign_id'],'ORIGINAL_SUBJECT');roles={}
  for role in ('build','config','sql','data','reference')+(()if request['expected_identities'].get('telemetry')is None else('telemetry',)):
   key=(role,request['expected_identities'][role]);a.need(key in identities,'MISSING_DECLARED_IDENTITY:'+role+':'+aid);roles[role]=identities[key]
  base=str(Path(d['request_path']).parent);prediction=reader.ref(base+'/prediction.json');a.need(context['predictions'].get(aid)==prediction,'ORIGINAL_PREDICTION_LOCATOR');evidence={name:reader.optional(base+'/'+filename)for name,filename in {'invoke_response':'invoke-response.bin','metadata':'invoke-metadata.json','error_response':'aws-error-response.json','platform':'platform-tail.log','archive_index':'artifact-index.json'}.items()};eligible=t.get('qualification',{}).get('benchmark_eligible');a.need(type(eligible)is bool,'EXPLICIT_ELIGIBILITY')
  if eligible:
   a.need(t['record_type']=='OUTCOME','ELIGIBLE_RESOLUTION');resolved,terminal,index,errors=g.resolve_eligible(reader,request,t,objects,analysis,policy['binding']);missing.extend(errors);issuer={'ledger_relative':refs['ledger']['path'],'attempt_id':aid,'block':'confirmation','source_freeze_ref':refs['source_freeze'],'terminal_ref':terminal}
   if not errors:issuer.update(job_ref=resolved['job'],result_ref=resolved['result'])
  else:
   if t['record_type']=='RESOLUTION':a.need(t.get('outcome')=='DEFINITE_REJECTION_NO_EXECUTION'and evidence['error_response']is not None,'RESOLUTION_REQUIRES_ORIGINAL_ERROR')
   issuer={'ledger_ref':refs['ledger'],'attempt_id':aid,'source_freeze_ref':refs['source_freeze'],'evidence_refs':evidence,'owner_ref':None,'evidence_mode':'NATIVE_CAPTURE'};index=evidence['archive_index']
  inputs[aid]={'request':rr,'prediction':prediction,'archive_index':index,'identity_artifacts':roles,'issuer_inputs':issuer}
 reader.recheck()
 if missing:return {'status':'MISSING_ORIGINAL_PROOF','closure_spec':None,'recovery_objects':missing,'attempt_count':len(order)}
 artifacts={'ledger':refs['ledger'],'mapping':refs['mapping'],'source_freeze':refs['source_freeze'],'protocol':refs['protocol'],'admission':admission_ref,**exports};spec={'schema':'CONFIRMATION_CLOSURE_SPEC_V1','block':'confirmation_current','evidence_mode':context['evidence_mode'],'campaign_id':context['campaign_id'],'model':refs['model'],'artifacts':artifacts,'attempt_inputs':inputs,'repetitions':resolver['repetitions'],'target_boundary':resolver['target_boundary'],'report_path':resolver['report_path']};return {'status':'COMPLETE_AUTOMATIC_CONFIRMATION_CLOSURE_SPEC_NOT_EVALUATED','closure_spec':spec,'recovery_objects':[],'attempt_count':len(order)}

def prepare(root,context,resolver,output):
 """Actual future native API; no manual prediction map or attempt binding table.
 Derives canonical original prediction paths automatically from all dispatches.
 """
 reader=a.Reader(root);out=reader.path(output);a.need(Path(output).is_relative_to('evidence/qualification/confirmation-input-preparation')and not out.exists(),'EXCLUSIVE_OUTPUT');sys.path.insert(0,str(reader.root/'python'));from actions import campaign_lock,run_action,atomic_create_json
 import controller
 with campaign_lock(reader.root):
  def callback(directory):
   g=generator(reader);ds,ts,order=g.pairs(reader.read(context['artifacts']['ledger']),'confirmation');actual=dict(context);actual['predictions']={aid:reader.ref(str(Path(ds[aid][2]['request_path']).parent/'prediction.json'))for aid in order};admission=a.derive(reader.root,actual,a.Native(reader.root));out.mkdir(parents=True,exist_ok=False);ap=out/'admission.json';atomic_create_json(ap,admission);ar=reader.ref(str(ap.relative_to(reader.root)));records=out/'records.jsonl';controller.export_block(reader.root,'confirmation',records);exports={key:reader.ref(str(path.relative_to(reader.root)))for key,path in [('records',records),('feasibility',records.with_suffix('.cells.json')),('export_provenance',records.with_suffix('.provenance.json'))]};result=bind(reader,actual,resolver,ar,exports);reader.recheck();atomic_create_json(out/'preparation-result.json',result);return {'artifact_paths':list(out.iterdir()),'preparation':result,'worker_invocations':0}
  return run_action(reader.root,'prepare-confirmation-input-closure',[sys.executable,str(Path(__file__).resolve()),'API_PREPARE'],callback,inputs=[Path(__file__).resolve(),Path(a.__file__).resolve()],why='Derive genuine confirmation admission/export/automatic original bindings; no fit/evaluation/SDK.')
