"""Synthetic review contract refs; no real approvals or fullproof."""
import copy,json,tempfile,unittest
from pathlib import Path
import bind,subjects
class Bind(unittest.TestCase):
 def test_genuine_shape_joins_and_wrong_pointer_parser_contract_refuse(self):
  with tempfile.TemporaryDirectory()as t:
   root=Path(t).resolve()
   def put(name,v):
    p=root/name;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(bind.canonical(v));return bind.ref(root,name)
   cr=put('candidate/contract.json',{'managed_source_hashes':{'python/a.py':'a'*64}});ir=put('packet/inventory.json',{})
   comp={'source_files':[{'active_path':'python/calibration_epoch_auditor_contract.json','candidate_ref':cr}],'controller_only_dependency_refs':[]}
   rr=put('evidence/qualification/review.json',{'status':bind.REVIEW_STATUS,'source_contract_ref':dict(cr,path='python/calibration_epoch_auditor_contract.json'),'managed_source_hashes':{'python/a.py':'a'*64},'controller_only_dependency_refs':[],'source_inventory_ref':ir});pr=put('evidence/qualification/pointer.json',{'review_ref':rr});parser={'schema':'FINITE_SOURCE_PARSER_REVIEW_V1','status':'GO_SOURCE_ONLY','findings':[],'test_result':{'exit_code':0},'candidate_inventory_sha256':ir['sha256'],'contract_sha256':cr['sha256'],'review_ref':rr,'pointer_ref':pr};xr=put('evidence/qualification/parser.json',parser)
   self.assertTrue(bind.validate_review(root,comp,rr,pr,xr,ir))
   for key,value in [('contract_sha256','0'*64),('status','PENDING'),('review_ref',{})]:
    wrong=dict(parser);wrong[key]=value;bad=put('evidence/qualification/badparser.json',wrong)
    with self.assertRaises(ValueError):bind.validate_review(root,comp,rr,pr,bad,ir)
 def test_bound_namespace_requires_rootcontained_no_traversal(self):
  for path in ('/tmp/bound','evidence/qualification/worker-role-timing-platform-bound-contexts/../escape','python/active.json'):
   with self.assertRaises(ValueError):subjects.configure_bound(path,'a'*64)
if __name__=='__main__':unittest.main()
