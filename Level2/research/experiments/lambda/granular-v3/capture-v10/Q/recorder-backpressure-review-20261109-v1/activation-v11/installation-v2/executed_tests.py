from pathlib import Path
import json,datetime,subprocess,sys,hashlib
cap=Path('/Users/harshkashyap/Projects/Research/University of Edinburgh/Level2/research/experiments/lambda/granular-v3/capture-v10');out=cap/'Q/recorder-backpressure-review-20261109-v1/activation-v11/installation-v2';now=lambda:datetime.datetime.now(datetime.timezone.utc).isoformat();cmd=[sys.executable,'-m','unittest','discover','-s','tests','-v']
(out/'tests-STARTED.json').write_text(json.dumps({'started_utc':now(),'cwd':str(cap),'command':cmd,'scope':'Full Python test discovery, real installed module origins'},indent=2)+'\n')
import os
env=dict(os.environ);env['PYTHONPATH']=str(cap/'python')+os.pathsep+str(cap/'tests')
with (out/'tests.log').open('xb') as log:result=subprocess.run(cmd,cwd=cap,env=env,stdout=log,stderr=subprocess.STDOUT)
b=(out/'tests.log').read_bytes();(out/'tests-result.json').write_text(json.dumps({'finished_utc':now(),'exit_code':result.returncode,'status':'PASS' if result.returncode==0 else 'FAIL','log_sha256':hashlib.sha256(b).hexdigest(),'log_bytes':len(b),'query_invoked_by_runner':False},indent=2)+'\n');print(b.decode()[-6500:]);sys.exit(result.returncode)
