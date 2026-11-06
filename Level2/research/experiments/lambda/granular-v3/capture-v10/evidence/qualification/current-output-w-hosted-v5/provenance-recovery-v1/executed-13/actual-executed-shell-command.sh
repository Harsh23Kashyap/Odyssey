python3 -B - <<'PY'
from pathlib import Path
import sys,os
C=Path('Level2/research/experiments/lambda/granular-v3/capture-v10').resolve();sys.path.insert(0,str(C/'python'));import actions
p=C/'evidence/qualification/current-output-w-hosted-v5/test_W_v5_repair.py'
def f(r):actions.subprocess_checked([sys.executable,'-B',str(p)],C,r,name='six-W-v5-tests',env={**os.environ,'PYTHONDONTWRITEBYTECODE':'1'});return {'tests':6,'bounded_repair_exception':True,'native_or_cloud_calls':0}
print(actions.run_action(C,'test-six-bounded-W-v5-source-repair-regressions',[sys.executable,'-B',str(p)],f,inputs=[],why='Root-authorized tiny offline repair below floor; only small fixture JSON temporary writes, no full tree/native build/download.'))
PY