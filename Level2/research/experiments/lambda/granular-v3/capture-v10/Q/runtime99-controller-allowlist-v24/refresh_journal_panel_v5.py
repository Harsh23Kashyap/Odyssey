from pathlib import Path
import datetime
import hashlib
import json
import os

cap=Path(__file__).resolve().parents[2]
path=cap.parent/'ENGINEERING-JOURNAL.md'
raw=path.read_bytes()
start=raw.index(b'## Current status (')
end=raw.index(b'See the chronological entries and linked receipts below.\n\n',start)+len(b'See the chronological entries and linked receipts below.\n\n')
old=raw[start:end]
assert len(old)<2400
out=Path(__file__).resolve().parent/'journal-current-panel-v5'
out.mkdir(exist_ok=False)
(out/'previous-panel.md').write_bytes(old)
utc=datetime.datetime.now(datetime.timezone.utc).isoformat()
v=os.statvfs(cap);free=v.f_bavail*v.f_frsize
panel=f'''## Current status ({utc})

ACTIVE; research phase incomplete. Readiness 40/40. Calibration ledger: 427 dispatches, 425 outcomes, 2 resolutions, zero pending. The last saved response was reconciled without repeating its query.

The installed controller passed full guarded verification: 840 Python tests in 59.730 seconds, auxiliary compatibility and all 20 independent references, with exact previously validated hosted native evidence. This is not a new Rust execution. Source freeze succeeded: 75d130aaabf943daea8c538c73a16621614b09708033547e886d8322f39df8c5. Five qualified native binaries and deployed runtime are unchanged; canonical build publication and campaign admission remain pending. No new benchmark dispatch is admitted.

Both inactive-cache archives passed full remote checksum/member readback (1,453 and 428 members). Approved cache bodies were released with durable restoration metadata. Two still-required toolchain archives were then restored from exact retained source CAS. Current free space is {free} bytes; the unchanged campaign floor is 51,539,607,552 bytes. The transition checker refused stale Q preflight packaging and four redundant test-file hashes before any candidate/build publication; corrected versioned metadata is being prepared without changing the frozen source.

Code, archive proofs and restore receipts are pushed through branch checkpoint f5fbfd3b7; subsequent guarded verification/freeze receipts and journal/study updates are local pending the next checkpoint push. Discovery, model fitting and confirmation remain incomplete. Reserve contents remain unopened. Overall percentage and completion time are not yet verified. See the chronological entries and linked receipts below.

'''.encode()
new=raw[:start]+panel+raw[end:]
path.write_bytes(new)
(out/'current-panel.md').write_bytes(panel)
(out/'receipt-v5.json').write_text(json.dumps({'utc':utc,'before_sha256':hashlib.sha256(raw).hexdigest(),'after_sha256':hashlib.sha256(new).hexdigest(),'offset':start,'old_bytes':len(old),'new_bytes':len(panel),'all_other_bytes_unchanged':new[:start]==raw[:start] and new[start+len(panel):]==raw[end:],'free_bytes':free},indent=2)+'\n')
print('JOURNAL_CURRENT_PANEL_UPDATED_OTHER_BYTES_PRESERVED')
