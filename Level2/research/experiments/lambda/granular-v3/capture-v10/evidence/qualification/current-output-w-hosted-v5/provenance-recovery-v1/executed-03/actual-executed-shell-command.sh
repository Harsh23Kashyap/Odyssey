cat >/tmp/test_complete_w_prep.py <<'PY'
from pathlib import Path
import sys,os,shutil,hashlib,json
C=Path('Level2/research/experiments/lambda/granular-v3/capture-v10').resolve();sys.path.insert(0,str(C/'python'));import actions
Q=C/'evidence/qualification/current-output-w-complete-qualification-v1'
def prepare(r):
 old=C/'evidence/qualification/current-output-w-qualification-reuse-v1/test_qualify_existing_W_v2.py';s=old.read_text().replace("qualify_existing_W_v2.py","qualify_complete_W_v1.py").replace('CURRENT_W_BUILD_ARCHIVE_','CURRENT_COMPLETE_W_ARCHIVE_');s=s.replace("{'archive_s3_key':'foreign-key'}","{'artifact':{'id':999},'archive_s3_key':'foreign-key'}")
 needle="self.assertNotIn('PYTHONPATH=/source/python',cmd);";s=s.replace(needle,"self.assertIn('/tmp:rw,nosuid,nodev,size=2g',cmd);self.assertIn('--memory=2g',cmd);self.assertIn('--memory-swap=2g',cmd);self.assertIn('--cpus=2',cmd);self.assertIn('--pids-limit=96',cmd);"+needle)
 (Q/'test_complete_W_qualification_v1.py').write_text(s)
 return {'files_created':1,'no_execution':True}
print(actions.run_action(C,'prepare-complete-W-qualification-regression-tests',['prepare-tests'],prepare,inputs=[],why='Reuse proven preservation/source mount tests; assert hard 2 GiB hosting controls.'))
assert shutil.disk_usage(C).free>=48*1024**3+16*1024**2
def tests(r):
 for name,p in [('full-W-binding',C/'evidence/qualification/current-output-t-successor-preparer-v1/test_full_W_T_binding_v2.py'),('complete-W-qualification',Q/'test_complete_W_qualification_v1.py')]:actions.subprocess_checked([sys.executable,'-B',str(p)],C,r,name=name,env={**os.environ,'PYTHONDONTWRITEBYTECODE':'1'})
 return {'suite_files':2,'cloud_calls':0,'native_builds':0}
print(actions.run_action(C,'test-complete-W-qualification-and-retired-native-parent',['python','two-focused-suites'],tests,inputs=[],why='Bounded offline synthetic regressions with actual immutable source map; no Docker/cloud.'))
PY
python3 -B /tmp/test_complete_w_prep.py