import sys
sys.dont_write_bytecode=True
import importlib.util,json,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
HERE=Path(__file__).resolve().parent;ROOT=HERE.parents[3]
spec=importlib.util.spec_from_file_location('windowed_issuer',HERE/'output_role_deployment.py');m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
class Test(unittest.TestCase):
 def test_exact_actual_metadata_pins_and_no_main_identity_drift(self):
  self.assertEqual(m.PIN['worker_elf'],'77c88b976c0a032bb0cc7386863eb18ac4a33b9ca18f08bb80f94b9791f65564');self.assertEqual(m.PIN['main_package'],'8c5f42192fa57cb3315b9f027ca2a239bd6ae3eaf01c09c0f9ad3b2a2f6a20ea');self.assertEqual(m.sha(ROOT/m.LINUX_REL/'summary.json'),m.LINUX_SUMMARY_SHA);self.assertEqual(m.sha(ROOT/m.LINUX_REL/'run-plan-binding.json'),m.LINUX_BINDING_SHA)
 def fixture(self,root):
  evidence=root/m.LINUX_REL;evidence.mkdir(parents=True)
  for name in ('summary.json','run-plan-binding.json'):(evidence/name).write_bytes((ROOT/m.LINUX_REL/name).read_bytes())
  (evidence.parent/'artifact-hashes.tsv').write_text(''.join(m.sha(evidence/n)+'  ./result/'+n+'\n' for n in ('summary.json','run-plan-binding.json')))
  review=root/'review.json';review.write_text(json.dumps({'status':'OUTPUT_ROLE_LOCAL_LINUX_REVIEW_PASSED','summary_sha256':m.sha(evidence/'summary.json'),'run_plan_binding_sha256':m.sha(evidence/'run-plan-binding.json'),'source_freeze_sha256':m.PIN['source_freeze'],'package_sha256':m.PIN['package'],'worker_elf_sha256':m.PIN['worker_elf'],'deployed_execution':'NOT_EXERCISED'}))
  plan=root/'plan.json';plan.write_bytes((ROOT/m.FIXTURE_PLAN_REL).read_bytes());return evidence,review,{'fixture_plan_path':plan}
 def test_real_linux_validator_on_isolated_metadata_fixture(self):
  with tempfile.TemporaryDirectory() as td:
   root=Path(td).resolve();e,r,d=self.fixture(root);
   with patch.object(m,'LINUX_HASH_LIST_SHA',m.sha(e.parent/'artifact-hashes.tsv')):proof=m._linux_proof(root,e,r,d);self.assertEqual(proof['deployed_execution'],'NOT_EXERCISED')
   value=json.loads((e/'summary.json').read_bytes());value['telemetry_event_count']=21;(e/'summary.json').write_text(json.dumps(value))
   with self.assertRaisesRegex(ValueError,'EXACT_SAFEIDS'):m._linux_proof(root,e,r,d)
 def test_root_producer_validates_outer_list_before_create_only_attestation(self):
  with tempfile.TemporaryDirectory() as td:
   root=Path(td).resolve();e,r,d=self.fixture(root);dest=root/'evidence/qualification/output-only-deployment-v2/deployment-plan-windowed-v5/root-review.json';dest.parent.mkdir(parents=True)
   with patch.object(m,'load_output_inputs',return_value=d),patch.object(m,'LINUX_HASH_LIST_SHA',m.sha(e.parent/'artifact-hashes.tsv')):
    review=m.prepare_linux_review(root,e,dest);self.assertEqual(review['artifact_hash_list_sha256'],m.sha(e.parent/'artifact-hashes.tsv'))
    with self.assertRaises(ValueError):m.prepare_linux_review(root,e,dest)
    (e/'run-plan-binding.json').write_text('{}')
    with self.assertRaises(ValueError):m.prepare_linux_review(root,e,dest.with_name('bad.json'))
   self.assertFalse(dest.with_name('bad.json').exists())
  with self.assertRaisesRegex(ValueError,'REVIEW_REQUIRED_FOR_ISSUANCE'):m.issue_qualification(Path('/synthetic'),None,None,None,None)
 def test_strict_validator_ignores_foreign_cached_module(self):
  import types
  with tempfile.TemporaryDirectory() as td:
   root=Path(td).resolve();source=root/m.SOURCE_REL;(source/'python').mkdir(parents=True);path=source/'python/worker_roles.py';path.write_text('def verify_output_runtime_configuration(actual,selected):\n raise ValueError("PINNED_VALIDATOR_CALLED")\n')
   manifest=source/'SOURCE-CANDIDATE-MANIFEST.json';manifest.write_text(json.dumps({'files':[{'path':'python/worker_roles.py','bytes':path.stat().st_size,'sha256':m.sha(path)}]}));foreign=types.ModuleType('worker_roles');foreign.verify_output_runtime_configuration=lambda *a:None
   with patch.dict(m.PIN,source_manifest=m.sha(manifest)),patch.dict(sys.modules,worker_roles=foreign):
    validator=m._strict_worker_roles(root)
    with self.assertRaisesRegex(ValueError,'PINNED_VALIDATOR_CALLED'):validator.verify_output_runtime_configuration({}, {})
    path.write_text('tampered')
    with self.assertRaisesRegex(ValueError,'SOURCE_CHANGED'):m._strict_worker_roles(root)
 def test_actual_aws_layer_dictionary_metadata_keeps_raw_bytes(self):
  import copy,types
  with tempfile.TemporaryDirectory() as td:
   root=Path(td).resolve();normalizer=root/'evidence/qualification/aws-layer-normalization-v1/layers.py';normalizer.parent.mkdir(parents=True);normalizer.write_bytes((ROOT/'evidence/qualification/aws-layer-normalization-v1/layers.py').read_bytes());package=root/'package';package.write_bytes(b'zip');catalog=root/'catalog';catalog.write_text('{}');specs=[];rows=[]
   for memory in m.MEMORIES:
    name='output-'+str(memory);cfg={k:k for k in ('Runtime','Role','Handler','Timeout','Architectures','EphemeralStorage','Environment')};cfg.update(FunctionName=name,MemorySize=memory,Layers=[m.PIN['layer_arn']]);tags={'campaign':'campaign','source_freeze':m.PIN['source_freeze'],'worker_role':'output','build_manifest':m.PIN['build_manifest']};specs.append({'memory_mb':memory,'function_name':name,'create_function_configuration':cfg,'tags':tags});actual=copy.deepcopy(cfg);actual.update(Layers=[{'Arn':m.PIN['layer_arn'],'CodeSize':123}],Version='1',State='Active',CodeSize=3,FunctionArn='arn:aws:lambda:'+m.PIN['region']+':'+m.PIN['account']+':function:'+name+':1',CodeSha256=__import__('base64').b64encode(bytes.fromhex(m.PIN['package'])).decode());rows.append({'memory_mb':memory,'function_name':name,'role':'output','version':'1','tags':tags,'configuration':actual})
   metadata={'status':'OUTPUT_ROLE_LIVE_METADATA_CAPTURED','profile':m.PIN['profile'],'account':m.PIN['account'],'region':m.PIN['region'],'function_invocation_count':0,'functions':rows,'shared_layer':{'arn':m.PIN['layer_arn'],'version':1,'CodeSha256':__import__('base64').b64encode(bytes.fromhex(m.PIN['layer'])).decode(),'CompatibleArchitectures':['x86_64'],'CompatibleRuntimes':['provided.al2023']}};before=copy.deepcopy(metadata);data={'config':{'campaign_id':'campaign'},'function_specs':specs,'package_path':package,'function_prefix':'output','fixture_catalog_path':catalog}
   strict=types.ModuleType('actual_frozen_roles');exec(compile((ROOT/'evidence/qualification/aws-layer-normalization-v1/original_worker_roles.py').read_bytes(),'frozen-role','exec'),strict.__dict__)
   with patch.object(m,'_strict_worker_roles',return_value=strict):result=m.validate_metadata(root,data,metadata)
   self.assertEqual(metadata,before);self.assertIsInstance(result['functions'][0]['configuration']['Layers'][0],dict)
 def test_twenty_two_events_and_isolation_semantics_not_only_hash(self):
  with tempfile.TemporaryDirectory() as td:
   root=Path(td).resolve();e,r,d=self.fixture(root);value=json.loads((e/'summary.json').read_bytes());value['trace_isolation']='not verified';(e/'summary.json').write_text(json.dumps(value));review=json.loads(r.read_bytes());review['summary_sha256']=m.sha(e/'summary.json');r.write_text(json.dumps(review))
   with patch.object(m,'LINUX_SUMMARY_SHA',m.sha(e/'summary.json')),patch.object(m,'LINUX_HASH_LIST_SHA',m.sha(e.parent/'artifact-hashes.tsv')):
    with self.assertRaisesRegex(ValueError,'SUMMARY_NOT_QUALIFIED'):m._linux_proof(root,e,r,d)
if __name__=='__main__':unittest.main()
