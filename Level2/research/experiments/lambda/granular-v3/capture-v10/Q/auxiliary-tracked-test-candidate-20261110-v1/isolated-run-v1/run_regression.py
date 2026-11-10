"""Exercise the proposed test fragment without importing or changing live tests."""
from pathlib import Path
import contextlib
import datetime
import hashlib
import importlib.util
import io
import json
import shutil
import tempfile
import unittest

OUT = Path(__file__).resolve().parent
CAP = OUT.parents[2]
FRAGMENT = OUT.parent / 'test-insertion-v1.pyfrag'
CANDIDATE = CAP / 'Q/auxiliary-local-artifact-preflight-20261110-v1/candidate-v1/auxiliary_roles.py'
BASELINE = CAP / 'python/auxiliary_roles.py'
PINS = {
    FRAGMENT: 'c7e1ba3bb79a2fdbb8cbf899e7cd678eb4c534d0a10a438336829002f4b5c183',
    CANDIDATE: '2c99f4f0aca8b322bdda1fc0bca20484feccef5ff5a9c191eb4e8266a687d540',
    BASELINE: '27eabfa090526252abe331cc1768443cb4bcfb8cf9d1dd4541aef2354466939d',
}


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


for path, expected in PINS.items():
    if sha(path) != expected:
        raise RuntimeError('INPUT_PIN_CHANGED:' + str(path))

results = {}
for label, source in [('candidate', CANDIDATE), ('baseline', BASELINE)]:
    with tempfile.TemporaryDirectory(prefix='aux-bound-regression-') as temporary:
        isolated = Path(temporary)
        installed = isolated / 'python/auxiliary_roles.py'
        installed.parent.mkdir()
        shutil.copyfile(source, installed)
        namespace = {'CAP': isolated, 'Path': Path, 'importlib': __import__('importlib'),
                     'hashlib': hashlib}
        exec(compile(FRAGMENT.read_text(), str(FRAGMENT), 'exec'), namespace)

        def setUp(self):
            self.temporary = tempfile.TemporaryDirectory(prefix='aux-bound-data-')
            self.addCleanup(self.temporary.cleanup)
            self.root = Path(self.temporary.name)

        methods = {name: value for name, value in namespace.items()
                   if name.startswith('test_') and callable(value)}
        if len(methods) != 5:
            raise RuntimeError('EXPECTED_FIVE_REGRESSION_METHODS')
        methods['setUp'] = setUp
        case = type('BoundReferenceRegressionTests', (unittest.TestCase,), methods)
        stream = io.StringIO()
        result = unittest.TextTestRunner(stream=stream, verbosity=2).run(
            unittest.defaultTestLoader.loadTestsFromTestCase(case))
        (OUT / (label + '-test-output.txt')).write_text(stream.getvalue())
        results[label] = {'tests_run': result.testsRun, 'successful': result.wasSuccessful(),
                          'failures': len(result.failures), 'errors': len(result.errors),
                          'source_sha256': sha(installed),
                          'exact_import_origin': str(installed),
                          'failed_test_ids': [test.id() for test, _ in result.failures + result.errors]}

if not results['candidate']['successful'] or results['baseline']['successful']:
    raise RuntimeError('REGRESSION_EXPECTATION_FAILED:' + json.dumps(results))
receipt = {'schema_version': 1, 'campaign_id': 'lambda-granular-v3-capture-r10',
           'finished_utc': datetime.datetime.now(datetime.timezone.utc).isoformat(),
           'status': 'ISOLATED_REGRESSIONS_PASS_AND_DETECT_BASELINE_DEFECT',
           'inputs': [{'path': str(p.relative_to(CAP)), 'sha256': digest}
                      for p, digest in PINS.items()],
           'results': results, 'live_source_changed': False, 'live_tests_changed': False,
           'campaign_admission': False, 'cloud_calls': False,
           'limitation': 'Five proposed bound-reference methods only; no ordinary installed-suite or qualification claim.'}
(OUT / 'result.json').write_text(json.dumps(receipt, indent=2) + '\n')
print(json.dumps(receipt))
