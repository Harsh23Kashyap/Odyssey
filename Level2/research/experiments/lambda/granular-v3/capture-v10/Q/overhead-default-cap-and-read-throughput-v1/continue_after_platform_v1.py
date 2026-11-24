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

COLLECTOR_PID = 79932
COLLECTOR_ACTION = '32432a0c9f54439ca06f8418d12193d2'
FREEZE = '9aed699533bcebb03eddc23882dc15e2a907e762defdfdf9d748969437721d92'


def main():
    started = ROOT / 'evidence/actions' / COLLECTOR_ACTION / 'started.json'
    value = json.loads(started.read_bytes())
    if value['operation'] != 'platform' or value['argv'][-3:] != ['platform', '--block', 'overhead']:
        raise RuntimeError('EXACT_COLLECTOR_START_CHANGED')
    if actions.digest(ROOT / 'evidence/source/freeze.json') != FREEZE:
        raise RuntimeError('EXPECTED_CURRENT_SOURCE_CHANGED_BEFORE_WAIT')
    print(json.dumps({'state': 'WAITING_FOR_EXACT_LIVE_COLLECTOR',
                      'collector_action': COLLECTOR_ACTION, 'collector_pid': COLLECTOR_PID}), flush=True)
    terminal = ROOT / 'evidence/actions' / COLLECTOR_ACTION / 'terminal.json'
    while not terminal.is_file():
        try:
            os.kill(COLLECTOR_PID, 0)
        except ProcessLookupError:
            raise RuntimeError('COLLECTOR_EXITED_WITHOUT_TERMINAL_RECEIPT')
        time.sleep(5)
    receipt = json.loads(terminal.read_bytes())
    if receipt['status'] != 'SUCCEEDED' or receipt['result'].get('platform_gate_eligible') is not True:
        raise RuntimeError('EXACT_COLLECTOR_DID_NOT_PASS_PLATFORM_ADMISSION')
    # A terminal action receipt precedes the normal CLI gate write. Wait only
    # for that exact gate, without inferring success from a process or file count.
    gate_path = ROOT / 'evidence/gates/platform-overhead.json'
    for _ in range(12):
        candidate = json.loads(gate_path.read_bytes()) if gate_path.is_file() else {}
        if candidate.get('receipt_path') == terminal.relative_to(ROOT).as_posix():
            break
        time.sleep(5)
    else:
        raise RuntimeError('EXACT_SUCCESSFUL_COLLECTOR_GATE_NOT_WRITTEN')
    gate = campaign.require_gate(ROOT, 'platform-overhead')
    if (gate['receipt_path'] != terminal.relative_to(ROOT).as_posix()
            or gate['receipt_sha256'] != actions.digest(terminal)
            or actions.digest(ROOT / 'evidence/source/freeze.json') != FREEZE):
        raise RuntimeError('EXACT_COLLECTOR_GATE_OR_FROZEN_SOURCE_CHANGED')
    steps = [
        ('apply-completed-overhead-revalidation-v1.log',
         [sys.executable, str(CASE / 'refresh_completed_overhead.py'), '--apply']),
        ('instrumentation-qualification-v1.log',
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
