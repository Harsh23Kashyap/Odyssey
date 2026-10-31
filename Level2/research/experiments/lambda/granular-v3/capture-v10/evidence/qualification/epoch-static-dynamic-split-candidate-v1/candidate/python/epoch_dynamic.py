"""Exact V5 dynamic native projection; optional immutable static reader only."""
import ast,hashlib,json
from pathlib import Path
CONTROLLER_SHA="848ed0823887cc01799d8091b61b404d24ac5d997205b966bd12d3025a4af912"
def need(ok, code):
    if not ok:
        raise ValueError(code)

def sha(raw):
    return hashlib.sha256(raw).hexdigest()

def read(root, ref):
    rel = Path(ref['path'])
    need(not rel.is_absolute() and '..' not in rel.parts, 'RELATIVE_PATH')
    need(not any((x in str(rel).lower() for x in ('reserve', 'confirmation', 'sealed'))), 'PROTECTED_PATH')
    p = root
    for part in rel.parts:
        p = p / part
        need(not p.is_symlink(), 'SYMLINK')
    raw = p.read_bytes()
    need(type(ref['bytes']) is int and len(raw) == ref['bytes'] and (sha(raw) == ref['sha256']), 'REFERENCE_CHANGED')
    return raw

def native_subset(raw):
    need(sha(raw) == CONTROLLER_SHA, 'NATIVE_CONTROLLER_CHANGED')
    names = {'CellState', 'unexpected_recorder_failure', 'terminal_failure_requires_review', 'has_extension_terminal_error'}
    nodes = [n for n in ast.parse(raw).body if isinstance(n, (ast.ClassDef, ast.FunctionDef)) and n.name in names]
    need({n.name for n in nodes} == names, 'NATIVE_APIS_MISSING')
    env = {}
    exec(compile(ast.Module(body=nodes, type_ignores=[]), '<original-native-controller>', 'exec'), env)
    return env

class EpochView:
    """Pure proposed state split. Existing fatal functions remain unchanged."""

    def __init__(self, binding, records, current_attempt_ids, definition, native, *, old_runtime, new_runtime, order=None):
        need(old_runtime != new_runtime, 'GENUINELY_NEW_RUNTIME_REQUIRED')
        self.binding = binding
        self.records = list(records)
        self.native = native
        self.current_ids = set(current_attempt_ids)
        self.carried = {c['cell_id']: c for c in binding['complete_cells']}
        self.scientific_ids = {a for c in self.carried.values() for a in c['eligible_attempt_ids']}
        self.definition = definition
        self.states = {}
        self.charged = {}
        pending = None
        for row in self.records:
            aid = row['attempt_id']
            kind = row['record_type']
            cid = row['cell_id']
            if kind == 'DISPATCH':
                need(pending is None and aid not in self.charged, 'PENDING_OR_DUPLICATE_DISPATCH')
                self.charged[aid] = row
                pending = aid
                if aid in self.current_ids:
                    need(cid not in self.carried, 'CANNOT_RECOLLECT_CARRIED_CELL')
            else:
                need(kind in ('OUTCOME', 'RESOLUTION') and aid == pending, 'ORPHAN_TERMINAL')
                need(cid == self.charged[aid]['cell_id'], 'CELL_JOIN')
                pending = None
                if aid in self.current_ids:
                    need(native['unexpected_recorder_failure']('calibration', row) is None, 'FATAL_CURRENT_RUNTIME')
                    need(not row.get('qualification', {}).get('qualification_errors'), 'CURRENT_QUALIFICATION_FAILURE')
                    need(not (row.get('observation', {}).get('query_success') is True and row.get('qualification', {}).get('query_correct') is False), 'CURRENT_CORRECTNESS_FAILURE')
                    if kind == 'RESOLUTION':
                        need(row.get('qualification', {}).get('benchmark_eligible') is not True, 'RESOLUTION_NOT_SUCCESS')
        need(pending is None, 'PENDING_INVOCATION')
        historical = set(binding['charged_attempt_ids'])
        need(historical <= set(self.charged), 'HISTORICAL_CHARGES_MISSING')
        need(self.current_ids <= set(self.charged) and (not self.current_ids & historical), 'RUNTIME_IDS_NOT_DISJOINT')
        cell_ids = {r['cell_id'] for r in self.records} if order is None else {r['cell_id'] for r in order}
        need({r['cell_id'] for r in self.records} <= cell_ids, 'FOREIGN_CELL')
        for cid in cell_ids:
            state = native['CellState'](definition, [r for r in self.records if r['cell_id'] == cid], self.current_ids, cell_id=cid)
            need(len(state.dispatches) <= state.definition['cap'], 'ATTEMPT_CAP_EXCEEDED')
            self.states[cid] = state

    def complete(self, cid):
        return cid in self.carried or self.states[cid].complete

    def cohort(self, cid, observation, eligible):
        need(cid not in self.carried, 'CARRIED_CELL_DISPATCH_FORBIDDEN')
        return self.states[cid].cohort(observation, eligible)

    def scientific_attempt_ids(self):
        return self.scientific_ids | self.current_ids

    def export_flags(self, row):
        aid = row['attempt_id']
        return {'runtime_current': aid in self.current_ids, 'scientific_carried_complete_cell': aid in self.scientific_ids, 'dispatch_charge_preserved': aid in self.charged}

    def platform_scopes(self):
        return {'current_runtime_attempt_ids': sorted(self.current_ids), 'carried_original_attempt_ids': sorted(self.scientific_ids), 'all_charged_attempt_ids': sorted(self.charged), 'reuse_original_platform_proofs_only': True}

