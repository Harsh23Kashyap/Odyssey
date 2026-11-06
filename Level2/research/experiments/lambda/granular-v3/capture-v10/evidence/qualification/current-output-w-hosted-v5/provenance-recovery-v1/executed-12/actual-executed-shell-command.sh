cat >/tmp/prepare_W_v5_tests.py <<'PY'
from pathlib import Path
import sys
C=Path('Level2/research/experiments/lambda/granular-v3/capture-v10').resolve();sys.path.insert(0,str(C/'python'));import actions
N=C/'evidence/qualification/current-output-w-hosted-v5'
s='''import ast,copy,hashlib,importlib.util,json,tempfile,unittest
from pathlib import Path
HERE=Path(__file__).resolve().parent;ROOT=HERE.parents[2]
s=importlib.util.spec_from_file_location('W5',HERE/'hosted_w_driver_v5.py');m=importlib.util.module_from_spec(s);s.loader.exec_module(m)
class Repair(unittest.TestCase):
 def setUp(self):self.c=json.loads((HERE/'inputs-v5.json').read_bytes())
 def test_old_recipe_missing_JSONs_refuses_before_any_download(self):
  old=json.loads((ROOT/'evidence/qualification/current-output-w-hosted-v4/inputs-v4.json').read_bytes())
  with self.assertRaisesRegex(m.Refused,'MISSING_COMPILE_TIME_INPUT:testdata/output-fixture/W1000.json'):m.verify_overlay_include_closure(ROOT,old)
 def test_new_real_overlay_all_literal_include_bytes_have_manifest_rows(self):
  checked=m.verify_overlay_include_closure(ROOT,self.c);self.assertGreaterEqual(len(checked),10);self.assertEqual({r['target']for r in checked if r['target'].endswith('.json')},{'testdata/output-fixture/W1000.json','testdata/output-fixture/W10000.json','testdata/output-fixture/W100000.json'})
 def test_real_six_additions_materialize_exact_original_bytes_and_modes(self):
  with tempfile.TemporaryDirectory(prefix='_tiny-v5-',dir=HERE)as td:
   dest=Path(td);m.apply_source_additions(ROOT,dest,self.c);self.assertEqual(len(list(dest.rglob('*.json'))),6)
   for rel,row in self.c['source_additions'].items():p=dest/rel;self.assertEqual(p.read_bytes(),m.pin(ROOT,row).read_bytes());self.assertEqual(p.stat().st_mode&0o777,0o644)
 def test_materialized_include_guard_refuses_missing_and_accepts_actual_reference_files(self):
  with tempfile.TemporaryDirectory(prefix='_tiny-v5-',dir=HERE)as td:
   dest=Path(td);(dest/'src').mkdir();(dest/'src/check.rs').write_text('const X: &[u8] = include_bytes!("../testdata/output-fixture/W1000.json");')
   with self.assertRaisesRegex(m.Refused,'MISSING_MATERIALIZED_COMPILE_TIME_INPUT'):m.verify_materialized_include_closure(dest)
   m.apply_source_additions(ROOT,dest,self.c);self.assertEqual(len(m.verify_materialized_include_closure(dest)),1)
 def test_Rust_unchanged_tests_precede_worker_and_ELF_retention_precedes_packaging(self):
  old=json.loads((ROOT/'evidence/qualification/current-output-w-hosted-v4/inputs-v4.json').read_bytes());self.assertEqual(old['approved_native_override_shas'],self.c['approved_native_override_shas']);self.assertEqual(old['source_overrides'],self.c['source_overrides']);text=(HERE/'hosted_w_driver_v5.py').read_text();fn=next(n for n in ast.parse(text).body if isinstance(n,ast.FunctionDef)and n.name=='execute_build');assignment=next(n for n in fn.body if isinstance(n,ast.Assign)and any(isinstance(t,ast.Name)and t.id=='commands'for t in n.targets));items=assignment.value.elts;self.assertEqual([next(v.value for k,v in zip(n.keys,n.values)if k.value=='name')for n in items[:2]],['bootstrap-request-native-preflight-regressions','focused-release-rust-tests']);self.assertIsInstance(items[2],ast.Subscript);self.assertLess(text.index("results/'compiled-bootstrap'"),text.index("with zipfile.ZipFile(workerzip"));self.assertIn('size=2g',text);self.assertIn('--memory=2g',text);self.assertIn('--memory-swap=2g',text);self.assertNotIn('/tmp:rw,nosuid,nodev,size=96m',text)
 def test_all_recursive_contract_refs_covered_by_both_sparse_checkouts(self):
  text=(HERE/'workflow-candidate-v1.yml').read_text();segments=text.split('sparse-checkout: |')[1:];self.assertEqual(len(segments),2);prefix='Level2/research/experiments/lambda/granular-v3/capture-v10/';refs=[]
  def walk(x):
   if isinstance(x,dict):
    if {'path','bytes','sha256'}<=x.keys():refs.append(x);return
    for v in x.values():walk(v)
   elif isinstance(x,list):
    for v in x:walk(v)
  walk({k:v for k,v in self.c.items()if k!='fixture_source_refs'})
  for row in refs:
   m.pin(ROOT,row)
   for segment in segments:
    patterns=[l.strip()[1:]for l in segment.splitlines()if l.strip().startswith('/')];path=prefix+row['path'];self.assertTrue(any(path==p or(p.endswith('/')and path.startswith(p))for p in patterns),row['path'])
if __name__=='__main__':unittest.main()
'''
def f(r):(N/'test_W_v5_repair.py').write_text(s);return {'tests_prepared':6,'executed':False}
print(actions.run_action(C,'prepare-six-W-v5-static-and-real-fixture-materialization-regressions',['prepare-tests'],f,inputs=[],why='Small repair metadata only; actual tests wait until disk floor restored.'))
PY
python3 -B /tmp/prepare_W_v5_tests.py