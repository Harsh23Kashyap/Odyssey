"""Reproduce historical import order; test staged bytes without source installation."""
from pathlib import Path
import contextlib
import datetime
import hashlib
import io
import json
import sys
import types
import unittest

Q = Path(__file__).resolve().parent
CAP = Q.parents[1]
SOURCE = CAP / 'tests/test_auxiliary_schema.py'
CANDIDATE = Q / 'test_auxiliary_schema.py'
identity = json.loads((Q / 'source-identity.json').read_text())
sha = lambda raw: hashlib.sha256(raw).hexdigest()
assert sha(SOURCE.read_bytes()) == identity['before_sha256']
assert sha(CANDIDATE.read_bytes()) == identity['candidate_sha256']

def load(raw, name):
    module = types.ModuleType(name)
    # Preserve actual CAP-relative fixture lookup and explicit production loader.
    # Only the executed test bytes come from the candidate, clearly recorded.
    module.__file__ = str(SOURCE.resolve())
    sys.modules[name] = module
    exec(compile(raw, str(SOURCE.resolve()), 'exec'), module.__dict__)
    return module

baseline = load(SOURCE.read_bytes(), 'origin_baseline_tests')
assert not hasattr(baseline.t_witness, 'HISTORICAL_T01_FREEZE_PIN')
assert 'runtime99-v8-controller-transition-v1' in baseline.t_witness.__file__
name = 'test_actual_root_audited_current_t01_and_legacy_257_paths_both_validate'
output = io.StringIO()
result = unittest.TextTestRunner(stream=output, verbosity=2).run(
    unittest.TestSuite([baseline.CurrentT01WitnessIntegrationTests(name)]))
(Q / 'baseline.stderr.log').write_text(output.getvalue())
assert len(result.errors) == 1 and not result.failures
assert 'HISTORICAL_T01_FREEZE_PIN' in result.errors[0][1]
candidate = load(CANDIDATE.read_bytes(), 'origin_candidate_tests')
output = io.StringIO()
result = unittest.TextTestRunner(stream=output, verbosity=2).run(
    unittest.defaultTestLoader.loadTestsFromTestCase(candidate.CurrentT01WitnessIntegrationTests))
(Q / 'candidate.stderr.log').write_text(output.getvalue())
assert result.wasSuccessful(), output.getvalue()
assert sha(SOURCE.read_bytes()) == identity['before_sha256']
proof = {'schema_version': 1, 'campaign_id': 'lambda-granular-v3-capture-r10',
         'status': 'BASELINE_IMPORT_ORDER_ERROR_REPRODUCED_CANDIDATE_CLASS_PASSED',
         'completed_utc': datetime.datetime.now(datetime.timezone.utc).isoformat(),
         'candidate_tests': result.testsRun, 'baseline_expected_errors': 1,
         'historical_global_module': {'path': str(Path(baseline.t_witness.__file__).relative_to(CAP.resolve())),
                                      'sha256': sha(Path(baseline.t_witness.__file__).read_bytes())},
         'candidate_sha256': sha(CANDIDATE.read_bytes()),
         'installed_source_unchanged': True, 'cloud_calls': 0, 'reserve_accessed': False,
         'boundary': 'Source-executed staged test bytes with original file origin for fixture lookup; not installed full-suite verification'}
(Q / 'result.json').write_text(json.dumps(proof, indent=2) + '\n')
print(json.dumps(proof))
