"""Actual frozen source subjects only; projected-proof seam explicitly absent."""
import ast,json,unittest
from pathlib import Path
from unittest.mock import patch
import protocol as p
class FinalSubjects(unittest.TestCase):
 def test_actual_66_beforeimages_21operations_actual_reviews(self):
  root=Path(__file__).resolve().parents[3];candidate=json.loads((root/p.COMPOSITION/'composition.json').read_bytes());rows=candidate['source_files'];self.assertEqual(len(rows),66);changed=[x for x in rows if x['before_ref']is None or x['before_ref']['sha256']!=x['candidate_ref']['sha256']];self.assertEqual(len(changed),20);self.assertEqual(sum(x['before_ref']is None for x in rows),2)
  for row in rows:
   p.core.checked(root,row['candidate_ref'])
   if row['before_ref']is not None:p.core.checked(root,row['before_ref'])
  with patch.object(p,'validate_projected_proof',return_value=None):plan,authority=p.source_authority(root,{'TEST_ONLY_NO_ACTUAL_PROOF':True})
  self.assertEqual(len(plan['source_files']),66);self.assertEqual(len(plan['changed_paths'])+1,21);self.assertEqual(authority['independent_source_review_ref']['sha256'],'234e17a92e66a68c4d29794a93648f67449c206dfe89cf84f51f98782370ee6a');self.assertEqual(authority['staged_pointer_ref']['sha256'],'d3b8438035b4369636161b267f4f5f014db81c67c97b6d58f1fd81b36f5963c0')
 def test_complete_resume_source_verifier_and_core_preserved(self):
  here=Path(__file__).resolve().parent;old=here.with_name('granular-source-installation-tool-v2')
  def function(path,name):return ast.dump(next(x for x in ast.parse(path.read_text()).body if isinstance(x,ast.FunctionDef) and x.name==name),include_attributes=False)
  self.assertEqual(function(here/'protocol.py','validate_original_source_transaction'),function(old/'protocol.py','validate_original_source_transaction'));self.assertEqual((here/'transaction_core.py').read_bytes(),(old/'transaction_core.py').read_bytes())
if __name__=='__main__':unittest.main()
