"""Record local maintenance without rewriting the entire canonical journal.

Campaign measurement commands continue using the frozen normal frontdoor.
This wrapper appends small journal links and retains ordinary action receipts.
"""
import argparse
import hashlib
import json
import os
import subprocess
import sys
import time
import uuid
from pathlib import Path

root = Path(__file__).resolve().parents[1]
parser = argparse.ArgumentParser()
parser.add_argument('--why', required=True)
parser.add_argument('command', nargs=argparse.REMAINDER)
args = parser.parse_args()
command = args.command[1:] if args.command[:1] == ['--'] else args.command
assert command and not any('sealed-reserve' in value or value == '--sealed-reserve' for value in command)
assert any(value.startswith('Q/') and value.endswith('.py') for value in command), 'LOCAL_Q_SCRIPT_REQUIRED'
identity = uuid.uuid4().hex
directory = root / 'evidence/actions' / identity
directory.mkdir(exist_ok=False)

def durable(path, value):
    with path.open('xb') as stream:
        stream.write((json.dumps(value, sort_keys=True, indent=2) + '\n').encode())
        stream.flush(); os.fsync(stream.fileno())
    descriptor = os.open(path.parent, os.O_RDONLY)
    os.fsync(descriptor); os.close(descriptor)

def journal(status):
    path = root.parent / 'ENGINEERING-JOURNAL.md'
    with path.open('a') as stream:
        stream.write(f'\nMaintenance `{identity}`: **{status}**. {args.why} [Machine receipt](capture-v10/evidence/actions/{identity}/' + ('started.json' if status == 'STARTED' else 'terminal.json') + ').\n')
        stream.flush(); os.fsync(stream.fileno())

inputs = []
snapshots = []
snapshot_bodies = {}
for value in [str(Path(__file__).relative_to(root)), *command]:
    candidate = root / value
    if value.startswith('Q/') and candidate.suffix == '.py' and candidate.is_file():
        assert candidate.resolve().is_relative_to(root / 'Q') and not candidate.is_symlink() and candidate.stat().st_size <= 1024**2
        raw = candidate.read_bytes()
        digest = hashlib.sha256(raw).hexdigest()
        inputs.append({'path': str(candidate), 'sha256': digest})
        target = directory / 'input-snapshots' / digest
        snapshot_bodies[target] = raw
        snapshots.append({'path': str(candidate), 'sha256': digest, 'archived_path': str(target.relative_to(root))})
started = {'schema_version': 3, 'action_id': identity, 'operation': 'maintenance-command',
           'status': 'STARTED', 'started_utc_ns': time.time_ns(), 'argv': command,
           'cwd': str(root), 'why': args.why, 'inputs': inputs}
durable(directory / 'started.json', started)
for target, raw in snapshot_bodies.items():
    target.parent.mkdir(exist_ok=True)
    with target.open('xb') as stream:
        stream.write(raw); stream.flush(); os.fsync(stream.fileno())
durable(directory / 'input-snapshots.json', snapshots)
journal('STARTED')
begin = time.monotonic_ns()
code = 1
error = None
try:
    with (directory / 'command.stdout.log').open('xb') as stdout, (directory / 'command.stderr.log').open('xb') as stderr:
        code = subprocess.run(command, cwd=root, stdout=stdout, stderr=stderr, shell=False).returncode
        stdout.flush(); os.fsync(stdout.fileno()); stderr.flush(); os.fsync(stderr.fileno())
except BaseException as exception:
    error = {'type': type(exception).__name__, 'message': str(exception)}
terminal = {**started, 'status': 'SUCCEEDED' if code == 0 else 'FAILED',
            'completed_utc_ns': time.time_ns(), 'elapsed_ns': time.monotonic_ns() - begin,
            'exit_code': code, 'result': {}, 'outputs': []}
if error:
    terminal['error'] = error
durable(directory / 'terminal.json', terminal)
journal(terminal['status'])
print(identity, terminal['status'])
sys.exit(code if code >= 0 else 1)
