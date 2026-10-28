"""Versioned discovery-only analysis. Pending admission refuses before dataset access."""
from pathlib import Path
import argparse,builtins,contextlib,hashlib,importlib.util,io,json,os,re,shutil,socket,subprocess,sys,_io
HERE=Path(__file__).resolve().parent
GATES=('freeze-source','build','operator-mapping','discovery','platform-discovery','auxiliary','platform-auxiliary')
INPUTS={'discovery':'evidence/derived/discovery.jsonl','discovery_cells':'evidence/derived/discovery.cells.json','discovery_provenance':'evidence/derived/discovery.provenance.json','auxiliary':'evidence/derived/auxiliary.jsonl','auxiliary_cells':'evidence/derived/auxiliary.cells.json','auxiliary_provenance':'evidence/derived/auxiliary.provenance.json','mapping':'evidence/validation/operator-mapping.json'}
MODULES=('workloads','rust_debug','plan_diff','reporting','actions','historical_v2_inference','historical_transfer','application_timing','models')
class AnalysisGuardError(RuntimeError):pass
def need(value,code):
 if not value:raise AnalysisGuardError(code)
def digest_bytes(raw):return hashlib.sha256(raw).hexdigest()
def sha(path):return digest_bytes(Path(path).read_bytes())
def canonical(value):return (json.dumps(value,sort_keys=True,separators=(',',':'),allow_nan=False)+'\n').encode()
def safe_relative(value):
 p=Path(value);need(not p.is_absolute() and '..' not in p.parts and bool(p.parts),'PATH_OUTSIDE_ALLOWLIST')
 need(not any('reserve' in x.lower() or 'confirmation' in x.lower() for x in p.parts),'CONFIRMATION_OR_RESERVE_PATH_REFUSED');return p

def admission(value,capture_root):
 need(value.get('status')=='ROOT_REVIEWED_DISCOVERY_ANALYSIS' and isinstance(value.get('reviewer'),str) and bool(value['reviewer'].strip()),'ANALYSIS_ADMISSION_PENDING_ROOT_REVIEW')
 need(value.get('main_campaign_admitted') is False and value.get('confirmation_access') is False and value.get('reserve_access') is False,'ANALYSIS_SCOPE_CHANGED')
 need(value.get('inputs')==INPUTS and tuple(value.get('gates',[]))==GATES and value.get('repetitions')==10,'ANALYSIS_POPULATION_OR_GATE_POLICY_CHANGED')
 need(isinstance(value.get('capture_files'),dict) and value['capture_files'],'ANALYSIS_CAPTURE_IDENTITIES_PENDING')
 need(isinstance(value.get('generation_id'),str) and re.fullmatch('[a-z0-9][a-z0-9-]{0,63}',value['generation_id']) and isinstance(value.get('created_utc'),str),'ANALYSIS_GENERATION_ID_OR_TIME_INVALID')
 need(Path(value.get('capture_root','')).resolve()==Path(capture_root).resolve(),'CAPTURE_ROOT_MISMATCH')
 for relative,h in value['capture_files'].items():
  safe_relative(relative);need(isinstance(h,str) and re.fullmatch('[a-f0-9]{64}',h),'CAPTURE_HASH_INVALID')
 required=set(INPUTS.values())|{'config/campaign.json','config/model-protocol.json','config/historical-v2-transfer.json','evidence/sources/pricing/regional-price-index.json','python/models.py','python/controller.py',*('python/'+name+'.py' for name in MODULES if name!='models'),'evidence/source/freeze.json','evidence/build/manifest.json','evidence/raw/discovery.jsonl','evidence/raw/auxiliary.jsonl','evidence/orders/discovery.json','evidence/orders/auxiliary.json'}|{'evidence/gates/'+name+'.json' for name in GATES}
 need(required<=set(value['capture_files']),'ANALYSIS_REQUIRED_IDENTITIES_MISSING')
 return value

