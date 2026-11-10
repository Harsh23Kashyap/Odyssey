import hashlib
import importlib.util
import json
from pathlib import Path
import shutil
import sys
import tempfile
import types
from unittest.mock import patch

CAP = Path('/Users/harshkashyap/Projects/Research/University of Edinburgh/Level2/research/experiments/lambda/granular-v3/capture-v10')
SOURCES = {
    'candidate': CAP / 'Q/auxiliary-local-artifact-preflight-20261110-v1/candidate-v1/auxiliary_roles.py',
    'baseline': CAP / 'python/auxiliary_roles.py',
}

def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()

def run_case(source, mode, expects_fixed):
    with tempfile.TemporaryDirectory(prefix='aux-resolver-v2-') as td:
        root = Path(td) / 'empty-campaign-root'
        root.mkdir()
        copy = Path(td) / 'auxiliary_roles.py'
        shutil.copyfile(source, copy)
        spec = importlib.util.spec_from_file_location('auxiliary_roles_probe', copy)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        assert Path(module.__file__).resolve() == copy.resolve(), (module.__file__, copy)
        calls = {'build': [], 'resolver': []}
        worker = object()
        layer = object()
        class StopAtResolver(Exception):
            pass
        controller = types.ModuleType('controller')
        controller.build_artifact_path = lambda r, key, legacy: (
            calls['build'].append((r, key, legacy)) or (worker if key == 'worker_package_path' else layer))
        controller.platform_capture_mode = lambda config: mode
        def resolver(name):
            def invoke(r, config, got_worker, got_layer, *args, **kwargs):
                calls['resolver'].append({
                    'name': name, 'root_is_expected': r is root,
                    'config_is_expected': config is config_obj,
                    'worker_is_expected': got_worker is worker,
                    'layer_is_expected': got_layer is expected_layer,
                    'args': list(args), 'kwargs': kwargs,
                })
                raise StopAtResolver()
            return invoke
        controller.resolve_operation_generation = resolver('resolve_operation_generation')
        controller.resolve_controller_generation = resolver('resolve_controller_generation')
        deployment = types.ModuleType('deployment_generation')
        deployment.resolve_generation = lambda *a, **k: (_ for _ in ()).throw(AssertionError('unexpected resolver'))
        deployment.load_generation_index = lambda *a, **k: (_ for _ in ()).throw(AssertionError('generation index accessed'))
        roles = types.ModuleType('worker_roles')
        roles.load_output_role = lambda *a, **k: (_ for _ in ()).throw(AssertionError('worker evidence accessed'))
        roles.select_worker_role = lambda *a, **k: (_ for _ in ()).throw(AssertionError('worker selector accessed'))
        config_obj = object()
        expected_layer = None if mode == 'cloudwatch_only' else layer
        expected_build = [(root, 'worker_package_path', 'worker.zip')]
        if expected_layer is not None:
            expected_build.append((root, 'telemetry_layer_path', 'telemetry-layer.zip'))
        with patch.dict(sys.modules, {
            'controller': controller,
            'deployment_generation': deployment,
            'worker_roles': roles,
        }):
            try:
                module.qualification_artifacts(root, config_obj, Path(module.T_MANIFEST))
            except StopAtResolver:
                reached = True
            else:
                reached = False
        assert calls['build'] == expected_build, calls['build']
        assert len(calls['resolver']) == 1, calls['resolver']
        call = calls['resolver'][0]
        assert all(call[k] for k in ('root_is_expected', 'config_is_expected', 'worker_is_expected', 'layer_is_expected')), call
        fixed = call['name'] == 'resolve_operation_generation' and call['kwargs'] == {'purpose': 'auxiliary'}
        assert fixed == expects_fixed, (call, expects_fixed)
        assert reached, 'resolver sentinel was not reached'
        return {'mode': mode, 'build_calls': len(calls['build']), 'resolver': call, 'candidate_fix_passed': fixed}

results = {}
for label, source in SOURCES.items():
    results[label] = {
        'source': str(source),
        'source_sha256': sha(source),
        'source_sha256_length': len(sha(source)),
        'source_bytes': source.stat().st_size,
        'import_origin_verified_from_exact_temporary_copy': True,
        'cases': [run_case(source, mode, label == 'candidate') for mode in ('cloudwatch_only', 'external_layer')],
    }
print(json.dumps(results, sort_keys=True, indent=2))
