"""Explicit installed API composition; caller supplies already genuine references."""
import json
from pathlib import Path
from .population_assembler import assemble,reference,need

def _native_assemble_locked(root,*,store,catalog_cells,auxiliary_context=None,**options):
 from model_production_adapter import pipeline,native_issuer,excluded
 import controller
 root=Path(root).resolve()
 block=options['block'];allow_confirmation=block=='confirmation_current';ledger_block='confirmation' if allow_confirmation else block
 if options['block']=='auxiliary':
  from model_production_adapter import auxiliary
  extension=options['auxiliary_manifest'];subject=dict(extension,block='auxiliary',evidence_mode='NATIVE_CAPTURE',artifacts=dict(options['artifacts'],**extension['artifacts']))
  auxiliary_context=auxiliary.role_context(root,subject,store)
  w=pipeline.document(root,auxiliary_context['W_ref'])
  need(auxiliary_context['W_ref']['sha256']==auxiliary_context['role']['output_role_manifest_sha256'] and w.get('status')=='QUALIFIED_OUTPUT_ONLY' and w.get('role')=='output','EXACT_QUALIFIED_W_PARENT_REQUIRED')
  auxiliary_context['W_manifest']=w
 need(pipeline.H.resolve()==root/'python/model_production_adapter','INSTALLED_NATIVE_PACKAGE_REQUIRED')
 def export(block,output):
  need(block==ledger_block,'EXPORT_BLOCK_BINDING')
  controller.export_block(root,ledger_block,output)
  return {'records':reference(root,output),'feasibility':reference(root,output.with_suffix('.cells.json')),'export_provenance':reference(root,output.with_suffix('.provenance.json'))}
 return assemble(root,exporter=export,native_issuer=lambda record,inputs:native_issuer.issue(root,record=record,**inputs),excluded_issuer=lambda record,inputs:excluded.issue(root,record=record,**inputs),verify_authority=lambda manifest:pipeline.verify_authority(root,manifest,store,catalog_cells,allow_confirmation=allow_confirmation,auxiliary_context=auxiliary_context),sign=pipeline.m.signed,allow_confirmation=allow_confirmation,**options)


def native_assemble(root,**options):
 """Standalone API owns its lock; campaign operation uses the private locked body."""
 need(options.get('block')!='confirmation_current','CONFIRMATION_REQUIRES_GATED_CAMPAIGN_OPERATION')
 from actions import campaign_lock
 with campaign_lock(root):
  return _native_assemble_locked(root,**options)

def execute_binding_spec(root,spec,config,require_gate,verify_sources):
 """Called only by operations_hook inside campaign.main's genuine campaign lock."""
 from . import pipeline as p
 root=Path(root).resolve()
 fields={'schema','evidence_mode','block','artifacts','catalog_sha256','campaign_id','target_boundary','repetitions','attempt_inputs','output'}
 need(set(spec) in (fields,fields|{'auxiliary_manifest'}),'BINDING_SPEC_FIELDS')
 need(spec['schema']=='NATIVE_MODEL_POPULATION_BINDING_V1' and spec['evidence_mode']=='NATIVE_CAPTURE','NATIVE_BINDING_SPEC_REQUIRED')
 block=spec['block'];need(block in ('discovery','auxiliary','confirmation_current'),'POPULATION_BLOCK_SCOPE')
 need(spec['campaign_id']==config['campaign_id'],'CAMPAIGN_IDENTITY')
 if block=='confirmation_current':
  need(spec['artifacts']['ledger']['path']=='evidence/raw/confirmation.jsonl','CONFIRMATION_CANONICAL_LEDGER')
  for gate in ('freeze-source','build','qualification','operator-mapping','freeze','confirmation','platform-confirmation'):require_gate(root,gate)
 else:
  for gate in ('freeze-source','build','qualification','operator-mapping',block,'platform-'+block):require_gate(root,gate)
 verify_sources(root)
 allow_confirmation=block=='confirmation_current'
 def check(value):
  if isinstance(value,dict):
   need(value.get('synthetic') is not True and value.get('synthetic_fixture') is not True and value.get('evidence_mode','NATIVE_CAPTURE')=='NATIVE_CAPTURE','SYNTHETIC_NOT_NATIVE')
   if {'path','bytes','sha256'}<=set(value):read_value=value;from_ref=reference(root,read_value['path'],allow_confirmation);need(from_ref==read_value,'BOUND_SPEC_REFERENCE_CHANGED')
   for child in value.values():check(child)
  elif isinstance(value,list):
   for child in value:check(child)
 check(spec)
 output=Path(spec['output']);need(not output.is_absolute() and '..' not in output.parts and output.parts,'RELATIVE_POPULATION_OUTPUT')
 need(not any(any(word in part.lower() for word in ('reserve','confirmation','sealed'))for part in output.parts),'PROTECTED_OUTPUT')
 need((block=='auxiliary')==('auxiliary_manifest'in spec),'EXACT_AUXILIARY_ROLE_CONTEXT')
 store=p.c.verified_main_store(root);catalog=json.loads(p.scoped(root,'config/preinvoke-catalog.json').read_bytes())['cells']
 need(spec['catalog_sha256']==store.source_sha,'INPUT_CATALOG_BINDING')
 options={k:v for k,v in spec.items() if k not in ('schema','evidence_mode')}
 result=_native_assemble_locked(root,store=store,catalog_cells=catalog,**options)
 check(spec);verify_sources(root)
 return {'artifact_paths':[root/output], 'population_manifest_sha256':result['manifest_sha256'],'block':block,'worker_invocations':0}
