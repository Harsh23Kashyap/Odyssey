"""Issue root's bounded preservation review for the audited V5 source package."""
import hashlib
import importlib.util
import json
from datetime import datetime, timezone
from pathlib import Path
HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
TOOL_REL = 'Q/runtime99-source-delta-v1/package-v5-preservation-candidate/preserve_runtime99_source_package_v5_candidate.py'
tool_path = ROOT / TOOL_REL
assert hashlib.sha256(tool_path.read_bytes()).hexdigest() == '3f96d8a3d5c53362167d389d3ef1fb96ce2a0a3f523f19f9babfa7a48b65350c'
spec = importlib.util.spec_from_file_location('root_reviewed_v5_preserver', tool_path)
tool = importlib.util.module_from_spec(spec)
spec.loader.exec_module(tool)
local = tool.verify_local()
assert local['archive_ref']['sha256'] == 'ed066900429dfe43da844c24f31451da18626d441071b4598589b3fc4b32fb00'
assert local['source_freeze_sha256'] == 'e6be8f2f3ce1e73fa1928bd407ef0ad751ac559b328a0a1da520f5f0b24fb7e1'
assert local['build_manifest_sha256'] == 'ad368d561a38fcb5b78212fb6c65758ce329f2f37dd880b74705fe189d1b9504'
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

review = {'schema': 'runtime99-source-package-v5-s3-preservation-review-v1',
          'status': 'ROOT_APPROVED_RUNTIME99_V5_SOURCE_PACKAGE_S3_PRESERVATION_ONLY',
          'campaign_id': 'lambda-granular-v3-capture-r10', 'schema_version': 5,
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
          'review_scope': 'Root inspected uploader execution, review/plan guards and full finalizer, then reviewed proof-schema fixes. Actual 76-member package and V4/V18 inheritance independently audited. Preserve exactly six objects with conditional PUT and full GET; no query, deployment, deletion or qualification admission.',
          'finalizer_source': source_body('Q/runtime99-source-delta-v1/package-v5-preservation-candidate/finalize_runtime99_source_package_v6_candidate.py',
                                          '5fd5a790bad6f95bf228719da295cb9e324d3512e3264343a71af400e13d79be'),
          'independent_audit_source': source_body('Q/runtime99-source-delta-v1/audit_runtime99_source_delta_v5_actual_archive_v3.py',
                                                  '0df1e5b3580eaafa44e8983ef40453cd9ee82f36b7db4e79e3035a7f891d089c'),
          'independent_audit_result': source_body('Q/runtime99-source-delta-v1/package-v5-actual-audit-v2.json',
                                                  '8ea92b8b754fa249e384073e7c351e8bb201751d655173146947569f61977c7e'),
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
