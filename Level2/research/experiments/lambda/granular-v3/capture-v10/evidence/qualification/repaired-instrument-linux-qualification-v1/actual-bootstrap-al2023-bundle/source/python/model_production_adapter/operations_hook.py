"""Additive campaign operations, no implicit dispatch or gate publication."""
import json
from pathlib import Path
try:from . import pipeline as p
except ImportError:import pipeline as p
COMMAND_GATES={'model-freeze4':('freeze-source','build','qualification','discovery','platform-discovery','auxiliary','platform-auxiliary','operator-mapping'),'model-report4':('freeze-source','freeze','confirmation','platform-confirmation'),'model-replay4':('freeze-source','freeze','report'),'model-refit4':('freeze-source','freeze')}
def execute(args,root,config,directory,require_gate,verify_sources):
 root=Path(root);command=args.command;
 if command=='model-inputs4':
  p.f.need(args.manifest is not None,'POPULATION_BINDING_SPEC_REQUIRED')
  from .population import execute_binding_spec,reference
  relative=str(args.manifest.relative_to(root))if args.manifest.is_absolute()else str(args.manifest)
  spec_ref=reference(root,root/relative);spec_path=p.scoped(root,relative);raw=spec_path.read_bytes();spec=json.loads(raw)
  result=execute_binding_spec(root,spec,config,require_gate,verify_sources)
  p.f.need(reference(root,root/relative)==spec_ref and spec_path.read_bytes()==raw,'BINDING_SPEC_CHANGED')
  result['artifact_paths'].append(spec_path);return result
 p.f.need(command in COMMAND_GATES,'MODEL_OPERATION');p.f.need(command=='model-refit4' or args.manifest is not None,'MODEL_OPERATION_MANIFEST_REQUIRED')
 for gate in COMMAND_GATES[command]:require_gate(root,gate)
 verify_sources(root)
 # Import only after ordinary gate/source closure has passed.
 old=p.scientific_legacy(root);store=p.c.verified_main_store(root);catalog=json.loads(p.scoped(root,'config/preinvoke-catalog.json').read_bytes())['cells'];relative=None if command=='model-refit4' else (str(args.manifest.relative_to(root))if args.manifest.is_absolute()else str(args.manifest));authority=None if command=='model-refit4' else json.loads(p.scoped(root,relative,command!='model-freeze4').read_bytes());model_path=root/'evidence/models/frozen.json'
 if command=='model-freeze4':
  auxiliary=getattr(args,'aux_model_input_manifest',None);p.f.need(auxiliary is not None,'QUALIFIED_T_INPUT_MANIFEST_REQUIRED');aux_relative=str(auxiliary.relative_to(root))if auxiliary.is_absolute()else str(auxiliary);aux=json.loads(p.scoped(root,aux_relative).read_bytes());bundle=p.freeze_discovery(root,authority,store,catalog,old,auxiliary_manifest=aux);p.m.write_immutable(model_path,bundle);return {'artifact_paths':[model_path,root/relative,root/aux_relative,root/'python/model_production_adapter/analysis/model-protocol.json'],'model_sha256':bundle['model_sha256'],'schema_version':4,'worker_invocations':0}
 bundle=p.m.load(model_path,old);store=p.m.validate(bundle,old)
 if command=='model-refit4':
  from .refit import reproduce
  result=reproduce(p,root,bundle,store,catalog,old);output=Path(directory)/'model-discovery-refit.json';p.m.write_immutable(output,result);return {'artifact_paths':[output],'refit':result,'worker_invocations':0}
 if command=='model-report4':
  output=p.scoped_output(root,authority['report_path'],True);result=p.evaluate_once(root,authority,bundle,store,catalog,old,output);return {'artifact_paths':[output,root/relative],'report':result,'worker_invocations':0}
 report_path=authority['report_path'];path=p.scoped(root,report_path,True);ref={'path':report_path,'sha256':p.file_sha(path),'bytes':path.stat().st_size};output=Path(directory)/'model-offline-replay.json';result=p.replay_archive(root,authority,bundle,store,catalog,old,ref,output);return {'artifact_paths':[output,root/relative],'replay':result,'worker_invocations':0}
