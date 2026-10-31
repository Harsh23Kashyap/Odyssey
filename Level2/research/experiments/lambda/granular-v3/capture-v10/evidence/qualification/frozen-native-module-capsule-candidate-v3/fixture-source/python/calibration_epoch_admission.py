"""Finite epoch admission validator. No issuer, SDK calls or inferred approvals."""
import hashlib
import importlib.util
import json
from pathlib import Path

POLICY='python/calibration_epoch_binding.json'
ADAPTER_SHA='e60ea10eec2ae14857a672ef918b2d42b53de09c3efa6309315234d28e1960b1'
ADAPTER_PATH='evidence/qualification/calibration-epoch-controller-candidate-v4/epoch_candidate.py'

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
    p=contained(root,POLICY);need(p.stat().st_size<=32*1024*1024,'EPOCH_POLICY_METADATA_CAP');value=json.loads(p.read_bytes())
    need(value.get('schema_version')==1 and value.get('block')=='calibration','EPOCH_POLICY_SCOPE')
    need(value.get('adapter_ref',{}).get('path')==ADAPTER_PATH and value['adapter_ref'].get('sha256')==ADAPTER_SHA,'EPOCH_ADAPTER_IDENTITY')
    need(not any(k in value for k in ('creation_intent_ref','epoch_manifest_ref','native_equivalence_ref')),'EPOCH_POLICY_DERIVED_HASH_CYCLE')
    return value

def adapter(root,p):
    # Preserve the original static policy and historical adapter bytes. This
    # separately reviewed source successor selects only its hash-bound v5 replay.
    read(root,p['adapter_ref'])
    for reference in REPLAY_DEPENDENCY_REFS:read(root,reference)
    replay_dependency_paths(root)
    path=Path(root)/REPLAY_DEPENDENCY_REFS[0]['path']
    spec=importlib.util.spec_from_file_location('verified_calibration_epoch_v3',path)
    value=importlib.util.module_from_spec(spec);spec.loader.exec_module(value);return value

