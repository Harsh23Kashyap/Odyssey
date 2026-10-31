import copy
import ast
import importlib.util
import tempfile
import sys
import unittest
from pathlib import Path
from unittest.mock import patch
H=Path(__file__).resolve().parent
R=H.parents[2]
sys.path.insert(0,str(R/'python'))

def module(name,path):
 s=importlib.util.spec_from_file_location(name,path);m=importlib.util.module_from_spec(s);s.loader.exec_module(m);return m
refit=module('epoch_refit',H/'refit.py')
prepare=module('epoch_model_prepare',H/'prepare.py')
fixture=module('epoch_model_fixture',H.parent/'model-production-adapter-v3/test_pipeline.py')

class Tests(unittest.TestCase):
 def test_exact_discovery_refit_and_changed_coefficient_rejected(self):
  p=fixture.p;old=p.scientific_legacy(R)
  with tempfile.TemporaryDirectory()as tmp:
   root=Path(tmp);rows,store,catalog,block=fixture.prepare(root,old);manifest,_,_=block('discovery',rows)
   bundle=p.freeze_discovery(root,manifest,store,catalog,old,variants=('A',))
   with patch.object(p.c,'verified_main_store',return_value=store):
    result=refit.reproduce(p,root,bundle,store,catalog,old)
    self.assertEqual(result['status'],'EXACT_DISCOVERY_FIT_REPRODUCED')
    altered=copy.deepcopy(bundle);altered['objectives']['handler_ns']['models']['A']['stages']['fetch_ns']['coefficients'][0]+=0.1
    altered=p.m.signed({k:v for k,v in altered.items()if k!='model_sha256'},'model_sha256')
    with self.assertRaisesRegex(ValueError,'OFFLINE_DISCOVERY_REFIT_MISMATCH'):
     refit.reproduce(p,root,altered,store,catalog,old)
 def test_actual_overlay_preserves_epoch_and_auxiliary_functions(self):
  base=H.parent/'calibration-epoch-auxiliary-merge-v1/candidate';candidate=H/'proposal-v1/candidate/python'
  if not candidate.exists():self.skipTest('Final auxiliary proposal not yet generated')
  for name,allowed in (('controller.py',{'execute_attempt'}),('campaign.py',{'dispatch','main'})):
   def functions(path):return {n.name:ast.dump(n,include_attributes=False)for n in ast.parse(path.read_text()).body if isinstance(n,(ast.FunctionDef,ast.AsyncFunctionDef))}
   before,after=functions(base/name),functions(candidate/name)
   self.assertEqual(set(before),set(after))
   self.assertEqual({key for key in before if before[key]!=after[key]},allowed)
  for name in ('worker_roles.py','auxiliary_roles.py','layer_boundary.py','t_witness.py','output_fixture_contract.py'):
   self.assertEqual((base/name).read_bytes(),(candidate/name).read_bytes())
  for name in ('schema4.py','core.py','foundation.py'):
   self.assertEqual((H.parent/'model-production-adapter-v3/runtime'/name).read_bytes(),(candidate/'model_production_adapter/runtime'/name).read_bytes())
  self.assertEqual((R/'python/archive_auditor_session.py').read_bytes(),(candidate/'archive_auditor_session.py').read_bytes())
  self.assertIn('model-refit4',(candidate/'campaign.py').read_text())
 def test_refit_network_denied_before_fit(self):
  import socket
  p=fixture.p
  bundle={'schema_version':4,'production_input_manifest':{'block':'discovery'},'objectives':{'handler_ns':{'results':{'A':{}}}}}
  with patch.object(p,'validate_production'),patch.object(p.c,'verified_main_store',side_effect=lambda root:socket.create_connection(('example.com',443))):
   with self.assertRaisesRegex(RuntimeError,'OFFLINE'):
    refit.reproduce(p,Path('/nonexistent'),bundle,None,{},object())
 def test_changed_or_duplicate_seam_refused(self):
  with self.assertRaisesRegex(ValueError,'EXACT_MODEL_SEAM'):
   prepare.replace_once('xx','x','y','TEST')
 def test_non_discovery_manifest_refused_before_refit(self):
  p=fixture.p
  class Old:pass
  bundle={'schema_version':4,'production_input_manifest':{'block':'confirmation_current'}}
  with patch.object(p,'validate_production'),patch.object(p,'freeze_discovery',side_effect=AssertionError('fit called')):
   with self.assertRaisesRegex(ValueError,'REFIT_DISCOVERY_ONLY'):
    refit.reproduce(p,Path('/nonexistent'),bundle,None,{},Old())
if __name__=='__main__':unittest.main()
