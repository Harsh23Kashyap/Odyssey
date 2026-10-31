"""Finite epoch admission validator. No issuer, SDK calls or inferred approvals."""
import hashlib
import importlib.util
import json
from pathlib import Path

POLICY='python/calibration_epoch_binding.json'
ADAPTER_SHA='d6650fef87360809034f47c4a8dda7cd81031878cf4f2c352317da8ed9b0ca50'
ADAPTER_PATH='evidence/qualification/calibration-epoch-controller-candidate-v3/epoch_candidate.py'

def need(ok,code):
    if not ok:raise ValueError(code)

def read(root,ref):
    from archive import contained
    path=contained(root,ref['path'])
    need(not any(p in ('sealed-reserve','reserve','confirmation') for p in path.relative_to(Path(root).resolve()).parts),'EPOCH_PROTECTED_REFERENCE')
    raw=path.read_bytes();need(type(ref.get('bytes')) is int and len(raw)==ref['bytes'] and hashlib.sha256(raw).hexdigest()==ref['sha256'],'EPOCH_REFERENCE_CHANGED')
    return raw

def policy(root):
    from archive import contained
    p=contained(root,POLICY);value=json.loads(p.read_bytes())
    need(value.get('schema_version')==1 and value.get('block')=='calibration','EPOCH_POLICY_SCOPE')
    need(value.get('adapter_ref',{}).get('path')==ADAPTER_PATH and value['adapter_ref'].get('sha256')==ADAPTER_SHA,'EPOCH_ADAPTER_IDENTITY')
    need(not any(k in value for k in ('creation_intent_ref','epoch_manifest_ref','native_equivalence_ref')),'EPOCH_POLICY_DERIVED_HASH_CYCLE')
    return value

def adapter(root,p):
    read(root,p['adapter_ref']);path=Path(root)/ADAPTER_PATH
    spec=importlib.util.spec_from_file_location('verified_calibration_epoch_v3',path)
    value=importlib.util.module_from_spec(spec);spec.loader.exec_module(value);return value

def source_paths(root):
    """Explicit finite historical dependencies, no evidence tree scan."""
    root=Path(root).resolve();p=policy(root);refs=p['historical_source_refs']
    need(isinstance(refs,list) and 0<len(refs)<=100000,'EPOCH_SOURCE_CLOSURE_SIZE')
    paths=[r['path'] for r in refs];need(len(set(paths))==len(paths),'EPOCH_SOURCE_DUPLICATE')
    needed={ADAPTER_PATH,
      'evidence/qualification/calibration-epoch-controller-candidate-v3/historical-source-map.json',
      'evidence/qualification/calibration-epoch-controller-candidate-v3/original-controller.py',
      'evidence/qualification/calibration-epoch-controller-candidate-v3/original-config.json',
      'evidence/qualification/calibration-prefix-native-review-v1/run_cell_prefix_binding.py',
      'evidence/qualification/calibration-prefix-native-review-v1/native-binder-historical-all-v2/terminal.json',
      'evidence/qualification/calibration-prefix-native-review-v1/actual-cell-prefix-bindings-v1.json',
      'evidence/qualification/calibration-cell-prefix-binding-v1/cell_prefix_binding.py',
      'evidence/qualification/calibration-native-proof-binder-v2/binder.py',
      'evidence/qualification/calibration-native-proof-binder-v2/source-identities.json',
      'evidence/qualification/measurement-context32-cap9-v4/cap_policy.py',
      'evidence/qualification/calibration-r4-recovery-v1/owner-decision.approved.json'}
    a=adapter(root,p);binding=json.loads((root/a.BINDING_PATH).read_bytes())
    needed.update(r['path'] for r in binding['proof_refs'])
    needed.update(p[k]['path'] for k in ('previous_source_freeze_ref','previous_build_manifest_ref','previous_generation_index_ref'))
    old_freeze=json.loads(read(root,p['previous_source_freeze_ref']))
    needed.update(r['archived_path'] for r in old_freeze['artifacts'] if r['path']!='python/archive_auditor_binding.json')
    terminal=json.loads((root/'evidence/qualification/calibration-prefix-native-review-v1/native-binder-historical-all-v2/terminal.json').read_bytes())
    first=json.loads(read(root,terminal['proofs'][0]))
    needed.update(pair['snapshot_ref']['path'] for pair in first['historical_snapshot_provenance'])
    # Cap policy's remaining read-only references are frozen named constants.
    import ast
    cap=ast.parse((root/'evidence/qualification/measurement-context32-cap9-v4/cap_policy.py').read_bytes())
    for node in cap.body:
        if isinstance(node,ast.Assign) and any(isinstance(t,ast.Name) and t.id=='RECOVERY_REFS' for t in node.targets):
            recovery=ast.literal_eval(node.value)
            needed.update(recovery if isinstance(recovery,dict) else [r['path'] for r in recovery])
    need(needed<=set(paths),'EPOCH_SOURCE_CLOSURE_MISSING')
    for ref in refs:read(root,ref)
    return [root/path for path in paths]

