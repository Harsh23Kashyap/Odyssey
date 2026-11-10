"""Isolated source-extracted planner checks; no campaign or model execution."""
import ast
import datetime
import hashlib
import json
from pathlib import Path
import tempfile

CAP = Path(__file__).resolve().parents[2]
CANDIDATE = Path(__file__).resolve().parent / 'staged/python/model_production_adapter/cli.py'
OUT = Path(__file__).resolve().parent

def sha(data):
    return hashlib.sha256(data).hexdigest()

sources = {}
for name in ('python/model_production_adapter/cli.py', 'python/operations.py',
             'python/model_production_adapter/operations_hook.py',
             'python/model_production_adapter/refit.py', 'python/campaign.py'):
    data = (CAP / name).read_bytes()
    sources[name] = {'bytes': len(data), 'sha256': sha(data)}

# Compile only named pure planning and bounded-document functions from exact source.
# Numerical pipeline imports and campaign startup are deliberately not executed.
cli = ast.parse(CANDIDATE.read_text())
names = {'bounded_frontdoor_bytes', 'model_document_capacity',
         'frontdoor_document', 'frontdoor_plan'}
constants = {'MODEL_MANIFEST_CAP', 'MODEL_RUNBOOK_CAP', 'MODEL_ATTEMPT_ROWS',
             'MODEL_REFERENCE_COUNT'}
nodes = [n for n in cli.body if
         (isinstance(n, ast.FunctionDef) and n.name in names) or
         (isinstance(n, ast.Assign) and any(isinstance(t, ast.Name) and
                                          t.id in constants for t in n.targets))]
assert len(nodes) == 8
ns = {'Path': Path, 'json': json}
exec(compile(ast.Module(body=nodes, type_ignores=[]), str(CAP / 'python/model_production_adapter/cli.py'), 'exec'), ns)
ops = ast.parse((CAP / 'python/operations.py').read_text())
node = next(n for n in ops.body if isinstance(n, ast.FunctionDef) and n.name == 'resolve_command_alias')
exec(compile(ast.Module(body=[node], type_ignores=[]), str(CAP / 'python/operations.py'), 'exec'), ns)
checks = []
with tempfile.TemporaryDirectory(prefix='replay-frontdoor-fixture-') as temp:
    root = Path(temp).resolve()
    (root / 'config').mkdir()
    (root / 'python').mkdir()
    (root / 'evidence/qualification').mkdir(parents=True)
    (root / 'config/campaign.json').write_text(json.dumps({'campaign_id': 'FIXTURE_ONLY'}))
    contract = root / 'python/calibration_epoch_auditor_contract.json'
    contract.write_text('{}')
    authority = root / 'evidence/qualification/replay.json'
    authority.write_text(json.dumps({'campaign_id': 'FIXTURE_ONLY',
        'schema': 'STAGED_EVALUATION_AUTHORITY_V1',
        'operation': 'EVALUATE_FROZEN_ONCE_NO_TUNING', 'block': 'confirmation_current'}))
    runbook = root / 'evidence/qualification/runbook.json'
    runbook.write_text(json.dumps({'schema': 'EXPLICIT_SCHEMA4_RUNBOOK_V1',
        'campaign_id': 'FIXTURE_ONLY', 'model_schema_version': 4,
        'source_contract_sha256': sha(contract.read_bytes()),
        'manifests': {'replay': {'path': str(authority.relative_to(root)),
                                'bytes': authority.stat().st_size,
                                'sha256': sha(authority.read_bytes())}}}))
    raw = ['replay', '--offline', '--model-runbook', str(runbook.relative_to(root)),
           '--model-runbook-sha256', sha(runbook.read_bytes())]
    planned = ns['frontdoor_plan'](raw, root, ns['resolve_command_alias'])
    assert len(planned) == 2 and [c[0] for c in planned] == ['model-replay4', 'model-refit4']
    assert '--manifest' not in planned[1]
    assert planned[1][planned[1].index('--model-runbook-sha256') + 1] == sha(runbook.read_bytes())
    assert '--offline' not in planned[0]
    assert planned[0][planned[0].index('--manifest') + 1] == str(authority.relative_to(root))
    assert sum(c[0] == 'model-refit4' for c in planned) == 1
    checks.append({'case': 'pinned_schema4_offline_alias', 'status': 'PASS', 'planned': planned})
    rooted = ns['frontdoor_plan'](raw + ['--root', str(root)], root, ns['resolve_command_alias'])
    assert len(rooted) == 2
    assert all(c[c.index('--root') + 1] == str(root) for c in rooted)
    checks.append({'case': 'explicit_root_preserved_for_both_children', 'status': 'PASS'})
    campaign_tree = ast.parse((CAP / 'python/campaign.py').read_text())
    runner_node = next(n for n in campaign_tree.body if isinstance(n, ast.FunctionDef) and n.name == '_run_alias_commands')
    exec(compile(ast.Module(body=[runner_node], type_ignores=[]), '<exact-existing-alias-runner>', 'exec'), {**ns, 'ROOT': root}, runner_ns := {})
    seen = []
    def fail_first(command):
        seen.append(command[0])
        raise RuntimeError('FIXTURE_FIRST_CHILD_FAILED')
    try:
        runner_ns['_run_alias_commands'](planned, raw, fail_first, root)
    except RuntimeError as error:
        assert str(error) == 'FIXTURE_FIRST_CHILD_FAILED'
    else:
        raise AssertionError('child error swallowed')
    assert seen == ['model-replay4']
    checks.append({'case': 'existing_runner_stops_before_refit_on_replay_failure', 'status': 'PASS'})
    seen = []
    runner_ns['_run_alias_commands'](planned, raw, lambda command: seen.append(command[0]), root)
    assert seen == ['model-replay4', 'model-refit4']
    checks.append({'case': 'existing_runner_preserves_success_order', 'status': 'PASS'})
    try:
        ns['frontdoor_plan'](['replay', '--offline'], root, ns['resolve_command_alias'])
    except ValueError as error:
        assert str(error) == 'EXPLICIT_SCHEMA4_RUNBOOK_REQUIRED'
        checks.append({'case': 'missing_runbook_rejected', 'status': 'PASS'})
    else:
        raise AssertionError('missing runbook accepted')
    legacy = ns['frontdoor_plan'](['replay', '--offline', '--legacy-model-schema3'], root, ns['resolve_command_alias'])
    assert legacy == [['replay', '--legacy-model-schema3']]
    checks.append({'case': 'explicit_legacy_route', 'status': 'PASS', 'planned': legacy})
    bad = raw + ['--manifest', 'override.json']
    try:
        ns['frontdoor_plan'](bad, root, ns['resolve_command_alias'])
    except ValueError as error:
        assert str(error) == 'MODEL_RUNBOOK_MANIFEST_OVERRIDE_FORBIDDEN'
        checks.append({'case': 'manifest_override_rejected', 'status': 'PASS'})
    else:
        raise AssertionError('manifest override accepted')

