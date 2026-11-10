"""Reproduce overhead-only coverage from one pinned closed ledger prefix."""
from __future__ import annotations
import hashlib
import json
import datetime
import shutil
import sys
import tempfile
from collections import Counter
from dataclasses import replace
from pathlib import Path

CAP = Path(__file__).resolve().parents[2]
OUT = Path(__file__).resolve().parent / 'snapshot-v2.json'
CELL_OUT = Path(__file__).resolve().parent / 'per-cell-details-v2.json'
PREFIX = CAP / 'Q/settled-recorder-loss-4bef18e4-v1/closed-ledger-prefix/overhead-ledger-prefix.jsonl'
PINNED_PYTHON = Path('/Users/harshkashyap/.cache/edinburgh-granular-v3/controller-runtime-v1/bin/python')
EXPECTED = {
    'prefix_bytes': 428879297,
    'prefix_sha256': '77eba1f3733aa904dc8bd5f0ed4b8dc1e8d2aaec7b424284b9040e710e19b700',
    'campaign_sha256': '68d26e8c6a005fe9054bf40c4bb4b0dccb923c082979c867f2401735563e43da',
    'source_freeze_sha256': 'b53adbfc06d7b44fa97d4477780b3cd346eaddecca44ec6c8fd9ed843ab6bbd5',
    'build_manifest_sha256': 'ac9375302948882f61b84f4f32bfc9639458b0b9bf626f2a8a56d4f605e0228c',
    'runtime99_source_freeze_sha256': '99a0fdc081f4435d23820418dc2d0b8ba85c9f2a2e208ce276e8dc2f0078b084',
    'runtime99_build_manifest_sha256': '2731cf75f942e937a06d874f624c940b7031f5c4836ddde087cdb0d80fa04b3b',
    'runtime99_worker_sha256': 'abb21034d154c6129e7dd73bfd63cc4e29f4f91759c0ac7245ac3daa375d1aad',
    'runtime99_layer_sha256': 'eba0ae73fd2ec7a82d466fab5e705ae3e3a6ec94d5fdda2e679349fffe00224a',
    'restart_review_sha256': '99b3805f9642114f87c95e8d746400ec96ed87431b99650f37c474acc5edb4c1',
    'deployment_index_sha256': 'ee0745761bfaf68125cf4051736e0e11ea2b5455d81b5fc21cee3af650ef7fee',
    'overhead_order_sha256': '3d2004f87f413017f96d257b43ec138d7218831a9404b667e94c4bbd1d2de92a',
    'controller_sha256': '02e766e2deb5d1146b5ebd9cc7bbfd1c8605a0e4f685e5da33f9d749aa1a920a',
    'fresh_budget_policy_sha256': 'c9b0d4d1a4f748baa2f5c7eda9dfbd9276c839a6b526f14856796ba008dc9a13',
    'campaign_source_sha256': '8367bf84e4578cb35c918f666bfb167ac045fd58991c423c3cdde83df320a9c5',
}

