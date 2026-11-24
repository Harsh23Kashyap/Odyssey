"""Bind the exact qualified controller correction and reconciled independent reviews."""
from pathlib import Path
import datetime
import hashlib
import json
import sys

ROOT = Path(__file__).resolve().parents[2]
CASE = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / 'python'))
from combined_allocation_qualification import (
    file_ref, read_ref, source_rows, PARENT_INDEX_REF, verify_controller_patch, require,
)
import campaign


def main():
    campaign.require_verified_sources(ROOT)
    campaign.require_gate(ROOT, 'freeze-source')
    installation = json.loads((CASE / 'source-installation-v1.json').read_text())
    for path, sha in installation['changed_sources'].items():
        require(file_ref(ROOT, path)['sha256'] == sha, 'qualified installed source changed: ' + path)
    freeze_ref = file_ref(ROOT, 'evidence/source/freeze.json')
    current = read_ref(ROOT, freeze_ref)
    previous = json.loads((CASE / 'before/evidence/source/freeze.json').read_text())
    oldrows, newrows = source_rows(previous), source_rows(current)
    delta = {p for p in oldrows.keys() | newrows.keys() if oldrows.get(p) != newrows.get(p)}
    require(delta == set(installation['changed_sources']), 'unexpected controller delta')
    parent = read_ref(ROOT, PARENT_INDEX_REF)['references']
    parentrows = source_rows(read_ref(ROOT, parent['evidence/source/freeze.json']))
    patch = {p: {'before': parentrows.get(p), 'after': newrows.get(p)}
             for p in sorted(parentrows.keys() | newrows.keys()) if parentrows.get(p) != newrows.get(p)}
    changed = verify_controller_patch(ROOT, parent['evidence/source/freeze.json'], freeze_ref, patch)
    gate = campaign.require_gate(ROOT, 'verify-local')
    verification = read_ref(ROOT, file_ref(ROOT, gate['receipt_path']))
    require(verification['status'] == 'SUCCEEDED', 'official qualification failed')
    review_refs = [file_ref(ROOT, str((CASE / name).relative_to(ROOT))) for name in
                   ('independent-sol-review-v3.jsonl', 'independent-terra-review-v3.jsonl',
                    'independent-review-reconciliation-v1.json')]
    for name in ('independent-sol-review-v3.jsonl', 'independent-terra-review-v3.jsonl'):
        events = [json.loads(line) for line in (CASE / name).read_text().splitlines()]
        require(any(e.get('type') == 'turn.completed' for e in events), 'independent consult not terminal')
        require(any(e.get('item', {}).get('type') == 'agent_message' for e in events), 'independent review absent')
    accounting = (ROOT / 'python/platform_overhead_accounting.py').read_text()
    for field in ('validated_shared_budget_summary', 'validated_effective_overhead_cell_caps',
                  'validated_overhead_dispatch_charges_by_cell'):
        require(field in accounting, 'reviewed budget audit output missing: ' + field)
    conclusion = {
        'status': 'ROOT_ACCEPTED_AFTER_INDEPENDENT_FINDING_RECONCILIATION',
        'source_freeze': freeze_ref, 'independent_review_refs': review_refs,
        'accepted_findings_implemented': [
            'Expand sparse approved caps across the original treatment catalog without granting new overrides.',
            'Validate exact ten-failure cardinality, original default cap, and query-plus-auditor shared totals.',
            'Use bounded ordered reads with listed-object identity binding and returned-identity verification.',
            'Cancel queued futures on exit; join active reads for body closure.',
        ],
        'rejected_findings_ref': review_refs[-1],
        'review_limit': 'External reviews returned findings, not blanket approval. Root reconciled them against source, tests and the full approved plan.',
        'campaign_admission': False, 'query_invoked': False, 'reserve_accessed': False,
    }
    conclusion_path = CASE / 'independent-review-conclusion-v1.json'
    with conclusion_path.open('x') as handle:
        json.dump(conclusion, handle, indent=2, sort_keys=True)
        handle.write('\n')
    review = {
        'status': 'REVIEWED_COMBINED_ALLOCATION_CONTROLLER_PATCH', 'parent': PARENT_INDEX_REF,
        'source_freeze': freeze_ref, 'source_patch': patch, 'changed_paths': changed,
        'new_changes_since_previous_review': sorted(delta),
        'previous_review': file_ref(ROOT, 'Q/platform-extension-process-attribution-v1/combined-controller-review-v1.json'),
        'official_verification_ref': file_ref(ROOT, gate['receipt_path']),
        'independent_implementation_review_ref': file_ref(ROOT, str(conclusion_path.relative_to(ROOT))),
        'exact_owner_source_binding_ref': file_ref(ROOT, 'Q/platform-extension-process-attribution-v1/owner-exact-amendment-approval-v1.json'),
        'reviewer': 'root', 'reviewed_utc': datetime.datetime.now(datetime.timezone.utc).isoformat(),
        'scope': 'Default-cap catalog correction and bounded identity-checked post-capture reads; controller only, native runtime unchanged. All charges, caps, comparisons and reserve protection preserved.',
        'campaign_admission': False, 'query_invoked': False, 'reserve_accessed': False,
    }
    with (CASE / 'combined-controller-review-v1.json').open('x') as handle:
        json.dump(review, handle, indent=2, sort_keys=True)
        handle.write('\n')
    print(json.dumps({'status': review['status'], 'source_freeze': freeze_ref,
                      'new_delta': sorted(delta)}))


if __name__ == '__main__':
    main()
