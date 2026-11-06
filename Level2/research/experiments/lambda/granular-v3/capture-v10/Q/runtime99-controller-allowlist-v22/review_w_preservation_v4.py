"""Issue root's bounded review of the fully inspected W artifact uploader."""
import importlib.util
import json
from datetime import datetime, timezone
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
rel = 'evidence/qualification/current-output-w-functional-42305368965/s3-preservation-candidate-v4/'
path = ROOT / rel / 'preserve_w_v11_artifacts_v4.py'
spec = importlib.util.spec_from_file_location('reviewed_w_preserver', path)
tool = importlib.util.module_from_spec(spec)
spec.loader.exec_module(tool)
assert tool.sha(path.read_bytes()) == 'bebe94e9f4f5c644f6334ea1c709d095bbc07534111d910467893d2ea95529a9'
local = tool.verify_local()
descriptor, descriptor_ref = tool.read_json(tool.DESCRIPTOR_REL, tool.MAX_MANIFEST_BYTES)
assert descriptor_ref['sha256'] == '8ebcf16bf27ce0959c34ab5df7f7d956065158a72971c334a387a51047ca9c4d'
uploader_ref = {'path': str(path.relative_to(ROOT)), 'bytes': path.stat().st_size, 'sha256': tool.sha(path.read_bytes())}
review = {'schema': 'w-v11-raw-artifact-s3-preservation-review-v1',
          'status': 'ROOT_REVIEWED_SUCCESSFUL_LOCAL_W_QUALIFICATION_RAW_NOT_LAMBDA',
          'candidate_ref': descriptor_ref, 'manifest_ref': local['manifest_ref'], 'uploader_ref': uploader_ref,
          'reviewed_by': 'root', 'reviewed_utc': datetime.now(timezone.utc).isoformat(),
          'review_scope': 'Root read complete v3 uploader and exact v4 diff; independently verified all four local inputs, ZIP CRC and229 members. Conditional PUT and one full streamed GET per object, no automatic retries/deletions/Lambda calls. This is evidence retention only.',
          'run_id': tool.RUN_ID, 'head_sha': tool.HEAD_SHA, 'artifact_id': tool.ARTIFACT_ID,
          'artifact_bytes': tool.OFFICIAL_ARTIFACT_BYTES, 'artifact_sha256': tool.OFFICIAL_ARTIFACT_SHA,
          'bucket': tool.BUCKET, 'account': tool.ACCOUNT, 'principal_arn': tool.PRINCIPAL_ARN,
          'profile': tool.PROFILE, 'region': tool.REGION, 'key_prefix': tool.KEY_PREFIX,
          'object_ids': sorted(tool.OBJECTS), 'objects': tool.expected_rows(), 'max_object_count': len(tool.OBJECTS),
          'max_object_bytes': tool.MAX_OBJECT_BYTES, 'max_put_attempts_per_object': 1,
          'max_complete_get_attempts_per_object': 1, 'max_head_attempts_per_object': 2,
          'sdk_total_max_attempts': 1, 'hard_timeout_seconds': 1800, 'stream_chunk_bytes': 1048576,
          'local_qualification_status': 'SUCCESSFUL_LOCAL_W_QUALIFICATION_RAW_NOT_LAMBDA'}
for flag in ('deletion_authorized', 'campaign_admission', 'deployment_authorized', 'dispatch_authorized',
             'lambda_invoked', 'aws_called', 'native_rebuild', 'lambda_memory_qualification', 'performance_claim'):
    review[flag] = False
raw = (json.dumps(review, indent=2, sort_keys=True) + '\n').encode()
tool.root_review(raw, tool.sha(raw), local['manifest_ref'], uploader_ref)
with (ROOT / tool.REVIEW_REL).open('xb') as stream:
    stream.write(raw)
print(json.dumps({'path': tool.REVIEW_REL, 'bytes': len(raw), 'sha256': tool.sha(raw)}))
