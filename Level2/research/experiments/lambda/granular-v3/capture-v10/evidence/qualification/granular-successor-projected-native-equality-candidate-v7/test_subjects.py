"""Actual main/inspection resolver on thin synthetic and real source-only refs."""
import ast,hashlib,json,tempfile,unittest
from pathlib import Path
import subjects
HERE=Path(__file__).resolve().parent;ROOT=HERE.parents[2]
class Subjects(unittest.TestCase):
 def fixture(self,root):
  def write(name,value):
   p=root/name;p.parent.mkdir(parents=True,exist_ok=True);raw=value if isinstance(value,bytes)else json.dumps(value,sort_keys=True).encode();p.write_bytes(raw);return dict(path=name,bytes=len(raw),sha256=hashlib.sha256(raw).hexdigest())
  rows=[]
  for n,logical in enumerate(subjects.LOGICAL):
   r=write('retained-old-packet/files/'+str(n),('fixture-source-'+str(n)).encode());rows.append(dict(active_path=logical,candidate_ref=r))
  cr=write('new-thin/composition.json',dict(source_files=rows));ir=write('new-thin/inventory.json',dict(files=[cr]));return dict(bundle_inventory_ref=ir,candidate_source_rows=[dict(expected_active_path=r['active_path'],candidate_ref=r['candidate_ref'])for r in rows])
 def test_thin_no_common_candidate_directory_same_main_resolver(self):
  with tempfile.TemporaryDirectory()as t:
   root=Path(t).resolve();plan=self.fixture(root);out=subjects.resolve_candidate_subject(root,plan);self.assertEqual(set(out),set(subjects.LOGICAL));self.assertFalse((root/'new-thin/candidate').exists());self.assertTrue(all(p.is_file()for p in out.values()))
  source=(HERE/'validate.py').read_text();self.assertIn('resolved=resolve_candidate_subject(ROOT,plan)',source)
  tree=ast.parse(source);loaded=[node.args[1]for node in ast.walk(tree)if isinstance(node,ast.Call)and isinstance(node.func,ast.Name)and node.func.id=='load'];self.assertTrue(loaded);self.assertTrue(all(isinstance(node,ast.Subscript)and isinstance(node.value,ast.Name)and node.value.id=='resolved'for node in loaded))
 def test_missing_swapped_and_body_tamper_refuse(self):
  for mode in ('missing','swapped','body'):
   with self.subTest(mode=mode),tempfile.TemporaryDirectory()as t:
    root=Path(t).resolve();plan=self.fixture(root)
    if mode=='missing':plan['candidate_source_rows'].pop()
    elif mode=='swapped':plan['candidate_source_rows'][0]['candidate_ref']=plan['candidate_source_rows'][1]['candidate_ref']
    else:(root/plan['candidate_source_rows'][0]['candidate_ref']['path']).write_bytes(b'tamper')
    with self.assertRaises(ValueError):subjects.resolve_candidate_subject(root,plan)
 def test_actual_bound_v6_subject_thin_paths_all_resolve(self):
  plan=subjects.load_bound(ROOT);out=subjects.resolve_candidate_subject(ROOT,plan);self.assertEqual(set(out),set(subjects.LOGICAL));self.assertFalse((ROOT/'evidence/qualification/granular-complete-controller-model-successor-v6/candidate/python/presend_resolution.py').exists());self.assertIn('successor-v5',str(out['python/presend_resolution.py']))
if __name__=='__main__':unittest.main()
