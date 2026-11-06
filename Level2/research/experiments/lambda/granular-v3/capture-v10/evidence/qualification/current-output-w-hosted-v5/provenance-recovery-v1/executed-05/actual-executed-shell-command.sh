cat >/tmp/add_complete_w_binder_test.py <<'PY'
from pathlib import Path
import sys,os,shutil
C=Path('Level2/research/experiments/lambda/granular-v3/capture-v10').resolve();sys.path.insert(0,str(C/'python'));import actions
Q=C/'evidence/qualification/current-output-w-complete-qualification-v1'
s='''import importlib.util,json,tempfile,unittest
from pathlib import Path
HERE=Path(__file__).resolve().parent;ROOT=HERE.parents[2];T=ROOT/'evidence/qualification/current-output-t-successor-preparer-v1'
def load(name,p):
 s=importlib.util.spec_from_file_location(name,p);m=importlib.util.module_from_spec(s);s.loader.exec_module(m);return m
m=load('complete_W_metadata_binder',HERE/'bind_actual_complete_W_v1.py');fixtures=load('full_W_metadata_fixtures',T/'test_full_W_T_binding_v2.py')
class ActualBinder(unittest.TestCase):
 def test_synthetic_metadata_executes_complete_validator_and_outputs_only_unapproved_review(self):
  with tempfile.TemporaryDirectory(prefix='_synthetic-complete-W-',dir=HERE)as td:
   root=Path(td);data,*_=fixtures.FullW().fixture(root);shared=fixtures.m
   for filename in ('run.json','artifact.json','handoff.json','jobs.json'):
    p=data/filename;d=json.loads(p.read_bytes())
    if filename=='run.json':d.update(id=int(shared.W_RUN),head_sha=shared.W_HEAD)
    if filename=='artifact.json':d['name']='current-output-w-build-'+shared.W_RUN;d['workflow_run']['id']=int(shared.W_RUN)
    if filename=='handoff.json':d.update(run_id=shared.W_RUN,head_sha=shared.W_HEAD,root_review_sha256=shared.W_REVIEW)
    if filename=='jobs.json':d['jobs'][0]['id']=128008370931
    p.write_bytes(shared.enc(d))
   c=m.main(ROOT,data,root/'bound');self.assertEqual(c['status'],'ACTUAL_SUCCESSFUL_FULL_W_BUILD_BOUND');self.assertIsNone(c['original_parent_run_conclusion']);self.assertEqual(c['original_build_job_id'],128008370931);self.assertFalse(c['retirement_observation']['combined_success_synthesized']);review=json.loads((root/'bound/root-qualification-review-DRAFT.json').read_bytes());self.assertEqual(review['status'],'DRAFT_NOT_APPROVED');self.assertEqual(review['files'],[]);self.assertIsNone(review['reviewed_by'])
 def test_missing_actual_metadata_refuses_without_output(self):
  with tempfile.TemporaryDirectory(prefix='_synthetic-complete-W-',dir=HERE)as td:
   p=Path(td);(p/'empty').mkdir()
   with self.assertRaises(ValueError):m.main(ROOT,p/'empty',p/'bound')
   self.assertFalse((p/'bound').exists())
if __name__=='__main__':unittest.main()
'''
def create(r):(Q/'test_bind_complete_W_v1.py').write_text(s);return {'synthetic_tests_only':True}
print(actions.run_action(C,'prepare-complete-W-metadata-binder-public-entrypoint-regressions',['prepare'],create,inputs=[],why='Exercise actual complete validator through new binder with explicitly synthetic metadata; no qualification claim.'))
assert shutil.disk_usage(C).free>=48*1024**3+16*1024**2
def test(r):
 for name,p in [('full-W-binding',C/'evidence/qualification/current-output-t-successor-preparer-v1/test_full_W_T_binding_v2.py'),('qualifier',Q/'test_complete_W_qualification_v1.py'),('binder-entrypoint',Q/'test_bind_complete_W_v1.py')]:actions.subprocess_checked([sys.executable,'-B',str(p)],C,r,name=name,env={**os.environ,'PYTHONDONTWRITEBYTECODE':'1'})
 return {'tests':19,'cloud_calls':0,'native_builds':0,'actual_future_artifact_assumed':False}
print(actions.run_action(C,'final-complete-W-qualification-only-focused-validation',['python','three-suites'],test,inputs=[],why='Final exact candidates; synthetic retired-parent behavior and source/preservation/resource controls.'))
PY
python3 -B /tmp/add_complete_w_binder_test.py