"""Staged native controller adapters. No SDK or activation entrypoint."""
import ast
import hashlib
import json
from pathlib import Path

BINDING_SHA = '3cc01e658fe89ed540c16a430384e318ff8e9a87b31ecb5acac6b1ba82b13e5c'
CONTROLLER_SHA = '848ed0823887cc01799d8091b61b404d24ac5d997205b966bd12d3025a4af912'
BINDING_PATH = 'evidence/qualification/calibration-prefix-native-review-v1/actual-cell-prefix-bindings-v1.json'

def need(ok, code):
    if not ok: raise ValueError(code)

def sha(raw): return hashlib.sha256(raw).hexdigest()

def read(root, ref):
    rel=Path(ref['path']); need(not rel.is_absolute() and '..' not in rel.parts, 'RELATIVE_PATH')
    need(not any(x in str(rel).lower() for x in ('reserve','confirmation','sealed')), 'PROTECTED_PATH')
    p=root
    for part in rel.parts:
        p=p/part; need(not p.is_symlink(), 'SYMLINK')
    raw=p.read_bytes(); need(type(ref['bytes']) is int and len(raw)==ref['bytes'] and sha(raw)==ref['sha256'], 'REFERENCE_CHANGED')
    return raw

def load_binding_receipt(root, binding_ref):
    """Recheck original staged output and all directly referenced receipts/prefix bytes."""
    root=Path(root).resolve(strict=True)
    need(binding_ref['path']==BINDING_PATH and binding_ref['sha256']==BINDING_SHA, 'UNREVIEWED_BINDING')
    binding=json.loads(read(root,binding_ref))
    need(binding['status']=='STAGED_COMPLETE_CELL_BINDINGS_NOT_EPOCH_ADMISSION' and binding['activation_allowed'] is False and binding['scientific_carryforward_allowed'] is False, 'BINDING_SCOPE')
    checks=binding['root_additional_checks']
    need(all(checks.get(k) is True for k in ('all_three_snapshots_read_and_independent','proof_freeze_ref_and_consumed_snapshot_refs_checked','original_owner_policy_and_resolution_validated','native_effective_cap_policy_checked','complete_cells_identity_correctness_failures_absent')), 'ROOT_CHECKS_MISSING')
    # The canonical ledger may have an append-only suffix; never read it as an exact historical file.
    prefix_ref=binding['prefix_ref']; snapshot_ref=dict(prefix_ref,path='evidence/qualification/calibration-prefix-native-review-v1/immutable-prefix-v1/calibration.jsonl')
    snapshot=read(root,snapshot_ref); live=root/prefix_ref['path']
    need(not live.is_symlink(), 'LEDGER_SYMLINK')
    with live.open('rb') as stream: need(stream.read(len(snapshot))==snapshot, 'PREFIX_CHANGED')
    for ref in binding['proof_refs']: read(root,ref)
    return binding

def native_subset(raw):
    need(sha(raw)==CONTROLLER_SHA,'NATIVE_CONTROLLER_CHANGED')
    names={'CellState','unexpected_recorder_failure','terminal_failure_requires_review','has_extension_terminal_error'}
    nodes=[n for n in ast.parse(raw).body if isinstance(n,(ast.ClassDef,ast.FunctionDef)) and n.name in names]
    need({n.name for n in nodes}==names,'NATIVE_APIS_MISSING');env={}
    exec(compile(ast.Module(body=nodes,type_ignores=[]),'<original-native-controller>','exec'),env);return env

