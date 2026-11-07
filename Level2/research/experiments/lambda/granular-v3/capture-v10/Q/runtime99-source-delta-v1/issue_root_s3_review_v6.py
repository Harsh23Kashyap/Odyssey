"""Issue root's bounded preservation review for the audited V6 source package."""
import hashlib
import importlib.util
import json
from datetime import datetime, timezone
from pathlib import Path
HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
TOOL_REL = 'Q/runtime99-source-delta-v1/package-v6-preservation-candidate/preserve_runtime99_source_package_v6_candidate.py'
tool_path = ROOT / TOOL_REL
assert hashlib.sha256(tool_path.read_bytes()).hexdigest() == '9e0b0b6f49f6a7f0aba7a47d3e49b005635aa8773f3abdf05384dbdc7447d933'
spec = importlib.util.spec_from_file_location('root_reviewed_v6_preserver', tool_path)
tool = importlib.util.module_from_spec(spec)
spec.loader.exec_module(tool)
local = tool.verify_local()
assert local['archive_ref']['sha256'] == '6e5244224d2098e22964dc06b8fb4c443f9a99faa15a9596cf1ec3062a8a617b'
assert local['source_freeze_sha256'] == 'c0c072092a217efc6bf4edbcf8cbc90fcc6d0f4d18358edf190321114ae66e4c'
assert local['build_manifest_sha256'] == '38aa24566e350c42ff88837f3419070cc0ab6c65f3adaf0ad7af179b8534ed0a'
assert local['member_count'] == 153 and local['raw_bytes'] == 53753994
paths = [local['archive_ref']['path'], tool.MANIFEST_REL, tool.AUDIT_REL, tool.DESCRIPTOR_REL, TOOL_REL]
objects = []
for path in paths:
    item = tool.file_ref(path, tool.MAX_ARCHIVE if path.endswith('.tar.gz') else tool.MAX_UPLOADER)
    objects.append({**item, 'object_name': Path(path).name})

def source_body(path, expected_sha=None):
    raw = tool.read_local(path, tool.MAX_METADATA)
    digest = hashlib.sha256(raw).hexdigest()
    assert expected_sha is None or digest == expected_sha
    return {'path': path, 'bytes': len(raw), 'sha256': digest, 'utf8_source_bytes': raw.decode('utf-8')}

review = {'schema': 'runtime99-source-package-v6-s3-preservation-review-v1',
          'status': 'ROOT_APPROVED_RUNTIME99_V6_SOURCE_PACKAGE_S3_PRESERVATION_ONLY',
          'campaign_id': 'lambda-granular-v3-capture-r10', 'schema_version': 6,
          'reviewed_by': 'root', 'reviewed_utc': datetime.now(timezone.utc).isoformat(),
          'descriptor_ref': local['descriptor_ref'], 'uploader_ref': tool.file_ref(TOOL_REL, tool.MAX_UPLOADER),
          'approved_object_refs': objects, 'bucket': tool.BUCKET, 'account': tool.ACCOUNT,
          'principal_arn': tool.ARN, 'profile': tool.PROFILE, 'region': tool.REGION,
          'key_prefix': f'{tool.KEY_ROOT}/{tool.ARCHIVE_SHA}/', 'max_objects': 6,
          'max_script_seconds': 1800, 'max_total_bytes': tool.MAX_TOTAL_BYTES,
          'max_conditional_put_attempts_per_object': 1, 'max_full_get_attempts_per_object': 1,
          'max_head_attempts_per_object': 2, 'sdk_total_max_attempts': 1,
          'review_object_name': Path(tool.REVIEW_REL).name,
          'source_freeze_sha256': local['source_freeze_sha256'],
          'build_manifest_sha256': local['build_manifest_sha256'],
          'review_scope': 'Root inspected uploader execution, review/plan guards and full finalizer, then reviewed proof-schema fixes. Actual 153-member package and one-copy V5/V4/V18 inheritance independently audited. Offline six-object plan tests passed, including malformed review refusals. Preserve exactly six objects with conditional PUT and full GET; no query, deployment, deletion or qualification admission.',
          'finalizer_source': source_body('Q/runtime99-source-delta-v1/package-v6-preservation-candidate/finalize_runtime99_source_package_v6_candidate.py',
                                          '9f47e62a7ade465e78972f028413abb860769b906680274c2a97b885edd50aa4'),
          'independent_audit_source': source_body('Q/runtime99-source-delta-v1/audit_runtime99_source_delta_v6_actual_archive_v1.py',
                                                  '756826b6e71338a160d9791da3e7b9c9f39ff82cc36e3d0fd57ef3c792946911'),
          'independent_audit_result': source_body('Q/runtime99-source-delta-v1/package-v6-actual-audit-v1.json',
                                                  'f8f3994666b2c828f3352119d8166f980349c53b38656b550873e6e180d91e89'),
          'independent_audit_terminal': source_body('evidence/actions/c2f8c9ff880742aabf1c4a86b9dcd17f/terminal.json'),
          'parent_v5_closure_ref': local['parent_v5_closure_ref'],
          'review_issuer_source': source_body(str(Path(__file__).resolve().relative_to(ROOT)))}
for flag in ('campaign_admission', 'deployment_authorized', 'dispatch_authorized', 'scientific_qualification_reuse',
             'full_qualification_claim', 'query_invoked', 'lambda_invoked', 'reserve_access', 'native_recompiled_by_archiver'):
    review[flag] = False
raw = (json.dumps(review, sort_keys=True, indent=2) + '\n').encode()
assert len(raw) <= tool.MAX_REVIEW
tool.make_plan(raw, hashlib.sha256(raw).hexdigest())
with (ROOT / tool.REVIEW_REL).open('xb') as stream:
    stream.write(raw)
print(json.dumps({'path': tool.REVIEW_REL, 'bytes': len(raw), 'sha256': hashlib.sha256(raw).hexdigest(), 'object_count': 6}))
