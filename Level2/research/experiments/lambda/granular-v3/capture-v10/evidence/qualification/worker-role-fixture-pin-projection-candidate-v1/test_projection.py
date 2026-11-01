"""Execute exact candidate native loader prefix on actual metadata and synthetic seams."""
import ast,copy,hashlib,importlib.util,json,unittest
from pathlib import Path
from unittest.mock import patch
HERE=Path(__file__).resolve().parent;ROOT=HERE.parents[2]
s=importlib.util.spec_from_file_location('candidate_worker_roles',HERE/'worker_roles.py');candidate=importlib.util.module_from_spec(s);s.loader.exec_module(candidate)
CAT='evidence/qualification/output-only-deployment-v2/source-candidates/output-digest-windowed-r1/config/output-fixture-catalog.json'
CATALOG=json.loads((ROOT/CAT).read_bytes());MANIFEST=json.loads((ROOT/CATALOG['manifest_path']).read_bytes())
# Exact contiguous native code from originalmanifest file binding through sourcepincheck.
# No rewritten predicate; body opens are mocked to finite supplied metadata fixtures.
tree=ast.parse((HERE/'worker_roles.py').read_text());loader=next(x for x in tree.body if isinstance(x,ast.FunctionDef)and x.name=='load_output_role')
start=next(i for i,x in enumerate(loader.body)if isinstance(x,ast.Assign)and any(isinstance(t,ast.Name)and t.id=='fixture_manifest_path'for t in x.targets))
end=next(i for i,x in enumerate(loader.body)if isinstance(x,ast.Assign)and any(isinstance(t,ast.Name)and t.id=='manifest_rows'for t in x.targets))
code=compile(ast.fix_missing_locations(ast.Module(body=copy.deepcopy(loader.body[start:end]),type_ignores=[])),'<exact-candidate-source-binding-block>','exec')
class MetadataFile:
 def __init__(self,raw):self.raw=raw
 def read_text(self):return self.raw.decode()
class Projection(unittest.TestCase):
 def run_block(self,catalog,manifest,*,current_data=None,manifest_hash=None):
  raw=(json.dumps(manifest,sort_keys=True)+'\n').encode();mh=hashlib.sha256(raw).hexdigest()
  fixtures={catalog['manifest_path']:MetadataFile(raw),'config/dataset-manifest.json':MetadataFile(b'dataset'),'config/workloads.json':MetadataFile(b'workloads')}
  expected={'dataset':catalog['source_pins'].get('dataset_manifest_sha256'),'workloads':catalog['source_pins'].get('workload_catalog_sha256')}
  def digest(path):
   if path is fixtures[catalog['manifest_path']]:return manifest_hash or mh
   if path is fixtures['config/dataset-manifest.json']:return current_data or expected['dataset']
   return expected['workloads']
  data=copy.deepcopy(catalog);data['manifest_sha256']=mh
  env={'root':ROOT,'fixture_data':data,'_file':lambda root,name,kind:fixtures[name],'_sha':digest,'json':json}
  exec(code,env)
 def test_actual_two_published_pins_and_eight_original_fields(self):
  self.assertEqual(len(CATALOG['source_pins']),2);self.assertEqual(len(MANIFEST['source_pins']),8);self.run_block(CATALOG,MANIFEST)
 def test_actual_manifest_hash_and_current_sources(self):
  self.assertEqual(hashlib.sha256((ROOT/CATALOG['manifest_path']).read_bytes()).hexdigest(),CATALOG['manifest_sha256'])
  for path,key in [('config/dataset-manifest.json','dataset_manifest_sha256'),('config/workloads.json','workload_catalog_sha256')]:self.assertEqual(hashlib.sha256((ROOT/path).read_bytes()).hexdigest(),CATALOG['source_pins'][key])
 def test_missing_mismatched_and_extra_pins_refuse(self):
  for mode in ('mismatch','extra','missing_original','wrongcurrent','manifesthash'):
   c=copy.deepcopy(CATALOG);m=copy.deepcopy(MANIFEST);kwargs={}
   if mode=='mismatch':c['source_pins']['dataset_manifest_sha256']='0'*64
   elif mode=='extra':c['source_pins']['generator_sha256']=m['source_pins']['generator_sha256']
   elif mode=='missing_original':m['source_pins'].pop('workload_catalog_sha256')
   elif mode=='wrongcurrent':kwargs['current_data']='0'*64
   else:kwargs['manifest_hash']='0'*64
   with self.subTest(mode=mode),self.assertRaisesRegex(ValueError,'SOURCE_PINS_MISMATCH|MANIFEST_HASH_MISMATCH'):self.run_block(c,m,**kwargs)
 def test_original_provenance_unmodified_and_no_binary_open(self):
  self.assertIn('native_binary_sha256',MANIFEST['source_pins']);self.assertIn('generator_sha256',MANIFEST['source_pins'])
  self.run_block(CATALOG,MANIFEST) # fileprovider knows onlymanifest+currentdataset/workloads
  original=ast.parse((ROOT/'python/worker_roles.py').read_text());new=ast.parse((HERE/'worker_roles.py').read_text())
  a={x.name:ast.dump(x,include_attributes=False)for x in original.body if isinstance(x,ast.FunctionDef)};b={x.name:ast.dump(x,include_attributes=False)for x in new.body if isinstance(x,ast.FunctionDef)}
  self.assertEqual([n for n in a if a[n]!=b[n]],['load_output_role'])
if __name__=='__main__':unittest.main()