def rooted(root,relative):
 rel=safe_relative(relative);lexical_root=Path(root).absolute();need(not lexical_root.is_symlink(),'ANALYSIS_ROOT_SYMLINK_REFUSED');cursor=lexical_root.resolve()
 for part in rel.parts:
  cursor=cursor/part;need(not cursor.is_symlink(),'ANALYSIS_SYMLINK_REFUSED')
 need(cursor.is_file(),'ANALYSIS_INPUT_MISSING');return cursor

def validate_sources(source_root,closure,*,capture_root):
 lexical_root=Path(source_root).absolute();need(not lexical_root.is_symlink(),'ANALYSIS_SOURCE_ROOT_SYMLINK_REFUSED');root=lexical_root.resolve();need(root!=Path(capture_root).resolve(),'ANALYSIS_SOURCE_ROOT_NOT_CAPTURE_ROOT')
 for rel,h in closure['files'].items():need(sha(rooted(root,rel))==h,'ANALYSIS_SOURCE_CHANGED:'+rel)

@contextlib.contextmanager
def source_modules(source_root):
 """Isolate pinned analysis support modules from already imported active modules."""
 root=Path(source_root).resolve();previous={name:sys.modules.get(name) for name in MODULES};oldpath=list(sys.path);oldbytecode=sys.dont_write_bytecode;sys.dont_write_bytecode=True
 try:
  for name in MODULES:sys.modules.pop(name,None)
  sys.path.insert(0,str(root/'python'))
  for name in MODULES:
   source=root/'python'/(name+'.py');spec=importlib.util.spec_from_file_location(name,source);module=importlib.util.module_from_spec(spec);sys.modules[name]=module;exec(compile(source.read_bytes(),str(source),'exec'),module.__dict__)
  yield sys.modules['models']
 finally:
  sys.path[:]=oldpath;sys.dont_write_bytecode=oldbytecode
  for name,old in previous.items():
   sys.modules.pop(name,None)
   if old is not None:sys.modules[name]=old

@contextlib.contextmanager
def offline_boundary(read_files,write_root):
 """Exact project-file allowlist plus installed Python libraries; deny network/processes."""
 import numpy
 allowed={Path(p).resolve() for p in read_files};output=Path(write_root).resolve()
 libraries={Path(sys.base_prefix).resolve(),Path(sys.prefix).resolve(),Path(numpy.__file__).resolve().parents[1]}
 originals={}
 def denied(*_,**__):raise AnalysisGuardError('OFFLINE_NETWORK_OR_PROCESS_REFUSED')
 original_open=builtins.open;original_io=io.open;original_os_open=os.open;original_code=_io.open_code
 def check(file,mode='r'):
  if isinstance(file,int):return
  path=Path(file).resolve();need(not any('reserve' in part.lower() or 'confirmation' in part.lower() for part in path.parts),'OFFLINE_PROTECTED_PATH_REFUSED')
  writing=any(x in str(mode) for x in ('w','a','x','+'))
  if writing:need(path.is_relative_to(output),'OFFLINE_WRITE_OUTSIDE_GENERATION')
  else:need(path in allowed or path.is_relative_to(output) or any(path.is_relative_to(lib) for lib in libraries),'OFFLINE_READ_NOT_ALLOWLISTED:'+str(path))
 def opened(file,mode='r',*args,**kwargs):check(file,mode);return original_open(file,mode,*args,**kwargs)
 def io_opened(file,mode='r',*args,**kwargs):check(file,mode);return original_io(file,mode,*args,**kwargs)
 def os_opened(file,flags,*args,**kwargs):check(file,'w' if flags&(os.O_WRONLY|os.O_RDWR|os.O_CREAT|os.O_TRUNC|os.O_APPEND) else 'r');return original_os_open(file,flags,*args,**kwargs)
 def code_opened(file):check(file,'r');return original_code(file)
 replacements=[(_io,'open_code',code_opened),(io,'open_code',code_opened),(builtins,'open',opened),(io,'open',io_opened),(os,'open',os_opened),(socket,'socket',denied),(socket,'create_connection',denied),(socket,'getaddrinfo',denied),(socket,'gethostbyname',denied),(socket,'gethostbyname_ex',denied),(socket,'gethostbyaddr',denied),(subprocess,'Popen',denied),(subprocess,'run',denied),(subprocess,'check_call',denied),(subprocess,'check_output',denied),(os,'system',denied),(os,'popen',denied)]
 try:
  for obj,name,replacement in replacements:originals[(obj,name)]=getattr(obj,name);setattr(obj,name,replacement)
  yield
 finally:
  for (obj,name),original in originals.items():setattr(obj,name,original)