def source_paths(root):
    """Explicit finite historical dependencies, no evidence tree scan."""
    root=Path(root).resolve();p=policy(root);refs=p['historical_source_refs']
    need(isinstance(refs,list) and 0<len(refs)<=100000,'EPOCH_SOURCE_CLOSURE_SIZE')
    paths=[r['path'] for r in refs];need(len(set(paths))==len(paths),'EPOCH_SOURCE_DUPLICATE')
    needed={ADAPTER_PATH,
      'evidence/qualification/calibration-epoch-controller-candidate-v4/historical-source-map.json',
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
    from calibration_epoch_runtime import source_refs
    return [root/path for path in paths]+[root/path for path in review_dependency_paths(root,refresh=True)]+[root/ref['path'] for ref in source_refs(root)]+[root/path for path in prior_contract_dependency_paths(root)]+[root/path for path in replay_dependency_paths(root)]

def validate_creation_source(root,config,generation,context=None):
    from archive import verify_sources
    from campaign import require_gate
    root=Path(root).resolve();p=policy(root);a=adapter(root,p)
    if context is None:
        need(verify_sources(root)==generation.source_freeze_sha256,'EPOCH_SOURCE_FREEZE_CHANGED')
    else:
        need(context.identity=={k:getattr(generation,k) for k in context.identity},'EPOCH_RUNTIME_GENERATION_CHANGED')
        context.verify_current(config)
    for name in ('verify-local','freeze-source','build'):
        require_gate(root,name)
    source_paths(root)
    verify_native_input_equivalence(root,p,generation)
    intent_ref=runtime_ref(root,generation,'creation-intent.json')
    intent=json.loads(context.read(intent_ref) if context else read(root,intent_ref))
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
    from calibration_epoch_runtime import load_context
    context=load_context(root)
    if context is not None:
        pinned=context.generation()
        if generation is not None:
            need(generation==pinned,'EPOCH_RUNTIME_GENERATION_CHANGED')
        generation=pinned
    elif generation is None:
        layer=None if platform_capture_mode(config) in ('cloudwatch_only','telemetry_api_internal') else build_artifact_path(root,'telemetry_layer_path','telemetry-layer.zip')
        generation=resolve_generation(root,config,build_artifact_path(root,'worker_package_path','worker.zip'),layer)
    manifest_ref=runtime_ref(root,generation,'calibration-epoch.json')
    manifest=json.loads(context.read(manifest_ref) if context else read(root,manifest_ref))
    view=validate_epoch_document(root,config,order,records,generation,manifest,context=context)
    view.manifest_sha256=manifest_ref['sha256']
    return view


def validate_epoch_document(root,config,order,records,generation,manifest,context=None):
    """Same complete checks for prepublication candidate and persisted epoch."""
    from deployment_generation import load_generation_index,generation_index_path
    root=Path(root).resolve();p=policy(root);a=adapter(root,p)
    validate_creation_source(root,config,generation,context=context)
    runtime_read=lambda ref: context.read(ref) if context else read(root,ref)
    need(manifest.get('schema_version')==1 and manifest.get('block')=='calibration' and manifest.get('status')=='REVIEWED_CALIBRATION_EPOCH_ADMITTED','EPOCH_NOT_ADMITTED')
    expected={k:getattr(generation,k) for k in ('source_freeze_sha256','build_manifest_sha256','worker_package_sha256','telemetry_layer_sha256','function_prefix')}
    need(manifest.get('generation')==expected,'EPOCH_GENERATION_CHANGED')
    index=load_generation_index(generation,config)
    index_raw=runtime_read(manifest['deployment_index_ref'])
    need(index_raw==generation_index_path(generation).read_bytes() and json.loads(index_raw)==index,'EPOCH_DEPLOYMENT_INDEX_CHANGED')
    equivalence=json.loads(runtime_read(manifest['native_equivalence_ref']))
    need(equivalence.get('status')=='PASS' and equivalence.get('generation')==expected and equivalence.get('worker_package_sha256')==generation.worker_package_sha256 and equivalence.get('telemetry_layer_sha256')==generation.telemetry_layer_sha256,'EPOCH_NATIVE_EQUIVALENCE_MISSING')
    validate_equivalence_action(root,manifest,equivalence,context=context)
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
       config_ref=context.mapped(manifest['config_ref']) if context else manifest['config_ref'],
       freeze_ref=context.mapped(manifest['source_freeze_ref']) if context else manifest['source_freeze_ref'],
       build_ref=context.mapped(manifest['build_manifest_ref']) if context else manifest['build_manifest_ref'])
    need(manifest['config_ref']['path']=='config/campaign.json' and manifest['source_freeze_ref']['path']=='evidence/source/freeze.json' and manifest['build_manifest_ref']['path']=='evidence/build/manifest.json','EPOCH_CURRENT_REFERENCES')
    view.runtime_identity=expected;view.manifest_sha256=hashlib.sha256((json.dumps(manifest,sort_keys=True,indent=2)+'\n').encode()).hexdigest()
    return view


def runtime_ref(root,generation,name):
    """Derived artifacts live outside source closure; no self-referential frozen hashes."""
    from archive import contained
    need(name in ('creation-intent.json','calibration-epoch.json'),'EPOCH_RUNTIME_ROLE')
    path=contained(root,str((generation.directory/name).relative_to(Path(root).resolve())))
    raw=path.read_bytes()
    return {'path':str(path.relative_to(Path(root).resolve())),'bytes':len(raw),'sha256':hashlib.sha256(raw).hexdigest()}

