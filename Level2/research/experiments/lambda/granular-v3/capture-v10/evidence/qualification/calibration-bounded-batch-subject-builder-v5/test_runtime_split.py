"""Isolated future-controller/runtime fixtures; no real future subject or approval."""
import ast,copy,hashlib,importlib.util,json,sys,tempfile,types,unittest
from pathlib import Path
from unittest.mock import patch
HERE=Path(__file__).resolve().parent;ROOT=HERE.parents[2];sys.path.insert(0,str(ROOT/'python'))
def module(name,path):
 s=importlib.util.spec_from_file_location(name,path);m=importlib.util.module_from_spec(s);s.loader.exec_module(m);return m
builder=module('split_builder',HERE/'prepare_subject.py');runner=module('split_runner',ROOT/builder.RUNNER)
base=ROOT/'python'
mapper=module('split_reference_mapper',base/'calibration_epoch_reference_map.py')
with patch.dict(sys.modules,{'calibration_epoch_reference_map':mapper}):runtime=module('split_real_runtime',base/'calibration_epoch_runtime.py')

def fixture(root):
 def write(path,value):
  p=root/path;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(value if isinstance(value,bytes)else runner.encoded(value));return runner.local_reference(root,p)
 config=write('config/campaign.json',{'campaign_id':'isolated-test'})
 oldfreeze=write('evidence/source/freeze.json',{'artifacts':[],'fixture':'historical-runtime-controller'})
 oldbuild=write('evidence/build/manifest.json',{'source_freeze_sha256':oldfreeze['sha256'],'package_sha256':'a'*64,'telemetry_layer_sha256':'b'*64,'fixture':'oldbuild'})
 identity={'source_freeze_sha256':oldfreeze['sha256'],'build_manifest_sha256':oldbuild['sha256'],'worker_package_sha256':'a'*64,'telemetry_layer_sha256':'b'*64,'function_prefix':'harsh-isolated-old-runtime'}
 directory=f"evidence/deployment/generations/{oldfreeze['sha256']}/{oldbuild['sha256']}"
 eq=write(directory+'/equivalence.json',{'fixture':'original-equivalence'});action=write(directory+'/equivalence-action.json',{'fixture':'old-action'});index=write(directory+'/index.json',{'fixture':'old-index'})
 manifest={'generation':identity,'config_ref':config,'source_freeze_ref':oldfreeze,'build_manifest_ref':oldbuild,'native_equivalence_ref':eq,'native_equivalence_action_ref':action,'deployment_index_ref':index}
 original_epoch=write(directory+'/calibration-epoch.json',manifest)
 originalrefs=[config,oldfreeze,oldbuild,eq,action,index,original_epoch];mappings=[]
 for ref in originalrefs:
  raw=(root/ref['path']).read_bytes();snapshot=write('evidence/source/objects/'+ref['sha256'],raw);mappings.append({'original':ref,'snapshot':snapshot})
 document={'schema_version':1,'block':'calibration','runtime_identity':identity,'original_epoch_manifest_ref':original_epoch,'reference_map':mappings}
 subject_sha=runner.digest((json.dumps(document,sort_keys=True,separators=(',',':'))+'\n').encode())
 review=write('evidence/qualification/synthetic-runtime-review.json',{'status':runtime.STATUS,'runtime_binding_subject_sha256':subject_sha,'cloud_admission':False})
 document['review_ref']=review;write(runtime.BINDING,document)
 # Canonical logical source/build files now hold DIFFERENT current-controller bytes.
 currentfreeze=write('evidence/source/freeze.json',{'artifacts':[],'fixture':'NEW actual controller'})
 currentbuild=write('evidence/build/manifest.json',{'source_freeze_sha256':currentfreeze['sha256'],'package_sha256':'a'*64,'telemetry_layer_sha256':'b'*64,'fixture':'NEW actual build'})
 write('evidence/orders/calibration.json',[])
 for name in runner.GATES:
  write('evidence/actions/'+name+'/terminal.json',{'status':'SYNTHETIC_TEST_ONLY'})
  write('evidence/gates/'+name+'.json',{'receipt_path':'evidence/actions/'+name+'/terminal.json'})
 write(builder.RUNNER,(ROOT/builder.RUNNER).read_bytes());write(runner.CONDITIONS,(ROOT/runner.CONDITIONS).read_bytes());write('python/controller.py',(base/'controller.py').read_bytes());write('evidence/control/stop-request.json',(ROOT/'evidence/control/stop-request.json').read_bytes())
 cfg={'fixture':'current-native-config'};calls=[]
 campaign=types.SimpleNamespace(gate_path=lambda r,n:r/'evidence/gates'/(n+'.json'),configuration=lambda r:cfg,launch_preconditions=lambda r:calls.append('launch'),require_gate=lambda r,n:(calls.append(n)or json.loads((r/'evidence/gates'/(n+'.json')).read_bytes())))
 return campaign,calls,identity,currentfreeze,currentbuild,document

