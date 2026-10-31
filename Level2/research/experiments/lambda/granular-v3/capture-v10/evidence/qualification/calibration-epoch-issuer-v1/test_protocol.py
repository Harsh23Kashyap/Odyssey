import copy,hashlib,importlib.util,json,subprocess,sys,tempfile,unittest
from pathlib import Path
H=Path(__file__).resolve().parent;ROOT=H.parents[2]
sys.path.insert(0,str(ROOT/'python'))
def module(name,path):
 s=importlib.util.spec_from_file_location(name,path);m=importlib.util.module_from_spec(s);s.loader.exec_module(m);return m
issuer=module('issuer',H/'issue_epoch.py')
admission=module('admissionv2',H.parent/'calibration-epoch-native-integration-v2/calibration_epoch_admission.py')
adapter=module('adapterv4',H.parent/'calibration-epoch-controller-candidate-v4/epoch_candidate.py')
class Protocol(unittest.TestCase):
 def test_help_does_not_create_files(self):
  with tempfile.TemporaryDirectory() as d:
   r=subprocess.run([sys.executable,'-B',str(H/'issue_epoch.py'),'--help'],cwd=d,capture_output=True,text=True)
   self.assertEqual(r.returncode,0);self.assertIn('native-equivalence',r.stdout);self.assertEqual(list(Path(d).iterdir()),[])
 def test_exclusive_output_and_protected_paths(self):
  with tempfile.TemporaryDirectory() as d:
   root=Path(d);issuer.exclusive_json(root,'out.json',{'x':1})
   with self.assertRaises(FileExistsError):issuer.exclusive_json(root,'out.json',{'x':1})
   with self.assertRaises(ValueError):issuer.exclusive_json(root,'evidence/sealed-reserve/out.json',{})
 def test_native_action_receipt_roundtrip_and_tamper(self):
  from actions import run_action,atomic_create_json
  with tempfile.TemporaryDirectory() as d:
   root=Path(d)
   inputs=[]
   for name,value in [('freeze.json',{'status':'fixture'}),('build.json',{'fixture':True}),('index.json',{'schema_version':1,'generation':{'worker_package_sha256':'a'*64},'functions':[]})]:
    issuer.exclusive_json(root,name,value);inputs.append(root/name)
   equivalent={'status':'PASS','scope':'TEST_FIXTURE_ONLY','generation':{'worker_package_sha256':'a'*64}}
   out=root/'equivalence.json'
   def actual_action(_):
    atomic_create_json(out,equivalent)
    return dict(equivalent,artifact_paths=[out])
   terminal=run_action(root,'calibration-epoch-native-equivalence',['unit-fixture'],actual_action,inputs=inputs,why='Test native receipt encoding, not actual runtime qualification.')
   refs=[issuer.ref(root,str(p.relative_to(root))) for p in inputs]
   manifest={'source_freeze_ref':refs[0],'build_manifest_ref':refs[1],'deployment_index_ref':refs[2],
    'native_equivalence_ref':issuer.ref(root,'equivalence.json'),'native_equivalence_action_ref':issuer.ref(root,'evidence/actions/'+terminal['action_id']+'/terminal.json')}
   self.assertTrue(admission.validate_equivalence_action(root,manifest,equivalent)['native_action_receipt_verified'])
   (root/'build.json').write_text('{}')
   with self.assertRaisesRegex(ValueError,'REFERENCE_CHANGED'):admission.validate_equivalence_action(root,manifest,equivalent)
 def test_historical_classifier_rejects_native_and_current_build_tools(self):
  with tempfile.TemporaryDirectory() as d:
   root=Path(d);(root/'python').mkdir();(root/'config').mkdir()
   policy={'schema_version':1,'block':'calibration','historical_source_refs':[{'path':'evidence/qualification/historical/module.py'}],'previous_generation_index_ref':{'path':'evidence/deployment/generations/old/index.json'}}
   target=root/'python/calibration_epoch_binding.json';target.write_text(json.dumps(policy))
   self.assertEqual(admission.controller_only_historical_paths(root),{'evidence/qualification/historical/module.py'})
   for native in ('src/new.rs','config/new.json','vendor/new.rs','Cargo.toml','evidence/dependencies/index.json'):
    policy['historical_source_refs']=[{'path':native}];target.write_text(json.dumps(policy))
    with self.assertRaisesRegex(ValueError,'NATIVE_INPUT_FORBIDDEN'):admission.controller_only_historical_paths(root)
   path='evidence/qualification/current-tool';policy['historical_source_refs']=[{'path':path}];target.write_text(json.dumps(policy));(root/'config/build-toolchain.json').write_text(json.dumps({'tools':{'builder':{'path':path}}}))
   with self.assertRaisesRegex(ValueError,'CURRENT_BUILD_TOOL'):admission.controller_only_historical_paths(root)
 def test_epoch_full_validation_precedes_exclusive_publication(self):
  import ast
  tree=ast.parse((H/'issue_epoch.py').read_bytes())
  function=next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=='epoch_manifest')
  source=ast.unparse(function)
  self.assertLess(source.index('a.validate_epoch_document'),source.index('exclusive_json'))
  self.assertIn('READ_ONLY_EPOCH_PREFLIGHT_FULLY_VALIDATED',source)
 def test_actual_native_deployment_index_shape_accepts_suffix_request(self):
  candidates=sorted((ROOT/'evidence/deployment/generations').glob('*/*/index.json'))
  index=next(json.loads(p.read_bytes()) for p in candidates if json.loads(p.read_bytes()).get('generation',{}).get('worker_package_sha256'))
  from deployment_generation import DeploymentGeneration,validate_generation_index
  generation=DeploymentGeneration(**index['generation'],directory=ROOT/'evidence/deployment/fixture-unused')
  config=json.loads((ROOT/'config/campaign.json').read_bytes())
  validate_generation_index(index,generation,config)
  function=index['functions'][0];memory=function['memory_mb'];package=index['generation']['worker_package_sha256'];layer=index['generation']['telemetry_layer_sha256']
  with tempfile.TemporaryDirectory() as d:
   root=Path(d)
   cfg=issuer.exclusive_json(root,'config.json',{'campaign_id':'fixture','platform_capture':{'mode':'telemetry_api'}})
   freeze=issuer.exclusive_json(root,'freeze.json',{'status':'fixture'})
   build=issuer.exclusive_json(root,'build.json',{'source_freeze_sha256':freeze['sha256'],'package_sha256':package,'telemetry_layer_sha256':layer})
   cell={'cell_id':'Q6-sf1-m'+str(memory)+'-n1','memory_mb':memory,'query':'Q6','scale_factor':1,'target_partitions':1}
   request={'attempt_id':'fixture','cell_id':cell['cell_id'],'block':'calibration','campaign_id':'fixture','mode':'fetch_only','spec':{k:cell[k] for k in ('memory_mb','query','scale_factor','target_partitions')},'expected_identities':{'config':cfg['sha256'],'build':package,'telemetry':layer}}
   req=issuer.exclusive_json(root,'request.json',request)
   row={'record_type':'DISPATCH','attempt_id':'fixture','cell_id':cell['cell_id'],'request_path':req['path'],'request_sha256':req['sha256'],'deployment_identity':{k:function[k] for k in ('function_name','version','package_sha256')}}
   kwargs=dict(config_ref=cfg,freeze_ref=freeze,build_ref=build,deployment_index=index,order=[cell])
   self.assertEqual(adapter.verify_suffix_requests(root,[row],set(),**kwargs)['verified_suffix_request_ids'],['fixture'])
   altered=copy.deepcopy(index);altered['generation']['worker_package_sha256']='0'*64
   with self.assertRaisesRegex(ValueError,'BUILD_DEPLOYMENT_JOIN'):adapter.verify_suffix_requests(root,[row],set(),**dict(kwargs,deployment_index=altered))
if __name__=='__main__':unittest.main()
