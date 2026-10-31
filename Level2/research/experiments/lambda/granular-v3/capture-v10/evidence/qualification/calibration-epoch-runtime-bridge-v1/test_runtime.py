"""Synthetic local bridge protocol; never issues a production binding or gate."""
import hashlib,importlib.util,json,sys,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
HERE=Path(__file__).resolve().parent;ROOT=HERE.parents[2]
sys.path.insert(0,str(HERE/'candidate/python'));sys.path.insert(1,str(ROOT/'python'))
import calibration_epoch_runtime as runtime

def raw(value):return (json.dumps(value,sort_keys=True,separators=(',',':'))+'\n').encode()
def ref(root,path,bytes_):
 p=root/path;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(bytes_)
 return {'path':path,'bytes':len(bytes_),'sha256':hashlib.sha256(bytes_).hexdigest()}

class Runtime(unittest.TestCase):
 def context(self,root):
  identity={k:'a'*64 for k in ('source_freeze_sha256','build_manifest_sha256','worker_package_sha256','telemetry_layer_sha256')};identity['function_prefix']='synthetic-past'
  manifest={'generation':identity};original=ref(root,'evidence/deployment/generations/past/calibration-epoch.json',raw(manifest))
  snapshot=ref(root,'evidence/source/objects/'+original['sha256'],raw(manifest))
  doc={'schema_version':1,'block':'calibration','runtime_identity':identity,'original_epoch_manifest_ref':original,'reference_map':[{'original':original,'snapshot':snapshot}]}
  review={'status':runtime.STATUS,'runtime_binding_subject_sha256':hashlib.sha256(raw(doc)).hexdigest(),'cloud_admission':False}
  doc['review_ref']=ref(root,'evidence/qualification/calibration-epoch-runtime-bridge-v1/synthetic-review.json',raw(review))
  return runtime.RuntimeContext(root,doc),doc
 def test_past_identity_distinct_and_exact_manifest_bytes(self):
  with tempfile.TemporaryDirectory() as d:
   root=Path(d).resolve();ctx,doc=self.context(root);gen=ctx.generation()
   self.assertEqual(gen.source_freeze_sha256,'a'*64);self.assertEqual(gen.function_prefix,'synthetic-past')
   self.assertEqual(ctx.manifest,{'generation':ctx.identity});self.assertFalse(hasattr(ctx,'invoke_allowed'))
 def test_changed_binding_subject_and_unreviewed_status_reject(self):
  with tempfile.TemporaryDirectory() as d:
   root=Path(d).resolve();ctx,doc=self.context(root);doc['runtime_identity']=dict(doc['runtime_identity'],function_prefix='changed')
   with self.assertRaisesRegex(ValueError,'REVIEW_REQUIRED'):runtime.RuntimeContext(root,doc)
 def test_source_only_bridge_scope_preserves_model_and_auxiliary_hooks(self):
  import ast
  current=(HERE/'candidate/python/controller.py').read_text();base=(ROOT/'evidence/qualification/epoch-rich-model-integration-v1/proposal-v1/candidate/python/controller.py').read_text()
  def functions(text):return {n.name:ast.dump(n,include_attributes=False) for n in ast.parse(text).body if isinstance(n,ast.FunctionDef)}
  a=functions(current);b=functions(base)
  self.assertEqual({n for n in a if a[n]!=b[n]},{'resolve_controller_generation'})
  self.assertIn("purpose='calibration'",(HERE/'candidate/python/calibration_epoch_admission.py').read_text())
 def test_absent_binding_keeps_existing_runtime_path(self):
  with tempfile.TemporaryDirectory() as d:self.assertIsNone(runtime.load_context(Path(d)))
if __name__=='__main__':unittest.main()

