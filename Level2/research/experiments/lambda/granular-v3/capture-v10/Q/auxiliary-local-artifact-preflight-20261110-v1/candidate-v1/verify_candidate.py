"""Check the isolated auxiliary loader without publishing gates or calling AWS."""
import datetime
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import traceback


candidate = Path(__file__).resolve().parent
root = candidate.parents[2]
sys.path[:0] = [str(candidate), str(root / 'python')]
started = {
    'status': 'STARTED',
    'utc': datetime.datetime.now(datetime.timezone.utc).isoformat(),
    'candidate_sha256': hashlib.sha256((candidate / 'auxiliary_roles.py').read_bytes()).hexdigest(),
    'test_script_sha256': hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
    'live_source_sha256': hashlib.sha256((root / 'python/auxiliary_roles.py').read_bytes()).hexdigest(),
    'scope': 'Local isolated loader validation only; no gate publication or cloud dispatch',
}
(candidate / 'reproducible-check-STARTED.json').write_text(json.dumps(started, indent=2) + '\n')

import auxiliary_roles as loader
import campaign

checks = []
result = {'status': 'FAILED'}
try:
    with tempfile.TemporaryDirectory() as directory:
        local = Path(directory)
        (local / 'ok').write_bytes(b'fixture')
        base = {'path': 'ok', 'sha256': hashlib.sha256(b'fixture').hexdigest()}
        cases = [
            ('hash-only', base, True),
            ('with-size', dict(base, bytes=7), True),
            ('wrong-size', dict(base, bytes=8), False),
            ('negative-size', dict(base, bytes=-1), False),
            ('bool-size', dict(base, bytes=True), False),
            ('float-size', dict(base, bytes=7.0), False),
            ('hash-mismatch', dict(base, sha256='0' * 64), False),
            ('extra-field', dict(base, extra=1), False),
            ('absolute-path', dict(base, path=str(local / 'ok')), False),
            ('traversal', dict(base, path='../ok'), False),
            ('reserve-scope', dict(base, path='sealed-reserve/ok'), False),
            ('confirmation-scope', dict(base, path='confirmation/ok'), False),
        ]
        for name, reference, expected in cases:
            try:
                loader.bound(local, reference)
                accepted = True
            except ValueError:
                accepted = False
            if accepted != expected:
                raise AssertionError(name)
            checks.append(name)
        (local / 'link').symlink_to(local / 'ok')
        try:
            loader.bound(local, dict(base, path='link'))
        except ValueError:
            checks.append('symlink')
        else:
            raise AssertionError('symlink accepted')
    paths = loader.qualification_artifacts(root, campaign.configuration(root), Path(loader.T_MANIFEST))
    result = {
        'status': 'ISOLATED_CANDIDATE_PASSED_NOT_ADMISSION',
        'focused_checks': checks,
        'artifact_count': len(paths),
        'artifacts': [
            {'path': str(path.relative_to(root)), 'bytes': path.stat().st_size,
             'sha256': hashlib.sha256(path.read_bytes()).hexdigest()}
            for path in paths
        ],
    }
except Exception as error:
    result = {'status': 'FAILED', 'error': str(error), 'traceback': traceback.format_exc(),
              'focused_checks': checks}
result.update(
    utc=datetime.datetime.now(datetime.timezone.utc).isoformat(),
    live_source_unchanged=hashlib.sha256((root / 'python/auxiliary_roles.py').read_bytes()).hexdigest() == started['live_source_sha256'],
    cloud_dispatch=False,
    gate_published=False,
    reserve_access=False,
)
(candidate / 'reproducible-check-result.json').write_text(json.dumps(result, indent=2) + '\n')
print(json.dumps({key: result.get(key) for key in ('status', 'artifact_count', 'live_source_unchanged', 'error')}))
if result['status'] == 'FAILED' or not result['live_source_unchanged']:
    raise SystemExit(1)
