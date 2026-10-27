"""Promote exact discovery-only generation bytes; never fit or select another model."""
from pathlib import Path
import hashlib,importlib.util,json,sys
GATES=('freeze-source','build','operator-mapping','discovery','platform-discovery','auxiliary','platform-auxiliary')
DRIVER='evidence/qualification/analysis-generation-v1/analysis_driver.py'
DRIVER_SHA='681fbfb336ccd05d48bd712f78c1a3599202db6de53021a8d5aec3421b17b94d'
REQUIRED={'config/campaign.json','config/model-protocol.json','config/dataset-manifest.json','config/preinvoke-catalog.json','config/auxiliary-preinvoke-catalog.json','python/models.py','python/controller.py','evidence/source/freeze.json','evidence/build/manifest.json','evidence/raw/discovery.jsonl','evidence/raw/auxiliary.jsonl','evidence/orders/discovery.json','evidence/orders/auxiliary.json','evidence/validation/operator-mapping.json'}
REQUIRED|={f'evidence/derived/{b}{s}' for b in ('discovery','auxiliary') for s in ('.jsonl','.cells.json','.provenance.json')}
def need(v,c):
 if not v:raise ValueError(c)
def sha(path):return hashlib.sha256(Path(path).read_bytes()).hexdigest()
def canonical(value):return (json.dumps(value,sort_keys=True,separators=(',',':'),allow_nan=False)+'\n').encode()
def rooted(root,relative):
 p=Path(relative);need(not p.is_absolute() and '..' not in p.parts and not any('reserve' in x.lower() or 'confirmation' in x.lower() for x in p.parts),'PROMOTION_PATH_SCOPE')
 out=Path(root)
 for part in p.parts:out=out/part;need(not out.is_symlink(),'PROMOTION_SYMLINK')
 need(out.is_file(),'PROMOTION_FILE_MISSING:'+str(relative));return out

def unopened(root,config):
 # Existence only: never open sealed data, including in related campaign roots.
 for campaign in {Path(root).resolve(),*((Path(root)/rel).resolve() for rel in config.get('related_campaign_roots',[]))}:
  for rel in ('evidence/raw/confirmation.jsonl','evidence/raw/confirmation_current.jsonl','evidence/predictions/confirmation.jsonl','evidence/raw/reserve.jsonl','evidence/sealed-reserve/reserve.jsonl'):
   p=campaign/rel;need(not p.exists() and not p.is_symlink(),'CONFIRMATION_OR_RESERVE_ALREADY_PRESENT')

def load_driver(root,expected):
 path=rooted(root,DRIVER);need(expected==DRIVER_SHA and sha(path)==expected,'ANALYSIS_DRIVER_CHANGED')
 spec=importlib.util.spec_from_file_location('reviewed_promotion_analysis',path);module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module);return module

