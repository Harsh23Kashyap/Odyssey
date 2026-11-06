"""Record completed metadata publication and W retention without admission claims."""
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
project = ROOT.parents[5]
terminal_path = ROOT / 'evidence/actions/cf0d886456224fce83aa7df337985b9e/terminal.json'
terminal = json.loads(terminal_path.read_bytes())
assert terminal['status'] == 'SUCCEEDED'
assert hashlib.sha256((ROOT / 'evidence/build/manifest.json').read_bytes()).hexdigest() == 'ad368d561a38fcb5b78212fb6c65758ce329f2f37dd880b74705fe189d1b9504'
closure_path = ROOT / 'evidence/qualification/current-output-w-functional-42305368965/s3-preservation-candidate-v4/complete-remote-closure-v1.json'
assert hashlib.sha256(closure_path.read_bytes()).hexdigest() == '01dc6de7974559429ed4cfef31ee08423fc8f7e0b4630e0bb5c0568b3b172c23'
journal = ROOT.parent / 'ENGINEERING-JOURNAL.md'
with journal.open('a') as stream:
    stream.write(f'''\n\n### V22 build publication and W evidence preservation — {datetime.now(timezone.utc).isoformat()}\n\nRoot review `e9d6308757b0494890f8b7e14462cdd3` completed the two focused predecessor checks and actual strict/native verification. Metadata publication outer `73f2a0b9be134fc19256933e6eca0923`, inner `cf0d886456224fce83aa7df337985b9e`, succeeded under the campaign lock. Canonical build is now `ad368d561a38fcb5b78212fb6c65758ce329f2f37dd880b74705fe189d1b9504`, linked to freeze `e6be8f2f…fb7e1`. The previous8f manifest is retained by hash in build history. Post-publication strict verification passed; this was a metadata rekey, with no native compilation, deployment or query.\n\nAll four Wv11 raw evidence objects were conditionally uploaded and completely read back with matching SHA-256 and byte counts: outer action `7cb2c7fca3e8445cb6492526cb8fef6e`. Total verified bytes are76,058,627, including the75,998,994-byte official GitHub ZIP. Offline closure action `04282958b7ed4f31a70f4256340ae6a5` produced `capture-v10/evidence/qualification/current-output-w-functional-42305368965/s3-preservation-candidate-v4/complete-remote-closure-v1.json`, SHA-256 `01dc6de7974559429ed4cfef31ee08423fc8f7e0b4630e0bb5c0568b3b172c23`. This preserves local functional qualification evidence; it does not establish deployed Lambda memory/performance qualification. Local raw bytes remain retained.\n\nThe new e6be/ad368 source package and renewed bridge/cap graph are the next dependencies. Earlier f693/8f source closure remains historical evidence only. No new Lambda query was dispatched and the reserve remains unopened.\n''')
study = project / 'Level2/reports/study-guide/edinburgh-study-guide.html'
text = study.read_text()
old = 'canonical build publication and archive/bridge renewal are pending.'
new = 'canonical build <code>ad368d56…b9504</code> is published with the prior manifest preserved; source archive and bridge renewal are pending.'
assert text.count(old) == 1
text = text.replace(old, new, 1)
old = 'S3 preservation is pending.'
assert text.count(old) == 1
text = text.replace(old, 'All four evidence objects have passed complete S3 readback and hash verification (76,058,627 bytes total).', 1)
study.write_text(text)
print('Journal and study checkpoint updated from actual publication and full-readback receipts.')
