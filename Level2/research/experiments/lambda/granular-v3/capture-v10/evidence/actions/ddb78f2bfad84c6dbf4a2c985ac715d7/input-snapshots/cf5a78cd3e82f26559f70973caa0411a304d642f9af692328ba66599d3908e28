"""Run the actual worker/helper protocol locally with no network or AWS access."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import uuid

from native_foundation_runner import IMAGE


def identity(path):
    hasher = hashlib.sha256()
    with path.open('rb') as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b''):
            hasher.update(block)
    return {'bytes': path.stat().st_size, 'sha256': hasher.hexdigest()}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--extension', required=True, type=Path)
    parser.add_argument('--launcher', required=True, type=Path)
    parser.add_argument('--probe', required=True, type=Path)
    parser.add_argument('--output', required=True, type=Path)
    parser.add_argument('--architecture', choices=('arm64', 'amd64'), default='arm64')
    parser.add_argument('--image', help='immutable Docker image digest; required for amd64')
    parser.add_argument('--rounds', type=int, default=1,
                        help='sequential captures in one worker/helper process (1..8)')
    parser.add_argument('--fault-case', choices=('collector_sink_failure', 'trace_cap'),
                        help='inject a raw-retention fault exercise (single round only)')
    args = parser.parse_args()
    if args.architecture == 'amd64' and not args.image:
        parser.error('amd64 requires an explicitly pinned --image')
    container_image = args.image or IMAGE
    if not re.fullmatch(r'[a-z0-9][a-z0-9./:_-]*@sha256:[0-9a-f]{64}', container_image):
        parser.error('image must use an immutable sha256 digest')
    if not 1 <= args.rounds <= 8:
        parser.error('rounds must be 1..8')
    if args.fault_case is not None and args.rounds != 1:
        parser.error('fault injection supports one round only')
    root = Path(__file__).resolve().parents[1]
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=False)
    inputs = output / 'input'
    inputs.mkdir()
    binaries = {}
    for name, source in [('telemetry-extension', args.extension),
                         ('telemetry-limit-launcher', args.launcher),
                         ('remote-trace-probe', args.probe)]:
        source = source.resolve(strict=True)
        destination = inputs / name
        shutil.copyfile(source, destination)
        destination.chmod(0o755)
        with destination.open('rb') as stream:
            header = stream.read(20)
        machine = 183 if args.architecture == 'arm64' else 62
        if header[:4] != b'\x7fELF' or int.from_bytes(header[18:20], 'little') != machine:
            parser.error(f'{name} must be {args.architecture} Linux ELF')
        binaries[name] = identity(destination)
    results = output / 'result'
    results.mkdir()
    container = 'edinburgh-remote-protocol-' + uuid.uuid4().hex
    command = ['docker', 'run', '--name', container, '--rm', '--pull=never',
        '--platform=linux/' + args.architecture, '--network=none', '--read-only',
        '--memory=192m', '--memory-swap=192m', '--cpus=2', '--pids-limit=96',
        '--cap-drop=ALL', '--security-opt=no-new-privileges',
        '--add-host=sandbox.localdomain:127.0.0.1',
        '--user', f'{os.getuid()}:{os.getgid()}',
        '--tmpfs', '/tmp:rw,nosuid,nodev,size=96m',
        '--env', 'PYTHONDONTWRITEBYTECODE=1',
        '--mount', f'type=bind,src={root},dst=/sources,readonly',
        '--mount', f'type=bind,src={inputs},dst=/input,readonly',
        '--mount', f'type=bind,src={inputs / "telemetry-extension"},dst=/opt/granular-telemetry/telemetry-extension,readonly',
        '--mount', f'type=bind,src={results},dst=/output',
        container_image, 'python3', '/sources/python/remote_trace_protocol_fixture.py',
        '--binary', '/input/telemetry-limit-launcher',
        '--probe-binary', '/input/remote-trace-probe',
        '--source-root', '/sources', '--output', '/output/fixture',
        '--rounds', str(args.rounds)]
    if args.fault_case is not None:
        command.extend(['--fault-case', args.fault_case])
    receipt = {'schema_version': 1, 'status': 'STARTED', 'command': command,
        'binaries': binaries, 'runner': identity(Path(__file__)), 'rounds': args.rounds,
        'architecture': args.architecture, 'container_image': container_image,
        'fault_case': args.fault_case,
        'scope': 'Local protocol integration; 40 MiB helper process address-space limit; '
                 '192 MiB container also holds mock servers and test controller. '
                 'Not proof of combined 64 MiB telemetry ownership.'}
    path = output / 'runtime-receipt.json'
    path.write_text(json.dumps(receipt, indent=2) + '\n')
    try:
        with (output / 'stdout.log').open('wb') as stdout, (output / 'stderr.log').open('wb') as stderr:
            result = subprocess.run(command, stdout=stdout, stderr=stderr,
                                    timeout=150 * args.rounds)
        receipt.update(status='SUCCEEDED' if result.returncode == 0 else 'FAILED', exit_code=result.returncode)
    except Exception as error:
        receipt.update(status='FAILED', error=repr(error))
        subprocess.run(['docker', 'rm', '-f', container], capture_output=True, timeout=15)
    finally:
        receipt['outputs'] = {str(file.relative_to(output)): identity(file)
                              for file in sorted(results.rglob('*')) if file.is_file()}
        path.write_text(json.dumps(receipt, indent=2) + '\n')
    print(receipt['status'], path)
    return 0 if receipt['status'] == 'SUCCEEDED' else 1


if __name__ == '__main__':
    raise SystemExit(main())
