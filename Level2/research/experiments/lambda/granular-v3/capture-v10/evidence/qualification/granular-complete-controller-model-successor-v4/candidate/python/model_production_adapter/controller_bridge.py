"""Staged controller seam. A frozen source renewal must install this package first."""
import json
try:from . import pipeline as p
except ImportError:import pipeline as p
def prepare_prediction(root,base,bundle,request):
 old=p.scientific_legacy(root) # Exact local scientific source closure; native source/gate renewal is separate.
 store=p.m.validate(bundle,old)if bundle.get('schema_version')==4 else p.c.verified_main_store(root)
 catalog=json.loads(p.scoped(root,'config/preinvoke-catalog.json').read_bytes())['cells']
 return p.persist_prediction(root,base,bundle,request,store,catalog,old)
