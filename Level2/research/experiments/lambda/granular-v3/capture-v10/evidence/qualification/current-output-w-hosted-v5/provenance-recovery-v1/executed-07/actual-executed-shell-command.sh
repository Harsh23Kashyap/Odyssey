python3 -B - <<'PY'
from pathlib import Path
import sys,os,shutil
C=Path('Level2/research/experiments/lambda/granular-v3/capture-v10').resolve();sys.path.insert(0,str(C/'python'));import actions
D=C/'evidence/qualification/current-output-w-hosted-v4/run-42251752090-failure'
def f(r):
 assert shutil.disk_usage(C).free>=48*1024**3
 D.mkdir(exist_ok=True)
 for name,args in [('jobs',['gh','api','repos/Harsh23Kashyap/Odyssey/actions/runs/42251752090/jobs?per_page=100']),('artifacts',['gh','api','repos/Harsh23Kashyap/Odyssey/actions/runs/42251752090/artifacts?per_page=100']),('failed-log',['gh','run','view','42251752090','--repo','Harsh23Kashyap/Odyssey','--log-failed'])]:
  actions.subprocess_checked(args,C,r,name=name,env={**os.environ,'GH_PAGER':'cat','PAGER':'cat'})
  p=r/(name+'.stdout.log');assert p.stat().st_size<=16*1024**2;(D/(name+'.txt')).write_bytes(p.read_bytes())
 return {'directory':str(D.relative_to(C)),'github_read_only':True,'lambda_calls':0}
print(actions.run_action(C,'read-failed-current-W-build-official-metadata-and-bounded-logs',['gh','run','view','42251752090','--log-failed'],f,inputs=[],why='Read-only diagnosis of actual native test failure; no rebuild or cloud mutation.'))
PY