"""Root-reviewed actual proof adoption and release-input preparation; no unlink."""
import datetime
import hashlib
import json
from pathlib import Path
import subprocess
import types
import zipfile

cap = Path(__file__).resolve().parents[2]
here = Path(__file__).resolve().parent
host = cap / 'Q/hosted-exact-archive-readback-v2'
proof = host / 'hosted-run-42382642071'
out = here / 'actual-release-inputs-v3'
out.mkdir(exist_ok=False)
def write(path, value):
    with path.open('x') as f:
        json.dump(value, f, indent=2, sort_keys=True)
        f.write('\n')
def ref(path):
    raw = path.read_bytes()
    return {'path': path.relative_to(cap).as_posix(), 'bytes': len(raw), 'sha256': hashlib.sha256(raw).hexdigest()}
def load(path):
    return json.loads(path.read_bytes())
write(out / 'STARTED.json', {'utc': datetime.datetime.now(datetime.timezone.utc).isoformat(), 'scope': 'Actual hosted proof adoption and exact release inputs only', 'local_removal': False})
metadata_path = cap / 'evidence/actions/8d95681e7c264ffba5f9c9bafe1fe636/command.stdout.log'
metadata = load(metadata_path)
assert metadata['total_count'] == 1
artifact = metadata['artifacts'][0]
assert artifact['id'] == 13578296136 and artifact['expired'] is False
assert artifact['workflow_run']['id'] == 42382642071 and artifact['size_in_bytes'] < 1024 * 1024
zip_path = out / 'actual-hosted-proof.zip'
with zip_path.open('xb') as stream:
    result = subprocess.run(['gh', 'api', 'repos/Harsh23Kashyap/Odyssey/actions/artifacts/13578296136/zip'], stdout=stream, stderr=subprocess.PIPE)
assert result.returncode == 0, 'ARTIFACT_DOWNLOAD_FAILED'
zip_ref = ref(zip_path)
assert zip_ref['bytes'] == artifact['size_in_bytes']
assert 'sha256:' + zip_ref['sha256'] == artifact['digest']
names = {'preflight.json', 'STARTED.json', 'progress.json', 'terminal.json', 'member-audit.json'}
with zipfile.ZipFile(zip_path) as z:
    assert set(z.namelist()) == names and len(z.namelist()) == len(names)
    for name in names:
        assert z.read(name) == (proof / name).read_bytes(), 'ARTIFACT_MEMBER_DRIFT:' + name
bridge_path = here / 'release_bridge_v3.py'
executor_path = here / 'release_executor_v3.py'
test_path = here / 'test_release_executor_v3.py'
assert ref(bridge_path)['sha256'] == 'dcc207270cd9cb7983c82fea228f22ace5417a4f9f0303123919cc91a70f2870'
assert ref(executor_path)['sha256'] == 'e77436fd11845dcc9c488b4b6781f3ac05214ce245d95ffef4e5057302e0a1b3'
assert ref(test_path)['sha256'] == 'fba3684e05dda91af928023b9f5b31fa0d5eba1772b91b6d1d33db43eb3c8ff6'
test_terminal = load(cap / 'evidence/actions/b7f37adeda4c4dcbb7b8e7c9a7040842/terminal.json')
assert test_terminal['status'] == 'SUCCEEDED' and test_terminal['exit_code'] == 0
bridge = types.ModuleType('root_pinned_release_bridge_v3')
bridge.__file__ = str(bridge_path)
exec(compile(bridge_path.read_bytes(), str(bridge_path), 'exec'), bridge.__dict__)
inventory_path = cap / 'Q/historical-inactive-artifact-preservation-v4/inventory-v4.json'
inventory = load(inventory_path)
run_path = cap / 'evidence/actions/b77414f764f04595806a992208ea5d6a/command.stdout.log'
run = load(run_path)
identity = bridge.verify_run_identity(run, load(proof / 'preflight.json'))
workflow_path = host / 'workflow_hosted_exact_archive_candidate_v2.yml'
actual_workflow = subprocess.check_output(['git', 'show', run['head_sha'] + ':.github/workflows/edinburgh-granular-v3-native-package-retention.yml'])
assert actual_workflow == workflow_path.read_bytes()
refs = {'inventory': ref(inventory_path), 'target_manifest': ref(host / 'targets/historical-cache-v4.json'), 'workflow': ref(workflow_path), 'run_receipt': ref(run_path), 'run_query_started': ref(cap / 'evidence/actions/b77414f764f04595806a992208ea5d6a/started.json'), 'run_query_terminal': ref(cap / 'evidence/actions/b77414f764f04595806a992208ea5d6a/terminal.json')}
for role, name in {'hosted_preflight':'preflight.json', 'hosted_started':'STARTED.json', 'hosted_progress':'progress.json', 'hosted_terminal':'terminal.json', 'member_audit':'member-audit.json'}.items():
    refs[role] = ref(proof / name)
