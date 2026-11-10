"""Qualify OS network denial, without Python socket monkeypatches or AWS calls."""
import errno
import hashlib
import json
from pathlib import Path
import platform
import socket
import subprocess
import sys
import datetime

HERE = Path(__file__).resolve().parent

def probe(port, denied):
    try:
        with socket.create_connection(('127.0.0.1', port), timeout=3):
            status = {'connection': 'SUCCEEDED'}
    except OSError as error:
        status = {'connection': 'DENIED_OR_FAILED', 'errno': error.errno,
                  'error': type(error).__name__}
    if denied:
        assert status.get('errno') in (errno.EPERM, errno.EACCES), status
    else:
        assert status['connection'] == 'SUCCEEDED', status
    print(json.dumps(status))

if len(sys.argv) > 1:
    if sys.argv[1] == '--probe':
        probe(int(sys.argv[2]), sys.argv[3] == 'denied')
    elif sys.argv[1] == '--spawn-probe':
        child = subprocess.run([sys.executable, __file__, '--probe', sys.argv[2], 'denied'],
                               capture_output=True, text=True, timeout=10, check=True)
        print(json.dumps({'child': json.loads(child.stdout)}))
    else:
        raise ValueError('UNSUPPORTED_PROBE_MODE')
else:
    profile = HERE / 'deny-network.sb'
    invocations = []
    with socket.socket() as server:
        server.bind(('127.0.0.1', 0))
        server.listen(4)
        port = str(server.getsockname()[1])
        commands = [
            ('positive_control_before', [sys.executable, __file__, '--probe', port, 'allowed']),
            ('sandbox_direct', ['/usr/bin/sandbox-exec', '-f', str(profile), sys.executable,
                                __file__, '--probe', port, 'denied']),
            ('sandbox_inherited_child', ['/usr/bin/sandbox-exec', '-f', str(profile),
                                         sys.executable, __file__, '--spawn-probe', port]),
            ('positive_control_after', [sys.executable, __file__, '--probe', port, 'allowed'])]
        for name, argv in commands:
            run = subprocess.run(argv, capture_output=True, text=True, timeout=15)
            invocation = {'name': name, 'argv': argv, 'exit_code': run.returncode,
                          'stdout': run.stdout, 'stderr': run.stderr}
            invocations.append(invocation)
            # Preserve actual outputs even if qualification fails.
            (HERE / (name + '.json')).write_text(json.dumps(invocation, indent=2) + '\n')
            if run.returncode:
                raise RuntimeError('QUALIFICATION_FAILED:' + name)
    digest = lambda path: hashlib.sha256(Path(path).read_bytes()).hexdigest()
    result = {'schema_version': 1, 'campaign_id': 'lambda-granular-v3-capture-r10',
              'status': 'OS_NETWORK_DENIAL_LOCAL_PROBES_PASSED',
              'completed_utc': datetime.datetime.now(datetime.timezone.utc).isoformat(),
              'platform': platform.platform(), 'python': sys.executable,
              'python_sha256': digest(sys.executable),
              'sandbox_executable_sha256': digest('/usr/bin/sandbox-exec'),
              'profile_sha256': digest(profile), 'script_sha256': digest(__file__),
              'invocations': invocations,
              'meaning': 'Unsandboxed loopback TCP succeeds before and after. sandbox-exec deny network* causes EPERM/EACCES in the direct Python process and its child, without monkeypatching Python networking.',
              'limitations': ['This qualifies a local OS denial mechanism, not a completed scientific replay.',
                             'The final exact archived analysis command and numerical runtime still must execute under this profile and reproduce required artifacts.',
                             'Only loopback TCP probes were executed; the profile text denies all network operations, but every protocol or resolver mechanism was not separately probed.'],
              'aws_calls': 0, 'lambda_invocations': 0, 'reserve_accessed': False}
    (HERE / 'result.json').write_text(json.dumps(result, indent=2) + '\n')
    print(json.dumps({'status': result['status'], 'checks': len(invocations)}))