def check_gate(root,name,files,identity_root=None):
 gate=json.loads(rooted(root,'evidence/gates/'+name+'.json').read_bytes());need(gate.get('name')==name,'NAMED_GATE_MISMATCH')
 rel=str(safe_relative(gate['receipt_path']));need(re.fullmatch('evidence/actions/[a-f0-9]{32}/terminal.json',rel) is not None and files.get(rel)==gate.get('receipt_sha256'),'GATE_RECEIPT_NOT_PINNED')
 receipt=json.loads(rooted(root,rel).read_bytes());need(receipt.get('status')=='SUCCEEDED' and not receipt.get('sealed_receipt'),'GATE_NOT_UNSEALED_SUCCESS')
 need(gate.get('config_sha256')==files['config/campaign.json'],'GATE_CONFIG_STALE')
 for item in receipt.get('inputs',[]):
  path=Path(item['path']);relative=str(path.resolve().relative_to(Path(identity_root or root).resolve())) if path.is_absolute() else str(path)
  safe_relative(relative);need(files.get(relative)==item.get('sha256'),'GATE_INPUT_NOT_PINNED_OR_STALE:'+relative)
 for item in receipt.get('outputs',[]):
  relative=str(safe_relative(item['path']));need(files.get(relative)==item.get('sha256'),'GATE_OUTPUT_NOT_PINNED_OR_STALE:'+relative)
 if name.startswith('platform-'):
  binding=gate.get('ledger_binding') or {};block=name.removeprefix('platform-');need(binding.get('block')==block and binding.get('ledger_path')=='evidence/raw/'+block+'.jsonl' and binding.get('order_path')=='evidence/orders/'+block+'.json' and files.get(binding.get('ledger_path'))==binding.get('ledger_sha256') and files.get(binding.get('order_path'))==binding.get('order_sha256'),'PLATFORM_GATE_LEDGER_OR_ORDER_STALE')
  need(gate.get('ledger_binding')==receipt.get('result',{}).get('ledger_binding') and gate.get('ledger_binding',{}).get('terminal_full_block') is True,'PLATFORM_GATE_BINDING_INVALID')

def check_static_contract_closure(root,files):
 historical='config/historical-v2-transfer.json';pricing='evidence/sources/pricing/regional-price-index.json'
 for rel in (historical,pricing):need(rel in files and sha(rooted(root,rel))==files[rel],'STATIC_CONTRACT_NOT_PINNED:'+rel)
 h=json.loads(rooted(root,historical).read_bytes());price=json.loads(rooted(root,pricing).read_bytes());refs=list(h['sources'])+[price['prices']['AWSLambda']]
 need(h['model_path'] in {r['path']for r in h['sources']},'HISTORICAL_MODEL_NOT_IN_SOURCE_CLOSURE')
 for ref in refs:
  relative=str(safe_relative(ref['path']));need(files.get(relative)==ref['sha256'],'STATIC_CONTRACT_DEPENDENCY_NOT_PINNED:'+relative)

def fold_provenance(trainer,rows,aux):
 return [{'training_cell_ids':sorted(r['cell_id'] for r in train),'held_out_cell_ids':sorted(r['cell_id'] for r in held),'auxiliary_training_cell_ids':sorted(r['cell_id'] for r in trainer.filter_auxiliary(aux,held)),'excluded_auxiliary_cell_ids':sorted(set(r['cell_id'] for r in aux)-set(r['cell_id'] for r in trainer.filter_auxiliary(aux,held)))} for train,held in trainer.folds(rows)]

