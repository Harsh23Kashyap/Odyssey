"""Issue the root's exact local cache-release decision, without unlinking files."""
import hashlib
import json
import os
from pathlib import Path
from datetime import datetime, timezone

root = Path.cwd()
base = 'Q/historical-inactive-artifact-preservation-v5'
hosted = 'Q/hosted-exact-archive-readback-v3'
run = hosted + '/hosted-run-42399195767'

def ref(path):
    raw = (root / path).read_bytes()
    return {'path': path, 'bytes': len(raw), 'sha256': hashlib.sha256(raw).hexdigest()}

proof = json.loads((root / run / 'root-verified-proof-v1.json').read_bytes())
assert proof['status'] == 'ROOT_VERIFIED_V5_FULL_GET_AND_ALL_22_MEMBERS'
assert proof['head_sha'] == 'd841e1bfb4ba3e29703cf7efb18d522d65bb1d4a'
assert proof['archive_sha256'] == 'f144d03d1059921a4f65b211fdd4447fe31501cbc2501facc0a9a9358799000d'
upload = json.loads((root / base / 'upload-run-v1/result-v1.json').read_bytes())
review = {
    'schema': 'inactive-build-artifact-local-release-review-v5',
    'status': 'ROOT_REVIEWED_INACTIVE_BUILD_ARTIFACT_LOCAL_RELEASE_V5',
    'reviewed_by': 'root', 'reviewed_utc': datetime.now(timezone.utc).isoformat(),
    'release_authorized': True,
    'release_tool_ref': ref(base + '/release-v1/release_local_cache_v5.py'),
    'inventory_ref': ref(base + '/inventory-v5.json'),
    'upload_review_ref': ref(base + '/root-preservation-review-v1.json'),
    'upload_result_ref': ref(base + '/upload-run-v1/result-v1.json'),
    'full_get_root_review_ref': proof['root_review_ref'],
    'full_get_target_ref': proof['target_manifest_ref'],
    'full_get_terminal_ref': proof['terminal_ref'],
    'member_audit_ref': proof['member_audit_ref'],
    'api_root_adoption_ref': ref(run + '/root-verified-proof-v1.json'),
    'api_root_adoption_binding': {'schema': proof['schema'], 'status': proof['status']},
    'archive': {k: upload[k] for k in ('bucket','key','etag','version_id','archive_bytes','archive_sha256')},
    'archive_sha256': proof['archive_sha256'], 'archive_bytes': proof['archive_bytes'],
    'member_count': 22, 'logical_bytes': 391718533,
    'campaign_admission': False, 'deployment_authorized': False,
    'dispatch_authorized': False, 'query_invoked': False, 'remote_archive_removal': False,
    'scope': 'Only the 22 inactive duplicate native artifacts in the pinned inventory; exact current native artifacts, source, W17-W19 and toolchain inputs remain protected. Full remote GET and member proof precede durable restore pointers and local release.'
}
path = root / base / 'release-v1/root-release-review-v1.json'
with path.open('xb') as out:
    out.write((json.dumps(review, sort_keys=True, indent=2)+'\n').encode())
    out.flush()
    os.fsync(out.fileno())
print(json.dumps({'status': 'ROOT_REVIEW_ISSUED_NO_UNLINK', 'review_ref': ref(str(path.relative_to(root)))}))
