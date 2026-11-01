"""REAL native action outputs; MOCK CHILD proves protocol only, NOT native equality."""
import hashlib,json,sys,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
import run_proof as r
ROOT=Path(__file__).resolve().parents[3];sys.path.insert(0,str(ROOT/'python'));import actions
class ProofAction(unittest.TestCase):
 def fixture(self,root):
  def put(name,value):
   p=root/name;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes((json.dumps(value,sort_keys=True)+'\n').encode());return {'path':name,'bytes':p.stat().st_size,'sha256':hashlib.sha256(p.read_bytes()).hexdigest()}
  bound='evidence/qualification/worker-role-timing-platform-bound-contexts/synthetic/bound-plan.json';put(bound,{})
  plan={'output_directory':str(Path(bound).parent/'proof'),'bound_plan_sha256':'a'*64,'bundle_inventory_ref':put('packet/inventory.json',{}),'genuine_pointer_ref':put('packet/pointer.json',{}),'genuine_source_review_ref':put('packet/review.json',{}),'independent_parser_ref':put('packet/parser.json',{}),'baseline_source_freeze_ref':put('evidence/source/freeze.json',{}),'baseline_build_ref':put('evidence/build/manifest.json',{}),'tool_refs':{},'candidate_source_rows':[],'changed_source_rows':[],'runtime_identity':{'synthetic_runtime':True},'controller_only_dependency_refs':[]}
  (root/plan['output_directory']).mkdir();return put,bound,plan
 def test_action_outputs_descriptor_original_interpreter_and_tamper(self):
  with tempfile.TemporaryDirectory()as t:
   root=Path(t).resolve();put,bound,plan=self.fixture(root);here=root/'packet';here.mkdir(exist_ok=True)
   def fake_child(command,selected,directory,name):
    # Explicit synthetic child-output seam. Never invokes validate.py/native code.
    native={f'src/synthetic{i}':'0'*64 for i in range(24413)};mh=hashlib.sha256((json.dumps(native,sort_keys=True,separators=(',',':'))+'\n').encode()).hexdigest();passes=[{'pass':i,'native_input_files':24413,'native_map_sha256':mh,'synthetic_map':True}for i in (1,2)]
    put(plan['output_directory']+'/native-input-map.json',native)
    put(plan['output_directory']+'/result.json',{'status':'PROJECTED_FINAL64_FOUNDATION_NATIVE_EQUALITY_NOT_INSTALLED_POSTFREEZE_PROOF','passes':passes,'all_zip_native_member_bytes_verified':True,'composition_inventory_ref':plan['bundle_inventory_ref'],'actual_genuine_64_review_pointer':plan['genuine_pointer_ref'],'actual_review_ref':plan['genuine_source_review_ref'],'source_freeze_sha256':plan['baseline_source_freeze_ref']['sha256'],'current_build_manifest_ref':plan['baseline_build_ref'],'bound_plan_sha256':plan['bound_plan_sha256'],'exact_overrides':['python/calibration_epoch_auditor_review.json'],'runtime_identity':plan['runtime_identity'],'finite_controller_only_source_dependencies':[],'active_source_modified':False,'new_digest_or_validator_cache_used':False,'native_build_cloud_sdk_calls':0,'artifact_refs':{'worker_package_path':put('artifacts/worker.json',{}),'telemetry_layer_path':put('artifacts/layer.json',{})}})
    stdout=directory/(name+'.stdout.log');stderr=directory/(name+'.stderr.log');stdout.write_bytes(b'synthetic child');stderr.write_bytes(b'')
    actions.atomic_create_json(directory/(name+'-started.json'),{'argv':command});actions.atomic_create_json(directory/(name+'-exit.json'),{'argv':command,'exit_code':0,'stdout_sha256':actions.digest(stdout),'stderr_sha256':actions.digest(stderr)})
   with patch.object(r,'ROOT',root),patch.object(r,'HERE',here),patch.object(r,'configure_bound'),patch.object(r,'resolve_composition',return_value={'synthetic_authority_seam':True}),patch.object(r,'load_bound',return_value=plan),patch.object(actions,'subprocess_checked',side_effect=fake_child):
    terminal=r.execute(bound,'a'*64);tr=r.ref(root/'evidence/actions'/terminal['action_id']/'terminal.json');desc=r.descriptor(bound,'a'*64,tr);self.assertEqual(set(desc),{'composition_inventory_ref','staged_pointer_ref','action_terminal_ref','proof_artifact_ref'});self.assertEqual(len(terminal['outputs']),3)
    with patch.object(sys,'executable','/nonexistent/new/python'):self.assertEqual(r.descriptor(bound,'a'*64,tr),desc)
    native_path=root/plan['output_directory']/'native-input-map.json';native_path.write_text('{}')
    with self.assertRaises(ValueError):r.descriptor(bound,'a'*64,tr)
 def test_failed_child_no_derived_success(self):
  with tempfile.TemporaryDirectory()as t:
   root=Path(t).resolve();_,bound,plan=self.fixture(root)
   with patch.object(r,'ROOT',root),patch.object(r,'configure_bound'),patch.object(r,'resolve_composition',return_value={'synthetic_authority_seam':True}),patch.object(r,'load_bound',return_value=plan),patch.object(actions,'subprocess_checked',side_effect=RuntimeError('synthetic child failed')):
    with self.assertRaises(RuntimeError):r.execute(bound,'a'*64)
   self.assertFalse((root/plan['output_directory']/'derived-equality.json').exists());self.assertEqual(json.loads(next((root/'evidence/actions').glob('*/terminal.json')).read_bytes())['status'],'FAILED')
if __name__=='__main__':unittest.main()
