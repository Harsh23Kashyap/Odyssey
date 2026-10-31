import unittest,json,copy,hashlib,importlib.util
from pathlib import Path
from unittest.mock import patch
HERE=Path(__file__).resolve().parent;ROOT=HERE.parents[2]
s=importlib.util.spec_from_file_location('catalog_contract',HERE/'renewal_contract.py');c=importlib.util.module_from_spec(s);s.loader.exec_module(c)
class Catalog(unittest.TestCase):
 def plan(self):
  p=json.loads((ROOT/'evidence/qualification/calibration-canonical-contexts/actual-minimal-v6-1/plan.proposed.json').read_bytes())
  p['status']='ROOT_REVIEWED_EPOCH_CANONICAL_RENEWAL_PLAN' # IN-MEMORY TEST ONLY, NO APPROVAL
  for name in p['tool_refs']:
   f=HERE/name;p['tool_refs'][name]={'path':str(f.relative_to(ROOT)),'bytes':f.stat().st_size,'sha256':c.sha(f)}
  return p
 def test_actual68_consumer_inmemory_no_approval(self):
  p=self.plan();self.assertEqual(len(p['source_files']),68);self.assertIs(c.verify_plan(ROOT,p,require_promoted=True),p)
 def test_wrong_path_hash_size_contract(self):
  for field,value in [('active_path','evidence/qualification/foreign.json'),('candidate_sha256','0'*64),('candidate_bytes',7578)]:
   p=self.plan();row=p['source_files'][0];row[field]=value
   with self.assertRaises(ValueError):c.verify_subject_namespace(ROOT,p,row)
  p=self.plan();p['source_contract_references']['contract_ref']['sha256']='0'*64
  with self.assertRaises(ValueError):c.verify_subject_namespace(ROOT,p,p['source_files'][0])
 def test_changed_body_refused(self):
  p=self.plan()
  with patch.object(c,'sha',side_effect=lambda path:'0'*64 if str(path).endswith('/'+c.CATALOG_PATH) else hashlib.sha256(Path(path).read_bytes()).hexdigest()):
   with self.assertRaisesRegex(ValueError,'CATALOG_CHANGED'):c.verify_subject_namespace(ROOT,p,p['source_files'][0])
if __name__=='__main__':unittest.main()
