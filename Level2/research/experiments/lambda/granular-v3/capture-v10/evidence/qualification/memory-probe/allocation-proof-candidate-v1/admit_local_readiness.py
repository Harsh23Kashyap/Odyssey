"""Root review decision for the exact local accounting-envelope contract.

This permits deployed qualification only, never main campaign admission.
"""
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(ROOT / 'python'))
from actions import atomic_create_json, digest
from campaign import require_telemetry_allocation_qualification, launch_preconditions

BASE = 'evidence/qualification/memory-probe/'
PROOF = BASE + 'allocation-proof-candidate-v1/'

def load(relative):
    path = ROOT / relative
    assert path.is_file() and not path.is_symlink(), relative
    return json.loads(path.read_text())

def main():
    evidence = []
    def bind(relative, expected=None):
        path = ROOT / relative
        assert path.is_file() and not path.is_symlink() and path.resolve().is_relative_to(ROOT), relative
        actual = digest(path)
        assert expected is None or actual == expected, relative
        evidence.append({'path': relative, 'bytes': path.stat().st_size, 'sha256': actual})
        return actual

    build = load('evidence/build/manifest.json')
    allocation = load('config/telemetry-allocation-contract-v2.json')
    bind('evidence/source/freeze.json', 'a1af4df572783506fd95a7d48b71e75a13323ceb65e6367da03a231ee145b415')
    bind('evidence/build/manifest.json', '950ed73a67a2868a5a117549507c79e8f9819b4626f7e8482b6b7176de7c3422')
    bind(build['worker_package_path'], build['package_sha256'])
    bind(build['telemetry_layer_path'], build['telemetry_layer_sha256'])
    bind('config/telemetry-allocation-contract-v2.json')

    review_path = 'evidence/design/telemetry-allocation-ownership-current-v5/ownership-review.json'
    review = load(review_path)
    bind(review_path, '1d6ce6d462925ecda193c0f568edcc02ba6b5b72d8157a1e8f01f6f41deb1529')
    assert review['verdict']['concrete_worker_telemetry_heap_escape_found'] is False
    assert len(review['reviewed_source_files']) == 26
    freeze = {r['path']: r for r in load('evidence/source/freeze.json')['artifacts']}
    for row in review['reviewed_source_files']:
        assert freeze[row['path']]['sha256'] == row['sha256']
        bind(row['path'], row['sha256'])
        bind(row['freeze_archived_path'], row['sha256'])
    bind(review['prior_native_metric_review']['path'], review['prior_native_metric_review']['sha256'])

    for relative, count in [
        (PROOF + 'root-full-bootstrap-v9-audit-v3.json', 53),
        (PROOF + 'root-protocol-run003-audit.json', 539),
        (BASE + 'simultaneous-pressure-x86-v4/run-008-output/root-independent-verification-v2.json', 23),
    ]:
        result = load(relative)
        assert len(result['checks']) == count and all(v is True for v in result['checks'].values()), relative
        bind(relative)
    candidate_path = PROOF + 'candidate-assembly-006.json'
    candidate = load(candidate_path)
    bind(candidate_path, "01423e4dc5796e6622597ac7c9ff19c5818de0556cf6b6c79394a87581c77de5")
    assert not candidate['pending_exact_runs']
    # Raw bytes were independently parsed by the root replays above, not only
    # accepted from a guest's exit code or reported summary.
    for relative, sha in [
        (BASE + 'full-bootstrap-x86-v9-serial-prepared/output-share/full-bootstrap-eec81650-c577-4c6f-a727-d4643f204a9d.tar.gz', '25946ce8db2136bccbaa24314dcbc3bda9bcd837b06e308bdbdafd86fac59344'),
        (BASE + 'remote-protocol-x86-v7-prepared/output-share-003/remote-protocol-v7-93f692fb-8868-4587-b60e-ed8c98780804.tar.gz', '16365feca23e6ff819c2b5d88390e4cf8b601c626c2ef4fa4351174d527b5b54'),
    ]:
        bind(relative, sha)
    for relative in [
        PROOF + 'full-bootstrap-v9-audit-correction-receipt.json',
        BASE + 'archive-full-bootstrap-v9-serial-run002-v1/archive-receipt.json',
        BASE + 'archive-protocol-v7-run003-v1/archive-receipt.json',
    ]:
        bind(relative)

    assert allocation['worker_arena_cap_bytes'] + allocation['helper_process_rlimit_as_bytes'] == 56 * 1024**2
    assert allocation['accounting_envelope_bytes'] + allocation['unassigned_headroom_bytes'] == 64 * 1024**2
    receipt = {
        'schema_version': 1, 'outcome': 'PASS',
        'qualification_stage': 'LOCAL_PINNED_X86_READINESS',
        'contract_id': allocation['contract_id'], 'architecture': 'x86_64',
        'created_utc': datetime.now(timezone.utc).isoformat(),
        'covered_scope': allocation['requested_scope'],
        'source_freeze_sha256': digest(ROOT / 'evidence/source/freeze.json'),
        'build_manifest_sha256': digest(ROOT / 'evidence/build/manifest.json'),
        'worker_package_sha256': build['package_sha256'],
        'telemetry_layer_sha256': build['telemetry_layer_sha256'],
        'remote_trace_memory_identity': build['remote_trace_memory_identity'],
        'accounting_envelope_bytes': 56 * 1024**2,
        'unassigned_headroom_bytes': 8 * 1024**2,
        'physical_rss_hard_cap': False, 'main_campaign_admitted': False,
        'decision': 'Finite local readiness qualification of the frozen telemetry accounting envelope. Fixed worker heap and fail-closed helper whole-process address-space enforcement bound assigned allocations; source ownership and raw runtime replays support the current paths. Sampled maxima are diagnostic, not the basis of the additive bound.',
        'scope_limits': [
            'QEMU/TCG Linux functional qualification, not native timing or AWS Lambda performance evidence.',
            'Worker workload allocations and baseline Lambda runtime event parsing/transport are not telemetry-export allocations.',
            'Shared ring is charged once within helper address-space envelope; worker producer arena is nested within worker heap and helper Rust allocator within helper address-space limit.',
            'No physical RSS, arbitrary external custom metrics, future binaries, or universally successful capture is certified.',
            'Readiness, stress, overhead, faults and platform qualification must still pass before main capture.',
            'Historical failed and incomplete captures remain failures and are not reclassified by this decision.',
        ],
        'evidence': evidence,
        'review_script_sha256': digest(Path(__file__)),
    }
    atomic_create_json(ROOT / allocation['qualification_receipt_path'], receipt)
    require_telemetry_allocation_qualification(ROOT, allocation)
    launch_preconditions(ROOT)
    print(json.dumps({'local_readiness_qualification': 'PASS', 'launch_preconditions': 'PASS', 'main_campaign_admitted': False}))

if __name__ == '__main__':
    main()
