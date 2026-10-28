import ast
import hashlib
import importlib.util
import sys
import unittest
from pathlib import Path

sys.dont_write_bytecode=True
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE/'candidate'))
import auxiliary_roles as roles
import worker_roles

def function(path,name):
 tree=ast.parse(path.read_text());return next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name==name)
def dump(node):return ast.dump(node,include_attributes=False)

class Integration(unittest.TestCase):
 def test_strict_w_module_byte_identical(self):
  self.assertEqual((HERE/'original/worker_roles.py').read_bytes(),(HERE/'candidate/worker_roles.py').read_bytes())
 def test_request_only_declared_package_selection_delta(self):
  old=function(HERE/'original/controller.py','build_request');new=function(HERE/'candidate/controller.py','build_request')
  # Restore precisely the declared native-package identity expression and
  # require every other request-building AST node to remain identical.
  for i,node in enumerate(new.body):
   if isinstance(node,ast.Assign) and any(isinstance(t,ast.Name) and t.id=='selected_build' for t in node.targets):
    new.body[i]=next(n for n in old.body if isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id=='selected_build' for t in n.targets))
  self.assertEqual(dump(old),dump(new))
 def test_w_and_nonaux_real_original_selector_parity(self):
  workloads={'operator_cells':[{'cell_id':'T01','memory_mb':1769}], 'output_cells':[{'cell_id':'W','format':'arrow','row_count':1,'scale_factor':1,'memory_mb':1769,'target_partitions':1}]}
  main={1769:{'package_sha256':'main'}}
  q={'cell_id':'Q','memory_mb':1769};self.assertEqual(roles.select_auxiliary_role('discovery',q,workloads,main,None,None,worker_roles.select_worker_role),worker_roles.select_worker_role(q,workloads,main,None))
  w=workloads['output_cells'][0];output={'role':'output','manifest_sha256':'wmanifest','manifest':{'package_sha256':'bounded','source_freeze_sha256':'source','build_manifest_sha256':'build'},'catalog':{'W':{'cell_id':'W','fixture_id':'f'}},'fixture_catalog':{'f':{'fixture':'strict'}},'functions':{1769:{'package_sha256':'bounded'}}}
  self.assertEqual(roles.select_auxiliary_role('auxiliary',w,workloads,main,output,None,worker_roles.select_worker_role),worker_roles.select_worker_role(w,workloads,main,output))
 def test_fresh_runtime_validation_and_deployment_exact_alias(self):
  s=(HERE/'candidate/controller.py').read_text()
  self.assertIn("if output_role is not None:",s)
  self.assertIn("validate_function(actual, expected, output_package_sha)",s)
  self.assertIn("role_bindings = role_selections",s)
  self.assertIn("role=worker_selection['role']",s)
  self.assertIn("role_binding.get('role') not in ('output', 'auxiliary_t')",s)
if __name__=='__main__':unittest.main()
