"""Exact approved overhead admission scope, without changing raw completeness."""
from platform_exact_failure_accounting import account

def scoped_admission(records, proposal, approval, scope, integrity, joins, process_status):
    """Assess approved scope independently from unchanged raw completeness flags."""
    def require(condition, code):
        if not condition:
            raise ValueError('EXACT_FAILURE_ADMISSION_' + code)

    require(approval.get('owner_answer') == 'Approve this exact amendment' and
            approval.get('automatic_future_exceptions') is False and
            approval.get('prior_charges_preserved') is True, 'APPROVAL')
    expected = {r['attempt_id'] for r in proposal['failure_attempts']}
    require(len(proposal['failure_attempts']) == 10 and len(expected) == 10 and
            len(approval.get('attempt_ids', [])) == 10, 'FAILURE_CARDINALITY')
    require(scope.get('platform_completeness_scope') ==
            'CURRENT_DEPLOYMENT_COHORT_ALL_TERMINAL_ATTEMPTS' and
            'scientific_platform_complete' not in scope and
            'scientific_platform_evidence_scope' not in scope, 'SCIENTIFIC_SCOPE')
    require(set(approval.get('attempt_ids', [])) == expected and
            approval.get('overhead_ceiling') == 2291 and
            approval.get('global_ceiling') == 15584, 'APPROVAL_SCOPE')
    current = set(scope['current_cohort_attempt_ids'])
    require(expected <= current, 'FAILURE_COHORT')
    runtime = {r['attempt_id']: r for r in integrity}
    reports = {r['attempt_id']: r for r in joins}
    require(len(runtime) == len(integrity) and len(reports) == len(joins) and
            current <= runtime.keys() and current <= reports.keys(), 'COVERAGE')
    missing = {aid for aid in current if runtime[aid].get('complete') is not True}
    accounting = account(records, proposal, missing)
    require(all(reports[aid].get('status') == 'JOINED' for aid in current), 'REPORTS')
    require(all(runtime[aid].get('logs_dropped_observed') is False for aid in current), 'DROPPED_LOGS')
    status_ids = [row.get('environment_id') for row in process_status]
    required_ids = set(scope.get('current_cohort_environment_ids', []))
    require(bool(required_ids) and len(status_ids) == len(set(status_ids)) and
            set(status_ids) == required_ids, 'PROCESS_STATUS_COVERAGE')
    attributed = set()
    for aid in current:
        ids = runtime[aid].get('environment_ids')
        require(isinstance(ids, list) and bool(ids) and len(ids) == len(set(ids)) and
                set(ids) <= required_ids, 'ATTEMPT_PROCESS_COVERAGE')
        attributed.update(ids)
    require(attributed == required_ids, 'ATTRIBUTED_PROCESS_COVERAGE')
    require(bool(process_status) and all(r.get('status_found') is True and
            r.get('integrity_complete') is True for r in process_status), 'PROCESS_INTEGRITY')
    require(scope.get('current_cohort_reports_complete') is True and
            scope.get('current_cohort_environment_integrity_complete') is True, 'RAW_SCOPE')
    require(scope.get('current_cohort_runtime_done_complete') is False and
            scope.get('current_cohort_platform_complete') is False, 'RAW_FLAGS_PRESERVED')
    # The accounting helper cannot write a gate. The collector separately decides
    # eligibility after terminal-ledger and pagination checks.
    accounting = {key: value for key, value in accounting.items()
                  if key not in ('platform_gate_eligible', 'gate_written')}
    return {**accounting, 'approved_scope_conditions_satisfied': True,
            'accounting_writes_gate': False,
            'collector_terminal_ledger_and_pagination_checks_required': True,
            'admission_scope': 'EXACT_TEN_EXCLUDED_FAILURES_ACCOUNTED_ALL_OTHER_CURRENT_ATTEMPTS_COMPLETE',
            'raw_platform_completeness_preserved': True,
            'current_attempt_count': len(current), 'fully_observed_current_attempt_count': len(current - expected)}


DOCUMENT_PINS = {'platform-overhead-owner-approval-v1.json': '5c4c1e9694e72bf235420c36927915bc59114412f025ded41f94efb88cb64ed8', 'platform-overhead-amendment-proposal-v1.json': 'ccc15ba8638155d7f6eb90c7a71c5536f32113f0184320cbb2a16fa9fb324efc', 'platform-overhead-failure-policy-v1.json': '7cb24cd8d3b88ac001ec18b99e3d174b1bdad9e402fd958cd60ddf47d83dca60'}

def validated_shared_charge_total(shared):
    total = shared.get('total_dispatches')
    blocks = shared.get('blocks', {})
    sessions = shared.get('auditor_session_dispatches')
    query = shared.get('query_dispatches')
    if (shared.get('attempt_ceiling') != 15584 or type(total) is not int or not 0 <= total <= 15584
            or not blocks or type(sessions) is not int or sessions < 0
            or type(query) is not int or query < 0
            or any(type(row.get('dispatches')) is not int or row['dispatches'] < 0
                   or (row.get('allocation') is not None and
                       (type(row['allocation']) is not int or row['allocation'] < 0
                        or row['dispatches'] > row['allocation'])) for row in blocks.values())
            or query != sum(row['dispatches'] for row in blocks.values())
            or total != query + sessions):
        raise ValueError('EXACT_OVERHEAD_SHARED_BUDGET_EXCEEDED')
    return total


