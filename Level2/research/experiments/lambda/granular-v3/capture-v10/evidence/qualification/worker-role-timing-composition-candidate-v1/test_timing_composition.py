import ast,hashlib,json,unittest
from pathlib import Path
from unittest.mock import patch
import install_context,subjects
from test_authority_join import Authority
H=Path(__file__).resolve().parent;R=H.parents[2];OLD=H.with_name('worker-role-projection-pipeline-candidate-v2')
class Combined(unittest.TestCase):
 def test_full_source_exact_patch_and_pins(self):
  c=json.loads((H/'composition.json').read_bytes());rows={r['active_path']:r for r in c['source_files']};old=json.loads((OLD/'composition.json').read_bytes());oldrows={r['active_path']:r for r in old['source_files']}
  self.assertEqual(len(c['source_files']),78);self.assertEqual(len(c['changed_paths']),5)
  before=(R/'python/controller.py').read_text();actual=(H/'candidate/python/controller.py').read_text();diff=(H.with_name('controller-precache-timing-candidate-v2')/'EXACT-DIFF.patch').read_text().splitlines(keepends=True)[3:];a=''.join(x[1:]for x in diff if x.startswith((' ','-')));b=''.join(x[1:]for x in diff if x.startswith((' ','+')));self.assertEqual(before.replace(a,b),actual)
  bt=ast.parse(before);at=ast.parse(actual)
  for tree in (bt,at):tree.body=[n for n in tree.body if not(isinstance(n,ast.FunctionDef)and n.name=='execute_attempt')]
  self.assertEqual(ast.dump(bt),ast.dump(at))
  pins=json.loads((R/rows['python/model_production_adapter/runtime/adapter-pins.json']['candidate_ref']['path']).read_bytes());self.assertEqual(pins['python/controller.py'],hashlib.sha256(actual.encode()).hexdigest())
  contract=json.loads((R/rows['python/calibration_epoch_auditor_contract.json']['candidate_ref']['path']).read_bytes());self.assertEqual(len(contract['managed_source_hashes']),64)
  for name,digest in contract['managed_source_hashes'].items():self.assertEqual(rows[name]['candidate_ref']['sha256'],digest)
  for name,row in rows.items():
   self.assertEqual(row['before_ref'],oldrows[name]['before_ref'])
   if name not in ('python/controller.py','python/model_production_adapter/runtime/adapter-pins.json','python/calibration_epoch_auditor_contract.json'):self.assertEqual(row,oldrows[name])
 def test_engine_guard_and_projection_unchanged(self):
  for name in ('guard.py','projection.py'):self.assertEqual((H/name).read_bytes(),(OLD/name).read_bytes())
 def test_real_six_operation_authority_positive_and_old_arity_refusal(self):
  import tempfile
  with tempfile.TemporaryDirectory()as t:
   root=Path(t).resolve();here,cr,plan,put=Authority().fixture(root)
   # Positive strict resolver uses fixture reviews, never actual future authority.
   with patch.object(subjects,'HERE',here),patch.object(subjects,'COMPOSITION_SHA',cr['sha256']),patch.object(install_context,'configure_bound'),patch.object(install_context,'load_bound',return_value=plan),patch.object(install_context.run_proof,'descriptor',return_value={'action_terminal_ref':{}}),patch.object(install_context,'checked',return_value=b'{"action_terminal_ref":{}}'):
    _,rows=install_context.authority(root,'fixture','a'*64,{})
    self.assertEqual(len(rows),6);self.assertEqual(len({r['target']for r in rows}),6)
    plan['changed_source_rows']=plan['changed_source_rows'][:3]
    with self.assertRaises(ValueError):install_context.authority(root,'fixture','a'*64,{})
