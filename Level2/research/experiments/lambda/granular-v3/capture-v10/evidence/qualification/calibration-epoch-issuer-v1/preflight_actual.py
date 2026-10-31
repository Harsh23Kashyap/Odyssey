"""Read-only real historical closure roundtrip; installs no policy or gates."""
import importlib.util,json,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[3]
sys.path.insert(0,str(ROOT/'python'))
def module(name,path):
 spec=importlib.util.spec_from_file_location(name,path);value=importlib.util.module_from_spec(spec);spec.loader.exec_module(value);return value
issuer=module('actual_issuer_preflight',Path(__file__).with_name('issue_epoch.py'))
admission=module('actual_admission_preflight',ROOT/'evidence/qualification/calibration-epoch-native-integration-v2/calibration_epoch_admission.py')
policy=json.loads((ROOT/'python/archive_auditor_binding.json').read_bytes())
prior=json.loads((ROOT/policy['compatibility']['receipt_path']).read_bytes())['previous_deployment_generation']
value=issuer.make_policy(ROOT,prior['index_path'],prior['source_freeze_path'],prior['build_manifest_path'])
# Replace only the module-local static-policy reader for this read-only validation.
# The production native source policy and all gates remain untouched.
admission.policy=lambda root:value
paths=admission.source_paths(ROOT)
print(json.dumps({'status':'ACTUAL_STATIC_POLICY_SOURCE_CLOSURE_READ_ONLY_PASS',
 'source_refs':len(paths),'source_bytes':sum(r['bytes'] for r in value['historical_source_refs']),
 'policy_json_bytes':len((json.dumps(value,sort_keys=True,indent=2)+'\n').encode()),
 'active_policy_installed':False,'invoke_allowed':False},sort_keys=True))

# Classify the real policy in an isolated temporary root; no active policy install.
import ast,tempfile,types
from controller import _source_map_from_freeze,_worker_input_map_from_source_map
old_map,_=_source_map_from_freeze(ROOT,ROOT/prior['source_freeze_path'],previous=True)
current_map,_=_source_map_from_freeze(ROOT,ROOT/'evidence/source/freeze.json',previous=False)
old_worker=_worker_input_map_from_source_map(ROOT,old_map)
current_worker=_worker_input_map_from_source_map(ROOT,current_map)
with tempfile.TemporaryDirectory() as directory:
    isolated=Path(directory);(isolated/'python').mkdir();(isolated/'config').mkdir()
    (isolated/'python/calibration_epoch_binding.json').write_text(json.dumps(value))
    toolchain=ROOT/'config/build-toolchain.json'
    if toolchain.exists():(isolated/'config/build-toolchain.json').write_bytes(toolchain.read_bytes())
    classified=admission.controller_only_historical_paths(isolated)
    tree=ast.parse((ROOT/'evidence/qualification/calibration-epoch-native-integration-v2/campaign.py').read_bytes())
    node=next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=='requires_worker_rebuild')
    env={'Path':Path};exec(compile(ast.Module(body=[node],type_ignores=[]),'<staged native requires_worker_rebuild>','exec'),env)
    previous=sys.modules.get('calibration_epoch_admission');sys.modules['calibration_epoch_admission']=admission
    try:
        all_paths=set(current_map)|set(classified)
        proposed_worker={path:current_map[path] for path in all_paths if env['requires_worker_rebuild'](isolated,isolated/path)}
    finally:
        if previous is None:sys.modules.pop('calibration_epoch_admission',None)
        else:sys.modules['calibration_epoch_admission']=previous
    if not (old_worker==current_worker==proposed_worker):raise ValueError('ACTUAL_NATIVE_WORKER_INPUT_MAP_CHANGED')
    print(json.dumps({'status':'ACTUAL_NATIVE_WORKER_MAP_UNCHANGED_WITH_FINITE_HISTORICAL_CLOSURE',
        'old_worker_files':len(old_worker),'current_worker_files':len(current_worker),'proposed_worker_files':len(proposed_worker),
        'historical_controller_only_files':len(classified),'active_files_changed':False},sort_keys=True))