def effective_overhead_cell_caps(config, overrides):
    """Apply sparse approved exceptions to the original frozen treatment catalog."""
    from controller import CellState, cells
    catalog = cells(config, 'overhead')
    known = {cell['cell_id'] for cell in catalog}
    if (type(config['blocks']['overhead']['cap']) is not int
            or config['blocks']['overhead']['cap'] != 8
            or not isinstance(overrides, dict) or set(overrides) - known
            or any(type(cap) is not int or cap <= 0 for cap in overrides.values())):
        raise ValueError('EXACT_OVERHEAD_CELL_CAP_CATALOG_INVALID')
    control = {**config['blocks']['overhead'], 'approved_cell_caps': overrides}
    return {cell: CellState(control, [], cell_id=cell).definition['cap'] for cell in sorted(known)}


def approved_overhead_scope(root, config, block, records, scope, integrity, joins, process_status):
    """Load the exact approved amendment; every raw completeness flag is preserved."""
    if block != 'overhead' or config.get('campaign_id') != 'lambda-granular-v3-capture-r10':
        return None
    from campaign import require_gate, require_verified_sources
    from archive import verify_sources
    for gate in ('verify-local', 'freeze-source', 'build'):
        require_gate(root, gate)
    require_verified_sources(root)
    verify_sources(root)
    from pathlib import Path
    import hashlib, json
    root = Path(root).resolve()
    documents = {}
    refs = []
    for name, expected in DOCUMENT_PINS.items():
        path = root / 'python' / name
        if path.is_symlink() or path.resolve() != path or not path.is_file():
            raise ValueError('EXACT_OVERHEAD_POLICY_PATH')
        data = path.read_bytes()
        if hashlib.sha256(data).hexdigest() != expected:
            raise ValueError('EXACT_OVERHEAD_POLICY_HASH')
        documents[name] = json.loads(data)
        refs.append({'path': 'python/' + name, 'sha256': expected, 'bytes': len(data)})
    approval = documents['platform-overhead-owner-approval-v1.json']
    proposal = documents['platform-overhead-amendment-proposal-v1.json']
    policy = documents['platform-overhead-failure-policy-v1.json']
    policy_ids = [row['attempt_id'] for row in policy['failure_attempts']]
    policy_bindings = [ref for ref in proposal['evidence_refs'] if ref['path'] ==
        'Q/platform-extension-process-attribution-v1/retained-cohort-and-exact-failure-accounting-v2.json']
    if (approval['proposal_sha256'] != DOCUMENT_PINS['platform-overhead-amendment-proposal-v1.json']
            or approval['attempt_ids'] != proposal['attempt_ids']
            or len(policy_ids) != len(set(policy_ids))
            or sorted(policy_ids) != proposal['attempt_ids']
            or len(policy_bindings) != 1
            or policy_bindings[0]['sha256'] != DOCUMENT_PINS['platform-overhead-failure-policy-v1.json']
            or policy['ledger_sha256'] != proposal['ledger_sha256']
            or config.get('attempt_ceiling') != 15584):
        raise ValueError('EXACT_OVERHEAD_APPROVAL_BINDING')
    from controller import ledger_path
    if hashlib.sha256(ledger_path(root, block).read_bytes()).hexdigest() != policy['ledger_sha256']:
        raise ValueError('EXACT_OVERHEAD_LEDGER_CHANGED')
    from fresh_qualification_budget_policy import approved_cell_caps, recovery_effective_allocations
    from collections import Counter
    effective = recovery_effective_allocations(root, config)
    caps = effective_overhead_cell_caps(config, approved_cell_caps(root, config)['overhead'])
    charges = Counter(row['cell_id'] for row in records if row.get('record_type') == 'DISPATCH')
    if effective.get('overhead') != 2291 or sum(charges.values()) > 2291 or any(
            cell not in caps or count > caps[cell] for cell, count in charges.items()):
        raise ValueError('EXACT_OVERHEAD_ACTIVE_BUDGET_OR_CHARGES_CHANGED')
    # Use the same live shared ledger accounting required before any dispatch.
    # Ordinary callers retain reserve protection; no outcome/timing data is exported.
    from controller import shared_budget_summary
    shared = shared_budget_summary(root, config)
    shared_total = validated_shared_charge_total(shared)
    assessment = scoped_admission(records, policy, approval, scope, integrity, joins, process_status)
    return {**assessment, 'owner_approval_sha256': DOCUMENT_PINS['platform-overhead-owner-approval-v1.json'],
            'amendment_proposal_sha256': approval['proposal_sha256'], 'consumed_refs': refs,
            'shared_charged_dispatches': shared_total,
            'validated_shared_budget_summary': shared,
            'validated_effective_overhead_cell_caps': caps,
            'validated_overhead_dispatch_charges_by_cell': dict(sorted(charges.items())),
            'charged_dispatches': sum(charges.values()), 'active_overhead_ceiling': effective['overhead']}
