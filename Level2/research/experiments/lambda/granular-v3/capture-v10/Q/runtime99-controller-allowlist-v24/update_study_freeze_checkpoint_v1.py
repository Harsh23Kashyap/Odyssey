from pathlib import Path
import datetime
import hashlib
import json
import re

cap=Path(__file__).resolve().parents[2]
repo=cap.parents[5]
path=repo/'Level2/reports/study-guide/edinburgh-study-guide.html'
raw=path.read_bytes()
pattern=rb'<p id="checkpoint-w18-20261107">.*?</p>'
matches=list(re.finditer(pattern,raw,re.S))
assert len(matches)==1
match=matches[0]
out=Path(__file__).resolve().parent/'study-freeze-checkpoint-v1'
out.mkdir(exist_ok=False)
(out/'previous-paragraph.html').write_bytes(match.group())
utc=datetime.datetime.now(datetime.timezone.utc).isoformat()
paragraph=f'''<p id="checkpoint-w18-20261107"><b>Verified checkpoint, {utc}:</b> Readiness remains 40/40. Calibration has 427 charged dispatches, 425 outcomes, two resolutions and zero pending dispatches; the latest original response was settled without rerunning its query. Both output-role Lambda functions remain published at version 1; strict W and local T112 packages are validated, while canonical role pointers and auxiliary query execution remain pending. The current controller source passed full guarded verification: 840 Python tests in 59.730 seconds, auxiliary compatibility and all 20 independent references, with exact previously validated hosted native evidence. This is not a new Rust execution. The actual source freeze is now 75d130aaabf943daea8c538c73a16621614b09708033547e886d8322f39df8c5; the canonical build identity and five qualified native binaries remain unchanged pending the reviewed metadata transition. Two cache archives passed complete remote checksum and member readback: 1,453 members in the first and 428 members in the second. Their approved inactive local cache bodies were released with durable restore evidence; two toolchain archives required by verification were then restored from retained exact source CAS. The disk floor, prepare and reference gates passed. The transition packet checker refused stale Q preparation metadata before publishing any build or admission; corrected versioned metadata is being prepared with all older bytes preserved. Further queries wait for source/build publication and admission checks. These counts are not completion percentages. Real invocation, join and Parquet-page examples are documented. No granular model is fitted. The reserve remains unopened.</p>'''.encode()
new=raw[:match.start()]+paragraph+raw[match.end():]
assert new[:match.start()]==raw[:match.start()] and new[match.start()+len(paragraph):]==raw[match.end():]
path.write_bytes(new)
(out/'current-paragraph.html').write_bytes(paragraph)
(out/'receipt-v1.json').write_text(json.dumps({'utc':utc,'path':str(path),'before_sha256':hashlib.sha256(raw).hexdigest(),'after_sha256':hashlib.sha256(new).hexdigest(),'changed_paragraphs':1,'all_other_bytes_unchanged':True},indent=2)+'\n')
print('STUDY_CHECKPOINT_UPDATED_ONE_PARAGRAPH_ALL_OTHER_BYTES_UNCHANGED')