def derive_current_ids(records, deployment_index, order, historical_ids):
    """Native deployment identity equality, with strict suffix coverage."""
    functions = deployment_index['functions']
    by_memory = {r['memory_mb']: r for r in functions}
    need(len(by_memory) == len(functions), 'DUPLICATE_MEMORY')
    memory = {r['cell_id']: r['memory_mb'] for r in order}
    need(len(memory) == len(order), 'DUPLICATE_CELL')
    for f in functions:
        v = f['version']
        need(isinstance(v, str) and v.isascii() and v.isdecimal() and (int(v) > 0) and (str(int(v)) == v), 'IMMUTABLE_VERSION_REQUIRED')
        need(isinstance(f['function_name'], str) and f['function_name'], 'FUNCTION_REQUIRED')
        need(isinstance(f['package_sha256'], str) and len(f['package_sha256']) == 64, 'PACKAGE_HASH_REQUIRED')
    dispatches = {}
    terminals = set()
    pending = None
    current = set()
    for r in records:
        aid = r['attempt_id']
        kind = r['record_type']
        need(r.get('block') == 'calibration', 'FOREIGN_BLOCK')
        need(r['cell_id'] in memory, 'FOREIGN_CELL')
        if kind == 'DISPATCH':
            need(pending is None and aid not in dispatches, 'PENDING_OR_DUPLICATE_DISPATCH')
            dispatches[aid] = r
            pending = aid
            f = by_memory.get(memory[r['cell_id']])
            need(f is not None, 'MEMORY_NOT_DEPLOYED')
            identity = {k: f[k] for k in ('function_name', 'version', 'package_sha256')}
            matches = r.get('deployment_identity') == identity
            need(not (aid in historical_ids and matches), 'HISTORICAL_RUNTIME_REUSED')
            need(aid in historical_ids or matches, 'UNREVIEWED_SUFFIX_RUNTIME')
        else:
            need(kind in ('OUTCOME', 'RESOLUTION') and aid == pending and (aid not in terminals), 'ORPHAN_TERMINAL')
            need(r['cell_id'] == dispatches[aid]['cell_id'], 'CELL_JOIN')
            terminals.add(aid)
            pending = None
            if aid not in historical_ids:
                current.add(aid)
    need(pending is None, 'PENDING_INVOCATION')
    need(set(historical_ids) <= set(dispatches), 'HISTORICAL_CHARGES_MISSING')
    return current

def view_from_native_identity(binding, records, deployment_index, order, definition, native, *, old_runtime, new_runtime, root, config_ref, freeze_ref, build_ref, static_reader=None, request_reader=None):
    verify_suffix_requests(root, records, set(binding['charged_attempt_ids']), config_ref=config_ref, freeze_ref=freeze_ref, build_ref=build_ref, deployment_index=deployment_index, order=order, static_reader=static_reader, request_reader=request_reader)
    ids = derive_current_ids(records, deployment_index, order, set(binding['charged_attempt_ids']))
    return EpochView(binding, records, ids, definition, native, old_runtime=old_runtime, new_runtime=new_runtime, order=order)

