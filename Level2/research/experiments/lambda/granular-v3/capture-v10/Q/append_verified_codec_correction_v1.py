from pathlib import Path
import hashlib,json,os
r=Path(__file__).resolve().parents[1];d=r/'Q/real-readiness-worked-examples-v2';p=d/'proposed-journal-correction.md';raw=p.read_bytes()
assert hashlib.sha256(raw).hexdigest()=='9df350d9bb98804aea2e64bb03259ba1fcdc85fb5ae5d100a04539aa64762bd1'
a=d/'real-readiness-worked-examples-v2.json';assert hashlib.sha256(a.read_bytes()).hexdigest()=='46da22b9c0bd0c814526715fb32a0101acb0107ed8cfb89619a3a02b88beb1da'
text=raw.decode().replace('## Proposed journal correction','## Verified codec-identity and counter-meaning correction')
text+='\n[Versioned correction and exact native metadata/source references](capture-v10/Q/real-readiness-worked-examples-v2/real-readiness-worked-examples-v2.json).\n'
with (r.parent/'ENGINEERING-JOURNAL.md').open('ab') as f:f.write(b'\n'+text.encode());f.flush();os.fsync(f.fileno())
print('Verified codec correction appended; original evidence preserved')
