"""Record the activated controller and actual readback without claiming qualification."""
from pathlib import Path
import json,re,os
r=Path(__file__).resolve().parents[1]
for a in ('d2f247a994554910993f9eaf5373bf7d','96adc241f1ae486590746bc2fa76a920'):
 d=json.loads((r/'evidence/actions'/a/'terminal.json').read_text());assert d['status']=='SUCCEEDED' and d['exit_code']==0
p=r.parents[4]/'reports/study-guide/edinburgh-study-guide.html';s=p.read_text();m=re.search(r'<p id="checkpoint-w18-20261107">.*?</p>',s);assert m
old=m.group();new=old.replace('the corrected graph issuer and bridge activation come next','the corrected graph issuer passed its actual-data checks and emitted the package. The first installation failed its cap-selector reference check; a separately reviewed three-document repair then passed all production source, bridge and 40-cell cap validators. The failed state and beforeimages remain preserved. Live readback verified the four retained native functions and telemetry layer; ordinary qualification has resumed')
assert new!=old
q=r/'Q/study-activated-controller-v1';q.mkdir();(q/'before-paragraph.html').write_text(old);(q/'after-paragraph.html').write_text(new);assert p.read_text()==s
with p.open('w') as f:f.write(s[:m.start()]+new+s[m.end():]);f.flush();os.fsync(f.fileno())
print('Study checkpoint updated from actual activation and live-readback receipts; qualification and models remain incomplete')
