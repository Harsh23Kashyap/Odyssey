"""Explicit installed API composition; caller supplies already genuine references."""
import json
from pathlib import Path
from .population_assembler import assemble,reference,need

def native_assemble(root,*,store,catalog_cells,auxiliary_context=None,**options):
 from model_production_adapter import pipeline,native_issuer,excluded
 import controller
 root=Path(root).resolve()
 if options['block']=='auxiliary':
  from model_production_adapter import auxiliary
  extension=options['auxiliary_manifest'];subject=dict(extension,block='auxiliary',evidence_mode='NATIVE_CAPTURE',artifacts=dict(options['artifacts'],**extension['artifacts']))
  auxiliary_context=auxiliary.role_context(root,subject,store)
  w=pipeline.document(root,auxiliary_context['W_ref'])
  need(auxiliary_context['W_ref']['sha256']==auxiliary_context['role']['output_role_manifest_sha256'] and w.get('status')=='QUALIFIED_OUTPUT_ONLY' and w.get('role')=='output','EXACT_QUALIFIED_W_PARENT_REQUIRED')
  auxiliary_context['W_manifest']=w
 need(pipeline.H.resolve()==root/'python/model_production_adapter','INSTALLED_NATIVE_PACKAGE_REQUIRED')
 def export(block,output):
  controller.export_block(root,block,output)
  return {'records':reference(root,output),'feasibility':reference(root,output.with_suffix('.cells.json')),'export_provenance':reference(root,output.with_suffix('.provenance.json'))}
 from actions import campaign_lock
 with campaign_lock(root):
  return assemble(root,exporter=export,native_issuer=lambda record,inputs:native_issuer.issue(root,record=record,**inputs),excluded_issuer=lambda record,inputs:excluded.issue(root,record=record,**inputs),verify_authority=lambda manifest:pipeline.verify_authority(root,manifest,store,catalog_cells,auxiliary_context=auxiliary_context),sign=pipeline.m.signed,**options)
