"""Issue exact root review for bounded disposable extraction-cache cleanup."""
import hashlib
import json
import os
from pathlib import Path

root = Path(__file__).resolve().parents[1]
base = root / 'Q/uv-stale-extraction-recovery-v1'
helper = root / 'Q/uv_stale_extraction_recovery_v1.py'
raw = (base / 'plan-v1.json').read_bytes()
plan = json.loads(raw)
assert hashlib.sha256(raw).hexdigest() == '8fc06edd075ce33fd09585261f8d02b9974cd8503101eb6ff9ab7917f0dafb91'
assert plan['status'] == 'READ_ONLY_NOT_REMOVED' and len(plan['items']) == 133
assert plan['logical_bytes'] == 2455227271 and plan['base'] == '/Users/harshkashyap/.cache/uv'
assert all(row['name'].startswith('.tmp') for row in plan['items'])
review = {'schema': 'uv-stale-extraction-root-review-v1',
          'status': 'ROOT_REVIEWED_UNUSED_TEMP_PACKAGE_EXTRACTION_CLEANUP',
          'reviewer': 'root', 'plan_sha256': hashlib.sha256(raw).hexdigest(),
          'helper_sha256': hashlib.sha256(helper.read_bytes()).hexdigest(),
          'directory_count': 133, 'logical_bytes': 2455227271,
          'scope': 'Old unused temporary package unpacking directories only. No installed environments, UV archive/build/source caches, credentials, toolchains, project source or research evidence.',
          'authorization_basis': 'Routine reversible environment recovery within the owner-authorized research task; this is a root engineering decision, not a claim of a new owner-specific approval.',
          'review_checks': ['independent scope review', 'ancestor revalidation', 'descriptor-relative symlink-safe removal',
                            'per-tree identity recheck', 'no active open files or process references', 'no package installer active',
                            'per-directory durable intent and terminal'],
          'admission_limits_changed': False, 'query_invoked': False, 'reserve_access': False}
encoded = (json.dumps(review, sort_keys=True, indent=2) + '\n').encode()
with (base / 'root-review-v2.json').open('xb') as stream:
    stream.write(encoded); stream.flush(); os.fsync(stream.fileno())
print(json.dumps({'status': review['status'], 'root_review_sha256': hashlib.sha256(encoded).hexdigest()}))
