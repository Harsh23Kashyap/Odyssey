"""Run ordinary local gates in order; stop at first failure, never dispatch."""
from pathlib import Path
import datetime
import json
import os
import subprocess
import sys

Q = Path(__file__).resolve().parent
CAP = Q.parents[1]
OUT = Q / 'ordinary-local-transition-v1'
OUT.mkdir(exist_ok=False)
now = lambda: datetime.datetime.now(datetime.timezone.utc).isoformat()
steps = [('prepare', ['prepare']), ('references', ['references']),
         ('verify-local', ['verify-local', '--reuse-identical-native-tests']),
         ('freeze-source', ['freeze-source']),
         ('build', ['build', '--reuse-qualified-runtime99-controller'])]
start = {'schema_version': 1, 'campaign_id': 'lambda-granular-v3-capture-r10',
         'status': 'STARTED', 'started_utc': now(), 'cwd': str(CAP),
         'steps': steps, 'scope': 'Local ordinary gated transition only. No deploy, admission, model fit or query dispatch.'}
(OUT / 'STARTED.json').write_text(json.dumps(start, indent=2) + '\n')
results = []
for name, flags in steps:
    argv = [sys.executable, 'python/campaign.py', *flags]
    receipt = {'command': argv, 'cwd': str(CAP), 'started_utc': now()}
    (OUT / (name + '-STARTED.json')).write_text(json.dumps(receipt, indent=2) + '\n')
    with (OUT / (name + '.stdout.log')).open('xb') as stdout, (OUT / (name + '.stderr.log')).open('xb') as stderr:
        completed = subprocess.run(argv, cwd=CAP, stdout=stdout, stderr=stderr)
    receipt.update(finished_utc=now(), exit_code=completed.returncode)
    (OUT / (name + '-result.json')).write_text(json.dumps(receipt, indent=2) + '\n')
    results.append(receipt)
    if completed.returncode:
        break
result = {'schema_version': 1, 'campaign_id': 'lambda-granular-v3-capture-r10',
          'status': 'ORDINARY_LOCAL_TRANSITION_PASSED_NOT_ADMITTED' if len(results) == len(steps) and all(r['exit_code'] == 0 for r in results) else 'STOPPED_ON_LOCAL_STEP_FAILURE',
          'finished_utc': now(), 'steps': results, 'query_invoked': False,
          'deployment_authorized': False, 'campaign_admission': False}
(OUT / 'result.json').write_text(json.dumps(result, indent=2) + '\n')
print(json.dumps(result))
sys.exit(0 if result['status'].startswith('ORDINARY_') else 1)
