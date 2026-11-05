import hashlib,importlib.util,json,sys,tempfile,unittest
from pathlib import Path
HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[2]
sys.path.insert(0,str(ROOT/"python"));sys.path.insert(0,str(ROOT/"python/model_production_adapter"))
def load(name,path):
 s=importlib.util.spec_from_file_location(name,path);m=importlib.util.module_from_spec(s);s.loader.exec_module(m);return m
class SourceBindingTests(unittest.TestCase):
 def test_actual_current_pinset_and_offline_native_module_load(self):
  candidate=load("candidate_current_native_issuer",HERE/"native_issuer.py")
  modules=candidate.native_modules(ROOT)
  self.assertEqual(len(modules),2)
  pins=json.loads((HERE/"issuer-pins.json").read_text())
  self.assertEqual(len(pins),7)
  for rel,sha in pins.items():self.assertEqual(hashlib.sha256((ROOT/rel).read_bytes()).hexdigest(),sha)
 def test_old_issuer_pins_are_already_current(self):
  active=load("historical_current_native_issuer",ROOT/"python/model_production_adapter/native_issuer.py")
  self.assertEqual(len(active.native_modules(ROOT)),2)
 def test_runtime_old_drift_and_current_candidate_load(self):
  old=load("old_runtime_model_core",ROOT/"python/model_production_adapter/runtime/core.py")
  with self.assertRaisesRegex(Exception,"LEGACY_SOURCE_DRIFT"):old.legacy(ROOT)
  candidate=load("new_runtime_model_core",HERE/"runtime/core.py")
  loaded=candidate.legacy(ROOT)
  self.assertIsNotNone(loaded)
 def test_actual_current_frontdoor_scientific_source_loads_offline(self):
  pipeline=load("current_pipeline_no_fit",ROOT/"python/model_production_adapter/pipeline.py")
  science=pipeline.scientific_legacy(ROOT)
  self.assertTrue(hasattr(science,"_scientific_source_closure_sha256"))
 def test_changed_controller_pin_refuses_before_loading(self):
  candidate=load("candidate_for_badroot",HERE/"native_issuer.py")
  with tempfile.TemporaryDirectory() as d:
   r=Path(d)
   for rel in json.loads((HERE/"issuer-pins.json").read_text()):
    p=r/rel;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(b"changed")
   with self.assertRaisesRegex(Exception,"NATIVE_ISSUER_SOURCE_DRIFT"):candidate.native_modules(r)
 def test_issuer_unchanged_and_active_pins_preserved(self):
  self.assertEqual((HERE/"native_issuer.py").read_bytes(),(ROOT/"python/model_production_adapter/native_issuer.py").read_bytes())
  self.assertEqual((HERE/"issuer-pins.previous.json").read_bytes(),(ROOT/"python/model_production_adapter/issuer-pins.json").read_bytes())
if __name__=="__main__":unittest.main()