class NativeAction(unittest.TestCase):
 def test_actual_run_action_original_inputs_survive_current_pointer_change(self):
  from actions import run_action
  import calibration_epoch_admission as admission
  from calibration_epoch_reference_map import OriginalReferenceMap
  import types
  with tempfile.TemporaryDirectory() as d:
   root=Path(d).resolve()
   refs=[ref(root,p,raw({'original':p})) for p in ('evidence/source/freeze.json','evidence/build/manifest.json','evidence/deployment/generations/past/index.json')]
   equivalence={'status':'PASS','original_test_only':True}
   out=ref(root,'evidence/equivalence.json',raw(equivalence))
   terminal=run_action(root,'calibration-epoch-native-equivalence',['synthetic-local'],lambda directory:dict(equivalence,artifact_paths=[root/out['path']]),inputs=[root/r['path'] for r in refs])
   terminal_path=root/'evidence/actions'/terminal['action_id']/'terminal.json'
   terminal_ref={'path':str(terminal_path.relative_to(root)),'bytes':terminal_path.stat().st_size,'sha256':hashlib.sha256(terminal_path.read_bytes()).hexdigest()}
   rows=[]
   for original in refs+[out,terminal_ref]:
    snapshot=ref(root,'evidence/source/objects/'+original['sha256'],(root/original['path']).read_bytes());rows.append({'original':original,'snapshot':snapshot})
   mapper=OriginalReferenceMap(root,rows);context=types.SimpleNamespace(read=mapper.read_original)
   manifest=dict(zip(('source_freeze_ref','build_manifest_ref','deployment_index_ref'),refs));manifest.update(native_equivalence_ref=out,native_equivalence_action_ref=terminal_ref)
   (root/'evidence/source/freeze.json').write_bytes(b'new source pointer')
   result=admission.validate_equivalence_action(root,manifest,equivalence,context=context)
   self.assertTrue(result['native_action_receipt_verified'])
   self.assertEqual(terminal_path.read_bytes(),mapper.read_original(terminal_ref))
   corrupt=root/rows[0]['snapshot']['path'];corrupt.write_bytes(b'corrupt')
   with self.assertRaisesRegex(ValueError,'BYTES_CHANGED'):admission.validate_equivalence_action(root,manifest,equivalence,context=context)

class CurrentChecks(unittest.TestCase):
 def test_current_gates_and_native_drift_cannot_be_skipped(self):
  import types
  import controller,campaign,archive
  with tempfile.TemporaryDirectory() as d:
   root=Path(d).resolve();package=root/'worker.zip';layer=root/'layer.zip';package.write_bytes(b'worker');layer.write_bytes(b'layer')
   old={'source_freeze_sha256':'original-source','bootstrap_sha256':'b','extension_sha256':'e','launcher_sha256':'l','package_sha256':hashlib.sha256(b'worker').hexdigest(),'telemetry_layer_sha256':hashlib.sha256(b'layer').hexdigest()}
   new=dict(old,source_freeze_sha256='current-source');ref(root,'evidence/build/manifest.json',raw(new))
   config_ref=ref(root,'config/campaign.json',raw({'scope':'unchanged'}))
   documents={'freeze':{'artifacts':[]},'build':old,'config':{'scope':'unchanged'}}
   ctx=object.__new__(runtime.RuntimeContext);ctx.root=root;ctx.manifest={'source_freeze_ref':{'path':'freeze','sha256':'original-source'},'build_manifest_ref':{'path':'build'},'config_ref':dict(config_ref,path='config/campaign.json')};ctx.identity={'source_freeze_sha256':'original-source','worker_package_sha256':old['package_sha256'],'telemetry_layer_sha256':old['telemetry_layer_sha256']}
   ctx.read=lambda r:raw(documents['config' if r['path']=='config/campaign.json' else r['path']]);ctx.mapped=lambda r:{'path':'snapshot'}
   gates=[]
   with patch.object(archive,'verify_sources',return_value='current-source'),patch.object(campaign,'require_gate',side_effect=lambda r,n:gates.append(n)),patch.object(runtime,'archived_source_map',return_value={'src/lib.rs':'same'}),patch.object(controller,'_source_map_from_freeze',return_value=({'src/lib.rs':'same'},{})),patch.object(controller,'_worker_input_map_from_source_map',side_effect=lambda r,m:m),patch.object(controller,'build_artifact_path',side_effect=lambda r,k,n:package if k=='worker_package_path' else layer):
    self.assertTrue(ctx.verify_current({})['identical_native_inputs']);self.assertEqual(gates,['verify-local','freeze-source','build'])
    with patch.object(controller,'_source_map_from_freeze',return_value=({'src/lib.rs':'changed'},{})):
     with self.assertRaisesRegex(ValueError,'NATIVE_INPUTS_CHANGED'):ctx.verify_current({})
    with patch.object(campaign,'require_gate',side_effect=ValueError('native gate missing')):
     with self.assertRaisesRegex(ValueError,'native gate missing'):ctx.verify_current({})
