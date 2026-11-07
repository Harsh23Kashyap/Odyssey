"""Update the existing study checkpoint from completed storage receipts."""
import re
import json
from pathlib import Path

cap = Path.cwd()
repo = cap.parents[5]
page = repo/'Level2/reports/study-guide/edinburgh-study-guide.html'
text = page.read_text()
matches = list(re.finditer(r'<p[^>]*id="checkpoint-w18-20261107".*?</p>', text, re.S))
assert len(matches) == 1
old = matches[0].group(0)
terminal = json.loads((cap/'Q/historical-inactive-artifact-preservation-v5/release-v1/run-v1/terminal.json').read_bytes())
assert terminal['member_count'] == 22
assert terminal['status'] == 'ALL_MEMBERS_RELEASED_CAMPAIGN_CACHE_HOLD_REMAINS'
sentence = 'The archive closure finalizer and local graph installer passed focused offline tests'
assert sentence in old
new = old.replace(sentence, 'Hosted run 42399195767 has since verified the full 389,810,336-byte inactive-artifact archive and all 22 members. Root-reviewed cache release d76dbd76f5ca4ead9eb4ad19b8f70614 removed only those recoverable duplicate copies, with restoration records retained. Disk remains below the unchanged floor, so source archive writing is still held. The archive closure finalizer and local graph installer passed focused offline tests')
folder = cap/'Q/study-storage-checkpoint-v2'
folder.mkdir(exist_ok=False)
(folder/'before.html').write_text(old)
(folder/'after.html').write_text(new)
page.write_text(text[:matches[0].start()]+new+text[matches[0].end():])
print('STUDY_STORAGE_CHECKPOINT_UPDATED')