def validate_creation_source(root,config,generation):
    from archive import verify_sources
    from campaign import require_gate
    root=Path(root).resolve();p=policy(root);a=adapter(root,p)
    need(verify_sources(root)==generation.source_freeze_sha256,'EPOCH_SOURCE_FREEZE_CHANGED')
    for name in ('verify-local','freeze-source','build'):
        require_gate(root,name)
    source_paths(root)
    verify_native_input_equivalence(root,p,generation)
    intent=json.loads(read(root,runtime_ref(root,generation,'creation-intent.json')))
    expected=[generation.function_prefix+'-m'+str(m) for m in config['matrix']['memory_mb']]
    binding=a.load_binding(root,p['original_binding_ref'])
    previous=json.loads(read(root,p['previous_generation_index_ref']))
    a.validate_creation_intent(intent,frozen_source=generation.source_freeze_sha256,frozen_build=generation.build_manifest_sha256,
        expected_functions=expected,previous_functions=[f['function_name'] for f in previous['functions']])
    need(intent.get('worker_package_sha256')==generation.worker_package_sha256 and intent.get('telemetry_layer_sha256')==generation.telemetry_layer_sha256,'EPOCH_NATIVE_PACKAGE_CHANGED')
    return {'creation_source_valid':True,'invoke_allowed':False,'binding_cells':len(binding['complete_cells'])}

def load_admitted_epoch(root,config,order,records,*,generation=None):
    from controller import build_artifact_path,platform_capture_mode
    from deployment_generation import resolve_generation,load_generation_index,generation_index_path
    root=Path(root).resolve();p=policy(root);a=adapter(root,p)
    if generation is None:
        layer=None if platform_capture_mode(config) in ('cloudwatch_only','telemetry_api_internal') else build_artifact_path(root,'telemetry_layer_path','telemetry-layer.zip')
        generation=resolve_generation(root,config,build_artifact_path(root,'worker_package_path','worker.zip'),layer)
    validate_creation_source(root,config,generation)
    manifest_ref=runtime_ref(root,generation,'calibration-epoch.json')
    manifest=json.loads(read(root,manifest_ref))
    need(manifest.get('schema_version')==1 and manifest.get('block')=='calibration' and manifest.get('status')=='REVIEWED_CALIBRATION_EPOCH_ADMITTED','EPOCH_NOT_ADMITTED')
    expected={k:getattr(generation,k) for k in ('source_freeze_sha256','build_manifest_sha256','worker_package_sha256','telemetry_layer_sha256','function_prefix')}
    need(manifest.get('generation')==expected,'EPOCH_GENERATION_CHANGED')
    index=load_generation_index(generation,config)
    index_raw=read(root,manifest['deployment_index_ref'])
    need(index_raw==generation_index_path(generation).read_bytes() and json.loads(index_raw)==index,'EPOCH_DEPLOYMENT_INDEX_CHANGED')
    equivalence=json.loads(read(root,manifest['native_equivalence_ref']))
    need(equivalence.get('status')=='PASS' and equivalence.get('generation')==expected and equivalence.get('worker_package_sha256')==generation.worker_package_sha256 and equivalence.get('telemetry_layer_sha256')==generation.telemetry_layer_sha256,'EPOCH_NATIVE_EQUIVALENCE_MISSING')
    terminal=json.loads(read(root,manifest['native_equivalence_action_ref']))
    need(terminal.get('status')=='SUCCEEDED' and terminal.get('result')==equivalence,'EPOCH_EQUIVALENCE_ACTION_NOT_SUCCESSFUL')
    inputs=terminal.get('inputs',[])
    need(all(any(i.get('path')==r['path'] and i.get('sha256')==r['sha256'] for i in inputs) for r in
             (manifest['source_freeze_ref'],manifest['build_manifest_ref'],manifest['deployment_index_ref'])),'EPOCH_EQUIVALENCE_INPUT_BINDINGS')
    for ref in inputs+terminal.get('outputs',[]):
        # Only explicit normal artifact refs qualify; no file paths inferred from text.
        read(root,ref)
    # Normal native gates remain provenance-backed and config-bound; never accept manifest booleans.
    from campaign import require_gate
    for name in ('deploy','readiness','stress'):
        require_gate(root,name)
    binding=a.load_binding(root,p['original_binding_ref'])
    definition=dict(config['blocks']['calibration'])
    need({k:definition[k] for k in ('cap','cells','conditioning','retained','seed')}=={'cap':8,'cells':48,'conditioning':2,'retained':3,'seed':3103},'EPOCH_CALIBRATION_CONTROLS_CHANGED')
    need(definition.get('approved_cell_caps',{}) in ({},{'Q3-sf1-m3072-n1':9}),'EPOCH_CAP_OVERRIDES_CHANGED')
    definition['approved_cell_caps']={'Q3-sf1-m3072-n1':9}
    view=a.view_from_native_identity(binding,records,index,order,definition,a.native_subset((root/'evidence/qualification/calibration-epoch-controller-candidate-v3/original-controller.py').read_bytes()),
       old_runtime=json.loads(read(root,p['previous_generation_index_ref'])),new_runtime=index,root=root,
       config_ref=manifest['config_ref'],freeze_ref=manifest['source_freeze_ref'],build_ref=manifest['build_manifest_ref'])
    need(manifest['config_ref']['path']=='config/campaign.json' and manifest['source_freeze_ref']['path']=='evidence/source/freeze.json' and manifest['build_manifest_ref']['path']=='evidence/build/manifest.json','EPOCH_CURRENT_REFERENCES')
    view.runtime_identity=expected;view.manifest_sha256=manifest_ref['sha256']
    return view


