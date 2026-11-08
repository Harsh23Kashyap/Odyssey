"""Update the human study checkpoint from terminal receipts; no gate changes."""
import json,re,hashlib,os
from pathlib import Path
from datetime import datetime,timezone
cap=Path(__file__).resolve().parents[1]
refs={}
for aid in ('fa03444cc6f94e298a5df88763b06283','17594fd5f1654b49a81a9e067d9f7cf5','33af75927bc1493e8f00b824b252a9cf'):
 p=cap/'evidence/actions'/aid/'terminal.json'; raw=p.read_bytes(); d=json.loads(raw); assert d['status']=='SUCCEEDED'; refs[aid]={'path':str(p.relative_to(cap)),'sha256':hashlib.sha256(raw).hexdigest()}
stress=json.loads((cap/refs['fa03444cc6f94e298a5df88763b06283']['path']).read_text())['result']
platform=json.loads((cap/refs['17594fd5f1654b49a81a9e067d9f7cf5']['path']).read_text())['result']
assert platform['platform_gate_eligible'] is False
out=cap/'Q/study-stress-accounting-checkpoint-v3';out.mkdir(exist_ok=False)
guide=cap.parents[4]/'reports/study-guide/edinburgh-study-guide.html'
raw=guide.read_bytes(); text=raw.decode(); pattern=r'<p id="checkpoint-w18-20261107">.*?</p>'; old=re.findall(pattern,text,re.S);assert len(old)==1
(out/'prior-paragraph.html').write_text(old[0])
note='<p id="checkpoint-w18-20261107"><b>Verified checkpoint, '+datetime.now(timezone.utc).isoformat()+':</b> Current-worker readiness and platform-readiness pass for all 40 current cells. Calibration capture completed with 47 cells complete and one cap-exhausted transfer-only cell; its retained-repeat requirement was not met after process changes. Stress capture completed with 14 complete and two exhausted cells. Stress platform collection remains incomplete for two runtime-done records and is not a passed platform gate. The frozen qualification code has an exact, separately verified failure-accounting route that preserves these failures and platform gaps; final qualification is still required. Platform-calibration collection is active. Packing redundant Git object representations restored about 3.14 GB of observed local headroom while preserving every pre-existing object identity, refs and reflogs. Overhead and fault qualification, auxiliary measurements, discovery, fitted models, confirmation, sealed reserve capture, offline reproduction and final reporting remain outstanding. The reserve remains unopened.</p>'
updated=re.sub(pattern,lambda _:note,text,count=1,flags=re.S).encode()
with guide.open('wb') as f:f.write(updated);f.flush();os.fsync(f.fileno())
result={'status':'STUDY_CHECKPOINT_UPDATED','guide_sha256':hashlib.sha256(updated).hexdigest(),'evidence_refs':refs,'platform_stress_passed':False,'final_qualification_passed':False}
(out/'result.json').write_text(json.dumps(result,indent=2)+'\n')
with (cap.parent/'ENGINEERING-JOURNAL.md').open('a') as f:f.write('\n\nStudy checkpoint refreshed from completed stress and incomplete platform-stress receipts. The exact frozen accounting route is verified but final qualification remains outstanding. See [checkpoint proof](capture-v10/Q/study-stress-accounting-checkpoint-v3/result.json). No gate was changed and no reserve results were read.\n')
print(json.dumps(result))