class Split(unittest.TestCase):
 def test_actual_runtime_mapper_uses_old_snapshots_despite_new_canonical_bytes(self):
  with tempfile.TemporaryDirectory()as d:
   root=Path(d).resolve();campaign,calls,identity,currentfreeze,currentbuild,document=fixture(root)
   with patch.dict(sys.modules,{'calibration_epoch_runtime':runtime}):metadata,refs=builder.collect_context(root,campaign,runner)
   self.assertEqual(metadata['generation'],identity);self.assertEqual(metadata['controller_identity'],{'source_freeze_sha256':currentfreeze['sha256'],'build_manifest_sha256':currentbuild['sha256']});self.assertNotEqual(identity['source_freeze_sha256'],currentfreeze['sha256']);self.assertNotEqual(identity['build_manifest_sha256'],currentbuild['sha256'])
   oldref=metadata['runtime_reference_bindings']['source_freeze_ref'];self.assertEqual(oldref['original']['path'],'evidence/source/freeze.json');self.assertNotEqual(oldref['original']['sha256'],currentfreeze['sha256']);runner.checked(root,oldref['snapshot'])
   flat={r['path']:r for r in refs};self.assertEqual(flat['evidence/source/freeze.json'],currentfreeze);self.assertEqual(flat['evidence/build/manifest.json'],currentbuild);self.assertIn(oldref['snapshot']['path'],flat);self.assertIn('evidence/gates/operator-mapping.json',flat)
   self.assertFalse((root/'evidence/deployment/generations'/currentfreeze['sha256']/currentbuild['sha256']/'calibration-epoch.json').exists())
 def test_missing_binding_or_changed_snapshot_no_fallback(self):
  with tempfile.TemporaryDirectory()as d:
   root=Path(d).resolve();campaign,*_=fixture(root);binding=root/runtime.BINDING;document=json.loads(binding.read_bytes());p=root/document['reference_map'][1]['snapshot']['path'];p.write_text('changed')
   with patch.dict(sys.modules,{'calibration_epoch_runtime':runtime}):
    with self.assertRaisesRegex(ValueError,'SNAPSHOT_BYTES_CHANGED'):builder.collect_context(root,campaign,runner)
   binding.unlink()
   with patch.dict(sys.modules,{'calibration_epoch_runtime':runtime}):
    with self.assertRaises(FileNotFoundError):builder.collect_context(root,campaign,runner)
 def test_native_preflight_13_gates_current_fatal_pending_budget_and_split(self):
  with tempfile.TemporaryDirectory()as d:
   root=Path(d).resolve();campaign,calls,identity,*_=fixture(root)
   with patch.dict(sys.modules,{'calibration_epoch_runtime':runtime}):metadata,refs=builder.collect_context(root,campaign,runner)
   subject=dict(metadata,context_refs=refs,native_state_sha256=None)
   view=types.SimpleNamespace(runtime_identity=identity,states={'x':types.SimpleNamespace(pending=[])},current_ids={'current'},charged={'old','current'},carried={'historical-complete'})
   records=[{'record_type':'DISPATCH','attempt_id':'current'},{'record_type':'OUTCOME','attempt_id':'current','qualification':{},'observation':{}}]
   controller=types.SimpleNamespace(read_records=lambda p:records,ledger_path=lambda r,b:r/'evidence/raw/calibration.jsonl',unexpected_recorder_failure=lambda b,r:None,terminal_failure_requires_review=lambda o:False,is_partial_audit_incomplete_outcome=lambda *a:False,assert_dispatch_budget=lambda *a:{'exact_budget_fixture':True})
   admission=types.SimpleNamespace(load_admitted_epoch=lambda *a:view);capture=builder.capture_preflight(runner,(ROOT/builder.RUNNER).read_text())
   with patch.dict(sys.modules,{'calibration_epoch_runtime':runtime,'calibration_epoch_admission':admission}):
    cfg,state=capture(root,subject,campaign,controller);subject['native_state_sha256']=runner.digest(runner.encoded(state));runner.native_preflight(root,subject,campaign,controller)
    self.assertEqual(state['controller_identity'],metadata['controller_identity']);self.assertEqual(set(runner.GATES),set(calls)-{'launch'})
    view.states['x'].pending=['unresolved']
    with self.assertRaisesRegex(ValueError,'PENDING_INVOCATION'):runner.native_preflight(root,subject,campaign,controller)
    view.states['x'].pending=[];controller.unexpected_recorder_failure=lambda *a:'fatal'
    with self.assertRaisesRegex(ValueError,'RECORDER_FATAL'):runner.native_preflight(root,subject,campaign,controller)
    controller.unexpected_recorder_failure=lambda *a:None;subject['controller_identity']['build_manifest_sha256']='f'*64
    with self.assertRaisesRegex(ValueError,'CONTROLLER_OR_PINNED_RUNTIME_CHANGED'):runner.native_preflight(root,subject,campaign,controller)
 def test_actual_first_call_remains_historical_without_old_native_preflight(self):
  ref={'path':'evidence/qualification/calibration-first-call-independent-assessment-v1/assessment.candidate.json','bytes':12926,'sha256':'06266f3503962c6b5cfdd4f49a22177bc3ba0b1a8d24ea014cd2c36ad7e16fd7'};assessment=json.loads(runner.checked(ROOT,ref));conditions=json.loads((ROOT/runner.CONDITIONS).read_bytes());subject={'first_call_assessment_ref':ref,'generation':assessment['generation'],'stop_request_ref':conditions['stop_request_ref']}
  original_checked=runner.checked
  def checked(root,ref):
   self.assertNotEqual(ref['path'],'python/controller.py','Historical original-controller preflight must not run')
   return original_checked(root,ref)
  with patch.object(runner,'checked',side_effect=checked):self.assertEqual(runner.check_first_assessment(ROOT,subject)['first_call_attempt_id'],assessment['first_call_attempt_id'])
 def test_capture_defers_only_state_hash_and_output_scope(self):
  text=(ROOT/builder.RUNNER).read_text();node=next(n for n in ast.parse(text).body if isinstance(n,ast.FunctionDef)and n.name=='native_preflight');captured=[];original_compile=compile
  def compiling(source,filename,mode,*a,**kw):
   if filename=='pinned_native_preflight_for_subject':captured.append(source)
   return original_compile(source,filename,mode,*a,**kw)
  with patch('builtins.compile',side_effect=compiling):builder.capture_preflight(runner,text)
  self.assertEqual([ast.dump(n,include_attributes=False)for n in captured[0].body[0].body[:-1]],[ast.dump(n,include_attributes=False)for n in node.body[:-2]])
  with tempfile.TemporaryDirectory()as d:
   root=Path(d).resolve()
   for path in ('../outside','evidence/qualification/calibration-bounded-batch-subjects/old.json','evidence/sealed-reserve/no.json'):
    with self.assertRaises(ValueError):builder.validate_output(root,path)
   self.assertEqual(builder.validate_output(root,'evidence/qualification/calibration-bounded-batch-subjects-v5/future.json'),root/'evidence/qualification/calibration-bounded-batch-subjects-v5/future.json')
 def test_conditions_pin_final_controller_and_original_history(self):
  c=json.loads((ROOT/runner.CONDITIONS).read_bytes());raw=(base/'controller.py').read_bytes();self.assertEqual(c['controller_ref']['sha256'],hashlib.sha256(raw).hexdigest());self.assertEqual(c['controller_ref']['sha256'],'9b75ca536d8f524139267d5e64b420710cbc41cb7ef39193a096e09a0b796c15');self.assertEqual(runner.ORIGINAL_RUNNER_SHA,'1550a30b893a640baea0f9c175ad6bcf84f26c390ebe4508b234a6c0f21f9096');self.assertEqual(len(runner.GATES),13)
 def test_exact_new_subject_review_and_typed_limit_required(self):
  with tempfile.TemporaryDirectory()as d:
   root=Path(d).resolve();campaign,*_=fixture(root)
   with patch.dict(sys.modules,{'calibration_epoch_runtime':runtime}):metadata,refs=builder.collect_context(root,campaign,runner)
   conditions=json.loads((root/runner.CONDITIONS).read_bytes())
   subject=dict(metadata,schema_version=1,run_id='a'*32,runner_ref=builder.reference(root,builder.RUNNER),conditions_ref=builder.reference(root,runner.CONDITIONS),stop_request_ref=builder.reference(root,'evidence/control/stop-request.json'),command=['calibration','--root',str(root),'--limit','5'],context_refs=refs,native_state_sha256='synthetic-test-state-only',max_new_attempts=5,first_call_assessment_ref=conditions['first_call_assessment_ref'],previous_batch_assessment_ref={'synthetic':'only'},previous_batch_independent_ref={'synthetic':'only'})
   review={'status':runner.REVIEW_STATUS,'subject_sha256':runner.digest(runner.encoded(subject)),'max_new_attempts':5,'first_call_assessment_ref':subject['first_call_assessment_ref'],'root_execution_only':True,'previous_batch_assessment_ref':subject['previous_batch_assessment_ref'],'previous_batch_independent_ref':subject['previous_batch_independent_ref']}
   # Independent real first-history validation has its own test; this fixture
   # isolates exact future-subject review binding without creating an approval.
   with patch.object(runner,'check_first_assessment',return_value={}),patch.object(runner,'check_previous_batch',return_value={}):
    runner.validate_subject(root,subject,review)
    changed=dict(review,subject_sha256='0'*64)
    with self.assertRaisesRegex(ValueError,'ACTUAL_FUTURE_REVIEW_REQUIRED'):runner.validate_subject(root,subject,changed)
   for invalid in (True,False,0,51,'5'):
    with self.assertRaisesRegex(ValueError,'LIMIT_1_TO_50'):runner.reviewed_limit({'max_new_attempts':invalid})
if __name__=='__main__':unittest.main()
