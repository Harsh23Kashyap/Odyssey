"""Replay the inspected V3 publisher and issue root's exact metadata review."""
import hashlib
import importlib.util
import json
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT / 'python'))
path = HERE / 'publish_runtime99_build_rekey_v3_candidate.py'
assert hashlib.sha256(path.read_bytes()).hexdigest() == '6185ee4491ac1dbf2a834fe999335ae70d9f3b52a96cd6578e83fde477f418b7'
subprocess.run([sys.executable, '-B', str(HERE / 'test_publisher_v3_predecessor.py')], check=True)
spec = importlib.util.spec_from_file_location('root_reviewed_build_publisher_v3', path)
tool = importlib.util.module_from_spec(spec)
spec.loader.exec_module(tool)
manifest = 'Q/runtime99-native-build-rekey-v3/root-reviewed-input-refs-v1.json'
manifest_sha = 'a007098726f8d61748043ae61d0792353af08d8b398748b502f11b75abc3f648'
import campaign
with campaign.campaign_lock(ROOT):
    prepared = tool.verify_candidate(ROOT, manifest, manifest_sha)
    assert prepared['status'] == 'RUNTIME99_NATIVE_PRESERVING_BUILD_REKEY_READY_NOT_PUBLISHED'
    keys = ('input_manifest_ref', 'v3_preflight_verifier_ref', 'build_candidate_ref', 'source_freeze_ref',
            'source_candidate_ref', 'source_transition_review_ref', 'strict_source_result_ref', 'publisher_ref',
            'runtime_parent_build_ref', 'canonical_predecessor_build_ref', 'predecessor_closure_ref',
            'predecessor_history_destination', 'successor_source_freeze_sha256', 'successor_build_manifest_sha256',
            'strict_gate_status', 'actual_native_artifacts', 'fresh_native_build_performed', 'deployment_authorized',
            'generation_index_created', 'campaign_admission', 'dispatch_authorized', 'query_invoked', 'reserve_opened')
    review = {key: prepared[key] for key in keys}
    review.update(schema='runtime99-native-preserving-build-rekey-publication-v3',
                  status='ROOT_REVIEWED_RUNTIME99_NATIVE_PRESERVING_BUILD_REKEY_WITH_V22_PREDECESSOR_CLOSURE',
                  reviewed_by='root', reviewed_utc=datetime.now(timezone.utc).isoformat(),
                  review_scope='Root inspected complete V2-to-V3 diff and publication body. Exact e6be/ad368 successor; preserve canonical8f history and d279 full-readback predecessor closure; rehash five native files and replay strict source gate under lock. No compilation, cloud deployment, index creation, query dispatch or reserve access.')
    for name, value in [('root-readonly-verification-v1.json', prepared), ('root-publication-review-v1.json', review)]:
        with (HERE / name).open('x') as stream:
            json.dump(value, stream, indent=2, sort_keys=True)
            stream.write('\n')
    print(json.dumps({'status': review['status'], 'review_sha256': hashlib.sha256((HERE / 'root-publication-review-v1.json').read_bytes()).hexdigest()}))
