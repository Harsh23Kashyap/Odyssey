"""Actual main/inspection resolver on thin synthetic and real source-only refs."""
import ast,hashlib,json,tempfile,unittest
from pathlib import Path
import subjects
from unittest.mock import patch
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
   root=Path(t).resolve();plan=self.fixture(root);
   with patch.object(subjects,'resolve_composition',return_value={'source_files':[{'active_path':r['expected_active_path'],'candidate_ref':r['candidate_ref']}for r in plan['candidate_source_rows']]}):out=subjects.resolve_candidate_subject(root,plan)
   self.assertEqual(set(out),set(subjects.LOGICAL));self.assertFalse((root/'new-thin/candidate').exists());self.assertTrue(all(p.is_file()for p in out.values()))
  source=(HERE/'validate.py').read_text();self.assertIn('resolved=resolve_candidate_subject(ROOT,plan)',source)
  tree=ast.parse(source);loaded=[node.args[1]for node in ast.walk(tree)if isinstance(node,ast.Call)and isinstance(node.func,ast.Name)and node.func.id=='load'];self.assertTrue(loaded);self.assertTrue(all(isinstance(node,ast.Subscript)and isinstance(node.value,ast.Name)and node.value.id=='resolved'for node in loaded))
 def test_missing_internal_logical_ref_refuses(self):
  with tempfile.TemporaryDirectory()as t:
   root=Path(t).resolve();plan=self.fixture(root)
   with patch.object(subjects,'resolve_composition',return_value={'source_files':[]}):
    with self.assertRaises(KeyError):subjects.resolve_candidate_subject(root,plan)
if __name__=='__main__':unittest.main()