def preflight(root,manifest_path,manifest_sha,campaign):
 root=Path(root).resolve();manifest_path=Path(manifest_path)
 if manifest_path.is_absolute():
  need(manifest_path.is_relative_to(root),'PROMOTION_MANIFEST_PATH');relative=str(manifest_path.relative_to(root))
 else:relative=str(manifest_path)
 manifest_path=rooted(root,relative)
 need(sha(manifest_path)==manifest_sha,'PROMOTION_MANIFEST_CHANGED');v=json.loads(manifest_path.read_bytes())
 need(v.get('status')=='ROOT_REVIEWED_DISCOVERY_MODEL_PROMOTION' and v.get('schema_version')==1 and v.get('reviewer') and v.get('confirmation_access') is False and v.get('reserve_access') is False,'PROMOTION_PENDING_OR_SCOPE_INVALID')
 need(v.get('gates')==list(GATES) and v.get('record_blocks')==['discovery','auxiliary'],'PROMOTION_TRAINING_SCOPE')
 pins=v.get('capture_files');need(isinstance(pins,dict) and REQUIRED.issubset(pins),'PROMOTION_CAPTURE_CLOSURE_INCOMPLETE')
 # Identity/gate checks precede reading any training-population bytes.
 identity=lambda r:r.startswith(('python/','config/','evidence/gates/')) or r in ('evidence/source/freeze.json','evidence/build/manifest.json') or r.endswith('/terminal.json')
 for rel,h in pins.items():
  if identity(rel):need(sha(rooted(root,rel))==h,'PROMOTION_CAPTURE_CHANGED:'+rel)
 config=campaign.configuration(root);need(config['campaign_id']==v.get('campaign_id'),'PROMOTION_CAMPAIGN_CHANGED');unopened(root,config)
 for name in GATES:
  gate=campaign.require_gate(root,name);rel='evidence/gates/'+name+'.json';need(rel in pins and sha(rooted(root,rel))==pins[rel],'PROMOTION_GATE_NOT_PINNED')
  need(gate['receipt_path'] in pins and pins[gate['receipt_path']]==gate['receipt_sha256'],'PROMOTION_GATE_RECEIPT_NOT_PINNED')
 for rel,h in pins.items():need(sha(rooted(root,rel))==h,'PROMOTION_CAPTURE_CHANGED:'+rel)
 driver=load_driver(root,v.get('analysis_driver_sha256'))
 admission_path=rooted(root,v['analysis_admission']['path']);need(sha(admission_path)==v['analysis_admission']['sha256'],'ANALYSIS_ADMISSION_CHANGED')
 job=driver.AnalysisGeneration(root,admission_path,v['analysis_admission']['sha256']);job.preflight()
 need(job.value['source_closure_sha256']==v.get('source_closure_sha256') and job.value['weight_policy_sha256']==v.get('weight_policy_sha256'),'PROMOTION_SOURCE_OR_WEIGHT_POLICY_CHANGED')
 need(job.value['capture_files']==pins and job.value['campaign_id']==config['campaign_id'],'ANALYSIS_CAPTURE_IDENTITY_CHANGED')
 expected='evidence/analysis-generations/'+job.value['generation_id'];need(v.get('generation_path')==expected and job.output==root/expected,'GENERATION_PATH_CHANGED')
 gm_path=rooted(root,expected+'/generation-manifest.json');need(sha(gm_path)==v['generation_manifest_sha256'],'GENERATION_MANIFEST_CHANGED');gm=json.loads(gm_path.read_bytes())
 need(gm.get('status')=='OFFLINE_DISCOVERY_GENERATION_FROZEN' and gm.get('admission_sha256')==job.manifest_sha and gm.get('record_blocks')==['discovery','auxiliary'] and gm.get('confirmation_access') is False and gm.get('reserve_access') is False,'GENERATION_SCOPE_CHANGED')
 job.validate_archived_closure()
 for rel,h in gm['files'].items():need(sha(rooted(job.output,rel))==h,'GENERATION_BYTES_CHANGED:'+rel)
 model_path=rooted(job.output,'model/frozen.json');need(sha(model_path)==v['model_file_sha256'],'PROMOTION_MODEL_BYTES_CHANGED');bundle=json.loads(model_path.read_bytes())
 sys.path.insert(0,str(root/'python'))
 try:
  import models
  need(Path(models.__file__).resolve()==root/'python/models.py','PREDICTION_RUNTIME_ORIGIN_CHANGED');models.validate_bundle(bundle)
 finally:sys.path.pop(0)
 need(bundle['model_sha256']==gm['model_sha256']==v['model_sha256'],'PROMOTION_MODEL_IDENTITY_CHANGED')
 need(bundle.get('analysis_generation',{}).get('generation_id')==job.value['generation_id'],'MODEL_GENERATION_CHANGED')
 need(bundle['protocol'].get('primary_target_boundary')==config.get('application_timing_contract'),'PROMOTION_TARGET_BOUNDARY_CHANGED')
 need(sha(manifest_path)==manifest_sha,'PROMOTION_MANIFEST_CHANGED')
 return job,bundle,v

def promote(root,manifest_path,manifest_sha,directory,campaign):
 root=Path(root).resolve();directory=Path(directory);manifest_path=Path(manifest_path)
 if not manifest_path.is_absolute():manifest_path=root/manifest_path
 job,bundle,v=preflight(root,manifest_path,manifest_sha,campaign)
 target=root/'evidence/models/frozen.json';need(not target.exists() and not target.is_symlink(),'CANONICAL_MODEL_ALREADY_EXISTS')
 report=job.replay() # Existing trusted analysis replay re-fits only the frozen discovery/auxiliary closure offline.
 need(report.get('status')=='OFFLINE_DISCOVERY_MODEL_REPRODUCED' and report.get('model_sha256')==v['model_sha256'] and report.get('confirmation_access') is False and report.get('reserve_access') is False,'PROMOTION_REPLAY_FAILED')
 # Revalidate all current bytes/gates after replay and before the immutable copy.
 checked,again,_=preflight(root,manifest_path,manifest_sha,campaign);need(again==bundle,'PROMOTION_MODEL_MUTATED_DURING_REPLAY')
 from actions import atomic_create,atomic_create_json
 raw=rooted(checked.output,'model/frozen.json').read_bytes();need(hashlib.sha256(raw).hexdigest()==v['model_file_sha256'],'PROMOTION_MODEL_BYTES_CHANGED')
 atomic_create(target,raw)
 proof=directory/'model-promotion.json';atomic_create_json(proof,{'schema_version':1,'status':'DISCOVERY_MODEL_PROMOTED_BYTE_IDENTICAL','promotion_manifest_sha256':manifest_sha,'generation_manifest_sha256':v['generation_manifest_sha256'],'model_file_sha256':v['model_file_sha256'],'model_sha256':bundle['model_sha256'],'selected_candidate':bundle['selected_candidate'],'secondary_query_candidate':bundle['secondary_query_candidate'],'replay':report,'confirmation_access':False,'reserve_access':False,'model_bytes_rewritten':False,'replay_reproduces_discovery_training_and_selection':True,'note':'Replay regenerates the frozen discovery-only fit and selection for equality; only original model bytes are promoted.'})
 return {'status':'DISCOVERY_MODEL_PROMOTED_BYTE_IDENTICAL','model_sha256':bundle['model_sha256'],'artifact_paths':[target,proof,Path(manifest_path),rooted(job.output,'generation-manifest.json'),rooted(job.output,'replay-work/reproduction.json')]}
