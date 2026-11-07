"""Append current recovery facts without allocating a full journal replacement."""
import json
import os
from pathlib import Path

root = Path(__file__).resolve().parents[1]
proof_rel = 'Q/controller-numpy-closure-v2/preservation-v2-final/runs/a2fd79d0-ee88-4707-9e48-0c8d31a91036/terminal.json'
proof = json.loads((root / proof_rel).read_text())
assert proof['status'] == 'NUMPY_CLOSURE_S3_FULL_GET_VERIFIED_NOT_ADMISSION'
assert len(proof['objects']) == 6 and all(row['full_get_sha256_verified'] for row in proof['objects'])
pause = json.loads((root / 'evidence/actions/a661689df04349a3ace8297fb41ab188/terminal.json').read_text())
assert pause['result']['state'] == 'PAUSED_LOCAL_ARCHIVE_CACHE' and pause['result']['new_attempts'] == 0
marker = '### Verified authenticated recovery and renewed storage hold, 8 November 2026'
journal = root.parent / 'ENGINEERING-JOURNAL.md'
with journal.open('r') as stream:
    assert not any(marker in line for line in stream)
note = f'''\n\n{marker}

This checkpoint supersedes earlier current-state statements about pending authentication and an unresolved d0a9385c attempt. AWS identity was renewed and verified. Original-response reconciliation action `ac2ec43e09e54dd899c9df0fa508daa3` settled `d0a9385c-af43-4606-833a-c42826fd3bf9` with all qualification flags true, without rerunning the worker query.

NumPy preservation action `f75a6dfee8764e1c8968565032e9c63d` completed six conditional PUTs and six full GETs. Archive SHA `9257eb0feb5379e948ee16d75e37deb234d8ee5815d8d378ab280e501d34573a` is 15,225,440 bytes. [Complete object identities and readback receipts](capture-v10/{proof_rel}) also bind its manifest, descriptor, source bundle, audit and root review. The earlier audit refusal remains recorded. The generated local compressed encoding was subsequently released by `8a4160de063f4ca7b50fd159d928c89d`; [restore locator](capture-v10/Q/numpy-encoding-cache-release-v1/restore-locator.json) retains the exact key, ETag, size and hash. Rehydrate it before rerunning local package verification; local source and member manifests remain retained.

The resumed calibration action `a661689df04349a3ace8297fb41ab188` returned `PAUSED_LOCAL_ARCHIVE_CACHE` with zero new attempts. No complete calibration gate is inferred from its wrapper exit. The unchanged 48 GiB floor still blocks further measurements. Readiness remains verified at 40/40. The goal has been resumed by the owner; no overall completion percentage or ETA is established.

Recovery-only commands now use `capture-v10/Q/record_maintenance_v1.py`: durable STARTED/terminal receipts, source snapshots and logs under the ordinary action namespace, plus small append-only journal links. This avoids repeatedly materializing the entire 44 MB journal during cache recovery. Measurement commands and frozen controller source remain unchanged. A limited APFS clone proposal is being prepared for old private duplicate action snapshots; it must preserve all paths, bytes and metadata and exclude previously applied targets. No snapshot clone has been performed in this recovery yet. Reserve contents remain unopened.
'''
with journal.open('a') as stream:
    stream.write(note); stream.flush(); os.fsync(stream.fileno())
print(json.dumps({'status': 'AUTHENTICATED_RECOVERY_STATE_APPENDED', 'campaign_dispatch': False}))