def admit_dispatch(root,config,cell,deployment,*,operation_authority=None,epoch_static_handle=None):
    """Called while the native shared budget lock is held, before durable dispatch."""
    from controller import read_records,ledger_path,assert_dispatch_budget
    if operation_authority is None:
        need(epoch_static_handle is None,'EPOCH_HANDLE_WITHOUT_AUTHORITY')
        records=read_records(ledger_path(root,'calibration'))
        order=json.loads((Path(root)/'evidence/orders/calibration.json').read_bytes())
        view=load_admitted_epoch(root,config,order,records)
    else:
        from epoch_static import authority,project_epoch_records
        a=authority(root,operation_authority);a.assert_capsule_entry('calibration_epoch_admission','admit_dispatch')
        need(epoch_static_handle is not None,'EPOCH_STATIC_HANDLE_REQUIRED')
        need(config==json.loads(a.load_static(epoch_static_handle))['config'],'EPOCH_CALLER_CONFIG_CHANGED')
        a.begin_projection()
        view=project_epoch_records(root,operation_authority,epoch_static_handle)
    cid=cell['cell_id']
    need(cid not in view.carried,'EPOCH_CARRIED_CELL_DISPATCH')
    need(view.states[cid].can_dispatch(),'EPOCH_CELL_CAP_OR_COMPLETE')
    # Resolve actual index again; never trust an arbitrary deployment argument.
    from deployment_generation import resolve_generation,load_generation_index
    from controller import build_artifact_path,resolve_controller_generation
    if operation_authority is None:
        gen,_=resolve_controller_generation(root,config,build_artifact_path(root,'worker_package_path','worker.zip'),build_artifact_path(root,'telemetry_layer_path','telemetry-layer.zip'),purpose='calibration')
        actual=next(r for r in load_generation_index(gen,config)['functions'] if r['memory_mb']==cell['memory_mb'])
    else:
        actual=next(r for r in view.deployment_index['functions']if r['memory_mb']==cell['memory_mb'])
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


def validate_equivalence_action(root,manifest,equivalence,context=None):
    """Validate actual native ActionReceipt formats without rewriting their bytes."""
    root=Path(root).resolve()
    runtime_read=lambda ref: context.read(ref) if context else read(root,ref)
    terminal=json.loads(runtime_read(manifest['native_equivalence_action_ref']))
    need(terminal.get('status')=='SUCCEEDED' and terminal.get('exit_code')==0 and terminal.get('operation')=='calibration-epoch-native-equivalence' and terminal.get('result')==equivalence,'EPOCH_EQUIVALENCE_ACTION_NOT_SUCCESSFUL')
    normalized=[]
    for item in terminal.get('inputs',[]):
        path=Path(item['path'])
        need(path.is_absolute() and path.is_relative_to(root),'EPOCH_ACTION_INPUT_OUTSIDE_ROOT')
        relative=str(path.relative_to(root))
        from archive import contained
        if context:
            raw=context.read({'path':relative,'sha256':item['sha256']})
        else:
            actual=contained(root,relative);raw=actual.read_bytes()
        reference={'path':relative,'bytes':len(raw),'sha256':item['sha256']}
        runtime_read(reference);normalized.append(reference)
    need(all(r in normalized for r in (manifest['source_freeze_ref'],manifest['build_manifest_ref'],manifest['deployment_index_ref'])),'EPOCH_EQUIVALENCE_INPUT_BINDINGS')
    outputs=terminal.get('outputs',[])
    need(manifest['native_equivalence_ref'] in outputs,'EPOCH_EQUIVALENCE_OUTPUT_BINDING')
    for output in outputs:runtime_read(output)
    return {'native_action_receipt_verified':True,'inputs':normalized,'outputs':outputs}


