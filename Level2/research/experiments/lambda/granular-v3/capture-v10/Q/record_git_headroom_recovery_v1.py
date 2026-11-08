"""Record observed headroom recovery and exact Git preservation checks."""
import hashlib
import json
import os
import shutil
from pathlib import Path

root = Path(__file__).resolve().parents[1]
refs = ['Q/git-object-packing-v1/terminal.json', 'Q/git-all-loose-object-packing-v2/terminal.json']
rows = [json.loads((root / p).read_bytes()) for p in refs]
for row in rows:
    assert row['objects_before'] == row['objects_after'] == 218770
    assert row['missing_objects'] == 0 and row['refs_unchanged'] and row['reflogs_unchanged']
    assert row['research_payloads_removed'] is False and row['source_files_changed'] is False
assert rows[1]['unique_objects_pruned'] is False
freeze = root / 'evidence/source/freeze.json'
build = root / 'evidence/build/manifest.json'
sha = lambda p: hashlib.sha256(p.read_bytes()).hexdigest()
assert sha(freeze) == '75d130aaabf943daea8c538c73a16621614b09708033547e886d8322f39df8c5'
assert sha(build) == '60f33b3f881838e0a48f7b49b16196ee9ad334c72b77cdc113451d7af16d0648'
out = root / 'Q/git-headroom-recovery-checkpoint-v1'
out.mkdir(exist_ok=False)
result = {'status': 'HEADROOM_RECOVERED_WITH_ALL_GIT_OBJECTS_AND_RESEARCH_PAYLOADS_RETAINED',
    'source_freeze_sha256': sha(freeze), 'build_manifest_sha256': sha(build),
    'observed_free_bytes_increase_across_two_windows': sum(r['free_bytes_after'] - r['free_bytes_before'] for r in rows),
    'current_free_bytes': shutil.disk_usage(root).free, 'unchanged_floor_bytes': 51539607552,
    'objects_preserved_each_check': 218770,
    'references': [{'path': p, 'sha256': sha(root / p)} for p in refs],
    'caveat': 'Observed free-space deltas can also reflect concurrent host activity; exact object/ref/reflog preservation was checked independently.',
    'research_payloads_removed': False, 'unique_objects_pruned': False,
    'invocation_deployment_reserve_calls': 0}
(out / 'result.json').write_text(json.dumps(result, indent=2) + '\n')
with (root.parent / 'ENGINEERING-JOURNAL.md').open('a') as stream:
    stream.write('\n### Local headroom recovered by packing redundant Git representations\n\n'
                 'Git reported 3.36 GiB of loose object representations. The first normal loose-object packing pass preserved all 218,770 object IDs, refs and reflogs and increased observed free space by 141,012,992 bytes. '
                 'A second pass explicitly included every remaining loose object, including unreachable objects, verified the resulting pack before removing only redundant loose representations, and again preserved all 218,770 IDs, refs and reflogs. '
                 'Its observed free-space increase was 3,000,913,920 bytes; total observed increase across both windows was 3,141,926,912 bytes. Concurrent host activity can affect those free-space deltas. '
                 'No unique Git objects, research payloads, source bodies, toolchains or diagnostic bundles were removed. No ref reset, history rewrite, reflog expiration or unique-object pruning was performed. '
                 'The 48 GiB dispatch floor and all attempt limits are unchanged; source freeze 75d130aa and build manifest 60f33b3f remain unchanged. '
                 '[Exact preservation checks and current headroom](capture-v10/Q/git-headroom-recovery-checkpoint-v1/result.json).\n')
    stream.flush(); os.fsync(stream.fileno())
print(json.dumps(result))
