"""Verify the full hosted result ZIP against the run log and every member."""
import hashlib
import io
import json
import zipfile
from pathlib import Path
import boto3

q = Path(__file__).resolve().parent
run = q / 'run-42915447117'
put = json.loads((run / 'put-receipt.json').read_text())
metadata = json.loads((run / 'github-run.json').read_text())
assert metadata['conclusion'] == 'success' and metadata['headSha'] == '9464409894e74d165d20d3d0d5a16c42f68213a4'
assert metadata['jobs'][0]['steps'][3]['conclusion'] == 'success'
locator = json.loads((q / 'result-upload-locator-v2.json').read_text())
s3 = boto3.Session(profile_name='edinburgh-shyam', region_name='us-west-1').client('s3')
response = s3.get_object(Bucket=locator['bucket'], Key=locator['key'])
try:
    raw = response['Body'].read(2097153)
finally:
    response['Body'].close()
assert len(raw) == put['bytes'] <= 2097152 and hashlib.sha256(raw).hexdigest() == put['sha256']
archive = run / 'results.zip'
with archive.open('xb') as target:
    target.write(raw)
out = run / 'verified-members'
out.mkdir()
with zipfile.ZipFile(io.BytesIO(raw)) as z:
    names = z.namelist()
    assert len(names) == len(set(names)) == put['member_count'] + 1
    members = json.loads(z.read('archive-members.json'))['members']
    assert len(members) == put['member_count']
    assert {r['path'] for r in members} | {'archive-members.json'} == set(names)
    total = 0
    for row in members:
        rel = Path(row['path'])
        assert len(rel.parts) == 1 and rel.name not in ('.', '..')
        b = z.read(row['path']); total += len(b)
        assert total <= 2097152 and len(b) == row['bytes'] and hashlib.sha256(b).hexdigest() == row['sha256']
        with (out / rel).open('xb') as target:
            target.write(b)
    (out / 'archive-members.json').write_bytes(z.read('archive-members.json'))
result = json.loads((out / 'result.json').read_text())
assert result['github']['GITHUB_RUN_ID'] == '42915447117'
assert result['github']['GITHUB_SHA'] == metadata['headSha']
assert result['status'] == 'THREE_COMPONENTS_PASSED_NOT_FULL_NATIVE_ADMISSION'
proof = {'schema': 'telemetry-linux-component-full-get-proof-v1', 'status': 'FULL_REMOTE_COMPONENT_RESULT_ARCHIVE_VERIFIED', 'bucket': locator['bucket'], 'key': locator['key'], 'put_performed': True, 'put_actor': 'GitHub hosted component job 42915447117', 'root_put_performed': False, 'full_get': {'bytes': len(raw), 'sha256': hashlib.sha256(raw).hexdigest()}, 'etag': response.get('ETag'), 'version_id': response.get('VersionId'), 'member_count': len(members), 'all_members_size_sha_verified': True, 'github_run_id': '42915447117', 'archive_path': str(archive.relative_to(q.parents[1])), 'campaign_admission': False, 'lambda_invoked': False}
with (run / 'full-get-proof.json').open('x') as target:
    json.dump(proof, target, indent=2); target.write('\n')
print(json.dumps(proof, indent=2))
