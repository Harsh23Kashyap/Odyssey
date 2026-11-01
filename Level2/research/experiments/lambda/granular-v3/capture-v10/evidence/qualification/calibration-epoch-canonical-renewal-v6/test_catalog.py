"""Future exactcontract metadata fixture, not actual newcanonical approval."""
import copy,importlib.util,json,tempfile,unittest
from pathlib import Path
HERE=Path(__file__).resolve().parent;ROOT=HERE.parents[2]
s=importlib.util.spec_from_file_location('catalog_successor',HERE/'renewal_contract.py');c=importlib.util.module_from_spec(s);s.loader.exec_module(c)
class Catalog(unittest.TestCase):
 def fixture(self,root):
  catalog=root/c.CATALOG_PATH;catalog.parent.mkdir(parents=True);catalog.write_bytes((ROOT/c.CATALOG_PATH).read_bytes());contract=root/'python/calibration_epoch_auditor_contract.json';contract.parent.mkdir();contract.write_bytes((ROOT/'evidence/qualification/worker-role-projection-source-transition-candidate-v1/candidate/python/calibration_epoch_auditor_contract.json').read_bytes())
  reference={'path':str(contract.relative_to(root)),'bytes':contract.stat().st_size,'sha256':c.sha(contract)};row={'active_path':c.CATALOG_PATH,'candidate_bytes':7577,'candidate_sha256':c.CATALOG_SHA}
  return {'source_contract_references':{'contract_ref':reference}},row
 def test_exact_actual_candidate_contract_catalog_positive_and_mutation_refuse(self):
  with tempfile.TemporaryDirectory()as t:
   root=Path(t).resolve();plan,row=self.fixture(root);c.verify_subject_namespace(root,plan,row)
   for name,value in [('active_path','evidence/qualification/foreign.json'),('candidate_bytes',7578),('candidate_sha256','0'*64)]:
    bad=dict(row);bad[name]=value
    with self.assertRaises(ValueError):c.verify_subject_namespace(root,plan,bad)
   (root/c.CATALOG_PATH).write_bytes(b'changed')
   with self.assertRaises(ValueError):c.verify_subject_namespace(root,plan,row)
if __name__=='__main__':unittest.main()