_HISTORICAL_PATH_CACHE={}
_HISTORICAL_STAT_CACHE={}
def controller_only_historical_paths(root):
    """Classify only explicit archived evidence dependencies, never canonical build input."""
    root=Path(root).resolve();path=root/POLICY
    if not path.exists():return frozenset()
    need(not path.is_symlink(),'EPOCH_POLICY_SYMLINK')
    stat=path.stat();stamp=(str(root),stat.st_dev,stat.st_ino,stat.st_mtime_ns,stat.st_size)
    cached=_HISTORICAL_STAT_CACHE.get(stamp)
    if cached is not None:return controller_dependency_union(root,_HISTORICAL_PATH_CACHE[cached])
    need(stat.st_size<=32*1024*1024,'EPOCH_POLICY_METADATA_CAP')
    raw=path.read_bytes();key=(str(root),hashlib.sha256(raw).hexdigest())
    if key not in _HISTORICAL_PATH_CACHE:
        value=json.loads(raw);need(value.get('schema_version')==1 and value.get('block')=='calibration','EPOCH_POLICY_SCOPE')
        paths=[]
        toolchain=root/'config/build-toolchain.json'
        tools=json.loads(toolchain.read_bytes()).get('tools',{}) if toolchain.exists() else {}
        forbidden_tools={item.get('path') for item in tools.values()}
        for ref in value['historical_source_refs']:
            relative=Path(ref['path'])
            need(not relative.is_absolute() and '..' not in relative.parts,'EPOCH_HISTORICAL_PATH')
            need(relative.is_relative_to('evidence/qualification') or relative.is_relative_to('evidence/source/objects') or (relative.is_relative_to('evidence/deployment/generations') and str(relative)==value['previous_generation_index_ref']['path']),'EPOCH_HISTORICAL_NATIVE_INPUT_FORBIDDEN')
            need(str(relative) not in forbidden_tools,'EPOCH_CURRENT_BUILD_TOOL_FORBIDDEN')
            need(not any(p in ('reserve','sealed-reserve','confirmation') for p in relative.parts),'EPOCH_PROTECTED_REFERENCE')
            # Source-freeze files themselves are metadata; only archived artifacts are classified here.
            if relative.is_relative_to('evidence/source'):
                need(relative.parent==Path('evidence/source/objects') and len(relative.name)==64 and all(c in '0123456789abcdef' for c in relative.name),'EPOCH_HISTORICAL_SOURCE_NAMESPACE')
            paths.append(str(relative))
        need(0<len(paths)<=100000 and len(paths)==len(set(paths)),'EPOCH_HISTORICAL_PATH_SET')
        _HISTORICAL_PATH_CACHE[key]=frozenset(paths)
    _HISTORICAL_STAT_CACHE[stamp]=key
    return controller_dependency_union(root,_HISTORICAL_PATH_CACHE[key])


_REVIEW_DEPENDENCY_CACHE={}
def review_dependency_paths(root,refresh=False):
    """Exactly one pointed review artifact is source-frozen and controller-only."""
    root=Path(root).resolve();pointer=root/'python/calibration_epoch_auditor_review.json'
    contract=root/'python/calibration_epoch_auditor_contract.json'
    if not pointer.exists():return frozenset()
    need(not pointer.is_symlink() and not contract.is_symlink(),'EPOCH_AUDITOR_METADATA_SYMLINK')
    ps=pointer.stat();cs=contract.stat();key=(str(root),ps.st_ino,ps.st_mtime_ns,ps.st_size,cs.st_ino,cs.st_mtime_ns,cs.st_size)
    if not refresh and key in _REVIEW_DEPENDENCY_CACHE:return _REVIEW_DEPENDENCY_CACHE[key]
    need(ps.st_size<=32768 and cs.st_size<=1024*1024,'EPOCH_AUDITOR_METADATA_CAP')
    value=json.loads(pointer.read_bytes());ref=value['review_ref'];relative=Path(ref['path'])
    need(not relative.is_absolute() and '..' not in relative.parts and relative.is_relative_to('evidence/qualification'),'EPOCH_AUDITOR_REVIEW_SCOPE')
    toolchain=root/'config/build-toolchain.json'
    tools=json.loads(toolchain.read_bytes()).get('tools',{}) if toolchain.exists() else {}
    need(ref['path'] not in {v.get('path') for v in tools.values()},'EPOCH_AUDITOR_REVIEW_IS_BUILD_TOOL')
    review=json.loads(read(root,ref));raw=contract.read_bytes()
    need(review.get('status')=='BOUNDED_GO_FOR_CALIBRATION_EPOCH_AUDITOR_SOURCE_COMPATIBILITY_NOT_CLOUD_ADMISSION' and review.get('source_contract_ref')=={'path':'python/calibration_epoch_auditor_contract.json','bytes':len(raw),'sha256':hashlib.sha256(raw).hexdigest()},'EPOCH_AUDITOR_REVIEW_NOT_BOUND')
    result=frozenset({ref['path']});_REVIEW_DEPENDENCY_CACHE[key]=result;return result


