#!/usr/bin/env python3
from pathlib import Path
import sys
root = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(root / 'python'))
from actions import run_action, subprocess_checked
here = Path(__file__).resolve().parent
test = here / 'test_verify_guest_archive.py'
inputs = [here / 'verify_guest_archive.py', test,
          Path(__file__).resolve(),
          here / 'run-002/tools/guest-run.sh',
          here / 'run-002/input/qualification-host-v1/source/python/native_remote_trace_runner.py',
          here / 'run-002/input/qualification-host-v1/source/python/remote_trace_protocol_fixture.py',
          here / 'run-002/input/qualification-host-v1/source/python/runtime_response_fixture.py',
          here / 'run-002/input/qualification-host-v1/source/python/audit_native_query.py']
def execute(action_dir):
    subprocess_checked(['python3', str(test)], root, action_dir, name='guest-archive-selftests')
    return {'artifact_paths': [action_dir / 'guest-archive-selftests.stdout.log',
                               action_dir / 'guest-archive-selftests.stderr.log',
                               action_dir / 'guest-archive-selftests-exit.json']}
result = run_action(root, 'verify-guest-archive-bounded-selftests',
                    ['python3', str(test)], execute, inputs=inputs,
                    why='Run only three tiny synthetic archive-verifier tests; no QEMU, guest, AWS, or reserve access.')
print(result['action_id'], result['status'], result.get('result', {}))
