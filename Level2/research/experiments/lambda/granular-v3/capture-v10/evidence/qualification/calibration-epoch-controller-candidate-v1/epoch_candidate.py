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

def load_binding(root, binding_ref):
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
    def __init__(self,binding,records,current_attempt_ids,definition,native,*,old_runtime,new_runtime):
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
                need(kind in ('OUTCOME','RESOLUTION') and aid==pending,'ORPHAN_TERMINAL');pending=None
                if aid in self.current_ids:
                    need(native['unexpected_recorder_failure']('calibration',row) is None,'FATAL_CURRENT_RUNTIME')
                    need(not row.get('qualification',{}).get('qualification_errors'),'CURRENT_QUALIFICATION_FAILURE')
                    if kind=='RESOLUTION':need(row.get('qualification',{}).get('benchmark_eligible') is not True,'RESOLUTION_NOT_SUCCESS')
        need(pending is None,'PENDING_INVOCATION')
        historical=set(binding['charged_attempt_ids']);need(historical<=set(self.charged),'HISTORICAL_CHARGES_MISSING')
        need(self.current_ids<=set(self.charged) and not self.current_ids&historical,'RUNTIME_IDS_NOT_DISJOINT')
        for cid in {r['cell_id']for r in self.records}:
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