_RUNTIME_DEPENDENCY_CACHE={}
def runtime_dependency_paths(root):
    from calibration_epoch_runtime import source_refs,BINDING,original_review_dependency_paths
    root=Path(root).resolve();path=root/BINDING
    if not path.exists():return frozenset()
    need(not path.is_symlink(),'EPOCH_RUNTIME_BINDING_SYMLINK')
    raw=path.read_bytes();need(len(raw)<=32*1024*1024,'EPOCH_RUNTIME_BINDING_CAP')
    key=(str(root),hashlib.sha256(raw).hexdigest())
    if key in _RUNTIME_DEPENDENCY_CACHE:return _RUNTIME_DEPENDENCY_CACHE[key]
    refs=source_refs(root)
    original_reviews=original_review_dependency_paths(root)
    paths=set()
    for ref in refs:
        rel=Path(ref['path'])
        need(rel.is_relative_to('evidence/source/objects') or rel.is_relative_to('evidence/qualification/calibration-epoch-runtime-bridge-v1') or str(rel) in original_reviews,'EPOCH_RUNTIME_DEPENDENCY_NAMESPACE')
        paths.add(str(rel))
    result=frozenset(paths)
    _RUNTIME_DEPENDENCY_CACHE[key]=result
    return result


_PRIOR_CONTRACT_PATH_CACHE={}
def prior_contract_dependency_paths(root):
    root=Path(root).resolve()
    if str(root) in _PRIOR_CONTRACT_PATH_CACHE:return _PRIOR_CONTRACT_PATH_CACHE[str(root)]
    refs=[{'path': 'evidence/qualification/calibration-epoch-final-auditor-contract-v1/history/original-source-contract.json', 'bytes': 3322, 'sha256': '5c4a600ab4cb05fab20db20bb4344a8df5e30587c9834f4d2f76e1a06dc200e5'}, {'path': 'evidence/qualification/calibration-epoch-final-auditor-contract-v1/history/original-source-review.json', 'bytes': 2631, 'sha256': '45d9a66adb0991f3996c57c43007dd74a6e67526c4b0e1250350026dc03a7aab'}, {'bytes': 2458, 'path': 'evidence/qualification/calibration-epoch-controller-review-v1/review-recorder-fixture-contract-v1.json', 'sha256': '4431098f4f2c8c645fd28ee32184000d2961b1d64960b1f65a41c47c007806a2'}]
    for ref in refs:read(root,ref)
    result=frozenset(ref['path'] for ref in refs)
    _PRIOR_CONTRACT_PATH_CACHE[str(root)]=result
    return result


_CONTROLLER_DEPENDENCY_UNION_CACHE={}
def controller_dependency_union(root,historical):
    review=review_dependency_paths(root)
    runtime=runtime_dependency_paths(root)
    prior=prior_contract_dependency_paths(root)
    replay=replay_dependency_paths(root)
    from presend_resolution import dependency_paths
    presend=dependency_paths(root)
    key=(str(Path(root).resolve()),historical,review,runtime,prior,replay,presend)
    if key not in _CONTROLLER_DEPENDENCY_UNION_CACHE:
        _CONTROLLER_DEPENDENCY_UNION_CACHE[key]=historical|review|runtime|prior|replay|presend
    return _CONTROLLER_DEPENDENCY_UNION_CACHE[key]


REPLAY_DEPENDENCY_REFS=[{'path': 'evidence/qualification/calibration-epoch-controller-candidate-v5/epoch_candidate.py', 'bytes': 17288, 'sha256': '0afcf1fe63e80a46531128cba52e1800510d7993572c1e4863a0dbc5b42bd4b3'}, {'path': 'evidence/qualification/calibration-epoch-controller-candidate-v5/historical-source-map.json', 'bytes': 476, 'sha256': 'dcd056935854421c74e61bcc099d2f98419b854055152d3f6c487ad6b4bb1cfe'}]
_REPLAY_PATHS_CACHE={}
def replay_dependency_paths(root):
    root=Path(root).resolve();key=str(root)
    if key not in _REPLAY_PATHS_CACHE:
        for ref in REPLAY_DEPENDENCY_REFS:read(root,ref)
        _REPLAY_PATHS_CACHE[key]=frozenset(ref['path'] for ref in REPLAY_DEPENDENCY_REFS)
    return _REPLAY_PATHS_CACHE[key]