def sha_bytes(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()

def sha_file(p: Path) -> str:
    h = hashlib.sha256()
    with p.open('rb') as f:
        while chunk := f.read(1024 * 1024):
            h.update(chunk)
    return h.hexdigest()

def copy_exact(source: Path, root: Path, relative: str) -> Path:
    if source.is_symlink() or not source.is_file():
        raise RuntimeError('INPUT_NOT_REGULAR:' + str(source))
    dest = root / relative
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(source, dest)
    if source.stat().st_size != dest.stat().st_size or sha_file(source) != sha_file(dest):
        raise RuntimeError('COPY_HASH_MISMATCH:' + relative)
    return dest

if Path(sys.executable).resolve() != PINNED_PYTHON.resolve():
    raise RuntimeError('PINNED_PYTHON_REQUIRED:' + sys.executable)
if not CAP.is_dir() or CAP.name != 'capture-v10':
    raise RuntimeError('CAP_ROOT_MISMATCH')
if not PREFIX.is_file() or PREFIX.is_symlink():
    raise RuntimeError('PREFIX_NOT_REGULAR')
raw = PREFIX.read_bytes()
if len(raw) != EXPECTED['prefix_bytes'] or sha_bytes(raw) != EXPECTED['prefix_sha256']:
    raise RuntimeError('PREFIX_PIN_MISMATCH')

sys.path.insert(0, str(CAP / 'python'))
import controller
from fresh_qualification_budget_policy import OVERHEAD_APPROVED_CELLS
from deployment_generation import generation_index_path

config_path = CAP / 'config/campaign.json'
freeze_path = CAP / 'evidence/source/freeze.json'
build_path = CAP / 'evidence/build/manifest.json'
controller_path = CAP / 'python/controller.py'
config_raw = config_path.read_bytes()
if sha_bytes(config_raw) != EXPECTED['campaign_sha256']:
    raise RuntimeError('CONFIG_PIN_MISMATCH')
if sha_file(freeze_path) != EXPECTED['source_freeze_sha256']:
    raise RuntimeError('SOURCE_FREEZE_PIN_MISMATCH')
if sha_file(build_path) != EXPECTED['build_manifest_sha256']:
    raise RuntimeError('BUILD_MANIFEST_PIN_MISMATCH')
if sha_file(controller_path) != EXPECTED['controller_sha256']:
    raise RuntimeError('CONTROLLER_PIN_MISMATCH')
if sha_file(CAP / 'python/fresh_qualification_budget_policy.py') != EXPECTED['fresh_budget_policy_sha256']:
    raise RuntimeError('FRESH_BUDGET_POLICY_PIN_MISMATCH')
if sha_file(CAP / 'python/campaign.py') != EXPECTED['campaign_source_sha256']:
    raise RuntimeError('CAMPAIGN_SOURCE_PIN_MISMATCH')
config = json.loads(config_raw)
if config.get('campaign_id') != 'lambda-granular-v3-capture-r10':
    raise RuntimeError('CAMPAIGN_ID_MISMATCH')

# Strictly parse only this named overhead prefix; never call generic status/export.
lines = raw.splitlines(keepends=True)
if not lines or any(not line.endswith(b'\n') for line in lines):
    raise RuntimeError('PREFIX_TORN')
records = [controller._recorder_review_strict_json(line) for line in lines]
if len(records) != 1600:
    raise RuntimeError('PREFIX_LINE_COUNT_MISMATCH')
dispatch_ids = [r['attempt_id'] for r in records if r.get('record_type') == 'DISPATCH']
outcome_ids = [r['attempt_id'] for r in records if r.get('record_type') in ('OUTCOME', 'RESOLUTION')]
if (len(dispatch_ids) != 800 or len(outcome_ids) != 800
        or len(set(dispatch_ids)) != 800 or len(set(outcome_ids)) != 800
        or set(dispatch_ids) != set(outcome_ids)):
    raise RuntimeError('PREFIX_SETTLEMENT_COUNTS_OR_UNIQUENESS')
positions = {r['attempt_id']: i for i, r in enumerate(records) if r.get('record_type') == 'DISPATCH'}
if any(positions[r['attempt_id']] >= i for i, r in enumerate(records)
       if r.get('record_type') in ('OUTCOME', 'RESOLUTION')):
    raise RuntimeError('PREFIX_SETTLEMENT_ORDER')
order = controller.cells(config, 'overhead')
if len(order) != 320:
    raise RuntimeError('OVERHEAD_ORDER_COUNT_MISMATCH')
order_sha = hashlib.sha256(json.dumps(order, sort_keys=True, separators=(',', ':'), allow_nan=False).encode()).hexdigest()
if order_sha != EXPECTED['overhead_order_sha256']:
    raise RuntimeError('OVERHEAD_ORDER_PIN_MISMATCH')

# Resolve exact active operation generation locally. This is file-only and receives
# purpose=overhead; the deployment cohort is then recomputed against the supplied
# prefix in an isolated root so it cannot read the live overhead or reserve ledgers.
manifest = json.loads(build_path.read_bytes())
worker_source = CAP / manifest['worker_package_path']
layer_source = CAP / manifest['telemetry_layer_path']
generation, bridge = controller.resolve_operation_generation(CAP, config, worker_source, layer_source, purpose='overhead')
if (generation.source_freeze_sha256 != EXPECTED['runtime99_source_freeze_sha256']
        or generation.build_manifest_sha256 != EXPECTED['runtime99_build_manifest_sha256']
        or generation.worker_package_sha256 != EXPECTED['runtime99_worker_sha256']
        or generation.telemetry_layer_sha256 != EXPECTED['runtime99_layer_sha256']):
    raise RuntimeError('ACTIVE_RUNTIME99_IDENTITY_MISMATCH')
index_source = generation_index_path(generation)
index_sha = sha_file(index_source)
restart_source = CAP / 'evidence/reviews/deployment-generation-restarts/overhead.json'
restart_sha = sha_file(restart_source) if restart_source.is_file() else None
if index_sha != EXPECTED['deployment_index_sha256']:
    raise RuntimeError('DEPLOYMENT_INDEX_PIN_MISMATCH')
if restart_sha != EXPECTED['restart_review_sha256']:
    raise RuntimeError('RESTART_REVIEW_PIN_MISMATCH')

with tempfile.TemporaryDirectory(prefix='overhead-coverage-800-') as td:
    isolated = Path(td)
    # Copy only the files needed by the overhead-generation and cohort routines.
    copy_exact(config_path, isolated, 'config/campaign.json')
    copy_exact(freeze_path, isolated, 'evidence/source/freeze.json')
    copy_exact(build_path, isolated, 'evidence/build/manifest.json')
    copy_exact(worker_source, isolated, manifest['worker_package_path'])
    copy_exact(layer_source, isolated, manifest['telemetry_layer_path'])
    copy_exact(restart_source, isolated, 'evidence/reviews/deployment-generation-restarts/overhead.json')
    copy_exact(PREFIX, isolated, 'evidence/raw/overhead.jsonl')
    temp_generation_dir = isolated / 'evidence/deployment/generations' / generation.source_freeze_sha256 / generation.build_manifest_sha256
    temp_generation_dir.mkdir(parents=True, exist_ok=True)
    copy_exact(index_source, isolated, str((temp_generation_dir / 'index.json').relative_to(isolated)))
    isolated_generation = replace(generation, directory=temp_generation_dir)
    epoch = controller.calibration_epoch_view(isolated, config, 'overhead', order, records, isolated_generation)
    if epoch is not None:
        raise RuntimeError('UNEXPECTED_OVERHEAD_CALIBRATION_EPOCH')
    cohort = controller.deployment_generation_cohort(
        isolated, config, 'overhead', order, records, require_restart_review=True,
        generation_override=isolated_generation, generation_bridge=bridge)
    eligible_ids = set(cohort['current_attempt_ids'] or [])
    states = controller.cell_terminal_states(config['blocks']['overhead'], order, records, eligible_ids, epoch_view=epoch)
    by_cell = {}
    for cell in order:
        related = [r for r in records if r['cell_id'] == cell['cell_id']]
        state = controller.CellState(config['blocks']['overhead'], related, eligible_ids, cell_id=cell['cell_id'])
        by_cell[cell['cell_id']] = state

statuses = {k: sum(row['terminal_status'] == k for row in states.values())
            for k in ('COMPLETE', 'COMPLETE_CARRIED_ORIGINAL_PROOF', 'INCOMPLETE', 'CAP_EXHAUSTED', 'PENDING_TRANSPORT_OR_ARCHIVE')}
if sum(statuses.values()) != 320:
    raise RuntimeError('STATUS_PARTITION_MISMATCH')
current_conditioning_streak_sum = sum(state.conditioned for state in by_cell.values())
qualified_conditioning = sum(1 for row in records
    if row.get('record_type') in ('OUTCOME', 'RESOLUTION') and row.get('attempt_id') in eligible_ids
    and row.get('qualification', {}).get('benchmark_eligible') is True and row.get('cohort') == 'conditioning')
retained = sum(state.retained for state in by_cell.values())
retained_required = len(order) * config['blocks']['overhead']['retained']
remaining = sum(max(0, config['blocks']['overhead']['retained'] - by_cell[cell['cell_id']].retained) for cell in order)
cap_exhausted_remaining = sum(max(0, config['blocks']['overhead']['retained'] - by_cell[cid].retained)
                              for cid, row in states.items() if row['terminal_status'] == 'CAP_EXHAUSTED')
pending_attempts = sorted({aid for state in by_cell.values() for aid in state.pending})
current_outcomes = sum(row.get('attempt_id') in eligible_ids for row in records if row['record_type'] in ('OUTCOME','RESOLUTION'))
historical_outcomes = len(cohort.get('historical_attempt_ids', []))
if current_outcomes + historical_outcomes != sum(row['record_type'] in ('OUTCOME','RESOLUTION') for row in records):
    raise RuntimeError('COHORT_PARTITION_MISMATCH')

approved_overhead_cells = set(OVERHEAD_APPROVED_CELLS)
per_cell = []
cap_sensitive_cells = []
base_cap = config['blocks']['overhead']['cap']
retained_target = config['blocks']['overhead']['retained']
for cell in order:
    cid = cell['cell_id']
    state = by_cell[cid]
    terminal = states[cid]
    related = [row for row in records if row.get('cell_id') == cid]
    dispatch_rows = [row for row in related if row.get('record_type') == 'DISPATCH']
    outcome_rows = [row for row in related if row.get('record_type') in ('OUTCOME','RESOLUTION')]
    current_rows = [row for row in outcome_rows if row.get('attempt_id') in eligible_ids]
    current_conditioning_n = sum(1 for row in current_rows
        if row.get('qualification', {}).get('benchmark_eligible') is True and row.get('cohort') == 'conditioning')
    current_failure_counts = Counter((row.get('observation', {}).get('failure') or {}).get('category','UNKNOWN')
        for row in current_rows if row.get('qualification', {}).get('benchmark_eligible') is not True)
    approved_override = cid in approved_overhead_cells
    sensitive = approved_override and terminal['terminal_status'] == 'CAP_EXHAUSTED'
    if sensitive:
        cap_sensitive_cells.append(cid)
    if approved_override:
        exact_status = None if sensitive else terminal['terminal_status']
        approval_ref = {
            'policy_path':'python/fresh_qualification_budget_policy.py',
            'policy_sha256':EXPECTED['fresh_budget_policy_sha256'],
            'approved_cells_constant':'OVERHEAD_APPROVED_CELLS',
            'policy_rule':'approved cap is baseline dispatches plus additional_per_cell; exact numeric override is intentionally unresolved because its contract descriptor is outside this bounded input set.'
        }
        effective_cap = None
        cap_basis = 'APPROVED_PER_CELL_OVERRIDE_NUMERIC_VALUE_NOT_READ_IN_THIS_SCOPE'
    else:
        exact_status = terminal['terminal_status']
        approval_ref = None
        effective_cap = base_cap
        cap_basis = 'config/campaign.json blocks.overhead.cap; cell not in the two named overhead override cells'
    per_cell.append({
        'cell_id':cid,
        'spec':cell,
        'terminal_status_under_base_cap':terminal['terminal_status'],
        'terminal_status_under_actual_policy':exact_status,
        'feasibility_status_from_installed_cell_terminal_states':terminal['feasibility_status'],
        'lifetime_dispatches':len(dispatch_rows),
        'lifetime_settlements':len(outcome_rows),
        'current_generation_attempts':terminal['current_generation_attempts'],
        'current_generation_failures_not_benchmark_eligible':sum(current_failure_counts.values()),
        'current_generation_failure_counts':dict(sorted(current_failure_counts.items())),
        'current_generation_qualified_conditioning_outcomes':current_conditioning_n,
        'current_conditioning_streak':state.conditioned,
        'current_generation_qualified_retained_observations':state.retained,
        'retained_required_per_cell':retained_target,
        'remaining_required_retained_observations':max(0,retained_target-state.retained),
        'pending_attempt_ids':state.pending,
        'configured_base_cap':base_cap,
        'effective_cap_if_resolved':effective_cap,
        'cap_basis':cap_basis,
        'per_cell_approval_reference':approval_ref,
        'cap_override_sensitive':sensitive
    })
if len(per_cell) != 320:
    raise RuntimeError('PER_CELL_DETAIL_COUNT_MISMATCH')

cell_doc = {
 'schema_version':1,
 'status':'OVERHEAD_PER_CELL_DETAILS_DERIVED',
 'source_prefix_sha256':EXPECTED['prefix_sha256'],
 'config_sha256':EXPECTED['campaign_sha256'],
 'overhead_order_sha256':order_sha,
 'runtime_generation_index_sha256':index_sha,
 'restart_review_sha256':restart_sha,
 'per_cell':per_cell
}
CELL_OUT.write_text(json.dumps(cell_doc, indent=2, sort_keys=True)+'\n')
cell_details_sha = sha_file(CELL_OUT)

snapshot = {
 'schema_version': 1,
 'status': 'OVERHEAD_PREFIX_COVERAGE_DERIVED',
 'derived_utc': datetime.datetime.now(datetime.timezone.utc).isoformat(),
 'scope': 'Overhead block only; exact 800-dispatch/800-outcome closed prefix. No overall campaign progress, success rate, or reserve state.',
 'source_prefix': {'path': str(PREFIX.relative_to(CAP)), 'bytes': len(raw), 'sha256': sha_bytes(raw), 'lines': len(lines), 'dispatches': len(dispatch_ids), 'outcomes': len(outcome_ids), 'unique_attempt_ids': len(set(dispatch_ids)), 'all_outcomes_follow_dispatch': True},
 'active_inputs': {
   'controller_sha256': EXPECTED['controller_sha256'], 'config_sha256': EXPECTED['campaign_sha256'],
   'current_source_freeze_sha256': EXPECTED['source_freeze_sha256'], 'current_build_manifest_sha256': EXPECTED['build_manifest_sha256'],
   'runtime_generation': {'source_freeze_sha256': generation.source_freeze_sha256,
      'build_manifest_sha256': generation.build_manifest_sha256, 'worker_package_sha256': generation.worker_package_sha256,
      'telemetry_layer_sha256': generation.telemetry_layer_sha256, 'function_prefix': generation.function_prefix},
   'deployment_index_path': str(index_source.relative_to(CAP)), 'deployment_index_sha256': index_sha,
   'restart_review_path': str(restart_source.relative_to(CAP)), 'restart_review_sha256': restart_sha,
   'restart_review_baseline_bytes': json.loads(restart_source.read_bytes()).get('baseline_ledger_prefix_bytes'),
   'restart_review_baseline_sha256': json.loads(restart_source.read_bytes()).get('baseline_ledger_prefix_sha256'),
   'overhead_order_sha256': order_sha, 'overhead_cells': len(order), 'cohort_identity': cohort['identity'],
   'restart_review_bound': cohort.get('restart_review_sha256'), 'calibration_epoch': None,
   'fresh_budget_policy_path':'python/fresh_qualification_budget_policy.py',
   'fresh_budget_policy_sha256':EXPECTED['fresh_budget_policy_sha256'],
   'campaign_configuration_source_path':'python/campaign.py',
   'campaign_configuration_source_sha256':EXPECTED['campaign_source_sha256'],
   'fresh_budget_overhead_approved_cells':sorted(approved_overhead_cells),
   'base_overhead_cap':base_cap,
   'cap_authority_note':'campaign.configuration applies fresh-policy approved_cell_caps to overhead. The pinned policy source names exactly two overhead override cells; both are complete in this prefix. Their numeric cap values are not read because the approval contract is outside the bounded input set. The sole cap-exhausted cell is not in the approved override list, so its effective cap is the configured base cap of 8.',
   'bridge_provenance': bridge,
 },
 'coverage': {
   'complete_cells': statuses['COMPLETE'], 'carried_complete_cells': statuses['COMPLETE_CARRIED_ORIGINAL_PROOF'],
   'incomplete_cells': statuses['INCOMPLETE'], 'cap_exhausted_cells': statuses['CAP_EXHAUSTED'],
   'pending_cells': statuses['PENDING_TRANSPORT_OR_ARCHIVE'], 'cells_total': 320,
   'current_generation_qualified_conditioning_outcomes': qualified_conditioning,
   'current_conditioning_streak_sum_not_cumulative': current_conditioning_streak_sum,
   'current_generation_qualified_benchmark_eligible_outcomes': qualified_conditioning + retained,
   'qualified_retained_observations': retained,
   'retained_required_total': retained_required, 'remaining_required_retained_observations': remaining,
   'remaining_retained_slots_in_cap_exhausted_cells': cap_exhausted_remaining,
   'current_generation_cohort_outcomes_not_all_qualified': current_outcomes,
   'historical_generation_outcomes_excluded_from_current_coverage': historical_outcomes,
   'pending_attempt_ids': pending_attempts,
   'feasibility_status_counts': dict(sorted(Counter(row['feasibility_status'] for row in states.values()).items())),
   'cap_exhausted_feasibility_statuses': sorted({row['feasibility_status'] for row in states.values() if row['terminal_status'] == 'CAP_EXHAUSTED'}),
   'cap_exhausted_feasibility_note': 'Use installed terminal-state rule output; recorder/archive failures alone do not prove infeasibility.',
   'cap_override_sensitive_cells': cap_sensitive_cells,
   'status_partition_exact_under_current_inputs': len(cap_sensitive_cells) == 0,
   'status_partition_limitation': None if not cap_sensitive_cells else 'At least one approved per-cell cap override is at the base-cap boundary; exact contract numeric cap is outside this bounded input set, so status counts are provisional for that cell.'
 },
 'derivation_script': {'path': str(Path(__file__).relative_to(CAP)), 'sha256': sha_file(Path(__file__)), 'python_executable': str(PINNED_PYTHON)},
 'per_cell_details_ref': {'path':str(CELL_OUT.relative_to(CAP)),'bytes':CELL_OUT.stat().st_size,'sha256':cell_details_sha},
 'method': {
   'cell_order': 'controller.cells(config, "overhead") from the pinned campaign config and seed',
   'current_generation': 'controller.resolve_operation_generation(..., purpose="overhead") plus controller.deployment_generation_cohort(..., require_restart_review=True) evaluated in a disposable root containing only this exact overhead prefix and required local generation/restart artifacts',
   'cell_state': 'controller.cell_terminal_states and controller.CellState with current_generation_attempt_ids; pending/caps still count all dispatches per installed semantics',
   'reserve_access': False, 'live_ledger_read': False, 'live_ledger_write': False, 'cloud_calls': False,
   'test_or_attempt_budget_used_as_progress': False,
   'effective_overhead_cap_source': 'config base cap 8 plus only the two named fresh-qualification policy exception cells. campaign.configuration source is hash-pinned but not invoked because that would validate current budget prefixes; numeric overrides are not needed to classify the two completed exception cells. The cap-exhausted cell is not an exception.'
 },
 'limitations': [
   'The prefix is historical and immutable; resumed overhead attempts after its terminal are outside this snapshot.',
   'A retained slot deficit counts required qualified retained observations, not attempts. Future conditioning, lifecycle resets, correctness/trace/archive failures, pending calls, or cap exhaustion can require more attempts or prevent completion.',
   'Carried completions are reported only if installed calibration epoch semantics provide them; this overhead block has no calibration epoch view.',
   'The two separate fresh-budget override cells are listed in source policy; their numeric caps were not resolved here, but both are already complete, so they do not affect this block status partition. The Q18 cap-exhausted cell is not in the approved override list.'
 ]
}
OUT.write_text(json.dumps(snapshot, indent=2, sort_keys=True)+'\n')
print(json.dumps({'status':snapshot['status'],'snapshot':str(OUT),'per_cell_details':str(CELL_OUT),'coverage':snapshot['coverage'],'active_runtime':snapshot['active_inputs']['runtime_generation']},sort_keys=True))
