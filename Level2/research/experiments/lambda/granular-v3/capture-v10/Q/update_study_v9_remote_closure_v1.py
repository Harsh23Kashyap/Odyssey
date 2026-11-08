"""Update the study checkpoint only from completed preservation and closure receipts."""
from pathlib import Path
import json,re,os
r=Path(__file__).resolve().parents[1]
for a in ('d40d402b3dd540359af7cb504332ce8e','09af8ef65836485d856a1243eb534ac5'):
 d=json.loads((r/'evidence/actions'/a/'terminal.json').read_text());assert d['status']=='SUCCEEDED' and d['exit_code']==0
p=r.parents[4]/'reports/study-guide/edinburgh-study-guide.html';s=p.read_text();m=re.search(r'<p id="checkpoint-w18-20261107">.*?</p>',s);assert m
old=m.group();new=old.replace('The 99-member V9 source archive passed local verification and is uploading to S3; complete read-back verification and bridge activation come next','The 99-member V9 source archive passed local verification and all five S3 objects passed complete read-back hash verification. The source closure is finalized as <code>f6095e33</code>; the corrected graph issuer and bridge activation come next')
assert new!=old
q=r/'Q/study-v9-remote-closure-v1';q.mkdir();(q/'before-paragraph.html').write_text(old);(q/'after-paragraph.html').write_text(new)
assert p.read_text()==s
with p.open('w') as f:f.write(s[:m.start()]+new+s[m.end():]);f.flush();os.fsync(f.fileno())
print('Study checkpoint records completed five-object S3 closure; activation and research remain incomplete')