def verify_suffix_requests(root, records, historical_ids, *, config_ref, freeze_ref, build_ref, deployment_index, order, static_reader=None, request_reader=None):
    """Verify request and manifest identity joins; native gates validate source closure."""
    _read_static = (lambda root, ref: static_reader(ref)) if static_reader is not None else read
    root = Path(root).resolve(strict=True)
    def _read_request(reference):
        if request_reader is None:return read(root,reference)
        rel=Path(reference['path']);need(not rel.is_absolute()and '..'not in rel.parts,'RELATIVE_PATH');need(not any(x in str(rel).lower()for x in ('reserve','confirmation','sealed')),'PROTECTED_PATH')
        target=root
        for part in rel.parts:target/=part;need(not target.is_symlink(),'SYMLINK')
        raw=request_reader(str(rel));need(type(reference['bytes'])is int and len(raw)==reference['bytes']and sha(raw)==reference['sha256'],'REFERENCE_CHANGED');return raw
    config = json.loads(_read_static(root, config_ref))
    freeze = json.loads(_read_static(root, freeze_ref))
    build = json.loads(_read_static(root, build_ref))
    need(build.get('source_freeze_sha256') == freeze_ref['sha256'], 'BUILD_FREEZE_JOIN')
    need(build.get('package_sha256') == deployment_index.get('generation', {}).get('worker_package_sha256'), 'BUILD_DEPLOYMENT_JOIN')
    need(config.get('platform_capture', {}).get('mode') == 'telemetry_api', 'EXTERNAL_TELEMETRY_MODE_REQUIRED')
    by_memory = {r['memory_mb']: r for r in deployment_index['functions']}
    cells = {r['cell_id']: r for r in order}
    for row in records:
        if row['record_type'] != 'DISPATCH' or row['attempt_id'] in historical_ids:
            continue
        ref = {'path': row['request_path'], 'bytes': None, 'sha256': row['request_sha256']}
        path = Path(ref['path'])
        need(not path.is_absolute() and '..' not in path.parts, 'RELATIVE_PATH')
        target = root / path
        need(not target.is_symlink(), 'SYMLINK')
        if request_reader is not None:
            need(not any(x in str(path).lower()for x in ('reserve','confirmation','sealed')),'PROTECTED_PATH')
            current=root
            for part in path.parts:current/=part;need(not current.is_symlink(),'SYMLINK')
        raw = request_reader(str(path)) if request_reader is not None else target.read_bytes()
        ref['bytes'] = len(raw)
        request = json.loads(_read_request(ref))
        need(request.get('attempt_id') == row['attempt_id'] and request.get('cell_id') == row['cell_id'] and (request.get('block') == 'calibration'), 'REQUEST_JOIN')
        need(request.get('campaign_id') == config.get('campaign_id') and request.get('mode') == 'fetch_only', 'REQUEST_CAMPAIGN_MODE')
        cell = cells[row['cell_id']]
        need(request.get('spec') == {k: cell[k] for k in ('memory_mb', 'query', 'scale_factor', 'target_partitions')}, 'REQUEST_SPEC_JOIN')
        f = by_memory[cell['memory_mb']]
        need(row.get('deployment_identity') == {k: f[k] for k in ('function_name', 'version', 'package_sha256')}, 'REQUEST_DEPLOYMENT_JOIN')
        identities = request.get('expected_identities', {})
        need(identities.get('config') == config_ref['sha256'] and identities.get('build') == build.get('package_sha256') and (identities.get('telemetry') == build.get('telemetry_layer_sha256')), 'REQUEST_BUILD_CONFIG_LAYER')
    return {'verified_suffix_request_ids': sorted((r['attempt_id'] for r in records if r['record_type'] == 'DISPATCH' and r['attempt_id'] not in historical_ids)), 'source_freeze_sha256': freeze_ref['sha256'], 'build_manifest_sha256': build_ref['sha256'], 'invoke_allowed': False}
