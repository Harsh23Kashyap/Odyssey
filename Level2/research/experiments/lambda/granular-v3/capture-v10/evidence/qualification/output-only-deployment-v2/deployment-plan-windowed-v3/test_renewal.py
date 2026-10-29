import sys
sys.dont_write_bytecode=True
import importlib.util,json,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
HERE=Path(__file__).resolve().parent;ROOT=HERE.parents[3]
spec=importlib.util.spec_from_file_location('windowed_issuer',HERE/'output_role_deployment.py');m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
class Test(unittest.TestCase):
 def test_exact_actual_metadata_pins_and_no_main_identity_drift(self):
  self.assertEqual(m.PIN['worker_elf'],'77c88b976c0a032bb0cc7386863eb18ac4a33b9ca18f08bb80f94b9791f65564');self.assertEqual(m.PIN['main_package'],'8c5f42192fa57cb3315b9f027ca2a239bd6ae3eaf01c09c0f9ad3b2a2f6a20ea');self.assertEqual(m.sha(ROOT/m.LINUX_REL/'summary.json'),m.LINUX_SUMMARY_SHA);self.assertEqual(m.sha(ROOT/m.LINUX_REL/'run-plan-binding.json'),m.LINUX_BINDING_SHA)
 def fixture(self,root):
  evidence=root/m.LINUX_REL;evidence.mkdir(parents=True)
  for name in ('summary.json','run-plan-binding.json'):(evidence/name).write_bytes((ROOT/m.LINUX_REL/name).read_bytes())
  (evidence.parent/'artifact-hashes.tsv').write_text(''.join(m.sha(evidence/n)+'  ./result/'+n+'\n' for n in ('summary.json','run-plan-binding.json')))
  review=root/'review.json';review.write_text(json.dumps({'status':'OUTPUT_ROLE_LOCAL_LINUX_REVIEW_PASSED','summary_sha256':m.sha(evidence/'summary.json'),'run_plan_binding_sha256':m.sha(evidence/'run-plan-binding.json'),'source_freeze_sha256':m.PIN['source_freeze'],'package_sha256':m.PIN['package'],'worker_elf_sha256':m.PIN['worker_elf'],'deployed_execution':'NOT_EXERCISED'}))
  plan=root/'plan.json';plan.write_bytes((ROOT/m.FIXTURE_PLAN_REL).read_bytes());return evidence,review,{'fixture_plan_path':plan}
 def test_real_linux_validator_on_isolated_metadata_fixture(self):
  with tempfile.TemporaryDirectory() as td:
   root=Path(td).resolve();e,r,d=self.fixture(root);
   with patch.object(m,'LINUX_HASH_LIST_SHA',m.sha(e.parent/'artifact-hashes.tsv')):proof=m._linux_proof(root,e,r,d);self.assertEqual(proof['deployed_execution'],'NOT_EXERCISED')
   value=json.loads((e/'summary.json').read_bytes());value['telemetry_event_count']=21;(e/'summary.json').write_text(json.dumps(value))
   with self.assertRaisesRegex(ValueError,'EXACT_SAFEIDS'):m._linux_proof(root,e,r,d)
 def test_root_producer_validates_outer_list_before_create_only_attestation(self):
  with tempfile.TemporaryDirectory() as td:
   root=Path(td).resolve();e,r,d=self.fixture(root);dest=root/'evidence/qualification/output-only-deployment-v2/deployment-plan-windowed-v3/root-review.json';dest.parent.mkdir(parents=True)
   with patch.object(m,'load_output_inputs',return_value=d),patch.object(m,'LINUX_HASH_LIST_SHA',m.sha(e.parent/'artifact-hashes.tsv')):
    review=m.prepare_linux_review(root,e,dest);self.assertEqual(review['artifact_hash_list_sha256'],m.sha(e.parent/'artifact-hashes.tsv'))
    with self.assertRaises(ValueError):m.prepare_linux_review(root,e,dest)
    (e/'run-plan-binding.json').write_text('{}')
    with self.assertRaises(ValueError):m.prepare_linux_review(root,e,dest.with_name('bad.json'))
   self.assertFalse(dest.with_name('bad.json').exists())
  with self.assertRaisesRegex(ValueError,'REVIEW_REQUIRED_FOR_ISSUANCE'):m.issue_qualification(Path('/synthetic'),None,None,None,None)
 def test_twenty_two_events_and_isolation_semantics_not_only_hash(self):
  with tempfile.TemporaryDirectory() as td:
   root=Path(td).resolve();e,r,d=self.fixture(root);value=json.loads((e/'summary.json').read_bytes());value['trace_isolation']='not verified';(e/'summary.json').write_text(json.dumps(value));review=json.loads(r.read_bytes());review['summary_sha256']=m.sha(e/'summary.json');r.write_text(json.dumps(review))
   with patch.object(m,'LINUX_SUMMARY_SHA',m.sha(e/'summary.json')),patch.object(m,'LINUX_HASH_LIST_SHA',m.sha(e.parent/'artifact-hashes.tsv')):
    with self.assertRaisesRegex(ValueError,'SUMMARY_NOT_QUALIFIED'):m._linux_proof(root,e,r,d)
if __name__=='__main__':unittest.main()
