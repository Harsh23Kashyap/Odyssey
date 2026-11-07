from pathlib import Path
import datetime
import json

cap = Path(__file__).resolve().parents[2]
proof = json.loads((cap / 'Q/hosted-exact-archive-readback-v2/hosted-run-42382642071/root-proof-validation-v1.json').read_bytes())
assert proof['status'] == 'ROOT_VERIFIED_ACTUAL_HOSTED_FULL_GET_AND_ALL_428_MEMBERS'
journal = cap.parent / 'ENGINEERING-JOURNAL.md'
entry = '''

### Hosted historical archive readback, 2026-11-07

The Edinburgh STS identity was verified as account 356764711652 / IAM user harsh. The historical inactive-artifact archive upload completed with 2,057,323,549 compressed bytes (SHA-256 `7c67bbc852da2a1ee56a3a7218f7fb724538952b5d17826c4532f23d47ec9620`). Commit `5fe6942f5b34bdbc662689500e84ac2edd0656a8` was pushed with the exact target and root readback review.

Hosted run 42382553126 passed its no-network preflight, then refused before creating a GET STARTED receipt because the signing helper omitted the required identity response-encoding parameter. Its downloaded preflight and failed run remain preserved. Signing helper V2 adds that parameter and validates the complete signed URL through the pinned reader before secret publication. Neither helper prints or stores the URL.

Hosted run [42382642071](https://github.com/Harsh23Kashyap/Odyssey/actions/runs/42382642071) succeeded. Its one conditional GET returned HTTP 200 / request WPK26B7WBE7JZ8H5 and verified the complete compressed SHA and all 428 members (3,760,822,162 logical bytes) in 25.422 seconds. No archive or extracted member bodies were written on the runner. Root independently joined the actual GitHub run/head/branch, target, root review, terminal, and every inventory member in action `1046bf12183441cb85e3e92a17320b95`.

Evidence: `capture-v10/Q/hosted-exact-archive-readback-v2/hosted-run-42382642071/`. The archive is recoverable; local release is a separate pending action. An independent release-code review found that the draft V2 bridge expected local-action fields absent from the actual hosted schema. A new V3 bridge/executor is being prepared against the real hosted records; the V2 bytes and tests remain preserved. No release is authorized by the readback proof alone. Current worker binaries, 276 context files and the excluded V5 source archive remain protected. Campaign qualification/source gates remain pending, no new scientific query was invoked, no model was fitted, and the reserve remains unopened. Overall completion and a defensible remaining-time estimate are not yet verified.
'''
with journal.open('a') as stream:
    stream.write(entry)
print(json.dumps({'status': 'JOURNAL_CHECKPOINT_APPENDED', 'utc': datetime.datetime.now(datetime.timezone.utc).isoformat(), 'journal': str(journal)}))
