"""Actual pinned 4e metadata plus isolated future-pointer classification fixtures."""
import hashlib,importlib.util,json,sys,tempfile,types,unittest
from pathlib import Path
from unittest.mock import patch
HERE=Path(__file__).resolve().parent;ROOT=HERE.parents[2]
sys.path.insert(0,str(HERE/'candidate/python'));sys.path.insert(1,str(ROOT/'python'))
spec=importlib.util.spec_from_file_location('runtime_bridge_v2',HERE/'candidate/python/calibration_epoch_runtime.py');runtime=importlib.util.module_from_spec(spec);spec.loader.exec_module(runtime)
import controller,campaign
PROPOSAL=ROOT/'evidence/qualification/calibration-runtime-binding-proposal-v1'

def actual_context():
 subject=json.loads((PROPOSAL/'runtime-binding.subject.json').read_bytes());rows={r['original']['path']:r for r in subject['reference_map']}
 def read(ref):
  r=rows[ref['path']];raw=(PROPOSAL/'snapshots'/r['snapshot']['sha256']).read_bytes()
  if hashlib.sha256(raw).hexdigest()!=ref['sha256'] or len(raw)!=ref['bytes']:raise ValueError('ACTUAL_FIXTURE_CHANGED')
  return raw
 epoch=json.loads(read(subject['original_epoch_manifest_ref']))
 return types.SimpleNamespace(root=ROOT,read=read,manifest=epoch)

class Pointer(unittest.TestCase):
 def test_actual_original_review_is_derived_from_pinned_freeze_and_pointer(self):
  refs=runtime.original_runtime_review_refs(actual_context());self.assertEqual(len(refs),1)
  self.assertEqual(refs[0]['path'],'evidence/qualification/calibration-epoch-controller-review-v1/review-auditor-contract-v1.json');self.assertEqual(refs[0]['sha256'],'45d9a66adb0991f3996c57c43007dd74a6e67526c4b0e1250350026dc03a7aab')
 def test_changed_future_pointer_preserves_actual24413_native_map(self):
  ctx=actual_context();old_reviews=runtime.original_runtime_review_refs(ctx);freeze=json.loads(ctx.read(ctx.manifest['source_freeze_ref']));source={r['path']:r['sha256'] for r in freeze['artifacts'] if r['path']!='python/archive_auditor_binding.json'}
  policy=json.loads((ROOT/'python/calibration_epoch_binding.json').read_bytes());historical=frozenset(r['path'] for r in policy['historical_source_refs']);carry=frozenset(r['path'] for r in old_reviews)
  with tempfile.TemporaryDirectory() as d:
   root=Path(d).resolve();pointer=root/'python/calibration_epoch_auditor_review.json';pointer.parent.mkdir();(root/'python/calibration_epoch_binding.json').write_text('{}')
   # Relocate actual old review bytes as isolated future-pointer fixture only;
   # this is not a review of a new contract or a production approval.
   original=json.loads((ROOT/'python/calibration_epoch_auditor_review.json').read_bytes());pointer.write_text(json.dumps(original));future='evidence/qualification/isolated-future-pointer/review.json';p=root/future;p.parent.mkdir(parents=True);p.write_bytes((ROOT/old_reviews[0]['path']).read_bytes());original['review_ref']['path']=future;pointer.write_text(json.dumps(original));self.assertNotEqual(json.loads(pointer.read_bytes())['review_ref']['path'],old_reviews[0]['path'])
   current_review=frozenset({json.loads(pointer.read_bytes())['review_ref']['path']});fake=types.ModuleType('calibration_epoch_admission')
   def native_map(mapping,extra):
    declared=historical|current_review|extra
    fake.controller_only_historical_paths=lambda r:declared
    with patch.dict(sys.modules,{'calibration_epoch_admission':fake}):return controller._worker_input_map_from_source_map(root,mapping)
   before_fix=native_map(source,frozenset());self.assertEqual(len(before_fix),24414)
   old_native=native_map(source,carry);self.assertEqual(len(old_native),24413)
   future_source=dict(source);future_source[future]=hashlib.sha256(p.read_bytes()).hexdigest();future_source['python/new_controller_only_module.py']='a'*64
   future_native=native_map(future_source,carry);runtime.require_equal_native_maps(old_native,future_native)
   rust=next(p for p in old_native if p.startswith('src/') and p.endswith('.rs'));changed=dict(future_native);changed[rust]='0'*64
   with self.assertRaisesRegex(ValueError,'NATIVE_INPUTS_CHANGED'):runtime.require_equal_native_maps(old_native,changed)
 def test_runtime_worker_bytes_still_checked_independently(self):
  import archive
  with tempfile.TemporaryDirectory() as d:
   root=Path(d).resolve();worker=root/'worker.zip';layer=root/'layer.zip';worker.write_bytes(b'worker');layer.write_bytes(b'layer');old={'source_freeze_sha256':'old','bootstrap_sha256':'b','extension_sha256':'e','launcher_sha256':'l','package_sha256':hashlib.sha256(b'worker').hexdigest(),'telemetry_layer_sha256':hashlib.sha256(b'layer').hexdigest()};new=dict(old,source_freeze_sha256='current');p=root/'evidence/build/manifest.json';p.parent.mkdir(parents=True);p.write_text(json.dumps(new));config=b'{}';p=root/'config/campaign.json';p.parent.mkdir();p.write_bytes(config);configref={'path':'config/campaign.json','bytes':2,'sha256':hashlib.sha256(config).hexdigest()}
   ctx=object.__new__(runtime.RuntimeContext);ctx.root=root;ctx.identity={'source_freeze_sha256':'old','worker_package_sha256':old['package_sha256'],'telemetry_layer_sha256':old['telemetry_layer_sha256']};ctx.manifest={'source_freeze_ref':{'path':'freeze','sha256':'old'},'build_manifest_ref':{'path':'build'},'config_ref':configref};ctx.read=lambda r:config if r['path']=='config/campaign.json' else json.dumps(old if r['path']=='build' else {}).encode();ctx.mapped=lambda r:{'path':'snapshot'}
   with patch.object(archive,'verify_sources',return_value='current'),patch.object(campaign,'require_gate',return_value={}),patch.object(runtime,'archived_source_map',return_value={'src/a.rs':'same'}),patch.object(controller,'_source_map_from_freeze',return_value=({'src/a.rs':'same'},{})),patch.object(controller,'_worker_input_map_from_source_map',side_effect=lambda r,m:m),patch.object(controller,'build_artifact_path',side_effect=lambda r,k,n:worker if k=='worker_package_path' else layer):
    self.assertTrue(ctx.verify_current({})['identical_native_inputs']);worker.write_bytes(b'changed')
    with self.assertRaisesRegex(ValueError,'PACKAGE_BYTES_CHANGED'):ctx.verify_current({})
if __name__=='__main__':unittest.main()
