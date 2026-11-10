"""Run the actual proposed method against exact isolated candidate and baseline copies."""
from pathlib import Path
import datetime
import hashlib
import importlib
import io
import json
import shutil
import tempfile
import unittest

OUT = Path(__file__).resolve().parent
CAP = OUT.parents[1]
FRAGMENT = OUT / 'test-insertion-v3.pyfrag'
SOURCES = {
    'candidate': CAP / 'Q/auxiliary-local-artifact-preflight-20261110-v1/candidate-v1/auxiliary_roles.py',
    'baseline': CAP / 'python/auxiliary_roles.py',
}
EXPECTED = {
    FRAGMENT: 'd5629e7c720632b423fe7cbeda67582ad989b4547bc613127c43f3cf75e829a7',
    SOURCES['candidate']: '2c99f4f0aca8b322bdda1fc0bca20484feccef5ff5a9c191eb4e8266a687d540',
    SOURCES['baseline']: '27eabfa090526252abe331cc1768443cb4bcfb8cf9d1dd4541aef2354466939d',
}

def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

for path, expected_sha in EXPECTED.items():
    if sha(path) != expected_sha:
        raise RuntimeError('INPUT_PIN_CHANGED:' + str(path))

results = {}
for label, source in SOURCES.items():
    with tempfile.TemporaryDirectory(prefix='aux-resolver-method-') as temporary:
        isolated = Path(temporary)
        installed = isolated / 'python/auxiliary_roles.py'
        installed.parent.mkdir()
        shutil.copyfile(source, installed)
        namespace = {
            'CAP': isolated, 'Path': Path, 'importlib': importlib,
            'sys': __import__('sys'),
        }
        exec(compile(FRAGMENT.read_text(), str(FRAGMENT), 'exec'), namespace)

        def setUp(self):
            self.temporary = tempfile.TemporaryDirectory(prefix='aux-resolver-data-')
            self.addCleanup(self.temporary.cleanup)
            self.root = Path(self.temporary.name)

        methods = {name: value for name, value in namespace.items()
                   if name.startswith('test_') and callable(value)}
        if set(methods) != {'test_qualification_artifacts_uses_operation_generation_for_auxiliary'}:
            raise RuntimeError('EXPECTED_ONE_PROPOSED_TEST_METHOD')
        methods['setUp'] = setUp
        case = type('QualificationGenerationResolverRegression', (unittest.TestCase,), methods)
        stream = io.StringIO()
        result = unittest.TextTestRunner(stream=stream, verbosity=2).run(
            unittest.defaultTestLoader.loadTestsFromTestCase(case))
        (OUT / (label + '-method-output.txt')).write_text(stream.getvalue())
        results[label] = {
            'tests_run': result.testsRun,
            'successful': result.wasSuccessful(),
            'failures': len(result.failures),
            'errors': len(result.errors),
            'source_sha256': sha(installed),
            'source_bytes': installed.stat().st_size,
            'exact_import_origin': str(installed),
            'failed_test_ids': [test.id() for test, _ in result.failures + result.errors],
            'details': stream.getvalue(),
        }

expected = results['candidate']['successful'] and not results['baseline']['successful']
receipt = {
    'finished_utc': datetime.datetime.now(datetime.timezone.utc).isoformat(),
    'status': 'PROPOSED_METHOD_PASS_CANDIDATE_AND_FAIL_BASELINE' if expected else 'REGRESSION_EXPECTATION_FAILED',
    'fragment_sha256': sha(FRAGMENT),
    'fragment_bytes': FRAGMENT.stat().st_size,
    'source_pins': {label: {'path': str(source), 'sha256': sha(source), 'bytes': source.stat().st_size}
                    for label, source in SOURCES.items()},
    'results': results,
    'full_target_test_file_run': False,
    'live_source_or_tests_changed': False,
    'cloud_calls': False,
    'campaign_or_gate_mutation': False,
    'reserve_access': False,
    'limitation': 'This executes only the proposed method via the v1 exact-source loader and isolated disposable copies; no production artifacts or generation index are read.'
}
(OUT / 'method-result.json').write_text(json.dumps(receipt, indent=2) + '\n')
print(json.dumps(receipt, indent=2))
if not expected:
    raise SystemExit(1)
