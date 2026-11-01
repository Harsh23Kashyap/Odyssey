"""Finite projection semantics only; never executes source closure/native proof."""
import ast,hashlib,json,unittest
from pathlib import Path
from projection import *
HERE=Path(__file__).resolve().parent;ROOT=HERE.parents[2]
PLAN=HERE/'composition.json'
class Projection(unittest.TestCase):
 def test_all64_actual_candidate_rows_and_new_modules_applied(self):
  comp=json.loads(PLAN.read_bytes());plan={'candidate_source_rows':[{'expected_active_path':r['active_path'],'candidate_ref':r['candidate_ref']}for r in comp['source_files']],'genuine_pointer_ref':{'sha256':'synthetic-pointer'},'genuine_source_review_ref':{'path':'evidence/qualification/synthetic-review.json','sha256':'synthetic-review'},'new_paths':[],'changed_source_rows':[r for r in comp['source_files']if r['active_path']in comp['changed_paths']]};current={'src/lib.rs':'rust','vendor/x':'vendor'}
  for row in plan['candidate_source_rows']:
   ref=row['candidate_ref'];raw=(ROOT/ref['path']).read_bytes();self.assertEqual(hashlib.sha256(raw).hexdigest(),ref['sha256']);self.assertEqual(len(raw),ref['bytes'])
  result=apply_overrides(current,plan['candidate_source_rows'],plan['genuine_pointer_ref'],plan['genuine_source_review_ref'],policy_path='python/archive_auditor_binding.json');self.assertEqual(result['src/lib.rs'],'rust');self.assertEqual(result['vendor/x'],'vendor')
  for name in plan['new_paths']:self.assertIn(name,result)
  self.assertEqual(len(plan['new_paths']),0);self.assertEqual(len(plan['changed_source_rows']),3)
 def test_exact_future_review_only_not_blanket_evidence_exception(self):
  future={'path':'evidence/qualification/exact.json','sha256':'bound'};source={future['path']:'bound','evidence/qualification/unrelated.rs':'changed','src/lib.rs':'rust'};out=native_map(ROOT,source,lambda root,path:True,future_review=future);self.assertEqual(out,{'evidence/qualification/unrelated.rs':'changed','src/lib.rs':'rust'})
  source[future['path']]='tampered'
  with self.assertRaisesRegex(ValueError,'FUTURE_REVIEW_SOURCE_HASH_CHANGED'):native_map(ROOT,source,lambda *x:True,future_review=future)
 def test_exact443_is_present_in_actual_candidate_historical_authority(self):
  plan=json.loads(PLAN.read_bytes());plan['candidate_source_rows']=[{'expected_active_path':x['active_path'],'candidate_ref':x['candidate_ref']}for x in plan['source_files']];ref=plan['historical_review_ref'];raw=(ROOT/ref['path']).read_bytes();self.assertEqual(len(raw),14014);self.assertEqual(hashlib.sha256(raw).hexdigest(),ref['sha256']);admission=next(r['candidate_ref'] for r in plan['candidate_source_rows'] if r['expected_active_path']=='python/calibration_epoch_admission.py');source=(ROOT/admission['path']).read_text();self.assertIn(repr(ref['sha256']),source);self.assertIn(repr(ref['path']),source)
 def test_fresh_current_old_and_end_validations_are_retained(self):
  source=(HERE/'validate.py').read_text();ast.parse(source)
  for snippet in ('archive.verify_sources(ROOT)','for pass_number in (1,2):','controller._source_map_from_freeze','runtime.archived_source_map','candidate_bytes(plan)==candidate_before','verify_review(plan)==(review_ref,pointer_ref)','ref(ROOT/r[\'path\'])==r','locked_entry(ROOT,main)'):
   self.assertIn(snippet,source)
  self.assertNotIn('controller.digest =',source);self.assertNotIn('hashlib.sha256 =',source)
if __name__=='__main__':unittest.main()
class ThinV5(unittest.TestCase):
 def test_all78_refs_three_changes_and_eleven_finite_dependencies(self):
  comp=json.loads(PLAN.read_bytes());self.assertEqual(len(comp['source_files']),78);self.assertEqual(len(comp['changed_paths']),3);self.assertEqual(comp['managed_count'],64);self.assertEqual(len(comp['controller_only_dependency_refs']),11)
  rows={x['active_path']:x['candidate_ref']for x in comp['source_files']};deps={x['path']:x['sha256']for x in comp['controller_only_dependency_refs']};self.assertTrue(set(deps)<=set(rows))
  for r in comp['source_files']:
   if r['active_path']not in comp['changed_paths']:self.assertEqual(r['before_ref'],r['candidate_ref'])
 def test_source_guard_core_unchanged_and_fresh_dependency_body_checks_present(self):
  old=ROOT/'evidence/qualification/granular-successor-projected-native-equality-candidate-v4/guard.py';self.assertEqual((HERE/'guard.py').read_bytes(),old.read_bytes());self.assertIn('presend.source_paths(ROOT)',(HERE/'validate.py').read_text())
