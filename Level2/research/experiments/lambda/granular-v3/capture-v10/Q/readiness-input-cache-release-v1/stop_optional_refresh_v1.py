"""Stop only the root's redundant slow readback; keep its incomplete evidence."""
import json
import os
import signal
import subprocess
from pathlib import Path
from datetime import datetime, timezone

folder = Path.cwd()/'Q/readiness-input-cache-release-v1/fresh-full-get-v1'
pid = 93262
command = subprocess.check_output(['ps','-p',str(pid),'-o','command='],text=True).strip()
assert command.endswith('-B Q/readiness-input-cache-release-v1/refresh_six_remote_bodies_v1.py')
assert not (folder/'terminal.json').exists()
assert (folder/'00-started.json').exists() and not (folder/'00-verified.json').exists()
receipt = {'status':'ROOT_CANCELLED_OPTIONAL_REDUNDANT_REFRESH_INCOMPLETE_NOT_REUSABLE',
    'utc':datetime.now(timezone.utc).isoformat(),'pid':pid,'signal':'SIGTERM',
    'reason':'A process-specific nettop snapshot showed about 30.6 MB received after roughly three minutes. A fresh full readback is optional; existing complete full-GET preservation proofs remain the required recovery basis. Do not replace or upgrade them with this incomplete refresh.',
    'completed_object_count':0,'get_dispatch_intents':1,'body_bytes_verified':None,
    'query_invoked':False,'lambda_invoked':False,'reserve_access':False}
with (folder/'root-cancellation-intent.json').open('x') as out:
    json.dump(receipt,out,sort_keys=True,indent=2);out.write('\n');out.flush();os.fsync(out.fileno())
os.kill(pid,signal.SIGTERM)
print('OPTIONAL_REFRESH_SIGTERM_SENT_TO_EXACT_OWN_PROCESS')