def runtime_ref(root,generation,name):
    """Derived artifacts live outside source closure; no self-referential frozen hashes."""
    from archive import contained
    need(name in ('creation-intent.json','calibration-epoch.json'),'EPOCH_RUNTIME_ROLE')
    path=contained(root,str((generation.directory/name).relative_to(Path(root).resolve())))
    raw=path.read_bytes()
    return {'path':str(path.relative_to(Path(root).resolve())),'bytes':len(raw),'sha256':hashlib.sha256(raw).hexdigest()}

def admit_dispatch(root,config,cell,deployment):
    """Called while the native shared budget lock is held, before durable dispatch."""
    from controller import read_records,ledger_path,assert_dispatch_budget
    records=read_records(ledger_path(root,'calibration'))
    order=json.loads((Path(root)/'evidence/orders/calibration.json').read_bytes())
    view=load_admitted_epoch(root,config,order,records)
    cid=cell['cell_id']
    need(cid not in view.carried,'EPOCH_CARRIED_CELL_DISPATCH')
    need(view.states[cid].can_dispatch(),'EPOCH_CELL_CAP_OR_COMPLETE')
    # Resolve actual index again; never trust an arbitrary deployment argument.
    from deployment_generation import resolve_generation,load_generation_index
    from controller import build_artifact_path
    gen=resolve_generation(root,config,build_artifact_path(root,'worker_package_path','worker.zip'),build_artifact_path(root,'telemetry_layer_path','telemetry-layer.zip'))
    actual=next(r for r in load_generation_index(gen,config)['functions'] if r['memory_mb']==cell['memory_mb'])
    need(deployment==actual,'EPOCH_DISPATCH_DEPLOYMENT_CHANGED')
    return assert_dispatch_budget(root,config,'calibration')


def verify_native_input_equivalence(root,p,generation):
    """Recompute actual worker-source maps and exact runtime artifact identities."""
    from controller import _source_map_from_freeze,_worker_input_map_from_source_map,build_artifact_path
    old_freeze=json.loads(read(root,p['previous_source_freeze_ref']))
    old_build=json.loads(read(root,p['previous_build_manifest_ref']))
    previous=json.loads(read(root,p['previous_generation_index_ref']))
    need(previous['generation']['source_freeze_sha256']==p['previous_source_freeze_ref']['sha256'] and previous['generation']['build_manifest_sha256']==p['previous_build_manifest_ref']['sha256'],'EPOCH_PREVIOUS_GENERATION_JOIN')
    old_map,_=_source_map_from_freeze(root,Path(root)/p['previous_source_freeze_ref']['path'],previous=True)
    new_map,_=_source_map_from_freeze(root,Path(root)/'evidence/source/freeze.json',previous=False)
    old_inputs=_worker_input_map_from_source_map(root,old_map)
    new_inputs=_worker_input_map_from_source_map(root,new_map)
    need(old_inputs==new_inputs and bool(old_inputs),'EPOCH_NATIVE_INPUT_MAP_CHANGED')
    current=json.loads((Path(root)/'evidence/build/manifest.json').read_bytes())
    for name in ('bootstrap_sha256','extension_sha256','launcher_sha256','package_sha256','telemetry_layer_sha256'):
        need(current.get(name)==old_build.get(name) and isinstance(current.get(name),str) and len(current[name])==64,'EPOCH_NATIVE_ARTIFACT_CHANGED:'+name)
    need(old_build['package_sha256']==generation.worker_package_sha256 and old_build['telemetry_layer_sha256']==generation.telemetry_layer_sha256,'EPOCH_NATIVE_GENERATION_PACKAGE_CHANGED')
    package=build_artifact_path(root,'worker_package_path','worker.zip');layer=build_artifact_path(root,'telemetry_layer_path','telemetry-layer.zip')
    need(hashlib.sha256(package.read_bytes()).hexdigest()==old_build['package_sha256'] and hashlib.sha256(layer.read_bytes()).hexdigest()==old_build['telemetry_layer_sha256'],'EPOCH_NATIVE_PACKAGE_BYTES_CHANGED')
    return {'worker_input_files':len(old_inputs),'identical_native_inputs':True}
