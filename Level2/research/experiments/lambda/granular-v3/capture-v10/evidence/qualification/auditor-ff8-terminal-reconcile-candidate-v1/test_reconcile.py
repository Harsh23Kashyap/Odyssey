import ast,copy,importlib.util,io,json,tempfile,unittest
from pathlib import Path
H=Path(__file__).resolve().parent
s=importlib.util.spec_from_file_location('ff8_source',H/'reconcile_terminal_sessions.py');m=importlib.util.module_from_spec(s);s.loader.exec_module(m)
class Reconcile(unittest.TestCase):
 def test_exact_two_assignments_no_other_target(self):
  jobs=[{'job_number':n,'attempt_id':a,'manifest_sha256':sha}for n,a,sha in m.TARGET_JOBS]
  m.validate_target_session_jobs([m.TARGET_SESSION_ID],{m.TARGET_SESSION_ID:jobs})
  for v in [jobs[:1],jobs+jobs[:1],list(reversed(jobs)),[dict(jobs[0],manifest_sha256='0'*64),jobs[1]]]:
   with self.assertRaises(m.ReconciliationError):m.validate_target_session_jobs([m.TARGET_SESSION_ID],{m.TARGET_SESSION_ID:v})
 def test_no_pending_worker_allowed(self):
  self.assertEqual(m.validate_allowed_pending_worker(Path('/unused'),{},[])['pending_worker_dispatch_count'],0)
  with self.assertRaises(m.ReconciliationError):m.validate_allowed_pending_worker(Path('/unused'),{},['calibration:any'])
 def test_actual_end_exact_expired_not_closed(self):
  end=json.loads((m.ROOT/m.OBSERVED_END_REL).read_bytes());self.assertEqual(m.sha_bytes((m.ROOT/m.OBSERVED_END_REL).read_bytes()),m.OBSERVED_END_SHA256)
  binding={'code_sha256':end['auditor_code_sha256'],'session_runtime_source_sha256':end['session_source_sha256']};start={'session_id':m.TARGET_SESSION_ID,'auditor_code_sha256':binding['code_sha256'],'session_source_sha256':binding['session_runtime_source_sha256']}
  m.validate_exact_expired_counts(start,end,m.TARGET_SESSION_ID,2,binding)
  for key,value in [('status','CLOSED'),('next_job_number',3),('jobs_failed',1),('session_id','other'),('auditor_code_sha256','0'*64)]:
   bad=dict(end,**{key:value})
   with self.assertRaises(m.ReconciliationError):m.validate_exact_expired_counts(start,bad,m.TARGET_SESSION_ID,2,binding)
 def test_exact_manifest_and_preserved_validators(self):
  raw=(H/'settled-job-inputs.json').read_bytes();self.assertEqual(m.sha_bytes(raw),m.JOB_INPUTS_SHA256);doc=json.loads(raw);self.assertIsNone(doc['pending_worker']);self.assertEqual(len(doc['jobs']),2)
  old=m.ROOT/'evidence/qualification/calibration-pending-session-reconcile-v2/reconcile_terminal_sessions.py'
  def functions(p):return {x.name:ast.dump(x,include_attributes=False)for x in ast.parse(p.read_text()).body if isinstance(x,ast.FunctionDef)}
  a,b=functions(old),functions(H/'reconcile_terminal_sessions.py')
  for name in a:
   if name not in ['validate_allowed_pending_worker','validate_target_session_jobs','collect_plan','_validate_successful_session','main']:self.assertEqual(a[name],b[name],name)
 def test_download_preserves_original_bytes_and_caps(self):
  class S3:
   def get_object(self,**kw):return {'ContentLength':len(raw),'Body':io.BytesIO(raw),'VersionId':'v1','ResponseMetadata':{'RequestId':'synthetic'}}
  raw=b'{"original":  1}\n'
  with tempfile.TemporaryDirectory()as t:
   old=m.ROOT;m.ROOT=Path(t)
   try:
    dst=m.ROOT/'object.json';value,proof=m._download_json(S3(),'b','k',dst,cap=100,budget={'bytes':0});self.assertEqual(dst.read_bytes(),raw);self.assertEqual(proof['sha256'],m.sha_bytes(raw));self.assertEqual(proof['verification'],'DOWNLOADED_FULL_OBJECT_SHA256')
    with self.assertRaises(m.ReconciliationError):m._download_json(S3(),'b','k',m.ROOT/'other',cap=2,budget={'bytes':0})
    self.assertFalse((m.ROOT/'other').exists())
   finally:m.ROOT=old
 def test_review_binding_and_charge_semantics_unchanged(self):
  source=(H/'reconcile_terminal_sessions.py').read_text();self.assertIn('_record_terminal(row["session_id"], "OUTCOME", "PARTIAL", path)',source);self.assertNotIn('client.invoke(',source);self.assertIn('final_plan != plan',source);self.assertIn('ALL_TWO_ORIGINAL_JOBS_VERIFIED_COMPLETE',source)
if __name__=='__main__':unittest.main()