def finish_bundle(trainer,bundle,rows,aux,metadata):
 bundle['analysis_generation']={**metadata,'training_cell_ids':sorted(r['cell_id'] for r in rows),'auxiliary_cell_ids':sorted(r['cell_id'] for r in aux),'fold_membership':fold_provenance(trainer,rows,aux),'primary_selection':bundle['selected_candidate'],'secondary_selection':bundle['secondary_query_candidate'],'alpha_grid':list(trainer.ALPHAS),'operator_weighting':bundle['protocol']['operator_component_weighting']}
 bundle['model_sha256']=trainer.digest({k:v for k,v in bundle.items() if k!='model_sha256'});return bundle

def catalog_predictions(runtime,bundle,rows):
 runtime.validate_bundle(bundle)
 return [{'record_type':'ANALYSIS_ONLY_PREINVOKE_CATALOG','cell_id':r['cell_id'],'model_sha256':bundle['model_sha256'],'features_sha256':runtime.digest(r['features']),'predictions_ns':runtime.predict_candidate(bundle['candidates'][bundle['selected_candidate']],{'features':r['features'],'nodes':r['nodes'],'memory_mb':r['features']['memory_mb'],'target_partitions':r['features']['target_partitions']}),'secondary_predictions_ns':runtime.predict_candidate(bundle['secondary_candidates'][bundle['secondary_query_candidate']],{'features':r['features'],'nodes':r['nodes'],'memory_mb':r['features']['memory_mb'],'target_partitions':r['features']['target_partitions']}),'controller_receipt':False} for r in sorted(rows,key=lambda r:r['cell_id'])]

