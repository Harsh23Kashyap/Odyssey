"""Run ordinary admission commands only after all refreshed gates validate."""
import os
from pathlib import Path
import subprocess
import sys
ROOT = Path(__file__).resolve().parents[2]
CASE = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT/'python'))
from campaign import require_gate
for name in ('verify-local','freeze-source','build','readiness','stress','calibration','faults',
             'platform-readiness','platform-calibration','platform-faults'):
    require_gate(ROOT,name)
for command in ('forecast','input-heads','deploy'):
    with (CASE/(command+'-on-disposition-v1.log')).open('x') as log:
        result=subprocess.run(['/usr/bin/sandbox-exec','-f',str(ROOT/'Q/settled-recorder-loss-fe924b59-v1/capture-reserve-deny.sb'),
            sys.executable,'python/campaign.py',command],cwd=ROOT,stdout=log,stderr=subprocess.STDOUT)
    print(command,'exit',result.returncode,flush=True)
    if result.returncode:sys.exit(result.returncode)
