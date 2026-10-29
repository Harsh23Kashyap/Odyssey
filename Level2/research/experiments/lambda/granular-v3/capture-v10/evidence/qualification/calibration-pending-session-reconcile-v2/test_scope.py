import sys
sys.dont_write_bytecode=True
import ast,copy,hashlib,importlib.util,io,json,shutil,tempfile,unittest
from contextlib import ExitStack
from pathlib import Path
from unittest.mock import patch
HERE=Path(__file__).resolve().parent;ROOT=HERE.parents[2]
s=importlib.util.spec_from_file_location('expired_original_session_reviewed',HERE/'reconcile_terminal_sessions.py');m=importlib.util.module_from_spec(s);s.loader.exec_module(m)
def write_rows(p,rows):p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(b''.join(m.canonical(v)+b'\n' for v in rows))
class Tests(unittest.TestCase):
 def fixture(self,r):
  data=m.read_jsonl(ROOT/'evidence/raw/calibration.jsonl');ids={m.ALLOWED_PENDING_ATTEMPT,*[x[1] for x in m.TARGET_JOBS]};rows=[v for v in data if v.get('attempt_id') in ids];write_rows(r/'evidence/raw/calibration.jsonl',rows)
  for rel in [m.ALLOWED_REQUEST_REL,m.ALLOWED_ERROR_REL,m.OBSERVED_END_REL,*[f['path'] for v in json.loads((HERE/'settled-job-inputs.json').read_bytes())['jobs'] for f in v['files']]]:
   p=r/rel;p.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(ROOT/rel,p)
  bind=r/'python/archive_auditor_binding.json';bind.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(ROOT/'python/archive_auditor_binding.json',bind)
  ds=next(x for x in m.read_jsonl(m.ANALYSIS_LEDGER) if x.get('record_type')=='DISPATCH' and x.get('attempt_id')==m.TARGET_SESSION_ID)
  a=r/'analysis.jsonl';j=r/'jobs.jsonl';b=r/'budget.jsonl';write_rows(a,[ds]);jobs=[x for x in m.read_jsonl(m.JOB_REGISTRY) if x['session_id']==m.TARGET_SESSION_ID];write_rows(j,jobs);write_rows(b,jobs)
  (r/'evidence/locks').mkdir();(r/'evidence/locks/campaign.lock').touch();(r/'evidence/locks/shared-dispatch-budget.lock').touch();(r/'evidence/raw/reserve.jsonl').write_text('MUST NOT BE READ')
  cfg={'campaign_id':m.CAMPAIGN_ID,'blocks':{'calibration':{},'reserve':{}},'related_campaign_roots':[]}
  stack=ExitStack()
  for k,v in {'ROOT':r,'ANALYSIS_LEDGER':a,'JOB_REGISTRY':j,'JOB_LEDGER':b,'BINDING_PATH':bind}.items():stack.enter_context(patch.object(m,k,v))
  return cfg,stack,rows,j,b
 def test_exact_scope_preserves_pending_and_binds_three_archives(self):
  with tempfile.TemporaryDirectory() as td:
   r=Path(td).resolve();cfg,stack,rows,j,b=self.fixture(r)
   before=(r/'evidence/raw/calibration.jsonl').read_bytes()
   with stack:
    p=m.collect_plan(r,cfg);self.assertEqual(p['session_ids'],[m.TARGET_SESSION_ID]);self.assertEqual(p['job_counts'],{m.TARGET_SESSION_ID:3});self.assertEqual(p['pending_worker_dispatch_ids'],['calibration:'+m.ALLOWED_PENDING_ATTEMPT]);self.assertFalse(p['allowed_pending_worker']['execution_or_nonexecution_proven']);self.assertEqual(p['observed_end_status'],'EXPIRED_INSUFFICIENT_JOB_HEADROOM')
    review={**p,'schema_version':1,'status':'ROOT_REVIEWED_AUDITOR_SESSION_RECONCILIATION','main_campaign_admitted':False};q=r/'review.json';q.write_bytes(m.canonical(review));m._validate_review(q,p)
   self.assertEqual((r/'evidence/raw/calibration.jsonl').read_bytes(),before)
 def test_tamper_extra_pending_or_job_and_new_http_evidence_refuse(self):
  for variant in ('request','error','archive','outcome','extra-pending','crossed-job','saved-http','end'):
   with self.subTest(variant=variant),tempfile.TemporaryDirectory() as td:
    r=Path(td).resolve();cfg,stack,rows,j,b=self.fixture(r)
    if variant in ('request','error','end'):
     rel={'request':m.ALLOWED_REQUEST_REL,'error':m.ALLOWED_ERROR_REL,'end':m.OBSERVED_END_REL}[variant];(r/rel).write_text('{}')
    elif variant=='archive':
     ref=json.loads((HERE/'settled-job-inputs.json').read_bytes())['jobs'][0]['files'][-1];(r/ref['path']).write_text('{}')
    elif variant=='outcome':
     rows[1]['synthetic_mutation']=True;write_rows(r/'evidence/raw/calibration.jsonl',rows)
    elif variant=='extra-pending':write_rows(r/'evidence/raw/calibration.jsonl',rows+[{'record_type':'DISPATCH','attempt_id':'foreign'}])
    elif variant=='crossed-job':
     jobs=m.read_jsonl(j);jobs[0]['attempt_id']=m.ALLOWED_PENDING_ATTEMPT;write_rows(j,jobs);write_rows(b,jobs)
    elif variant=='saved-http':(r/m.ALLOWED_REQUEST_REL).with_name('invoke-metadata.json').write_text('{}')
    with stack,self.assertRaises(m.ReconciliationError):m.collect_plan(r,cfg)
 def test_exact_expired_reason_only_never_closed_completed(self):
  end=json.loads((ROOT/m.OBSERVED_END_REL).read_bytes());binding={'code_sha256':end['auditor_code_sha256'],'session_runtime_source_sha256':end['session_source_sha256']};start={'session_id':m.TARGET_SESSION_ID,'auditor_code_sha256':binding['code_sha256'],'session_source_sha256':binding['session_runtime_source_sha256']}
  m.validate_exact_expired_counts(start,end,m.TARGET_SESSION_ID,3,binding)
  for key,value in [('status','CLOSED'),('status','TIMED_OUT'),('jobs_succeeded',2),('jobs_failed',1),('next_job_number',4),('session_id','foreign')]:
   v=copy.deepcopy(end);v[key]=value
   with self.subTest(key=key,value=value),self.assertRaises(m.ReconciliationError):m.validate_exact_expired_counts(start,v,m.TARGET_SESSION_ID,3,binding)
 def test_fullget_validator_preserved_except_declared_terminal_semantics(self):
  old=ast.parse((ROOT/'evidence/qualification/pending-worker-session-reconcile-v1/reconcile_terminal_sessions.py').read_text());new=ast.parse((HERE/'reconcile_terminal_sessions.py').read_text());fn=lambda t,n:next(x for x in t.body if isinstance(x,ast.FunctionDef) and x.name==n)
  self.assertEqual(ast.dump(fn(old,'_download_json')),ast.dump(fn(new,'_download_json')))
  class Normalize(ast.NodeTransformer):
   def visit_If(self,n):
    if 'ORIGINAL_EXPIRED_END_BYTES_CHANGED' in ast.dump(n):return None
    return self.generic_visit(n)
   def visit_Name(self,n):
    if n.id=='validate_exact_expired_counts':n.id='validate_closed_counts'
    return n
   def visit_Dict(self,n):
    self.generic_visit(n);items=[(k,v) for k,v in zip(n.keys,n.values) if not(isinstance(k,ast.Constant) and k.value in ('session_end_status','session_end_closed','job_integrity_status'))];n.keys=[k for k,v in items];n.values=[v for k,v in items]
    for k,v in zip(n.keys,n.values):
     if isinstance(k,ast.Constant) and k.value=='terminal_status' and isinstance(v,ast.Constant) and v.value=='PARTIAL':v.value='COMPLETED'
    return n
  normalized=Normalize().visit(copy.deepcopy(fn(new,'_validate_successful_session')))
  self.assertEqual(ast.dump(fn(old,'_validate_successful_session')),ast.dump(normalized))
  text=(HERE/'reconcile_terminal_sessions.py').read_text();self.assertIn('admission._record_terminal(row["session_id"], "OUTCOME", "PARTIAL", path)',text);self.assertNotIn('"CLOSED"',text)
if __name__=='__main__':unittest.main()
