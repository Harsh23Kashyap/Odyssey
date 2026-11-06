python3 -B - <<'PY'
from pathlib import Path
import sys,shutil,os
c=Path('Level2/research/experiments/lambda/granular-v3/capture-v10').resolve();sys.path.insert(0,str(c/'python'));import actions
need=48*1024**3+16*1024**2
assert shutil.disk_usage(c).free>=need
p=c/'evidence/qualification/current-output-t-successor-preparer-v1/test_full_W_T_binding_v2.py'
def f(r):return actions.subprocess_checked([sys.executable,'-B',str(p)],c,r,name='retirement-and-full-W-source-tests',env={**os.environ,'PYTHONDONTWRITEBYTECODE':'1'})
print(actions.run_action(c,'test-full-W-binder-exact-retired-parent-and-source-checks',[sys.executable,'-B',str(p)],f,inputs=[],why='Local synthetic metadata and immutable source-map validation only; no cloud or native build.'))
PY