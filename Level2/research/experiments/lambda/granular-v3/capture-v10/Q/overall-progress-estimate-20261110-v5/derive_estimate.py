"""Engineering planning only; does not fit a research model or read reserve data."""
from pathlib import Path
import datetime, hashlib, json, math

OUT = Path(__file__).resolve().parent
CAP = OUT.parents[1]
now = lambda: datetime.datetime.now(datetime.timezone.utc).isoformat()

def write(name, value):
    with (OUT / name).open('x') as stream:
        json.dump(value, stream, indent=2, sort_keys=True)
        stream.write('\n')

def ref(path):
    raw = path.read_bytes()
    return {'path': str(path.relative_to(CAP)), 'bytes': len(raw), 'sha256': hashlib.sha256(raw).hexdigest()}

write('STARTED.json', {'schema_version': 3, 'campaign_id': 'lambda-granular-v3-capture-r10',
    'started_utc': now(), 'operation': 'Refresh conditional full-scope planning range from five closed overhead actions including resource-failure recovery',
    'query_invoked': False, 'reserve_access': False})
prior_path = CAP / 'Q/overall-progress-estimate-20261110-v4/estimate.json'
prior = json.loads(prior_path.read_bytes())
batches = []
for aid, expected_count in [('6548401becb64eaa8e1464cf96803e86', 30),
                            ('1ff32bd017d34725bdb4538f3fcf752d', 93),
                            ('ea4df9283c71483f87d3eabbc273d637', 100),
                            ('cb68f1baa0614f0aae3a20152b4ab97b', 48),
                            ('644346d0c4bc40359b3128b8053dc86d', 65)]:
    path = CAP / 'evidence/actions' / aid / 'terminal.json'
    receipt = json.loads(path.read_bytes())
    assert receipt['operation'] == 'overhead' and receipt['status'] == 'SUCCEEDED'
    assert receipt['result']['new_attempts'] == expected_count
    pins = [row['sha256'] for row in receipt['inputs'] if row['path'].endswith('/python/controller.py')]
    assert pins == ['02e766e2deb5d1146b5ebd9cc7bbfd1c8605a0e4f685e5da33f9d749aa1a920a']
    seconds = receipt['elapsed_ns'] / 1e9
    batches.append({'action_id': aid, 'receipt_ref': ref(path), 'attempts': expected_count,
        'elapsed_seconds': seconds, 'seconds_per_attempt': seconds / expected_count})
audit_path = CAP / 'Q/overhead-batch-ea4df928-terminal-audit-v1/result.json'
audit = json.loads(audit_path.read_bytes())
assert audit['status'] == 'CLOSED_BATCH_ALL100_CAPTURE_ELIGIBLE' and audit['completed_cells'] == 61
assert len(json.loads((CAP / 'evidence/orders/overhead.json').read_bytes())) == 320
remaining = (320 - audit['completed_cells']) * 5 + 124 * 5 + 3 * 160 * 12
assert remaining == 7675
cadence = sum(row['elapsed_seconds'] for row in batches) / sum(row['attempts'] for row in batches)
capture_days = remaining * cadence / 86400
lower = capture_days + 1
upper = 1.5 * capture_days + 3
result = dict(prior)
result.update(schema='granular-v3-overall-milestone-and-runtime-estimate-v5', recorded_utc=now(),
    prior_estimate_ref=ref(prior_path), overall_done_percent_approx=35, overall_left_percent_approx=65,
    remaining_time_days_range=[math.floor(lower), math.ceil(upper)],
    status='CONDITIONAL_PLANNING_RANGE_NOT_DEADLINE_OR_ACCEPTANCE',
    planning_arithmetic={'source_batches': batches, 'closed_batch_audit_ref': ref(audit_path),
        'weighted_mean_seconds_per_attempt': cadence, 'nominal_remaining_design_slots': remaining,
        'rounded_remaining_design_slots': 7700, 'formula': '(320-61)*5 +124*5 +3*160*12',
        'partial_cell_credits_taken': False, 'failures_or_future_reconditioning_included': False,
        'observed_failed_attempts_and_recovery_time_in_cadence': True,
        'remaining_slot_bound_excludes_future_failure_attempts': True,
        'later_completed_or_infeasible_cells_not_credited': True,
        'nominal_capture_days': capture_days, 'slower_mix_factor': 1.5,
        'slower_mix_capture_days': capture_days * 1.5,
        'additional_engineering_analysis_archive_report_cleanup_days': [1, 3],
        'unrounded_full_phase_days': [lower, upper], 'rounding': 'floor lower, ceil upper'},
    limitations=['Uneven query/resource/cohort/on-off mix; startup and evidence workflow included.',
        'Engineering cadence is not query runtime, a fitted research model, a confidence interval or a deadline.',
        'Remaining slots use the frozen design only; reserve outcomes were not read.',
        'Failures, authentication/network interruptions, infeasibility and repairs may extend beyond the range.'],
    model_fit_performed=False, model_selection_performed=False, reserve_results_inspected=False,
    source_changed_by_estimate=False)
write('estimate.json', result)
print(json.dumps({'status': result['status'], 'done_percent_approx': 35,
    'left_percent_approx': 65, 'remaining_time_days_range': result['remaining_time_days_range'],
    'weighted_mean_seconds_per_attempt': cadence, 'nominal_capture_days': capture_days}))
