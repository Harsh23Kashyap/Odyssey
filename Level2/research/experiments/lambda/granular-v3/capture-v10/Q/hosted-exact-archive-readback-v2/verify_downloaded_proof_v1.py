"""Root check of downloaded hosted archive proof against exact run and inventory."""
from pathlib import Path
import hashlib
import json
import datetime

base = Path(__file__).resolve().parent
cap = base.parents[1]
out = base / 'hosted-run-42382642071'
run_raw = (cap / 'evidence/actions/b77414f764f04595806a992208ea5d6a/command.stdout.log').read_bytes()
run = json.loads(run_raw)
assert run['id'] == 42382642071 and run['workflow_id'] == 408424526
assert run['conclusion'] == 'success' and run['status'] == 'completed'
assert run['head_sha'] == '5fe6942f5b34bdbc662689500e84ac2edd0656a8'
assert run['head_branch'] == 'codex/lambda-granular-v3-r10' and run['event'] == 'workflow_dispatch'
assert run['repository']['full_name'] == 'Harsh23Kashyap/Odyssey'
(out / 'github-run.json').write_bytes(run_raw)
load = lambda p: json.loads(p.read_bytes())
target = load(base / 'targets/historical-cache-v4.json')
terminal = load(out / 'terminal.json')
started = load(out / 'STARTED.json')
preflight = load(out / 'preflight.json')
audit = load(out / 'member-audit.json')
inventory = load(cap / target['member_manifest_ref']['path'])
review_sha = hashlib.sha256((base / 'root-review-v2.json').read_bytes()).hexdigest()
for record in (terminal, started, preflight):
    assert record['target_manifest_ref'] == audit['target_manifest_ref']
    assert record['object'] == target['object']
    assert record['root_review_sha256'] == review_sha
runner = preflight['runner']
assert runner['run_id'] == str(run['id']) and runner['head_sha'] == run['head_sha']
assert runner['repository'] == 'Harsh23Kashyap/Odyssey'
assert runner['ref'] == 'refs/heads/codex/lambda-granular-v3-r10'
assert terminal['status'] == 'FULL_GET_AND_ALL_MEMBERS_SHA256_VERIFIED'
assert terminal['http_status'] == 200 and terminal['request_id']
assert terminal['archive_sha256'] == target['object']['sha256']
assert terminal['bytes_received'] == terminal['response_content_length'] == target['object']['bytes']
assert terminal['response_etag'] == target['object']['etag']
assert terminal['get_attempts'] == 1
for key in ('head_attempts', 'put_attempts', 'delete_attempts', 'lambda_invocations'):
    assert terminal[key] == 0
for key in ('archive_file_written', 'member_files_extracted', 'aws_credentials_used', 'query_invoked', 'reserve_access'):
    assert terminal[key] is False
assert audit['status'] == 'ALL_MEMBERS_VERIFIED_FROM_FULL_GET'
assert audit['object'] == target['object']
assert terminal['member_audit_sha256'] == hashlib.sha256((out / 'member-audit.json').read_bytes()).hexdigest()
assert terminal['member_audit_bytes'] == (out / 'member-audit.json').stat().st_size
assert terminal['members_verified'] == audit['member_count'] == len(inventory['members']) == 428
assert terminal['logical_bytes_verified'] == audit['logical_bytes'] == inventory['logical_bytes'] == 3760822162
assert [(r['path'], r['bytes'], r['sha256']) for r in audit['members']] == [(r['path'], r['bytes'], r['sha256']) for r in inventory['members']]
result = {'status': 'ROOT_VERIFIED_ACTUAL_HOSTED_FULL_GET_AND_ALL_428_MEMBERS', 'utc': datetime.datetime.now(datetime.timezone.utc).isoformat(), 'run_id': run['id'], 'head_sha': run['head_sha'], 'archive_sha256': terminal['archive_sha256'], 'archive_bytes': terminal['bytes_received'], 'members': 428, 'local_release_authorized': False, 'query_invoked': False}
(out / 'root-proof-validation-v1.json').write_text(json.dumps(result, indent=2) + '\n')
print(json.dumps(result))
