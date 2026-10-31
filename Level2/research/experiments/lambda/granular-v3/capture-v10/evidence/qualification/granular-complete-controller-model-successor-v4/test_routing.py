import ast,hashlib,importlib.util,json,sys,tempfile,unittest
from pathlib import Path
HERE=Path(__file__).resolve().parent;ROOT=HERE.parents[2];CANDIDATE=HERE/'candidate/python'
spec=importlib.util.spec_from_file_location('output_fixture_contract',CANDIDATE/'output_fixture_contract.py');m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
class Routing(unittest.TestCase):
 def test_actual_catalog_exact_hash(self):
  self.assertEqual(m.archived_catalog_source_paths(ROOT),[ROOT/m.ARCHIVED_CATALOG_RELATIVE]);self.assertFalse((ROOT/'config/output-fixture-catalog.json').exists())
 def test_role_bound_catalog_and_mutation_negatives(self):
  with tempfile.TemporaryDirectory() as t:
   root=Path(t).resolve();dest=root/m.ARCHIVED_CATALOG_RELATIVE;dest.parent.mkdir(parents=True);dest.write_bytes((ROOT/m.ARCHIVED_CATALOG_RELATIVE).read_bytes());rolepath=root/m.ROLE_MANIFEST_RELATIVE;rolepath.parent.mkdir(parents=True,exist_ok=True)
   role={'role':'output','status':'QUALIFIED_OUTPUT_ONLY','fixture_catalog_path':m.ARCHIVED_CATALOG_RELATIVE,'fixture_catalog_sha256':m.ARCHIVED_CATALOG_SHA256};rolepath.write_text(json.dumps(role));h=m.sha256(rolepath)
   self.assertEqual(m.catalog_for_role(root,h),dest)
   with self.assertRaisesRegex(ValueError,'MANIFEST_CHANGED'):m.catalog_for_role(root,'0'*64)
   role['fixture_catalog_path']='config/output-fixture-catalog.json';rolepath.write_text(json.dumps(role))
   with self.assertRaisesRegex(ValueError,'NOT_PINNED'):m.catalog_for_role(root,m.sha256(rolepath))
   dest.write_bytes(b'changed')
   with self.assertRaisesRegex(ValueError,'CHANGED'):m.archived_catalog_source_paths(root)
 def test_catalog_symlink_rejected(self):
  with tempfile.TemporaryDirectory() as t:
   root=Path(t);dest=root/m.ARCHIVED_CATALOG_RELATIVE;dest.parent.mkdir(parents=True);dest.symlink_to(ROOT/m.ARCHIVED_CATALOG_RELATIVE)
   with self.assertRaisesRegex(ValueError,'SYMLINK'):m.archived_catalog_source_paths(root)
 def test_descriptor_existing_guards_retained(self):
  old=ast.parse((ROOT/'python/output_fixture_contract.py').read_text());new=ast.parse((CANDIDATE/'output_fixture_contract.py').read_text());a=next(n for n in old.body if isinstance(n,ast.FunctionDef) and n.name=='descriptor_for');b=next(n for n in new.body if isinstance(n,ast.FunctionDef) and n.name=='descriptor_for');a.args=b.args;a.body[1]=b.body[1];self.assertEqual(ast.dump(a),ast.dump(b))
 def test_classifier_exact_catalog_only(self):
  tree=ast.parse((CANDIDATE/'campaign.py').read_text());fn=next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=='requires_worker_rebuild');env={'Path':Path};old=sys.modules.get('output_fixture_contract');sys.modules['output_fixture_contract']=m
  try:
   exec(compile(ast.Module(body=[fn],type_ignores=[]),'classifier','exec'),env)
   with tempfile.TemporaryDirectory() as t:
    root=Path(t).resolve();dest=root/m.ARCHIVED_CATALOG_RELATIVE;dest.parent.mkdir(parents=True);dest.write_bytes((ROOT/m.ARCHIVED_CATALOG_RELATIVE).read_bytes());self.assertFalse(env['requires_worker_rebuild'](root,dest))
    for name in ('src/new.rs','config/other.json','config/output-fixture-catalog.json','vendor/new.rs'):self.assertTrue(env['requires_worker_rebuild'](root,root/name))
  finally:
   if old is None:sys.modules.pop('output_fixture_contract',None)
   else:sys.modules['output_fixture_contract']=old
if __name__=='__main__':unittest.main()