class EpochView:
    """Pure proposed state split. Existing fatal functions remain unchanged."""
    def __init__(self,binding,records,current_attempt_ids,definition,native,*,old_runtime,new_runtime,order=None):
        need(old_runtime!=new_runtime,'GENUINELY_NEW_RUNTIME_REQUIRED')
        self.binding=binding;self.records=list(records);self.native=native
        self.current_ids=set(current_attempt_ids);self.carried={c['cell_id']:c for c in binding['complete_cells']}
        self.scientific_ids={a for c in self.carried.values() for a in c['eligible_attempt_ids']}
        self.definition=definition;self.states={};self.charged={};pending=None
        for row in self.records:
            aid=row['attempt_id'];kind=row['record_type'];cid=row['cell_id']
            if kind=='DISPATCH':
                need(pending is None and aid not in self.charged,'PENDING_OR_DUPLICATE_DISPATCH');self.charged[aid]=row;pending=aid
                if aid in self.current_ids: need(cid not in self.carried,'CANNOT_RECOLLECT_CARRIED_CELL')
            else:
                need(kind in ('OUTCOME','RESOLUTION') and aid==pending,'ORPHAN_TERMINAL');need(cid==self.charged[aid]['cell_id'],'CELL_JOIN');pending=None
                if aid in self.current_ids:
                    need(native['unexpected_recorder_failure']('calibration',row) is None,'FATAL_CURRENT_RUNTIME')
                    need(not row.get('qualification',{}).get('qualification_errors'),'CURRENT_QUALIFICATION_FAILURE')
                    need(not (row.get('observation',{}).get('query_success') is True and row.get('qualification',{}).get('query_correct') is False),'CURRENT_CORRECTNESS_FAILURE')
                    if kind=='RESOLUTION':need(row.get('qualification',{}).get('benchmark_eligible') is not True,'RESOLUTION_NOT_SUCCESS')
        need(pending is None,'PENDING_INVOCATION')
        historical=set(binding['charged_attempt_ids']);need(historical<=set(self.charged),'HISTORICAL_CHARGES_MISSING')
        need(self.current_ids<=set(self.charged) and not self.current_ids&historical,'RUNTIME_IDS_NOT_DISJOINT')
        cell_ids = {r['cell_id'] for r in self.records} if order is None else {r['cell_id'] for r in order}
        need({r['cell_id'] for r in self.records} <= cell_ids, 'FOREIGN_CELL')
        for cid in cell_ids:
            state=native['CellState'](definition,[r for r in self.records if r['cell_id']==cid],self.current_ids,cell_id=cid)
            need(len(state.dispatches)<=state.definition['cap'],'ATTEMPT_CAP_EXCEEDED');self.states[cid]=state
    def complete(self,cid):return cid in self.carried or self.states[cid].complete
    def cohort(self,cid,observation,eligible):
        need(cid not in self.carried,'CARRIED_CELL_DISPATCH_FORBIDDEN')
        return self.states[cid].cohort(observation,eligible)
    def scientific_attempt_ids(self):return self.scientific_ids|self.current_ids
    def export_flags(self,row):
        aid=row['attempt_id'];return {'runtime_current':aid in self.current_ids,'scientific_carried_complete_cell':aid in self.scientific_ids,'dispatch_charge_preserved':aid in self.charged}
    def platform_scopes(self):
        return {'current_runtime_attempt_ids':sorted(self.current_ids),'carried_original_attempt_ids':sorted(self.scientific_ids),'all_charged_attempt_ids':sorted(self.charged),'reuse_original_platform_proofs_only':True}

def require_activation(*args,**kwargs):
    raise RuntimeError('STAGED_ONLY_FRESH_DEPLOYMENT_EQUIVALENCE_QUALIFICATION_AND_LIVE_BUDGET_REVIEW_NOT_IMPLEMENTED')

def fresh_deployment_choice(mode):
    need(mode in ('existing_readonly_bridge','fresh_capture_epoch'),'UNKNOWN_DEPLOYMENT_MODE')
    if mode=='fresh_capture_epoch':require_activation()
    return {'reuse_existing_generation':True,'deployment_mutation_allowed':False}

ROOT_WRAPPER_SHA = 'cdcdd60a77dbeb2ee0800d916fdfcadffa63dfaf4356c31169b43ed334ef3d44'

