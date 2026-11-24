"""Continue two local qualification steps after this exact live collector succeeds."""
import json
import os
from pathlib import Path
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[2]
CASE = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / 'python'))
import actions
import campaign

COLLECTOR_PID = 49271
COLLECTOR_ACTION = 'f3b8ab6902db4c1bb548292a12667eea'
FREEZE = '864fc19e4a666607f949fe0ff45b51801eff016526f3e037e279068a22ecf9c1'


def main():
    started = ROOT / 'evidence/actions' / COLLECTOR_ACTION / 'started.json'
    value = json.loads(started.read_bytes())
    if value['operation'] != 'platform' or value['argv'][-3:] != ['platform', '--block', 'overhead']:
        raise RuntimeError('EXACT_COLLECTOR_START_CHANGED')
    print(json.dumps({'state': 'WAITING_FOR_EXACT_LIVE_COLLECTOR',
                      'collector_action': COLLECTOR_ACTION, 'collector_pid': COLLECTOR_PID}), flush=True)
    while True:
        try:
            os.kill(COLLECTOR_PID, 0)
        except ProcessLookupError:
            break
        time.sleep(5)
    terminal = ROOT / 'evidence/actions' / COLLECTOR_ACTION / 'terminal.json'
    receipt = json.loads(terminal.read_bytes())
    if receipt['status'] != 'SUCCEEDED' or receipt['result'].get('platform_gate_eligible') is not True:
        raise RuntimeError('EXACT_COLLECTOR_DID_NOT_PASS_PLATFORM_ADMISSION')
    gate = campaign.require_gate(ROOT, 'platform-overhead')
    if (gate['receipt_path'] != terminal.relative_to(ROOT).as_posix()
            or gate['receipt_sha256'] != actions.digest(terminal)
            or actions.digest(ROOT / 'evidence/source/freeze.json') != FREEZE):
        raise RuntimeError('EXACT_COLLECTOR_GATE_OR_FROZEN_SOURCE_CHANGED')
    steps = [
        ('apply-completed-overhead-revalidation-v1.log',
         [sys.executable, str(CASE / 'refresh_completed_overhead.py'), '--apply']),
        ('instrumentation-qualification-v2.log',
         [sys.executable, 'python/campaign.py', 'qualification', '--auxiliary-role-manifest',
          'evidence/qualification/auxiliary-controller-integration-v1/auxiliary-t-role.json']),
    ]
    for log_name, command in steps:
        print(json.dumps({'state': 'RUNNING_LOCAL_STEP', 'argv': command}), flush=True)
        with (CASE / log_name).open('xb') as log:
            subprocess.run(command, cwd=ROOT, stdout=log, stderr=subprocess.STDOUT, check=True)
    gate = campaign.require_gate(ROOT, 'qualification')
    print(json.dumps({'state': 'QUALIFICATION_GATE_VERIFIED', 'gate': gate,
                      'query_invoked': False, 'automatic_retry': False}), flush=True)


if __name__ == '__main__':
    main()
