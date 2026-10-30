import sys
sys.dont_write_bytecode=True
import copy,hashlib,json,tempfile,unittest
from pathlib import Path
HERE=Path(__file__).resolve().parent;ROOT=HERE.parents[2]
sys.path.insert(0,str(HERE/'candidate'))
import auxiliary_roles as roles,t_witness
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
class ActualBindings(unittest.TestCase):
 def fixture(self,root):
  bindings=json.loads((HERE/'existing-t-bindings.json').read_bytes());workloads=json.loads((ROOT/'config/workloads.json').read_bytes());self.assertEqual(sha(ROOT/'config/workloads.json'),bindings['workloads_sha256']);self.assertEqual(sha(ROOT/'config/auxiliary-preinvoke-catalog.json'),bindings['auxiliary_catalog_sha256'])
  files={r['path']:r['sha256'] for r in bindings['references']}
  files.update({r['preinvoke_plan']['path']:r['preinvoke_plan']['sha256'] for r in bindings['cells']});files.update({r['path']:r['sha256'] for r in t_witness.FIXED_WITNESS_REFS.values()});files['config/workloads.json']=bindings['workloads_sha256']
  for rel,h in files.items():
   source=ROOT/rel;self.assertEqual(sha(source),h);target=root/rel;target.parent.mkdir(parents=True,exist_ok=True);target.write_bytes(source.read_bytes())
  # Synthetic role envelope only; actual W metadata/manifest is intentionally
  # not issued or claimed. All plan/reference/witness bytes are existing real.
  identity={'source_freeze_sha256':t_witness.FIXED_WITNESS_REFS['worker_source_freeze']['sha256'],'build_manifest_sha256':'b'*64,'package_sha256':'c'*64,'telemetry_layer_sha256':'d'*64};main={'synthetic_fixture_only':True}
  output={'role':'output','manifest_sha256':'synthetic-not-issued','manifest':identity,'functions':{1769:{'synthetic_memory':1769},10240:{'synthetic_memory':10240}}}
  qualification={'status':'PASSED_LOCAL_AUXILIARY_PREQUALIFICATION','shared_worker_identity':identity,'claims':{'bounded_digest_witness':True,'local_t_fixture_witness':True,'aws_t_tested':False,'aws_w_tested':False},'local_t_witness_chain':copy.deepcopy(t_witness.FIXED_WITNESS_REFS),'scope':'LOCAL_FUNCTIONAL_W_AND_SYNTHETIC_T01_SHARED_SOURCE_ONLY','bootstrap_helper_memory_qualified':False,'evidence':list(t_witness.FIXED_WITNESS_REFS.values())}
  qp=root/'synthetic-qualification.json';qp.write_text(json.dumps(qualification));templates={t['template_id']:t for t in workloads['operator_templates']};cells={c['cell_id']:c for c in workloads['operator_cells']}
  manifest={'schema_version':1,'status':'QUALIFIED_AUXILIARY_T_ROLE','main_identity':main,'output_role_manifest_sha256':output['manifest_sha256'],'shared_worker_identity':identity,'scope':{'kind':'exact_operator_cells','cells':sorted(cells)},'workloads_sha256':bindings['workloads_sha256'],'qualification':{'path':qp.name,'sha256':sha(qp)},'cells':[dict(r,cell=cells[r['cell_id']],template=templates[cells[r['cell_id']]['template_id']]) for r in bindings['cells']]}
  return workloads,main,output,manifest
 def load(self,root,workloads,main,output,manifest):
  p=root/'synthetic-manifest.json';p.write_text(json.dumps(manifest));return roles.load_t_role(root,{'path':p.name,'sha256':sha(p)},workloads,main,output)
 def test_all_actual_28_references_and_112_plans_pass_exact_identity(self):
  with tempfile.TemporaryDirectory() as td:
   root=Path(td).resolve();w,main,out,m=self.fixture(root);result=self.load(root,w,main,out,m);self.assertEqual(len(result['cells']),112);self.assertEqual(len({r['reference']['path'] for r in result['cells'].values()}),28)
   for row in result['cells'].values():
    cell=row['cell'];ref=json.loads((root/row['reference']['path']).read_bytes());self.assertEqual(ref['identity'],f"{cell['template_id']}-SF{cell['scale_factor']}")
 def test_bare_template_wrong_sf_sql_digest_rejected_despite_valid_rehash(self):
  for field,value in (('identity','T01'),('identity','T01-SF10'),('scale_factor',10),('sql_sha256','wrong'),('digest',[])):
   with self.subTest(field=field,value=value),tempfile.TemporaryDirectory() as td:
    root=Path(td).resolve();w,main,out,m=self.fixture(root);row=m['cells'][0];p=root/row['reference']['path'];doc=json.loads(p.read_bytes());doc[field]=value;p.write_text(json.dumps(doc))
    for item in m['cells']:
     if item['reference']['path']==row['reference']['path']:item['reference']['sha256']=sha(p)
    with self.assertRaisesRegex(ValueError,'T_REFERENCE_BINDING_CHANGED'):self.load(root,w,main,out,m)
 def test_changed_plan_cell_or_execution_rejected(self):
  for field,value in (('query_executed',True),('sql_sha256','wrong')):
   with self.subTest(field=field),tempfile.TemporaryDirectory() as td:
    root=Path(td).resolve();w,main,out,m=self.fixture(root);row=m['cells'][0];p=root/row['preinvoke_plan']['path'];doc=json.loads(p.read_bytes());doc[field]=value;p.write_text(json.dumps(doc));row['preinvoke_plan']['sha256']=sha(p)
    with self.assertRaisesRegex(ValueError,'T_PLAN_BINDING_CHANGED'):self.load(root,w,main,out,m)
 def test_only_exact_predicate_changed_other_sources_identical(self):
  old=HERE.parent/'auxiliary-controller-renewal-v3/candidate';new=HERE/'candidate';s=(old/'auxiliary_roles.py').read_text();s=s.replace("reference.get('identity') == cell['template_id']","reference.get('identity') == f\"{cell['template_id']}-SF{cell['scale_factor']}\"");self.assertEqual(s,(new/'auxiliary_roles.py').read_text())
  for p in old.glob('*.py'):
   if p.name!='auxiliary_roles.py':self.assertEqual(p.read_bytes(),(new/p.name).read_bytes())
if __name__=='__main__':unittest.main()
