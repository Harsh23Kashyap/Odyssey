"""Append observed storage outcomes without claiming campaign admission."""
import json
import os
from pathlib import Path

root = Path.cwd()
terminal = json.loads((root/'Q/historical-inactive-artifact-preservation-v5/release-v1/run-v1/terminal.json').read_bytes())
assert terminal['member_count'] == 22
assert terminal['status'] == 'ALL_MEMBERS_RELEASED_CAMPAIGN_CACHE_HOLD_REMAINS'
text = '''

### Full hosted readback and actual bounded-cache release, 2026-11-07

The V5 archive upload completed in action e8bbe912747d48e5919a35a26783faf4. Hosted run 42399195767 performed one complete GET of 389,810,336 compressed bytes, verified SHA f144d03d1059921a4f65b211fdd4447fe31501cbc2501facc0a9a9358799000d and all 22 members / 391,718,533 logical bytes. Root action b71a36dd89914f1f9a92b67c4a5bb8ff verified the actual GitHub API metadata, artifact ZIP digest, terminal and member audit. The temporary presigned-GET secret was removed afterward.

Independent release test action a434a31a30584a84b003a1ef62a76619 refused because the validator expected artifact-ID fields absent from the actual root proof. The corrected executor retains the actual proof unchanged and joins its exact metadata and run refs. Root verification 6c8d43f6547847ed8dfc41480cd48f89 passed all 8 tests including the real hosted chain. Root review 4cc6b81d86654d4ba1eea2051caf2826 and read-only preflight 8bf567d7d20346dab64be4c20db411bb passed.

Actual release d76dbd76f5ca4ead9eb4ad19b8f70614 ran under the campaign lock, wrote durable restoration pointers and unlink intents, and released exactly the 22 inactive duplicate artifacts. Current native artifacts, source bodies, W17-W19 and required toolchain inputs were retained. Final available space was 51,370,049,536 bytes, below the unchanged 51,539,607,552-byte floor; the terminal correctly records ALL_MEMBERS_RELEASED_CAMPAIGN_CACHE_HOLD_REMAINS. Background disk consumption exceeded the recovered space. The next source archive has not been written, no new query was dispatched, and the reserve remains unopened.
'''
with (root.parent/'ENGINEERING-JOURNAL.md').open('a') as out:
    out.write(text)
    out.flush()
    os.fsync(out.fileno())
print('ACTUAL_STORAGE_CHECKPOINT_APPENDED')