class AnalysisGeneration:
 def __init__(self,capture_root,manifest,manifest_sha):
  self.capture_root=Path(capture_root).resolve();self.manifest=Path(manifest).resolve();need(self.manifest.is_relative_to(HERE) and not self.manifest.is_symlink() and sha(self.manifest)==manifest_sha,'ADMISSION_PATH_OR_HASH_INVALID')
  self.value=admission(json.loads(self.manifest.read_bytes()),self.capture_root);self.manifest_sha=manifest_sha
  self.source_root=(HERE/'source').resolve();self.closure=json.loads((HERE/'source-closure.json').read_bytes())
  need(sha(HERE/'analysis_driver.py')==self.value['analysis_driver_sha256'],'ANALYSIS_WRAPPER_CHANGED')
  need(sha(HERE/'source-closure.json')==self.value['source_closure_sha256'] and sha(HERE/'weight-policy.json')==self.value['weight_policy_sha256'],'ANALYSIS_PROTOCOL_CHANGED');validate_sources(self.source_root,self.closure,capture_root=self.capture_root)
  relative=safe_relative('evidence/analysis-generations/'+self.value['generation_id']);cursor=self.capture_root
  for part in relative.parts:
   cursor=cursor/part;need(not cursor.is_symlink(),'GENERATION_OUTPUT_SYMLINK_REFUSED')
  self.output=cursor
 def preflight(self):
  files=self.value['capture_files']
  identity=lambda rel:rel.startswith(('python/','config/','evidence/gates/')) or (rel.startswith('evidence/actions/') and rel.endswith('/terminal.json')) or rel in ('evidence/source/freeze.json','evidence/build/manifest.json')
  for rel,h in files.items():
   if identity(rel):need(sha(rooted(self.capture_root,rel))==h,'CAPTURE_IDENTITY_CHANGED:'+rel)
  for gate in GATES:check_gate(self.capture_root,gate,files)
  check_static_contract_closure(self.capture_root,files)
  # Population bytes are accessed only after named gate/receipt/config checks pass.
  for rel,h in files.items():need(sha(rooted(self.capture_root,rel))==h,'CAPTURE_FILE_CHANGED:'+rel)
  config=json.loads(rooted(self.capture_root,'config/campaign.json').read_bytes());build=json.loads(rooted(self.capture_root,'evidence/build/manifest.json').read_bytes())
  need(config.get('campaign_id')==self.value['campaign_id'] and build.get('source_freeze_sha256')==files['evidence/source/freeze.json'],'CAPTURE_CAMPAIGN_OR_BUILD_FREEZE_MISMATCH')
  for block in ('discovery','auxiliary'):
   side=json.loads(rooted(self.capture_root,INPUTS[block+'_cells']).read_bytes());prov=json.loads(rooted(self.capture_root,INPUTS[block+'_provenance']).read_bytes())
   need(side.get('block')==block and prov.get('operation')=='export_block' and prov.get('schema_version')==3,'DERIVATION_SIDECAR_CONTRACT_CHANGED')
   for entry in [*prov.get('inputs',[]),*prov.get('outputs',[]),*prov.get('transform_sources',[]),prov.get('configuration') or {},prov.get('source_freeze') or {}]:
    relative=str(safe_relative(entry.get('path','')));need(files.get(relative)==entry.get('sha256'),'DERIVATION_PROVENANCE_NOT_PINNED:'+relative)
   need(any(x.get('path')==INPUTS[block] and x.get('sha256')==files[INPUTS[block]] for x in prov['outputs']),'DERIVED_INPUT_NOT_BOUND_TO_EXPORT')
  need(sha(self.manifest)==self.manifest_sha,'ADMISSION_CHANGED')
  return {'status':'DISCOVERY_ANALYSIS_PREFLIGHT_NO_FIT_NO_NETWORK','generation_id':self.value['generation_id'],'capture_root':str(self.capture_root),'analysis_source_root':str(self.source_root),'capture_file_count':len(files),'confirmation_access':False,'reserve_access':False}
 def _fit(self,source_root,input_root,capture_contract_root=None):
  contract_root=Path(capture_contract_root or self.capture_root)
  with source_modules(source_root) as trainer:
   records=trainer.read_records(input_root/'discovery.jsonl');aux_records=trainer.read_records(input_root/'auxiliary.jsonl')
   need(all(r.get('block')=='discovery' for r in records) and all(r.get('block')=='auxiliary' for r in aux_records),'TRAINING_BLOCK_NOT_ALLOWLISTED')
   need(all(r.get('campaign_id')==self.value['campaign_id'] for r in [*records,*aux_records]),'MIXED_TRAINING_CAMPAIGN')
   for block,data in [('discovery',records),('auxiliary',aux_records)]:
    cells=json.loads((input_root/(block+'_cells.json')).read_bytes());need(all(r.get('source_sha256')==cells.get('source_sha256') for r in data),'EXPORTED_SOURCE_LEDGER_MISMATCH')
   mapping=json.loads((input_root/'mapping.json').read_bytes());build=json.loads((contract_root/'evidence/build/manifest.json').read_bytes());need(mapping.get('build_sha256')==build.get('package_sha256'),'OPERATOR_MAPPING_BUILD_MISMATCH');records=trainer.enrich_operator_records(records,mapping)
   rows,excluded=trainer.cell_means(records,repetitions=self.value['repetitions']);aux,excluded_aux=trainer.auxiliary_cells(aux_records,mapping)
   cfg=json.loads((contract_root/'config/campaign.json').read_bytes());need(all(r.get('target_boundary')==cfg.get('application_timing_contract') for r in rows),'MODEL_TARGET_BOUNDARY_CHANGED')
   from historical_transfer import load_contract
   from reporting import load_billing_contract
   target=rooted(source_root,'python/fit_lineage.py');spec=importlib.util.spec_from_file_location('archived_fit_lineage',target);lineage_module=importlib.util.module_from_spec(spec);exec(compile(target.read_bytes(),str(target),'exec'),lineage_module.__dict__)
   bundle,lineage=lineage_module.audited_freeze(trainer,rows,aux,historical_contract=load_contract(contract_root),billing_contract=load_billing_contract(contract_root),analysis_source_root=source_root,created_utc=self.value['created_utc'])
   metadata={'generation_id':self.value['generation_id'],'admission_sha256':self.manifest_sha,'weight_policy_sha256':self.value['weight_policy_sha256'],'analysis_fit_source_sha256':self.value['source_closure_sha256'],'analysis_driver_sha256':self.value['analysis_driver_sha256'],'capture_prediction_runtime_sha256':self.value['capture_files']['python/models.py'],'capture_controller_sha256':self.value['capture_files']['python/controller.py'],'capture_source_freeze_sha256':self.value['capture_files']['evidence/source/freeze.json'],'capture_build_sha256':self.value['capture_files']['evidence/build/manifest.json'],'input_sha256':{k:self.value['capture_files'][v] for k,v in INPUTS.items()}}
   bundle=finish_bundle(trainer,bundle,rows,aux,metadata);bundle['excluded_input_records']=excluded;bundle['excluded_auxiliary_records']=excluded_aux;bundle['model_sha256']=trainer.digest({k:v for k,v in bundle.items() if k!='model_sha256'})
   lineage['model_sha256']=bundle['model_sha256'];lineage['receipt_sha256']=trainer.digest({k:v for k,v in lineage.items()if k!='receipt_sha256'});self._latest_fit_lineage=lineage
   return bundle,rows
 def validate_archived_closure(self):
  need(sha(rooted(self.output,'analysis-admission.json'))==self.manifest_sha,'ARCHIVED_ADMISSION_CHANGED')
  need(sha(rooted(self.output,'source-closure.json'))==self.value['source_closure_sha256'],'ARCHIVED_SOURCE_CLOSURE_CHANGED')
  need(sha(rooted(self.output,'weight-policy.json'))==self.value['weight_policy_sha256'],'ARCHIVED_WEIGHT_POLICY_CHANGED')
  need(sha(rooted(self.output,'analysis_driver.py'))==self.value['analysis_driver_sha256'],'ARCHIVED_ANALYSIS_WRAPPER_CHANGED')
  validate_sources(self.output/'source',self.closure,capture_root=self.capture_root)
  for rel,h in self.value['capture_files'].items():need(sha(rooted(self.output/'capture-inputs',rel))==h,'ARCHIVED_CAPTURE_CHANGED:'+rel)
  for name,rel in INPUTS.items():
   target=self.output/'inputs'/(name+'.jsonl' if name in ('discovery','auxiliary') else name+'.json')
   need(sha(rooted(self.output/'inputs',target.name))==self.value['capture_files'][rel],'ARCHIVED_DERIVED_INPUT_CHANGED:'+name)
 def run(self):
  self.preflight();need(not self.output.exists(),'GENERATION_ALREADY_EXISTS');self.output.mkdir(parents=True)
  source=self.output/'source';source.mkdir()
  for rel in self.closure['files']:
   destination=source/rel;destination.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(rooted(self.source_root,rel),destination)
  captured=self.output/'capture-inputs';captured.mkdir()
  for rel in self.value['capture_files']:
   destination=captured/rel;destination.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(rooted(self.capture_root,rel),destination)
  shutil.copyfile(self.manifest,self.output/'analysis-admission.json');shutil.copyfile(HERE/'source-closure.json',self.output/'source-closure.json');shutil.copyfile(HERE/'weight-policy.json',self.output/'weight-policy.json');shutil.copyfile(HERE/'analysis_driver.py',self.output/'analysis_driver.py')
  inputs=self.output/'inputs';inputs.mkdir()
  for name,rel in INPUTS.items():shutil.copyfile(rooted(self.capture_root,rel),inputs/(name+'.jsonl' if name in ('discovery','auxiliary') else name+'.json'))
  self.validate_archived_closure()
  allowed=[captured/rel for rel in self.value['capture_files']]+[p for p in source.rglob('*') if p.is_file()]+[p for p in inputs.iterdir() if p.is_file()]
  with offline_boundary(allowed,self.output):
   bundle,rows=self._fit(source,inputs,captured)
   (self.output/'fit-lineage.json').write_bytes(canonical(self._latest_fit_lineage))
   # Runtime copy stays unmodified; read it only from the hash-bound capture source.
   with source_modules(captured) as runtime:predictions=catalog_predictions(runtime,bundle,rows)
   model=self.output/'model/frozen.json';model.parent.mkdir();model.write_bytes(canonical(bundle));(self.output/'discovery-validation.json').write_bytes(canonical({'status':'DISCOVERY_ONLY_NOT_CONFIRMATION','validation':bundle['discovery_validation'],'secondary':bundle['secondary_discovery_validation'],'folds':bundle['analysis_generation']['fold_membership']}));(self.output/'preinvoke-catalog.json').write_bytes(canonical(predictions))
  manifest={'status':'OFFLINE_DISCOVERY_GENERATION_FROZEN','admission_sha256':self.manifest_sha,'generation_id':self.value['generation_id'],'files':{str(p.relative_to(self.output)):sha(p) for p in sorted(self.output.rglob('*')) if p.is_file()},'model_sha256':bundle['model_sha256'],'record_blocks':['discovery','auxiliary'],'confirmation_access':False,'reserve_access':False}
  (self.output/'generation-manifest.json').write_bytes(canonical(manifest));return manifest
 def replay(self):
  self.validate_archived_closure()
  manifest=json.loads(rooted(self.output,'generation-manifest.json').read_bytes());need(manifest.get('admission_sha256')==self.manifest_sha and manifest.get('record_blocks')==['discovery','auxiliary'],'GENERATION_MANIFEST_SCOPE_CHANGED')
  for rel,h in manifest['files'].items():need(sha(rooted(self.output,rel))==h,'GENERATION_BYTES_CHANGED:'+rel)
  captured=self.output/'capture-inputs'
  for rel,h in self.value['capture_files'].items():need(sha(rooted(captured,rel))==h,'ARCHIVED_CAPTURE_CHANGED:'+rel)
  for gate in GATES:check_gate(captured,gate,self.value['capture_files'],identity_root=self.capture_root)
  scratch=self.output/'replay-work';need(not scratch.exists(),'REPLAY_WORK_ALREADY_EXISTS');scratch.mkdir()
  allowed=[self.output/rel for rel in manifest['files']]
  with offline_boundary(allowed,scratch):
   bundle,rows=self._fit(self.output/'source',self.output/'inputs',captured)
   need(canonical(bundle)==rooted(self.output,'model/frozen.json').read_bytes(),'REPLAY_MODEL_CHANGED')
   need(canonical(self._latest_fit_lineage)==rooted(self.output,'fit-lineage.json').read_bytes(),'REPLAY_FIT_LINEAGE_CHANGED')
   with source_modules(captured) as runtime:predictions=catalog_predictions(runtime,bundle,rows)
   need(canonical(predictions)==rooted(self.output,'preinvoke-catalog.json').read_bytes(),'REPLAY_PREDICTIONS_CHANGED')
   report={'status':'OFFLINE_DISCOVERY_MODEL_REPRODUCED','model_sha256':bundle['model_sha256'],'confirmation_access':False,'reserve_access':False};(scratch/'reproduction.json').write_bytes(canonical(report));return report

def main():
 p=argparse.ArgumentParser();p.add_argument('command',choices=['preflight','fit','replay']);p.add_argument('--capture-root',type=Path,required=True);p.add_argument('--admission',type=Path,default=HERE/'admission.pending.json');p.add_argument('--admission-sha',required=True);a=p.parse_args();job=AnalysisGeneration(a.capture_root,a.admission,a.admission_sha);print(json.dumps(job.preflight() if a.command=='preflight' else job.run() if a.command=='fit' else job.replay(),sort_keys=True))
if __name__=='__main__':main()
