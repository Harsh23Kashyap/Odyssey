from pathlib import Path
import datetime
import hashlib
import json
import re

cap=Path(__file__).resolve().parents[3]
here=Path(__file__).resolve().parent
terminal=json.loads((cap/'evidence/actions/3ff4a3516b0647cfbb4b32ca55f9077a/terminal.json').read_bytes())
assert terminal['status']=='SUCCEEDED' and terminal['exit_code']==0
assert hashlib.sha256((cap/'evidence/build/manifest.json').read_bytes()).hexdigest()=='60f33b3f881838e0a48f7b49b16196ee9ad334c72b77cdc113451d7af16d0648'
out=here/'documentation-checkpoint-v1';out.mkdir(exist_ok=False)
utc=datetime.datetime.now(datetime.timezone.utc).isoformat()
journal=cap.parent/'ENGINEERING-JOURNAL.md'
raw=journal.read_bytes()
start=raw.index(b'## Current status (')
marker=b'See the chronological entries and linked receipts below.\n\n'
end=raw.index(marker,start)+len(marker)
(out/'previous-current-panel.md').write_bytes(raw[start:end])
panel=f'''## Current status ({utc})

ACTIVE; research phase incomplete. Readiness 40/40. Calibration ledger: 427 dispatches, 425 outcomes, 2 resolutions, zero pending. No earlier query was repeated during this recovery.

Full guarded local verification passed: 840 Python tests in 59.730 seconds, auxiliary compatibility and all20 independent references, with exact previously validated hosted native evidence (not new Rust execution). Actual source freeze:75d130aaabf943daea8c538c73a16621614b09708033547e886d8322f39df8c5. The installed V24 source candidate/root review passed the unmodified strict gate. Controller build metadata publication succeeded:60f33b3f881838e0a48f7b49b16196ee9ad334c72b77cdc113451d7af16d0648. The previous38aa manifest is preserved; all5 native artifacts and deployed runtime remain unchanged.

Both inactive-cache archives passed full remote checksum/member readback (1,453 and428 members). Cache bodies were released with durable restoration records; two still-required toolchain archives were restored from exact retained source CAS. The disk floor and normal prepare/reference gates passed. The current source package is being completed with all5 native bodies and actual recipes. A versioned resume-graph preflight is being aligned to the actual V5 publication origins. Archive readback and graph/admission checks remain required before further scientific dispatches.

Discovery, model fitting and confirmation remain incomplete. Reserve contents remain unopened. Overall percentage and completion time are not yet verified. See the chronological entries and linked receipts below.

'''.encode()
entry=b'''
### Actual strict source transition and build publication, 2026-11-07

The corrected V24 metadata helper passed 11 independent tests (`4b44abb783cc43c8a4627664416e3e9a`) and prepared actual Q-only source/build candidates in `17b9da134b4f44ef920d6cc934825473`. Its preflight result is explicitly a pointer rebinding of the saved actual prefreeze result to a map-only corrected staged manifest, not a new replay after freeze. V1 metadata and the failed V3 preparation remain preserved.

The root-reviewed V3 installer passed independent guards (`9ee45cf9578e4c309c24fdde817e17ef`), then installed the source candidate/review after rechecking54 inputs under the campaign lock (`90614eb33caa4662814067ea09c4d3b7`). The unmodified strict source gate passed in `8d001d97529a4d26a9dc46d9c1f43515`, producing the actual strict result SHA `1aafc8068016ba6fa71323877a76fa466e508963623605a48fd7b6e81d4d1521`.

The original V4 publisher preflight refused in `d1a5f5d99cd544bd8667d253483c0bc0`: its verifier required six successor refs while its publisher expected five. Static review also found an undefined return variable. A separate V5 implementation corrects these two interface defects while retaining the V4 publication protocol. All10 tests passed, including the complete real six-ref read-only chain, in `4399dd0033ca4d3cada89f96ae51b286` (94.062seconds); the canonical build remained unchanged during that test. Independent diff and Ruff checks passed. Original V4 bytes and failure receipts are preserved.

Actual publication then SUCCEEDED: outer action `0df9773b09424109bb69b7f7f2240f6e`, inner action `3ff4a3516b0647cfbb4b32ca55f9077a`. The canonical build is now `60f33b3f881838e0a48f7b49b16196ee9ad334c72b77cdc113451d7af16d0648`, bound to actual frozen source `75d130aaabf943daea8c538c73a16621614b09708033547e886d8322f39df8c5`. This is exactly the three-field metadata rekey from immutable native parent2731. The38aa predecessor was preserved in build history, and all5 native artifact bodies retained their exact hashes. No native compilation, deployment, generation index or query was created.

The next graph preflight needs a versioned origin update because its old exact origins name the V4 publisher and a proposed input filename, while the actual successful action records V5 and actual-input-refs-v1. The source archive draft is also being corrected before admission: full source review found entrypoint, undefined-name, parent-ref and callable-shadowing defects not covered by its initial focused tests. No actual source archive was emitted from those drafts. The new archive must carry all5 native bodies, current recipes and the preserved history-gap note; complete real-input plan-only validation and remote readback remain required. No granular model was fitted and no reserve contents were accessed.
'''
journal.write_bytes(raw[:start]+panel+raw[end:]+entry)
(out/'current-panel.md').write_bytes(panel)
study=cap.parents[5]/'Level2/reports/study-guide/edinburgh-study-guide.html'
sraw=study.read_bytes();matches=list(re.finditer(rb'<p id="checkpoint-w18-20261107">.*?</p>',sraw,re.S));assert len(matches)==1
m=matches[0];(out/'previous-study-paragraph.html').write_bytes(m.group())
paragraph=f'''<p id="checkpoint-w18-20261107"><b>Verified checkpoint,{utc}:</b> Readiness remains40/40; calibration has427 charged dispatches,425 outcomes,two resolutions andzero pending. The current controller passed full guarded verification:840 Python tests in59.730seconds, auxiliary compatibility andall20 independent references, using exact previously validated hosted native evidence. Actual source freeze75d130aaabf943daea8c538c73a16621614b09708033547e886d8322f39df8c5 and the unmodified strict source gate passed. Actual controller build publication succeeded:60f33b3f881838e0a48f7b49b16196ee9ad334c72b77cdc113451d7af16d0648. The38aa predecessor is preserved andall5 qualified native bodies remain unchanged; no new native compilation or Lambda dispatch is claimed. Both cache archives passed full checksum/member readback. Their cache bodies were released with restore evidence; two verification inputs were restored from retained exact source CAS. The current source archive is being completed with actual native binaries and recipes. Archive readback and the resume/admission graph remain pending before further queries. W/T role packages remain validated but their canonical pointers/auxiliary execution are pending. These counts are not completion percentages. No granular model is fitted. The reserve remains unopened.</p>'''.encode()
study.write_bytes(sraw[:m.start()]+paragraph+sraw[m.end():])
(out/'current-study-paragraph.html').write_bytes(paragraph)
(out/'receipt-v1.json').write_text(json.dumps({'utc':utc,'publication_action_id':terminal['action_id'],'journal_previous_sha256':hashlib.sha256(raw).hexdigest(),'journal_new_sha256':hashlib.sha256(journal.read_bytes()).hexdigest(),'study_previous_sha256':hashlib.sha256(sraw).hexdigest(),'study_new_sha256':hashlib.sha256(study.read_bytes()).hexdigest(),'study_changed_paragraphs':1,'query_invoked':False},indent=2)+'\n')
print('ACTUAL_PUBLICATION_DOCUMENTED_IN_JOURNAL_AND_STUDY')