def reconstruct_binding(root):
    """Rerun the frozen root checks without its exclusive-create publication suffix."""
    root = Path(root).resolve(strict=True)
    path = root / 'evidence/qualification/calibration-prefix-native-review-v1/run_cell_prefix_binding.py'
    raw = path.read_bytes()
    need(sha(raw) == ROOT_WRAPPER_SHA, 'ROOT_WRAPPER_CHANGED')
    mapping_path = Path(__file__).with_name('historical-source-map.json')
    mapping = json.loads(mapping_path.read_text())
    need(set(mapping)=={'python/controller.py','config/campaign.json'},'EXACT_HISTORICAL_SOURCE_MAP')
    expected={'python/controller.py':CONTROLLER_SHA,'config/campaign.json':'68d26e8c6a005fe9054bf40c4bb4b0dccb923c082979c867f2401735563e43da'}
    base='evidence/qualification/calibration-epoch-controller-candidate-v3/'
    names={'python/controller.py':'original-controller.py','config/campaign.json':'original-config.json'}
    for canonical,reference in mapping.items():
        need(reference['path']==base+names[canonical] and reference['sha256']==expected[canonical],'HISTORICAL_SOURCE_MAPPING_CHANGED')
        read(root,reference)
        path_copy=root/reference['path']
        need(path_copy.stat().st_nlink==1 and path_copy.stat().st_mode&0o777==0o444,'HISTORICAL_SOURCE_COPY_NOT_READONLY')
        live=root/canonical
        need(not live.exists() or live.stat().st_ino!=path_copy.stat().st_ino,'HISTORICAL_SOURCE_HARDLINK')
    tree = ast.parse(raw)
    class HistoricalSourcePaths(ast.NodeTransformer):
        def visit_Constant(self,node):
            if isinstance(node.value,str) and node.value in mapping:
                return ast.copy_location(ast.Constant(value=mapping[node.value]['path']),node)
            return node
    tree=HistoricalSourcePaths().visit(tree)
    main = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == 'main')
    cut = next(i for i,n in enumerate(main.body) if isinstance(n, ast.Assign) and
               any(isinstance(t,ast.Name) and t.id == 'output' for t in n.targets))
    main.body = main.body[:cut] + [ast.Return(value=ast.Name(id='result',ctx=ast.Load()))]
    tree.body = [n for n in tree.body if not isinstance(n, ast.If)]
    ast.fix_missing_locations(tree)
    namespace = {'__file__': str(path), '__name__': 'frozen_root_reconstruction'}
    exec(compile(tree, str(path), 'exec', optimize=0), namespace)
    return namespace['main']()

def load_binding(root, binding_ref):
    saved = load_binding_receipt(root, binding_ref)
    rebuilt = reconstruct_binding(root)
    need(rebuilt == saved, 'RECONSTRUCTED_BINDING_CHANGED')
    return rebuilt

def derive_current_ids(records, deployment_index, order, historical_ids):
    """Native deployment identity equality, with strict suffix coverage."""
    functions = deployment_index['functions']
    by_memory = {r['memory_mb']: r for r in functions}
    need(len(by_memory) == len(functions), 'DUPLICATE_MEMORY')
    memory = {r['cell_id']: r['memory_mb'] for r in order}
    need(len(memory) == len(order), 'DUPLICATE_CELL')
    for f in functions:
        v = f['version']
        need(isinstance(v,str) and v.isascii() and v.isdecimal() and int(v)>0 and str(int(v))==v, 'IMMUTABLE_VERSION_REQUIRED')
        need(isinstance(f['function_name'],str) and f['function_name'], 'FUNCTION_REQUIRED')
        need(isinstance(f['package_sha256'],str) and len(f['package_sha256'])==64, 'PACKAGE_HASH_REQUIRED')
    dispatches = {}; terminals = set(); pending = None; current = set()
    for r in records:
        aid=r['attempt_id']; kind=r['record_type']
        need(r.get('block') == 'calibration', 'FOREIGN_BLOCK')
        need(r['cell_id'] in memory, 'FOREIGN_CELL')
        if kind == 'DISPATCH':
            need(pending is None and aid not in dispatches, 'PENDING_OR_DUPLICATE_DISPATCH')
            dispatches[aid]=r; pending=aid
            f=by_memory.get(memory[r['cell_id']]); need(f is not None,'MEMORY_NOT_DEPLOYED')
            identity={k:f[k] for k in ('function_name','version','package_sha256')}
            matches=r.get('deployment_identity') == identity
            need(not (aid in historical_ids and matches), 'HISTORICAL_RUNTIME_REUSED')
            need(aid in historical_ids or matches, 'UNREVIEWED_SUFFIX_RUNTIME')
        else:
            need(kind in ('OUTCOME','RESOLUTION') and aid==pending and aid not in terminals, 'ORPHAN_TERMINAL')
            need(r['cell_id']==dispatches[aid]['cell_id'], 'CELL_JOIN')
            terminals.add(aid); pending=None
            if aid not in historical_ids: current.add(aid)
    need(pending is None,'PENDING_INVOCATION')
    need(set(historical_ids)<=set(dispatches),'HISTORICAL_CHARGES_MISSING')
    return current

