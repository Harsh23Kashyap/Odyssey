"""Purpose policy tests; no unavailablefutureapproval fabricated."""
import ast,unittest,json
from unittest.mock import patch
from pathlib import Path
import protocol as p
class Purpose(unittest.TestCase):
 def test_exact13_baseline_and_pending_scientific_gates(self):
  self.assertEqual(len(p.GATES),13);self.assertEqual(set(p.POST_REPAIR_GATES),{'calibration','platform-calibration','qualification'});self.assertFalse(set(p.GATES)&set(p.POST_REPAIR_GATES))
  root=Path(__file__).resolve().parents[3]
  with patch.object(p,'validate_projected_proof',return_value=None):plan,authority=p.source_authority(root,{'SYNTHETIC_SEAM_NO_ACTUAL_PROOF':True})
  self.assertEqual(len(plan['source_files']),78);self.assertEqual(len(plan['changed_paths'])+1,24);self.assertEqual(sum(r['before_ref']is None for r in plan['source_files']),3);self.assertEqual(authority['independent_source_review_ref']['sha256'],'48a0a0626ff7ff1851efe70cbae93b1f6848726a739ce461f309d586b19a7d09')
  deps=json.loads((root/p.COMPOSITION/'composition.json').read_bytes())['controller_only_dependency_refs'];self.assertEqual(len(deps),11)
  for d in deps:
   r=next(r for r in plan['source_files']if r['active_path']==d['path']);self.assertEqual(r['before_ref'],r['candidate_ref']);self.assertNotIn(d['path'],plan['changed_paths'])
 def test_core_and_original_source_recovery_preserved(self):
  h=Path(__file__).resolve().parent;old=h.with_name('granular-source-installation-tool-v4');self.assertEqual((h/'transaction_core.py').read_bytes(),(old/'transaction_core.py').read_bytes())
  def function(path):return ast.dump(next(n for n in ast.parse(path.read_text()).body if isinstance(n,ast.FunctionDef)and n.name=='validate_original_source_transaction'),include_attributes=False)
  self.assertEqual(function(h/'protocol.py'),function(old/'protocol.py'))

class RepairPurposeGuards(unittest.TestCase):
 def test_pending_scientific_gate_cannot_be_marked_passed(self):
  import tempfile
  with tempfile.TemporaryDirectory()as tmp:
   root=Path(tmp).resolve();v={'purpose':p.PURPOSE,'scientific_gate_waiver':False,'all_query_attempts_settled':True,'post_repair_gates':{n:'REQUIRES_POST_REPAIR_NATIVE_VALIDATION'for n in p.POST_REPAIR_GATES}};v['post_repair_gates']['qualification']='PASSED';f=root/'context.json';f.write_text(json.dumps(v))
   with self.assertRaisesRegex(ValueError,'PURPOSE_NOT_ADMISSION'):p.validate_context(root,'context.json',p.sha(f.read_bytes()))
 def test_exact_consumer_call_and_missing_duplicate_resolution_refuse(self):
  import tempfile
  with tempfile.TemporaryDirectory()as tmp:
   root=Path(tmp).resolve();helper=root/'helper.py';helper.write_text("def validate(root,row,dispatch):\n assert dispatch['attempt_id']==row['attempt_id']\n return {'kind':'PROVEN_NONEXECUTION_BEFORE_SEND','attempt_charged':True,'fixture_only':True}\n");plan={'source_files':[{'active_path':'python/presend_resolution.py','candidate_ref':p.core.reference(root,helper)}]};ledger=root/'evidence/raw/calibration.jsonl';ledger.parent.mkdir(parents=True);d={'record_type':'DISPATCH','attempt_id':'synthetic'};row={'record_type':'RESOLUTION','outcome':'PROVEN_NONEXECUTION_BEFORE_SEND','attempt_id':'synthetic'};ledger.write_text(json.dumps(d)+'\n'+json.dumps(row)+'\n');self.assertTrue(p.validate_repair_resolution(root,plan)['validated_proof_scope']['attempt_charged']);ledger.write_text(json.dumps(d)+'\n')
   with self.assertRaisesRegex(ValueError,'EXACT_SETTLED_REPAIR_RESOLUTION_REQUIRED'):p.validate_repair_resolution(root,plan)
   ledger.write_text(json.dumps(d)+'\n'+json.dumps(row)+'\n'+json.dumps(row)+'\n')
   with self.assertRaisesRegex(ValueError,'EXACT_SETTLED_REPAIR_RESOLUTION_REQUIRED'):p.validate_repair_resolution(root,plan)
