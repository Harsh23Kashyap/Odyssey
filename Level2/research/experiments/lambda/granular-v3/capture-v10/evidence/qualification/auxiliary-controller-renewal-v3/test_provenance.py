"""Real collector and hash/path checks; generation and role validation are test seams."""
import sys
sys.dont_write_bytecode=True
import copy,json,hashlib,tempfile,types,unittest,contextlib,importlib.util
from pathlib import Path
from unittest.mock import patch
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE/'candidate'))
import auxiliary_roles as roles,worker_roles

class Provenance(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.root=Path(self.tmp.name);self.expected=set()
  def write(rel,value):
   p=self.root/rel;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(value if isinstance(value,bytes) else (json.dumps(value,sort_keys=True)+'\n').encode());self.expected.add(p);return {'path':rel,'sha256':roles.sha(p)}
  self.write=write
  self.direct={stem:write('evidence/qualification/w/'+stem+'.json',{'fixture':stem}) for stem in ('package','catalog','index','source_freeze','build_manifest','build_recipe')}
  self.fixture_manifest=write('evidence/qualification/w/fixtures.json',{'fixture':'source'})
  self.receipts=[write('evidence/qualification/w/receipt'+str(i)+'.json',{'fixture':i}) for i in range(3)]
  fixtures=[{'archive_receipt_path':r['path'],'archive_receipt_sha256':r['sha256']} for r in self.receipts]
  self.direct['fixture_catalog']=write('config/output-fixture-catalog.json',{'manifest_path':self.fixture_manifest['path'],'manifest_sha256':self.fixture_manifest['sha256'],'fixtures':fixtures})
  self.w_evidence=write('evidence/qualification/w/local-proof.json',{'fixture':'local'})
  self.direct['qualification_receipt']=write('evidence/qualification/w/qualification.json',{'status':'OUTPUT_ROLE_QUALIFICATION_PASSED','evidence':[self.w_evidence]})
  manifest={}
  for stem,ref in self.direct.items():manifest[stem+'_path']=ref['path'];manifest[stem+'_sha256']=ref['sha256']
  self.w_ref=write('evidence/qualification/output-only-deployment-v2/output-role.json',manifest)
  self.output={'manifest':manifest,'manifest_sha256':self.w_ref['sha256']}
  self.t_evidence=write('evidence/qualification/t/local-proof.json',{'fixture':'t'})
  self.witness={str(i):write('evidence/qualification/t/witness'+str(i)+'.json',{'fixture':i}) for i in range(5)}
  self.t_qualification=write('evidence/qualification/t/qualification.json',{'evidence':[self.t_evidence,self.w_evidence],'local_t_witness_chain':self.witness})
  plan=write('evidence/qualification/t/plan.json',{'fixture':'plan'});reference=write('evidence/qualification/t/reference.json',{'fixture':'reference'})
  self.role={'manifest':{'qualification':self.t_qualification},'cells':{'T':{'preinvoke_plan':plan,'reference':reference}}}
  write(roles.T_MANIFEST,{'fixture':'manifest'})
  (self.root/'config/workloads.json').write_text('{}')
  self.gen=types.SimpleNamespace(source_freeze_sha256='s',build_manifest_sha256='b',worker_package_sha256='p',telemetry_layer_sha256='l')
 def tearDown(self):self.tmp.cleanup()
 def collect(self,strict_w=False):
  generation=types.ModuleType('deployment_generation');generation.resolve_generation=lambda *a:None;generation.load_generation_index=lambda *a:{'telemetry_layer':{'arn':'layer'}}
  controller=types.ModuleType('controller');controller.build_artifact_path=lambda *a:self.root/'unused';controller.resolve_controller_generation=lambda *a:(self.gen,None);controller.platform_capture_mode=lambda *a:'cloudwatch_only'
  with patch.dict(sys.modules,{'deployment_generation':generation,'controller':controller}),(contextlib.nullcontext() if strict_w else patch.object(worker_roles,'load_output_role',return_value=self.output)),patch.object(roles,'load_t_role',return_value=self.role):
   return roles.qualification_artifacts(self.root,{},Path(roles.T_MANIFEST))
 def test_actual_strict_w_loader_then_real_collector(self):
  source=HERE.parents[2]/'evidence/qualification/output-only-deployment-v2/tests/test_worker_roles.py'
  self.assertEqual(hashlib.sha256(source.read_bytes()).hexdigest(),'ef6a71b7b5b7c90de734d6c12b6c167afaab23ef6b4548bd7618008f85fe03c3')
  spec=importlib.util.spec_from_file_location('qualified_w_synthetic_fixture',source);fixture=importlib.util.module_from_spec(spec);spec.loader.exec_module(fixture)
  self.gen=types.SimpleNamespace(source_freeze_sha256='c'*64,build_manifest_sha256='d'*64,worker_package_sha256='e'*64,telemetry_layer_sha256=None)
  identity={'source_freeze_sha256':self.gen.source_freeze_sha256,'build_manifest_sha256':self.gen.build_manifest_sha256,'worker_package_sha256':self.gen.worker_package_sha256,'telemetry_layer_sha256':None,'telemetry_layer_arn':None}
  config,path,manifest=fixture.make_role(self.root,main_identity=identity)
  fixed='evidence/qualification/output-only-deployment-v2/output-role.json'
  self.write(fixed,(self.root/path).read_bytes())
  generation=types.ModuleType('deployment_generation');generation.resolve_generation=lambda *a:None;generation.load_generation_index=lambda *a:{'telemetry_layer':{'arn':None}}
  controller=types.ModuleType('controller');controller.build_artifact_path=lambda *a:self.root/'unused';controller.resolve_controller_generation=lambda *a:(self.gen,None);controller.platform_capture_mode=lambda *a:'cloudwatch_only'
  with patch.dict(sys.modules,{'deployment_generation':generation,'controller':controller}),patch.object(roles,'load_t_role',return_value=self.role):
   result=set(roles.qualification_artifacts(self.root,config,Path(roles.T_MANIFEST)))
  self.assertIn(self.root/fixed,result)
  for stem in ('package','catalog','fixture_catalog','index','qualification_receipt','source_freeze','build_manifest','build_recipe'):
   self.assertIn(self.root/manifest[stem+'_path'],result)
  catalog=json.loads((self.root/manifest['fixture_catalog_path']).read_bytes())
  self.assertIn(self.root/catalog['manifest_path'],result)
  self.assertTrue(all(self.root/r['archive_receipt_path'] in result for r in catalog['fixtures']))
 def test_complete_union_and_exact_dedup(self):
  result=self.collect();self.assertEqual(set(result),self.expected);self.assertEqual(len(result),len(set(result)));self.assertEqual(result,sorted(result))
 def test_missing_w_direct_artifact_refuses(self):
  (self.root/self.direct['catalog']['path']).unlink()
  with self.assertRaisesRegex(ValueError,'REFERENCE_CHANGED'):self.collect()
 def test_tampered_w_fixture_receipt_refuses(self):
  (self.root/self.receipts[0]['path']).write_text('{"tampered":true}')
  with self.assertRaisesRegex(ValueError,'REFERENCE_CHANGED'):self.collect()
 def test_changed_w_manifest_refuses(self):
  (self.root/self.w_ref['path']).write_text('{}')
  with self.assertRaisesRegex(ValueError,'REFERENCE_CHANGED'):self.collect()
 def test_symlink_w_artifact_refuses(self):
  path=self.root/self.direct['package']['path'];data=path.read_bytes();path.unlink();target=self.root/'outside-package';target.write_bytes(data);path.symlink_to(target)
  with self.assertRaisesRegex(ValueError,'REFERENCE_SYMLINK'):self.collect()
 def test_conflicting_duplicate_ref_refuses(self):
  document=json.loads((self.root/self.direct['qualification_receipt']['path']).read_bytes());document['evidence'].append({'path':self.w_evidence['path'],'sha256':'0'*64})
  ref=self.write(self.direct['qualification_receipt']['path'],document);self.output['manifest']['qualification_receipt_sha256']=ref['sha256'];self.w_ref=self.write(self.w_ref['path'],self.output['manifest']);self.output['manifest_sha256']=self.w_ref['sha256']
  with self.assertRaisesRegex(ValueError,'QUALIFICATION_REFERENCE_HASH_CONFLICT'):self.collect()
 def test_declared_w_evidence_cannot_escape_or_read_protected_scope(self):
  document={'evidence':[{'path':'evidence/sealed-reserve/must-not-be-opened','sha256':'0'*64}]};ref=self.write(self.direct['qualification_receipt']['path'],document);self.output['manifest']['qualification_receipt_sha256']=ref['sha256'];self.w_ref=self.write(self.w_ref['path'],self.output['manifest']);self.output['manifest_sha256']=self.w_ref['sha256']
  with self.assertRaisesRegex(ValueError,'REFERENCE_SCOPE'):self.collect()
if __name__=='__main__':unittest.main()
