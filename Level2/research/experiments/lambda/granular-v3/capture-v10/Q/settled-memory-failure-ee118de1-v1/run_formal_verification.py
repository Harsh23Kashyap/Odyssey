"""Run ordinary qualification with external network and reserve access denied."""
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

root = Path(__file__).resolve().parents[2]
output = Path(__file__).resolve().parent
environment = os.environ.copy()
environment.update(RUST_TEST_THREADS='1', CARGO_INCREMENTAL='0',
                   CARGO_PROFILE_DEV_DEBUG='0', CARGO_PROFILE_TEST_DEBUG='0',
                   PYTHONDONTWRITEBYTECODE='1')
target = tempfile.mkdtemp(prefix='q18-failure-guard-native-')
environment['CARGO_TARGET_DIR'] = target
try:
    with (output / sys.argv[1]).open('x') as log:
        for command in ('prepare', 'references', 'verify-local'):
            result = subprocess.run([
                '/usr/bin/sandbox-exec', '-f', str(output / 'verification-sandbox.sb'),
                '/Users/harshkashyap/.cache/edinburgh-granular-v3/controller-runtime-v1/bin/python',
                'python/campaign.py', command], cwd=root, env=environment,
                stdout=log, stderr=subprocess.STDOUT)
            print(command, 'exit', result.returncode, flush=True)
            if result.returncode:
                sys.exit(result.returncode)
finally:
    shutil.rmtree(target)