def view_from_native_identity(binding, records, deployment_index, order, definition, native, *, old_runtime, new_runtime, root, config_ref, freeze_ref, build_ref):
    verify_suffix_requests(root,records,set(binding['charged_attempt_ids']),config_ref=config_ref,freeze_ref=freeze_ref,build_ref=build_ref,deployment_index=deployment_index,order=order)
    ids=derive_current_ids(records,deployment_index,order,set(binding['charged_attempt_ids']))
    return EpochView(binding,records,ids,definition,native,old_runtime=old_runtime,new_runtime=new_runtime,order=order)

def validate_creation_intent(intent, *, frozen_source, frozen_build, expected_functions, previous_functions):
    """Pre-create validation uses predicted names, never a nonexistent deployment receipt."""
    need(intent.get('schema_version')==1 and intent.get('block')=='calibration','INTENT_SCOPE')
    need(intent.get('source_freeze_sha256')==frozen_source and intent.get('build_manifest_sha256')==frozen_build,'INTENT_BUILD_CHANGED')
    need(intent.get('function_names')==expected_functions and len(expected_functions)==4 and len(set(expected_functions))==4,'INTENT_FUNCTIONS')
    need(not set(expected_functions)&set(previous_functions),'GENUINELY_NEW_FUNCTIONS_REQUIRED')
    need(all(isinstance(n,str) and n.startswith('harsh-') and len(n)<=64 for n in expected_functions),'FUNCTION_NAMESPACE')
    return {'creation_intent_valid':True,'invoke_allowed':False,'requires_native_source_build_budget_lock_and_creation_gates':True}

def invocation_admission(*args, **kwargs):
    # Immutable deployment, runtime equivalence and live gates are not issued here.
    raise RuntimeError('NATIVE_DEPLOYMENT_EQUIVALENCE_AND_LIVE_ADMISSION_REQUIRED')


def verify_suffix_requests(root, records, historical_ids, *, config_ref, freeze_ref, build_ref, deployment_index, order):
    """Verify request and manifest identity joins; native gates validate source closure."""
    root=Path(root).resolve(strict=True)
    config=json.loads(read(root,config_ref)); freeze=json.loads(read(root,freeze_ref)); build=json.loads(read(root,build_ref))
    need(build.get('source_freeze_sha256')==freeze_ref['sha256'],'BUILD_FREEZE_JOIN')
    need(build.get('package_sha256')==deployment_index.get('generation',{}).get('worker_package_sha256'),'BUILD_DEPLOYMENT_JOIN')
    need(config.get('platform_capture',{}).get('mode')=='telemetry_api','EXTERNAL_TELEMETRY_MODE_REQUIRED')
    by_memory={r['memory_mb']:r for r in deployment_index['functions']}
    cells={r['cell_id']:r for r in order}
    for row in records:
        if row['record_type']!='DISPATCH' or row['attempt_id'] in historical_ids:continue
        ref={'path':row['request_path'],'bytes':None,'sha256':row['request_sha256']}
        path=Path(ref['path']);need(not path.is_absolute() and '..' not in path.parts,'RELATIVE_PATH')
        target=root/path;need(not target.is_symlink(),'SYMLINK')
        raw=target.read_bytes();ref['bytes']=len(raw); request=json.loads(read(root,ref))
        need(request.get('attempt_id')==row['attempt_id'] and request.get('cell_id')==row['cell_id'] and request.get('block')=='calibration','REQUEST_JOIN')
        need(request.get('campaign_id')==config.get('campaign_id') and request.get('mode')=='fetch_only','REQUEST_CAMPAIGN_MODE')
        cell=cells[row['cell_id']]
        need(request.get('spec')=={k:cell[k] for k in ('memory_mb','query','scale_factor','target_partitions')},'REQUEST_SPEC_JOIN')
        f=by_memory[cell['memory_mb']]
        need(row.get('deployment_identity')=={k:f[k] for k in ('function_name','version','package_sha256')},'REQUEST_DEPLOYMENT_JOIN')
        identities=request.get('expected_identities',{})
        need(identities.get('config')==config_ref['sha256'] and identities.get('build')==build.get('package_sha256') and identities.get('telemetry')==build.get('telemetry_layer_sha256'),'REQUEST_BUILD_CONFIG_LAYER')
    return {'verified_suffix_request_ids':sorted(r['attempt_id'] for r in records if r['record_type']=='DISPATCH' and r['attempt_id'] not in historical_ids),
            'source_freeze_sha256':freeze_ref['sha256'],'build_manifest_sha256':build_ref['sha256'], 'invoke_allowed':False}
