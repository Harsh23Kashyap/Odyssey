"""Record fresh remote verification and the decision to retain unique local results."""
import hashlib
import json
import os
from pathlib import Path

root = Path(__file__).resolve().parents[1]
proof = root / 'Q/candidate-diagnostic-remote-verification-v3/terminal.json'
raw = proof.read_bytes()
assert hashlib.sha256(raw).hexdigest() == '5e7086dd8d69bbce4125ed813913f353413b8c1fbc738b9046c6d183242bfacc'
result = json.loads(raw)
assert result['full_get_sha256_verified'] is True and result['local_copy_removed'] is False
path = root / result['local_path']
assert path.is_file() and path.stat().st_size == result['bytes']
approval = root / 'evidence/receipts/approvals/s3-bounded-local-cache-2026-10-19.json'
policy = json.loads(approval.read_bytes())
assert policy['historical_local_deletion_authorized'] is False
out = root / 'Q/diagnostic-archive-retention-decision-v1'
out.mkdir(exist_ok=False)
decision = {'status': 'REMOTE_BYTES_VERIFIED_UNIQUE_LOCAL_DIAGNOSTIC_RETAINED',
            'reason': 'Some guest-result members exist locally only inside this bundle. The S3-primary approval does not clearly authorize unlinking this historical diagnostic file, and its historical-deletion flag remains false.',
            'proof': {'path': str(proof.relative_to(root)), 'sha256': hashlib.sha256(raw).hexdigest()},
            'approval': {'path': str(approval.relative_to(root)), 'sha256': hashlib.sha256(approval.read_bytes()).hexdigest()},
            'probe_actions': ['bbb77e54796a4e44a0b11b6084979ad2', '86568e4323c34c0fa270066f85425fdc', 'e524c10d58704954aad4ca9bcd8ab858'],
            'get_calls_across_probes': 3, 'full_successful_get_bytes': result['bytes'],
            'transported_bytes_upper_bound_across_probes': 3 * result['bytes'],
            'cost_forecast_upper_usd_across_probes': 0.06,
            'local_bytes_removed': 0, 'aws_put_invoke_deploy_delete_reserve_calls': 0}
(out / 'decision.json').write_text(json.dumps(decision, indent=2) + '\n')
with (root.parent / 'ENGINEERING-JOURNAL.md').open('a') as stream:
    stream.write('\n### Diagnostic archive verified; unique local guest results retained\n\n'
                 'The 78,237,051-byte failed x86 candidate-v2 diagnostic bundle was freshly read in full from its existing S3 key. '
                 'Its SHA-256 matched `470cb2f7cf815fa2b0e126e28e596adfa8572ee741897e0ccfde906fe4dd7dcb`; exact ETag and restoration provenance are retained. '
                 'The first probe failed on a response-body API mismatch and the second reached its 120-second time bound; both failures remain visible. '
                 'The corrected bounded probe completed in approximately 427 seconds without large local payload writes. '
                 'Some guest members are not unpacked locally, so this is not a redundant-copy release. The local bundle is retained under the existing historical-deletion restriction. '
                 'The failed diagnostic remains failed and does not establish qualification. Three read-only GET probes were charged to usage, with a combined forecast upper bound of $0.06; no PUT, invocation, deployment, deletion or reserve access occurred. '
                 '[Decision and exact proof](capture-v10/Q/diagnostic-archive-retention-decision-v1/decision.json).\n')
    stream.flush(); os.fsync(stream.fileno())
print(json.dumps(decision))
