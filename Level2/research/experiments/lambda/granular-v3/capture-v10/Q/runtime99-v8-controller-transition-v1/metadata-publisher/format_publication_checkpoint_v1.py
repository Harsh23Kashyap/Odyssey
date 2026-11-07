from pathlib import Path
import hashlib
import json
import re

cap=Path(__file__).resolve().parents[3]
out=Path(__file__).resolve().parent/'documentation-spacing-v1';out.mkdir(exist_ok=False)
replacements={'all20':'all 20','all5':'all 5','all10':'all 10','All10':'All 10','previous38aa':'previous 38aa','previous38aa':'previous 38aa','The38aa':'The 38aa','the38aa':'the 38aa','parent2731':'parent 2731','rechecking54':'rechecking 54','94.062seconds':'94.062 seconds','freeze:75d':'freeze: 75d','succeeded:60f':'succeeded: 60f','and428':'and 428','checkpoint,':'checkpoint, ','remains40/40':'remains 40/40','has427':'has 427','dispatches,425':'dispatches, 425','outcomes,two':'outcomes, two','resolutions andzero':'resolutions and zero','verification:840':'verification: 840','in59.730seconds':'in 59.730 seconds','Source freeze75d':'Source freeze 75d','source freeze75d':'source freeze 75d','unchanged; no':'unchanged; no'}
def formatted(raw):
    text=raw.decode()
    for before,after in replacements.items(): text=text.replace(before,after)
    return text.encode()
journal=cap.parent/'ENGINEERING-JOURNAL.md';raw=journal.read_bytes()
start=raw.index(b'## Current status (');marker=b'See the chronological entries and linked receipts below.\n\n';end=raw.index(marker,start)+len(marker)
entry_start=raw.index(b'### Actual strict source transition and build publication, 2026-11-07')
entry_end=raw.index(b'No granular model was fitted and no reserve contents were accessed.\n',entry_start)+len(b'No granular model was fitted and no reserve contents were accessed.\n')
(out/'previous-panel.md').write_bytes(raw[start:end]);(out/'previous-entry.md').write_bytes(raw[entry_start:entry_end])
new=raw[:start]+formatted(raw[start:end])+raw[end:entry_start]+formatted(raw[entry_start:entry_end])+raw[entry_end:]
journal.write_bytes(new)
study=cap.parents[5]/'Level2/reports/study-guide/edinburgh-study-guide.html';sraw=study.read_bytes();matches=list(re.finditer(rb'<p id="checkpoint-w18-20261107">.*?</p>',sraw,re.S));assert len(matches)==1
m=matches[0];(out/'previous-study-paragraph.html').write_bytes(m.group())
study.write_bytes(sraw[:m.start()]+formatted(m.group())+sraw[m.end():])
(out/'receipt.json').write_text(json.dumps({'journal_before_sha256':hashlib.sha256(raw).hexdigest(),'journal_after_sha256':hashlib.sha256(new).hexdigest(),'only_current_panel_and_latest_entry_and_one_study_paragraph_formatted':True,'research_values_changed':False},indent=2)+'\n')
print('CHECKPOINT_WORD_SPACING_FIXED_WITH_PREVIOUS_TEXT_PRESERVED')
