"""Activate one delegated incident review only after source and runtime admission."""
from pathlib import Path
import sys, json, datetime
if sys.flags.optimize:
    raise RuntimeError("OPTIMIZED_ACTIVATION_FORBIDDEN")
ROOT = Path(__file__).resolve().parents[2]
CASE = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / 'python'))
import actions, campaign, controller
import q18_n1_crash_recovery as recovery
from archive import verify_sources
CONCLUSION_SHA = '8dc2533b89a4faddb203fae1017274fd0011e8ef6b16a238e18910f597f37eec'

def body(directory):
    for gate in ('verify-local', 'freeze-source', 'build', 'deploy', 'readiness'):
        campaign.require_gate(ROOT, gate)
    verify_sources(ROOT)
    campaign.require_verified_sources(ROOT)
    config = campaign.configuration(ROOT)
    controller.require_no_unresolved_query_dispatches(ROOT, config)
    ledger = ROOT / 'evidence/raw/overhead.jsonl'
    before = actions.digest(ledger)
    records = controller.read_records(ledger)
    outcomes = [r for r in records if r.get('record_type') == 'OUTCOME' and r.get('attempt_id') == recovery.ATTEMPT]
    recovery.require(len(outcomes) == 1 and recovery.preserved_failure(ROOT, config, 'overhead', outcomes[0], records), 'EXACT_N1_ACTIVATION_GUARD_LINE_19')
    original_cell_dispatches = [r for r in records if r.get('record_type') == 'DISPATCH' and r.get('cell_id') == recovery.CELL]
    recovery.require([r['attempt_id'] for r in original_cell_dispatches] == ['a522aad7-7641-4a96-85ec-8d6861c3cb98', recovery.ATTEMPT], 'EXACT_N1_ACTIVATION_GUARD_LINE_21')
    preservation = json.loads((CASE / 'local-preservation-v1.json').read_bytes())
    recovery.require(all((preservation[key] is False for key in ('charges_refunded', 'trace_promoted', 'oom_inferred', 'physical_infeasibility_inferred', 'automatic_future_exception'))), 'EXACT_N1_ACTIVATION_GUARD_LINE_23')
    conclusion_path = CASE / 'implementation-review-conclusion-v1.json'
    recovery.require(actions.digest(conclusion_path) == CONCLUSION_SHA, 'EXACT_N1_ACTIVATION_GUARD_LINE_25')
    conclusion = json.loads(conclusion_path.read_bytes())
    recovery.require(conclusion['status'] == 'IMPLEMENTATION_REVIEW_PASSED', 'EXACT_N1_ACTIVATION_GUARD_LINE_27')
    for ref in conclusion['production_refs']:
        recovery.require(actions.digest(ROOT / ref['path']) == ref['sha256'], 'EXACT_N1_ACTIVATION_GUARD_LINE_28')
    recovery.require({ref['path'] for ref in conclusion['production_refs']} == {'config/campaign.json', 'python/controller.py', 'python/q18_n1_crash_recovery.py', 'python/expected_failure_accounting.py', 'python/expected_fault_accounting.py', 'python/campaign.py', 'tests/test_q18_n1_crash_recovery.py', 'tests/test_q18_n1_post_recovery_stop.py'}, 'EXACT_N1_ACTIVATION_GUARD_LINE_29')
    budget = controller.assert_dispatch_budget(ROOT, config, 'overhead')
    recovery.require(budget['attempt_ceiling'] == 15584 and budget['blocks']['overhead']['allocation'] == 2291, 'EXACT_N1_ACTIVATION_GUARD_LINE_31')
    paths = {'config': 'config/campaign.json', 'freeze': 'evidence/source/freeze.json', 'controller': 'python/controller.py', 'module': 'python/q18_n1_crash_recovery.py', 'build': 'evidence/build/manifest.json', 'deployment': 'evidence/gates/deploy.json'}
    review = {'status': 'REVIEWED_EXACT_DELEGATED_SETTLED_EXTENSION_CRASH', 'authority': 'DELEGATED_ROUTINE_ENGINEERING_NOT_EXACT_OWNER_APPROVAL', 'attempt_id': recovery.ATTEMPT, 'cell_id': recovery.CELL, 'binding_sha256': recovery.BINDING_SHA, 'automatic_future_recovery': False, 'budget_refunded': False, 'trace_promoted': False, 'caps_changed': False, 'scientific_coverage_changed': False, 'cell_declared_infeasible': False, 'oom_inferred': False, 'reviewed_by': ['root', 'codex/gpt-5.6-sol', 'codex/gpt-5.6-terra'], 'independent_implementation_review_passed': True, 'implementation_review_ref': {'path': str(conclusion_path.relative_to(ROOT)), 'sha256': CONCLUSION_SHA}, 'reviewed_utc': datetime.datetime.now(datetime.timezone.utc).isoformat(), 'rationale': 'Fresh incident-specific engineering decision under owner delegation. Exact definite final failure preserved, excluded and charged. Same approved tracing-off cell and cap; no inference of OOM or infeasibility. All ordinary admission checks remain. Any subsequent failed outcome in this cell requires fresh review.', 'active_identities': {key: actions.digest(ROOT / path) for key, path in paths.items()}}
    target = ROOT / recovery.REVIEW_PATH
    recovery.require(not target.exists() and (not target.is_symlink()), 'EXACT_N1_ACTIVATION_GUARD_LINE_35')
    actions.atomic_create_json(target, review)
    recovery.require(recovery.reviewed_crash(ROOT, config, 'overhead', outcomes[0], records), 'EXACT_N1_ACTIVATION_GUARD_LINE_37')
    recovery.require(controller.reviewed_recorder_capacity_loss(ROOT, config, 'overhead', outcomes[0], records), 'EXACT_N1_ACTIVATION_GUARD_LINE_38')
    recovery.require(actions.digest(ledger) == before, 'EXACT_N1_ACTIVATION_GUARD_LINE_39')
    return {'status': 'EXACT_DELEGATED_INCIDENT_REVIEW_ACTIVATED_NO_QUERY', 'artifact_paths': [target], 'query_invoked': False, 'ledger_sha256_unchanged': before, 'caps_changed': False, 'automatic_future_recovery': False}
if __name__ == '__main__':
    with actions.campaign_lock(ROOT):
        receipt = actions.run_action(ROOT, 'activate-exact-q18-n1-recovery', sys.argv, body, inputs=[Path(__file__), CASE / 'recovery-preservation-binding-v1.json', CASE / 'implementation-review-conclusion-v1.json'], why='Activate only this reviewed delegated engineering recovery after source/build/deployment/readiness gates; no query invocation.')
        print(json.dumps({'action_id': receipt['action_id'], 'status': receipt['status'], 'result': receipt['result']}, default=str))
