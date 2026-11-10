"""Synthetic schema-four numerical compatibility under OS network denial."""
import datetime
import hashlib
import importlib.util
import json
from pathlib import Path
import subprocess
import sys

HERE = Path(__file__).resolve().parent
CAP = HERE.parents[2]
FOUNDATION = CAP / 'python/model_production_adapter/runtime/foundation.py'
PROFILE = HERE.parent / 'deny-network.sb'

def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()

def probe():
    spec = importlib.util.spec_from_file_location('exact_schema4_foundation', FOUNDATION)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    rows = [{'input_rows': i * 100, 'node_est_output_rows': None if i == 2 else i * 20,
             'memory_mb': 1769 + i * 100} for i in range(1, 7)]
    targets = [1000 + i * i * 50 for i in range(1, 7)]
    weights = [1, 2, 1, 1, 2, 1]
    args = (rows, targets, weights, ('input_rows', 'node_est_output_rows', 'memory_mb'), 1.0)
    kwargs = {'log_names': ('input_rows', 'node_est_output_rows'),
              'nullable': ('node_est_output_rows',)}
    model = module.fit_ridge(*args, **kwargs)
    assert module.fit_ridge(*args, **kwargs) == model
    predictions = [module.predict(model, row) for row in rows]
    held_prediction = module.predict(model, {'input_rows': 750, 'node_est_output_rows': None,
                                            'memory_mb': 2500})
    assert all(module.number(value) and value >= 0 for value in [*predictions, held_prediction])
    print(json.dumps({'source_sha256': digest(FOUNDATION), 'numpy_version': module.np.__version__,
                      'numpy_source_sha256': digest(module.np.__file__),
                      'model': model, 'predictions': predictions,
                      'held_synthetic_prediction': held_prediction,
                      'repeat_fit_exact': True}, sort_keys=True, separators=(',', ':'), allow_nan=False))

if __name__ == '__main__':
    if sys.argv[1:] == ['--probe']:
        probe()
    else:
        runs = []
        for name, prefix in [('unsandboxed', []),
                             ('os_network_denied', ['/usr/bin/sandbox-exec', '-f', str(PROFILE)])]:
            argv = [*prefix, sys.executable, __file__, '--probe']
            run = subprocess.run(argv, capture_output=True, text=True, timeout=45)
            record = {'name': name, 'argv': argv, 'exit_code': run.returncode,
                      'stdout': run.stdout, 'stderr': run.stderr}
            (HERE / (name + '.json')).write_text(json.dumps(record, indent=2) + '\n')
            runs.append(record)
            if run.returncode:
                raise RuntimeError('SYNTHETIC_NUMERICAL_COMPATIBILITY_FAILED:' + name)
        assert runs[0]['stdout'] == runs[1]['stdout'], 'NUMERICAL_OUTPUT_BYTES_DIFFER'
        result = {'schema_version': 1, 'campaign_id': 'lambda-granular-v3-capture-r10',
                  'status': 'SYNTHETIC_SCHEMA4_NUMERICS_MATCH_UNDER_OS_NETWORK_DENIAL',
                  'completed_utc': datetime.datetime.now(datetime.timezone.utc).isoformat(),
                  'foundation_sha256': digest(FOUNDATION), 'profile_sha256': digest(PROFILE),
                  'script_sha256': digest(__file__), 'python_sha256': digest(sys.executable),
                  'canonical_output_sha256': hashlib.sha256(runs[0]['stdout'].encode()).hexdigest(),
                  'canonical_output_bytes_equal': True,
                  'coverage': ['Exact installed weighted ridge fitting and prediction',
                               'Training-only preprocessing with log transforms and a missing feature',
                               'Repeated synthetic fit equality and inference on a synthetic held row',
                               'Separate sandboxed and unsandboxed processes produce identical canonical numerical bytes'],
                  'limitations': ['Synthetic numerical compatibility only; no real discovery or auxiliary observations were used.',
                                  'Does not execute campaign gates, full schema4 selection/cross-fitting, actual refit, report replay or archive derivation.',
                                  'The final archived numerical runtime and actual scientific artifacts still require end-to-end OS-isolated reproduction.'],
                  'cloud_calls': 0, 'reserve_accessed': False, 'live_source_changed': False}
        (HERE / 'result.json').write_text(json.dumps(result, indent=2) + '\n')
        print(json.dumps({'status': result['status'], 'canonical_output_bytes_equal': True}))