artifact_identity = {'artifact_id': artifact['id'], 'name': artifact['name'], 'workflow_run_id': str(run['id']), 'expired': False, 'downloaded_bytes': zip_ref['bytes'], 'downloaded_archive_sha256': zip_ref['sha256'], 'contents': {k: refs[k] for k in ('hosted_preflight','hosted_started','hosted_progress','hosted_terminal','member_audit')}, 'metadata_ref': ref(metadata_path), 'downloaded_zip_ref': zip_ref}
adoption_path = out / 'adoption-v3.json'
write(adoption_path, {'schema_version': bridge.ADOPTION_SCHEMA, 'status': 'ROOT_APPROVED_HOSTED_ARCHIVE_FULL_GET_AND_MEMBER_AUDIT', 'campaign_id': 'lambda-granular-v3-capture-r10', 'bindings': dict(refs), 'run_identity': identity, 'artifact': artifact_identity, 'root_independent_proof_action': '1046bf12183441cb85e3e92a17320b95', 'local_release_authorized': False})
refs['adoption'] = ref(adoption_path)
review_path = out / 'release-review-v3.json'
review_bindings = {'adoption_ref': refs['adoption'], 'inventory_ref': refs['inventory'], 'target_manifest_ref': refs['target_manifest'], 'workflow_ref': refs['workflow'], 'run_receipt_ref': refs['run_receipt'], 'hosted_preflight_ref': refs['hosted_preflight'], 'hosted_started_ref': refs['hosted_started'], 'hosted_progress_ref': refs['hosted_progress'], 'hosted_terminal_ref': refs['hosted_terminal'], 'member_audit_ref': refs['member_audit'], 'run_identity': identity, 'artifact_id': artifact['id'], 'artifact_downloaded_bytes': zip_ref['bytes'], 'artifact_downloaded_archive_sha256': zip_ref['sha256']}
write(review_path, {'schema_version': bridge.REVIEW_SCHEMA, 'status': 'ROOT_REVIEWED_EXACT_HISTORICAL_ARTIFACT_RELEASE_PLAN', 'release_authorized': True, 'bindings': review_bindings, 'scope': '152 explicit eligible inactive bodies only; retain276context, excludedV5archive and5active native artifacts', 'review_basis': 'Root read complete V2 and cumulative V3 diffs; independent15tests passed; actual proof and zip joined to GitHub run.'})
refs['release_review'] = ref(review_path)
for role, key in {'strict_result':'current_strict_result_ref','runtime_index':'current_runtime99_index_ref','build_manifest':'current_build_manifest_ref'}.items():
    refs[role] = inventory[key]
bindings_path = out / 'bindings-v3.json'
bindings = {'schema_version':'historical-inactive-archive-release-bindings-v3', 'status':'ROOT_REVIEWED_INPUTS_READY_FOR_READ_ONLY_PREFLIGHT', 'campaign_id':'lambda-granular-v3-capture-r10', 'refs':refs}
write(bindings_path, bindings)
plan = bridge.verify_bindings(bindings)
write(out / 'root-read-only-bridge-preflight-v3.json', plan)
execution_path = out / 'execution-review-v3.json'
write(execution_path, {'schema_version':'historical-inactive-archive-release-executor-review-v3', 'status':'ROOT_REVIEWED_EXACT_ARCHIVE_RELEASE_EXECUTOR_V3', 'release_authorized':True, 'bindings': {'bindings_ref':ref(bindings_path), 'bridge_source_ref':ref(bridge_path), 'executor_source_ref':ref(executor_path), 'executor_test_ref':ref(test_path), **refs}, 'counts':{'member_count':428,'release_eligible_count':152,'context_retained_count':276,'eligible_bytes':3746803297}, 'campaign_admission':False,'deployment_authorized':False,'dispatch_authorized':False,'query_invoked':False,'reserve_access':False,'remote_archive_removal':False})
print(json.dumps({'status':'ACTUAL_HOSTED_PROOF_ADOPTED_AND_RELEASE_INPUTS_READY_NO_UNLINK', 'execution_review_ref':ref(execution_path), 'bindings_ref':ref(bindings_path)}))
