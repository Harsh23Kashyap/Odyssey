"""Prepare actual uploaded-object refs and root GET review; never contact AWS."""
from pathlib import Path
from datetime import datetime, timezone
import argparse
import hashlib
import importlib.util
import json

CAP = Path(__file__).resolve().parents[2]
REPO = CAP.parents[5]
BASE = CAP / 'Q/hosted-exact-archive-readback-v2'
ARCHIVE = CAP / 'Q/historical-inactive-artifact-preservation-v4'

def digest(raw):
    return hashlib.sha256(raw).hexdigest()

def reference(path, anchor=CAP):
    raw = path.read_bytes()
    return {'path': str(path.relative_to(anchor)), 'bytes': len(raw), 'sha256': digest(raw)}

def write_once(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open('xb') as stream:
        stream.write((json.dumps(value, sort_keys=True, indent=2) + '\n').encode())
        stream.flush()
        import os
        os.fsync(stream.fileno())

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--upload-action-id', required=True)
    args = parser.parse_args()
    assert len(args.upload_action_id) == 32 and all(c in '0123456789abcdef' for c in args.upload_action_id)
    terminal_path = CAP / 'evidence/actions' / args.upload_action_id / 'terminal.json'
    terminal = json.loads(terminal_path.read_bytes())
    assert terminal['status'] == 'SUCCEEDED' and terminal['exit_code'] == 0
    assert any('stream_preserve_inactive_artifacts_v4.py' in x for x in terminal['argv'])
    result_path = ARCHIVE / 'upload-run-v1/result-v1.json'
    result = json.loads(result_path.read_bytes())
    assert result['status'] == 'MULTIPART_COMPLETE_UPLOAD_ONLY_FULL_GET_PENDING'
    assert result['bucket'] == 'harsh-lambda-full-v1-356764711652'
    assert result['inventory_sha256'] == '2a808a3ea972823ac81060985a4aa908c002def4c0589d548d95f170551878f3'
    assert result['member_count'] == 428 and result['logical_bytes'] == 3760822162
    assert 0 < result['archive_bytes'] <= 2 * 1024**3 and result.get('version_id') is None
    inventory = ARCHIVE / 'inventory-v4.json'
    assert reference(inventory)['sha256'] == result['inventory_sha256']
    target_path = BASE / 'targets/historical-cache-v4.json'
    review_path = BASE / 'root-review-v2.json'
    assert not target_path.exists() and not review_path.exists()
    publication = ARCHIVE / 'publication-receipts-v1'
    publication.mkdir(exist_ok=False)
    copied_terminal = publication / 'upload-terminal.json'
    copied_terminal.write_bytes(terminal_path.read_bytes())
    write_once(publication / 'mapping.json', {'original': reference(terminal_path), 'copy': reference(copied_terminal)})
    obj = {'bucket': result['bucket'], 'region': 'us-west-1', 'expected_bucket_owner': '356764711652',
           'key': result['key'], 'bytes': result['archive_bytes'], 'sha256': result['archive_sha256'],
           'etag': result['etag'], 'version_id': None,
           'presigned_host': result['bucket'] + '.s3.us-west-1.amazonaws.com'}
    assert obj['key'].startswith('campaigns/lambda-granular-v3-capture-r10/qualification/retired-build-artifacts-v1/')
    assert not ({'reserve', 'sealed-reserve', 'confirmation'} & set(obj['key'].split('/')))
    evidence = [ARCHIVE / 'root-preservation-review-v1.json', result_path,
                ARCHIVE / 'stream_preserve_inactive_artifacts_v4.py', copied_terminal,
                ARCHIVE / 'prelaunch-storage-forecast-v2.json']
    target = {'schema': 'hosted-exact-archive-target-v1', 'status': 'TARGET_BYTES_PINNED_PENDING_ROOT_REVIEW',
              'campaign_id': 'lambda-granular-v3-capture-r10', 'object': obj,
              'member_manifest_ref': reference(inventory), 'member_count': 428,
              'logical_bytes': 3760822162, 'upload_evidence_refs': [reference(p) for p in evidence]}
    write_once(target_path, target)
    workflow = REPO / '.github/workflows/edinburgh-granular-v3-native-package-retention.yml'
    candidate = BASE / 'workflow_hosted_exact_archive_candidate_v2.yml'
    assert workflow.read_bytes() == candidate.read_bytes()
    review = {'schema': 'hosted-exact-archive-readback-root-review-v2',
              'status': 'ROOT_APPROVED_HOSTED_EXACT_ARCHIVE_READBACK_V2',
              'campaign_id': target['campaign_id'], 'repository': 'Harsh23Kashyap/Odyssey',
              'branch': 'codex/lambda-granular-v3-r10', 'workflow_id': 408424526,
              'reviewed_utc': datetime.now(timezone.utc).isoformat(),
              'policy_ref': reference(BASE / 'candidate-policy-v2.json'),
              'target_manifest_ref': reference(target_path), 'target_object': obj,
              'member_manifest_ref': reference(inventory), 'upload_evidence_refs': target['upload_evidence_refs'],
              'get_only_authorized': True,
              'reviewed_files': {'reader': reference(BASE / 'stream_exact_archive_signed_get_v2.py'),
                  'tests': reference(BASE / 'test_stream_exact_archive_signed_get_v2.py'),
                  'workflow_candidate': reference(candidate), 'registered_workflow': reference(workflow, REPO),
                  'registered_workflow_beforeimage': reference(BASE / 'registered-workflow-beforeimage-v1.yml'),
                  'pure_verifier': reference(CAP / 'Q/retired-build-cache-retention-v1/v2/verify_full_get_v2.py')},
              'security_tests_ref': reference(BASE / 'test_hosted_exact_archive_readback_v2_security.py'),
              'independent_nine_test_action': '6205e02172d549b29b5dc562a7a928c5',
              'review_scope': 'Root and independent GET/code/workflow review; exact target from successful actual upload. One GET, no redirects/retries, no local archive/extraction. URL secret and dispatch are separate recorded actions.'}
    for flag in ('local_removal', 'campaign_admission', 'deployment_authorized', 'query_invoked',
                 'aws_credentials_used', 'head_authorized', 'put_authorized', 'delete_authorized',
                 'lambda_invocation', 'reserve_access'):
        review[flag] = False
    write_once(review_path, review)
    reader_path = BASE / 'stream_exact_archive_signed_get_v2.py'
    raw = reader_path.read_bytes()
    assert digest(raw) == '4c09d4f57a75ed252bbd307713f82246d506ce15a061f1a412a5f552c580f937'
    spec = importlib.util.spec_from_loader('root_local_target_validator', loader=None)
    module = importlib.util.module_from_spec(spec)
    module.__file__ = str(reader_path)
    exec(compile(raw, str(reader_path), 'exec'), module.__dict__)
    module.validate_review(CAP, reference(review_path)['sha256'], reference(target_path)['path'], reference(target_path)['sha256'])
    report = {'status': 'ACTUAL_UPLOAD_TARGET_AND_ROOT_GET_REVIEW_VALIDATED_NOT_DISPATCHED',
              'target_ref': reference(target_path), 'review_ref': reference(review_path),
              'upload_terminal_ref': reference(copied_terminal), 'secret_set': False,
              'workflow_dispatched': False, 'network_calls': 0}
    write_once(BASE / 'local-target-review-validation-v1.json', report)
    print(json.dumps(report, sort_keys=True))

if __name__ == '__main__':
    main()
