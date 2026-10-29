import sys
sys.dont_write_bytecode=True
import ast,base64,copy,hashlib,importlib.util,json,unittest
from pathlib import Path
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE/'candidate'))
import worker_roles,t_witness,layer_boundary,auxiliary_roles
class Closure(unittest.TestCase):
 def test_exact_source_links_and_origins(self):
  manifest=json.loads((HERE/'closure.json').read_bytes())
  for row in manifest['files']:
   path=HERE/'candidate'/Path(row['target']).name;data=path.read_bytes();self.assertEqual(hashlib.sha256(data).hexdigest(),row['sha256']);self.assertEqual(len(data),row['bytes']);base=(HERE.parents[2]/row['reviewed_source']).read_bytes()
   if row.get('source_changed'):
    self.assertEqual(hashlib.sha256(base).hexdigest(),row['base_source_sha256'])
    old,new=ast.parse(base),ast.parse(data)
    old.body=[n for n in old.body if not (isinstance(n,ast.FunctionDef) and n.name=='qualification_artifacts')]
    new.body=[n for n in new.body if not (isinstance(n,ast.FunctionDef) and n.name=='qualification_artifacts')]
    self.assertEqual(ast.dump(old,include_attributes=False),ast.dump(new,include_attributes=False))
   else:self.assertEqual(data,base)
  for m in (worker_roles,t_witness,layer_boundary,auxiliary_roles):self.assertEqual(Path(m.__file__).parent,HERE/'candidate')
 def test_fresh_package_identity_manifest(self):
  manifest=json.loads((HERE/'source-identities.json').read_bytes())
  self.assertEqual(manifest['status'],'STAGED_V3_NOT_ADMITTED')
  for relative,expected in manifest['files'].items():
   path=HERE/relative;self.assertFalse(path.is_symlink());self.assertEqual(hashlib.sha256(path.read_bytes()).hexdigest(),expected)
 def test_real_merged_runtime_boundary_preserves_raw_and_refuses_wrong_layer(self):
  arn='arn:aws:lambda:us-west-1:356764711652:layer:qualified:1';package='a'*64
  expected={k:k for k in ('FunctionName','Runtime','Role','Handler','Timeout','Architectures','EphemeralStorage','Environment')};expected.update(MemorySize=1769,Layers=[arn],CodeSha256=base64.b64encode(bytes.fromhex(package)).decode())
  actual=copy.deepcopy(expected);actual.update(Layers=[{'Arn':arn,'CodeSize':42}],Version='1',State='Active');raw=copy.deepcopy(actual)
  selected={'role':'output','package_sha256':package,'deployment':{'function_name':'f','version':'1','memory_mb':1769,'configuration':expected}}
  self.assertTrue(worker_roles.verify_output_runtime_configuration(actual,selected));self.assertEqual(actual,raw)
  actual['Layers'][0]['Arn']+='wrong'
  with self.assertRaisesRegex(ValueError,'ARN_MISMATCH'):worker_roles.verify_output_runtime_configuration(actual,selected)
 def test_witness_fixed_chain_and_mandatory_link_retained(self):
  self.assertEqual(len(t_witness.FIXED_WITNESS_REFS),5)
  source=(HERE/'candidate/auxiliary_roles.py').read_text();self.assertIn('t_witness.validate(root, qualification, identity, bound)',source);self.assertIn("refs += list(qualification['local_t_witness_chain'].values())",source)
 def test_combined_actual_witness_and_canonical_role_selection(self):
  root=HERE.parents[2]
  q={'local_t_witness_chain':copy.deepcopy(t_witness.FIXED_WITNESS_REFS),'scope':'LOCAL_FUNCTIONAL_W_AND_SYNTHETIC_T01_SHARED_SOURCE_ONLY','bootstrap_helper_memory_qualified':False}
  identity={'source_freeze_sha256':q['local_t_witness_chain']['worker_source_freeze']['sha256']}
  self.assertEqual(len(t_witness.validate(root,q,identity,auxiliary_roles.bound)),5)
  cell={'cell_id':'T01','memory_mb':1769};workloads={'operator_cells':[cell],'output_cells':[]};dep={'memory_mb':1769,'function_name':'bounded','version':'1'}
  role={'manifest_sha256':'synthetic-not-issued','cells':{'T01':{'cell':cell}},'functions':{1769:dep},'manifest':{'shared_worker_identity':{'package_sha256':'a'*64,'source_freeze_sha256':'source','build_manifest_sha256':'build'}}}
  original=copy.deepcopy(cell)
  selected=auxiliary_roles.select_auxiliary_role('auxiliary',cell,workloads,{},None,role,worker_roles.select_worker_role)
  self.assertEqual(selected['role'],'auxiliary_t');self.assertEqual(selected['deployment'],dep);self.assertIsNone(selected['fixture']);self.assertEqual(cell,original)
  main={'memory_mb':1769,'function_name':'main','package_sha256':'main'}
  self.assertEqual(auxiliary_roles.select_auxiliary_role('discovery',cell,workloads,{1769:main},None,role,worker_roles.select_worker_role),worker_roles.select_worker_role(cell,workloads,{1769:main},None))
 def test_main_request_parity_outside_declared_build_selection(self):
  original=HERE.parents[0]/'auxiliary-controller-integration-v1/original/controller.py'
  def fn(p):return next(n for n in ast.parse(p.read_text()).body if isinstance(n,ast.FunctionDef) and n.name=='build_request')
  old,new=fn(original),fn(HERE/'candidate/controller.py')
  for i,n in enumerate(new.body):
   if isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id=='selected_build' for t in n.targets):new.body[i]=next(v for v in old.body if isinstance(v,ast.Assign) and any(isinstance(t,ast.Name) and t.id=='selected_build' for t in v.targets))
  self.assertEqual(ast.dump(old,include_attributes=False),ast.dump(new,include_attributes=False))
if __name__=='__main__':unittest.main()