prior = CAP / 'Q/replay-frontdoor-audit-20261110-v1/result.json'
result = {'schema_version': 1, 'campaign_id': 'lambda-granular-v3-capture-r10',
    'status': 'STAGED_REPLAY_REFIT_COMPOSITION_PLANNER_CHECKS_PASSED',
    'completed_utc': datetime.datetime.now(datetime.timezone.utc).isoformat(),
    'corrects': {'path': str(prior.relative_to(CAP)), 'sha256': sha(prior.read_bytes())},
    'sources': sources, 'candidate_cli_sha256': sha(CANDIDATE.read_bytes()), 'checks': checks,
    'historical_audit_correction': 'Generic replay without --offline has a legacy implementation, but the documented replay --offline command already requires a pinned schema4 runbook and routes to model-replay4 unless explicit legacy mode is selected. The v1 audit omitted frontdoor_plan and must not be used to claim the documented command always invokes schema3.',
    'remaining': ['Candidate schedules both ordinary gated children but is not installed or tested through campaign main. Actual end-to-end integration remains pending.',
                  'Python socket/subprocess guards do not establish OS-enforced network denial.',
                  'Actual discovery model, confirmation report and final archive do not yet exist; real end-to-end replay remains unexecuted.'],
    'validation_boundary': 'Seven isolated source-extracted planner/runner fixtures; no campaign main, pipeline execution, scientific gate, numerical replay or refit tested.',
    'live_source_changed': False, 'reserve_accessed': False, 'cloud_calls': 0}
(OUT / 'result.json').write_text(json.dumps(result, indent=2) + '\n')
print(json.dumps({'status': result['status'], 'checks': len(checks)}))
