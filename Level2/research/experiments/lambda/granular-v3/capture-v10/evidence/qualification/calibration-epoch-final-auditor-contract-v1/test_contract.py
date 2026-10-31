"""Synthetic isolated metadata for exact validator protocol; not production approval."""
import ast,hashlib,importlib.util,json,sys,tempfile,types,unittest
from pathlib import Path
from unittest.mock import patch
HERE=Path(__file__).resolve().parent;ROOT=HERE.parents[2]
sys.path.insert(0,str(ROOT/'python'))
import archive_auditor_session as native

def sha(raw):return hashlib.sha256(raw).hexdigest()
class Contract(unittest.TestCase):
 def fixture(self,root):
  current={};contract=json.loads((HERE/'source-contract.candidate.json').read_bytes())
  def write(path,value):
   raw=json.dumps(value,sort_keys=True).encode() if not isinstance(value,bytes) else value;p=root/path;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(raw);current[path]=sha(raw);return {'path':path,'bytes':len(raw),'sha256':sha(raw)}
  static=write('python/calibration_epoch_binding.json',b'{}');contract['static_epoch_policy_ref']=static
  cref=write('python/calibration_epoch_auditor_contract.json',contract)
  reviewref=write('evidence/qualification/synthetic-test-review.json',{'status':'BOUNDED_GO_FOR_CALIBRATION_EPOCH_AUDITOR_SOURCE_COMPATIBILITY_NOT_CLOUD_ADMISSION','source_contract_ref':cref})
  write('python/calibration_epoch_auditor_review.json',{'review_ref':reviewref})
  historicalref=write('evidence/source/objects/'+'a'*64,b'historical')
  for r in contract['preserved_original_contract_refs']:
   write(r['path'],(ROOT/r['path']).read_bytes())
  current.update(contract['managed_source_hashes'])
  receipt=json.loads((ROOT/'evidence/qualification/platform-context-v15/metadata/compatibility-v15-r2/compatibility-receipt.json').read_bytes())
  fake=types.ModuleType('calibration_epoch_admission');fake.policy=lambda r:{'historical_source_refs':[historicalref]};fake.review_dependency_paths=lambda r:{reviewref['path']};fake.runtime_dependency_paths=lambda r:set();fake.prior_contract_dependency_paths=lambda r:{x['path'] for x in contract['preserved_original_contract_refs']};fake.controller_only_historical_paths=lambda r:{historicalref['path'],reviewref['path']}|fake.prior_contract_dependency_paths(r)
  source=HERE/'candidate/python/archive_auditor_session.py';node=next(n for n in ast.parse(source.read_text()).body if getattr(n,'name',None)=='validate_calibration_epoch_source_contract');env=dict(native.__dict__,__file__=str(source));exec(compile(ast.Module(body=[node],type_ignores=[]),str(source),'exec'),env)
  return env['validate_calibration_epoch_source_contract'],fake,current,receipt
 def test_exact57_managed_positive_and_unknown_native_negative(self):
  with tempfile.TemporaryDirectory() as d:
   root=Path(d).resolve();validate,fake,current,receipt=self.fixture(root)
   with patch.dict(sys.modules,{'calibration_epoch_admission':fake}):
    result=validate(root,receipt,{},current);self.assertFalse(result['cloud_admission']);self.assertTrue(result['legacy_receipt_unchanged'])
    p=root/'python/calibration_epoch_auditor_contract.json';c=json.loads(p.read_bytes());c['managed_source_hashes']['src/evil.rs']='a'*64;p.write_text(json.dumps(c));current[str(p.relative_to(root))]=sha(p.read_bytes())
    # Rebind synthetic test review only; exact path validator must still reject.
    review=root/'evidence/qualification/synthetic-test-review.json';r=json.loads(review.read_bytes());r['source_contract_ref'].update(bytes=p.stat().st_size,sha256=sha(p.read_bytes()));review.write_text(json.dumps(r));current[str(review.relative_to(root))]=sha(review.read_bytes());pointer=root/'python/calibration_epoch_auditor_review.json';value=json.loads(pointer.read_bytes());value['review_ref'].update(bytes=review.stat().st_size,sha256=sha(review.read_bytes()));pointer.write_text(json.dumps(value));current[str(pointer.relative_to(root))]=sha(pointer.read_bytes())
    with self.assertRaisesRegex(native.SessionAuditError,'MANAGED_SOURCE_SET'):validate(root,receipt,{},current)
 def test_actual_extension_is_finite_exact_candidate_set(self):
  contract=json.loads((HERE/'source-contract.candidate.json').read_bytes());old=json.loads((HERE/'history/original-source-contract.json').read_bytes());extension=json.loads((HERE/'extension-paths.json').read_bytes())
  self.assertEqual(set(contract['managed_source_hashes']),set(old['managed_source_hashes'])|set(extension));self.assertEqual(len(contract['managed_source_hashes']),57)
  self.assertEqual(sha((HERE/'history/original-source-review.json').read_bytes()),'45d9a66adb0991f3996c57c43007dd74a6e67526c4b0e1250350026dc03a7aab')
 def test_all_model_pin_entries_equal_final_composed_sources(self):
  base=ROOT/'evidence/qualification/calibration-epoch-runtime-bridge-v1/candidate'
  for rel in ('python/model_production_adapter/issuer-pins.json','python/model_production_adapter/runtime/adapter-pins.json'):
   pins=json.loads((HERE/'candidate'/rel).read_bytes())
   self.assertNotIn(rel,pins)
   self.assertEqual(set(pins),set(json.loads((base/rel).read_bytes())))
   for path,expected in pins.items():
    overlay=HERE/'candidate'/path;candidate=base/path
    actual=overlay if overlay.is_file() else candidate if candidate.is_file() else ROOT/path
    self.assertEqual(sha(actual.read_bytes()),expected,path)
 def test_dependency_union_reuses_exact_sets_and_refreshes_changed_sets(self):
  spec=importlib.util.spec_from_file_location('final_admission_union_test',HERE/'candidate/python/calibration_epoch_admission.py');module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
  base=frozenset({'historical'});review=frozenset({'review-a'});runtime=frozenset({'runtime-a'})
  with patch.object(module,'review_dependency_paths',side_effect=lambda r:review),patch.object(module,'runtime_dependency_paths',side_effect=lambda r:runtime),patch.object(module,'prior_contract_dependency_paths',return_value=frozenset({'prior'})):
   a=module.controller_dependency_union(ROOT,base);self.assertIs(a,module.controller_dependency_union(ROOT,base))
   review=frozenset({'review-b'});runtime=frozenset({'runtime-b'})
   b=module.controller_dependency_union(ROOT,base);self.assertEqual(b,frozenset({'historical','review-b','runtime-b','prior'}));self.assertNotIn('review-a',b);self.assertNotIn('runtime-a',b)
if __name__=='__main__':unittest.main()
