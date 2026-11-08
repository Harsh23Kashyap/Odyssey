"""Correct the earlier stage object-count arithmetic without any cloud calls."""
import hashlib
import json
import os
import pathlib
import uuid

root = pathlib.Path(__file__).resolve().parents[1]
listing_terminals = list((root / 'Q/platform-status-prefix-list-v1').glob('run-*/terminal.json'))
assert len(listing_terminals) == 1
listing_path = listing_terminals[0]
listing_raw = listing_path.read_bytes()
listing = json.loads(listing_raw)
assert listing['status'] == 'COMPLETE' and listing['status_key_count'] == 3469 and listing['pages_persisted'] == 4
previous_action_rel = 'evidence/actions/b20767b6145540c79f44db9e981d4b29/terminal.json'
previous_action_raw = (root / previous_action_rel).read_bytes()
previous_action = json.loads(previous_action_raw)
assert previous_action['status'] == 'SUCCEEDED'
old_global = 4905
raw_objects_already_listed = 2058
status_keys = listing['status_key_count']
status_objects_already_downloaded_estimate = old_global - raw_objects_already_listed
old_snapshot_remaining_upper_by_key = max(0, status_keys - status_objects_already_downloaded_estimate)
current_global_reported = 5578
max_distinct_objects_if_all_raw_and_status_unique = raw_objects_already_listed + status_keys
receipt = {
    'schema': 'platform-status-stage-count-correction-v1',
    'status': 'CORRECTED_ESTIMATE_NO_NEW_CLOUD_CALLS',
    'supersedes': 'The earlier message incorrectly treated 4905 minus 2058 as remaining objects; that difference is the estimated status objects already downloaded.',
    'basis': {
        'old_global_object_count': old_global,
        'raw_objects_already_listed': raw_objects_already_listed,
        'status_objects_already_downloaded_estimate': status_objects_already_downloaded_estimate,
        'complete_status_key_count': status_keys,
        'old_snapshot_remaining_status_keys_upper_by_key': old_snapshot_remaining_upper_by_key,
        'current_global_count_reported_by_root': current_global_reported,
        'max_distinct_total_if_raw_and_status_keys_are_all_unique': max_distinct_objects_if_all_raw_and_status_unique,
        'remaining_from_current_global_count': max(0, max_distinct_objects_if_all_raw_and_status_unique - current_global_reported)
    },
    'interpretation': 'At the old 4,905 global-object snapshot, 2,847 (4,905 - 2,058) is the estimated status-object count already downloaded; against 3,469 complete status keys, the simple upper-by-key remainder is 622. This assumes a one-to-one distinct mapping and is not exact GET cardinality. The later 5,578 global count includes other prefixes and is not a current platform-status count. Raw/status overlap, hash deduplication, other raw batches, and auxiliary prefixes are unknown. No remaining-GET count or stage ETA is established.',
    'listing_terminal_ref': {'path': str(listing_path.relative_to(root)), 'sha256': hashlib.sha256(listing_raw).hexdigest()},
    'listing_action_terminal_ref': {'path': previous_action_rel, 'sha256': hashlib.sha256(previous_action_raw).hexdigest()},
    'aws_calls_this_correction': 0
}
raw = (json.dumps(receipt, sort_keys=True, indent=2) + '\n').encode()
out = root / 'Q/platform-status-eta-correction-v1'
out.mkdir(exist_ok=False)
with (out / 'receipt.json').open('xb') as f:
    f.write(raw); f.flush(); os.fsync(f.fileno())
fd = os.open(out, os.O_RDONLY); os.fsync(fd); os.close(fd)
print(json.dumps({'receipt': str((out / 'receipt.json').relative_to(root)), 'sha256': hashlib.sha256(raw).hexdigest(),
                  'old_snapshot_remaining_status_keys_upper_by_key': old_snapshot_remaining_upper_by_key,
                  'current_global_count_reported_by_root': current_global_reported,
                  'aws_calls': 0}))
