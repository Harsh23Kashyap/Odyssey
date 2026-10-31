"""Finite c21 review metadata classification; no native source-byte proof claimed."""
import ast,hashlib,importlib.util,json,sys,tempfile,types,unittest
from pathlib import Path
from unittest.mock import patch
H=Path(__file__).resolve().parent;R=H.parents[2];C=H/'candidate';sys.path.insert(0,str(R/'python'))
def load(name,p):
 s=importlib.util.spec_from_file_location(name,p);m=importlib.util.module_from_spec(s);s.loader.exec_module(m);return m
admission=load('final_prior_review_admission',C/'python/calibration_epoch_admission.py');campaign=load('final_prior_review_campaign',C/'python/campaign.py');catalog_helper=load('final_prior_catalog_helper',C/'python/output_fixture_contract.py')
def declared():
 f=next(n for n in ast.parse((C/'python/calibration_epoch_admission.py').read_text()).body if isinstance(n,ast.FunctionDef)and n.name=='prior_contract_dependency_paths');return ast.literal_eval(next(n.value for n in f.body if isinstance(n,ast.Assign)and any(isinstance(t,ast.Name)and t.id=='refs'for t in n.targets)))
class PriorReview(unittest.TestCase):
 def populate(self,root):
  for ref in declared():
   p=root/ref['path'];p.parent.mkdir(parents=True,exist_ok=True);raw=(R/ref['path']).read_bytes();self.assertEqual(len(raw),ref['bytes']);self.assertEqual(hashlib.sha256(raw).hexdigest(),ref['sha256']);p.write_bytes(raw)
  p=root/'python/calibration_epoch_binding.json';p.parent.mkdir(exist_ok=True);p.write_text('finite classifier fixture only')
 def test_only_exact_third_review_ref_added_preserve_original_two(self):
  old=ast.parse((R/'python/calibration_epoch_admission.py').read_text());fn=next(n for n in old.body if isinstance(n,ast.FunctionDef)and n.name=='prior_contract_dependency_paths');refs=ast.literal_eval(next(n.value for n in fn.body if isinstance(n,ast.Assign)and any(isinstance(t,ast.Name)and t.id=='refs'for t in n.targets)))
  self.assertEqual(declared()[:2],refs);self.assertEqual(len(declared()),3);self.assertEqual(declared()[2],{'path':'evidence/qualification/calibration-epoch-controller-review-v1/review-recorder-fixture-contract-v1.json','bytes':2458,'sha256':'4431098f4f2c8c645fd28ee32184000d2961b1d64960b1f65a41c47c007806a2'})
 def test_tampered_renamed_symlink_wrongsize_review_refused_on_source_read(self):
  for kind in ('bytes','rename','symlink','size'):
   with self.subTest(kind=kind),tempfile.TemporaryDirectory()as t:
    root=Path(t).resolve();self.populate(root);p=root/declared()[2]['path']
    if kind=='bytes':raw=p.read_bytes();p.write_bytes(bytes([raw[0]^1])+raw[1:])
    elif kind=='rename':p.rename(p.with_name('arbitrary-review.json'))
    elif kind=='symlink':saved=p.with_name('saved');p.rename(saved);p.symlink_to(saved)
    else:p.write_bytes(p.read_bytes()+b' ')
    with self.assertRaises((ValueError,FileNotFoundError)):admission.prior_contract_dependency_paths(root)
 def test_baseline_current_projected_classification_keeps24413_inputs_and_rust_sensitive(self):
  # Reuse only the saved native NAMES/hash map as finite test data. No source-body
  # reconstruction or claim of a real new current-source proof occurs here.
  native=json.loads((R/'evidence/qualification/auxiliary-projected-native-equality-v1/native-input-map.json').read_bytes());self.assertEqual(len(native),24413)
  old_review=declared()[2]['path'];current={**native,old_review:declared()[2]['sha256']};old=dict(native);projected=dict(current)
  with tempfile.TemporaryDirectory()as t:
   root=Path(t).resolve();self.populate(root);paths=admission.prior_contract_dependency_paths(root);fake=types.SimpleNamespace(controller_only_historical_paths=lambda r:paths)
   with patch.dict(sys.modules,{'calibration_epoch_admission':fake,'output_fixture_contract':catalog_helper}):
    classify=lambda values:{n:h for n,h in values.items()if campaign.requires_worker_rebuild(root,root/n)}
    self.assertEqual(classify(old),classify(current));self.assertEqual(classify(current),classify(projected));self.assertEqual(len(classify(projected)),24413)
    unknown='evidence/qualification/arbitrary-review.json';self.assertIn(unknown,classify({unknown:'0'*64}))
    rust=next(n for n in native if n.startswith('src/'));changed=dict(projected);changed[rust]='0'*64;self.assertNotEqual(classify(changed),classify(projected));self.assertTrue(campaign.requires_worker_rebuild(root,root/rust))
if __name__=='__main__':unittest.main()
