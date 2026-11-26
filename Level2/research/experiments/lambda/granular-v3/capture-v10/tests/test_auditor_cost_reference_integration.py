from pathlib import Path
import sys,tempfile,shutil,json,unittest,importlib.util
ROOT=Path(__file__).resolve().parents[1];STAGE=ROOT/'python'
sys.path.insert(0,str(STAGE))
import archive_auditor_session as client
spec=importlib.util.spec_from_file_location('fixtures',ROOT/'tests/test_archive_auditor_session.py');mod=importlib.util.module_from_spec(spec);spec.loader.exec_module(mod)
REF=json.loads((STAGE/'auditor_job_cost_reference.json').read_bytes())
class IntegratedReferenceTests(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.root=Path(self.tmp.name);(self.root/'python').mkdir();shutil.copyfile(STAGE/'auditor_job_cost_reference.json',self.root/'python/auditor_job_cost_reference.json');self.binding=mod.binding();self.binding.update(REF['auditor'])
 def make(self,**kwargs):return client.SessionClient(self.root,mod.MemoryS3(),object(),self.binding,session_budget_path=self.root/'sessions.jsonl',**kwargs)
 def manifest(self,b,n):return {'observation':{'bytes':b-n+1},'chunks':[{'bytes':1} for _ in range(n-1)]}
 def test_real_client_uses_reference_with_cold_and_domain_guards(self):
  c=self.make();m=self.manifest(300000000,216);self.assertEqual(c._estimated_job_seconds(m),600);self.assertTrue(c._job_fits_fresh_session(m));c._record_job_sample(50,m);self.assertLess(c._estimated_job_seconds(m),600)
  with self.assertRaisesRegex(ValueError,'DOMAIN'):c._job_fits_fresh_session(self.manifest(REF['reference_bytes']+1,1))
 def test_real_client_observation_keeps_full_duration(self):
  c=self.make();m=self.manifest(REF['reference_bytes'],REF['reference_objects']);c._record_job_sample(300,m);self.assertEqual(c._estimated_job_seconds(m),1800);self.assertFalse(c._job_fits_fresh_session(m))
 def test_reference_missing_or_modified_refuses_client_construction(self):
  p=self.root/'python/auditor_job_cost_reference.json';p.write_bytes(p.read_bytes()+b' ')
  with self.assertRaisesRegex(ValueError,'DIGEST'):self.make()
  p.unlink()
  with self.assertRaisesRegex(ValueError,'PATH'):self.make()
 def test_reference_symlink_refuses_client_construction(self):
  p=self.root/'python/auditor_job_cost_reference.json';p.unlink();p.symlink_to(STAGE.resolve()/'auditor_job_cost_reference.json')
  with self.assertRaisesRegex(ValueError,'PATH'):self.make()
 def test_foreign_live_binding_and_policy_refused(self):
  self.binding['source_sha256']='f'*64
  with self.assertRaisesRegex(ValueError,'AUDITOR_MISMATCH'):self.make()
  self.binding.update(REF['auditor'])
  with self.assertRaisesRegex(ValueError,'POLICY_OVERRIDE'):self.make(cold_job_estimate_seconds=300)
 def test_pending_manifest_enters_normal_client_and_still_stops_on_slow_upper(self):
  c=self.make();m=self.manifest(171826355,295);self.assertEqual(c._estimated_job_seconds(m),600);self.assertTrue(c._job_fits_fresh_session(m));c._record_job_sample(300,m);self.assertFalse(c._job_fits_fresh_session(m))
if __name__=='__main__':unittest.main(verbosity=2)
