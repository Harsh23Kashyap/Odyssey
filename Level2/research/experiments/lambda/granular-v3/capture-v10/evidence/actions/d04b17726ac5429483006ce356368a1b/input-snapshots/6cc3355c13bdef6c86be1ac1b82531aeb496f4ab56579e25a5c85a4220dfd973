"""Refresh only the fixed-size current panel, avoiding a full journal rewrite."""
from pathlib import Path
import datetime,hashlib,json,os,re,shutil
r=Path(__file__).resolve().parents[1];j=r.parent/'ENGINEERING-JOURNAL.md'
for a in ('d2f247a994554910993f9eaf5373bf7d','96adc241f1ae486590746bc2fa76a920','a26f9f5a9f3949ff9c6f3e9bfc147745','f89b37ad64d5492db9bd2a1a66648320','e072bd990fc846c8976b9cf84e446701'):
 d=json.loads((r/'evidence/actions'/a/'terminal.json').read_bytes());assert d['status']=='SUCCEEDED' and d['exit_code']==0
raw=j.read_bytes();pat=rb'<!-- CURRENT ENGINEERING STATE BEGIN -->.*?<!-- CURRENT ENGINEERING STATE END -->';m=re.search(pat,raw,re.S);assert m
q=r/'Q/current-panel-readiness-passed-platform-live-v1';q.mkdir();old=m.group();(q/'before-block.md').write_bytes(old)
now=datetime.datetime.now(datetime.timezone.utc).isoformat();free=shutil.disk_usage(r).free
text=f'''<!-- CURRENT ENGINEERING STATE BEGIN -->

## Current status ({now})

**ACTIVE; the full research phase is not complete.** Source preservation and controller activation are verified. Qualification resumption stopped before dispatch at a stale readiness-epoch verifier reference; the reviewed metadata renewal is now installed and the full production native/readiness context passes on the actual files. Further dispatch remains subject to the unchanged 48 GiB free-space floor. Storage recovery succeeded after independently decoding all 220,450 Git objects (49,200,876,932 decoded bytes). Only redundant pack encodings were removed, saving 405,112,239 encoded bytes; every logical object, user ref, staged index and reflog was preserved. Earlier stopped attempts remain visible. At this checkpoint, free space is {free:,} bytes versus 51,539,607,552 required. The ordinary qualification command reached its AWS identity check and stopped before query dispatch because the login refresh token expired (action 213e169fa56443d0bbeea4f43049033e). Fresh browser authorization and live STS identity verification subsequently passed. Readiness action e072bd990fc846c8976b9cf84e446701 completed all 40 cells with zero exhausted cells and zero new attempts. The same normal command is now collecting readiness platform evidence (action 736994cdad3b445f98b6e220ef39b8cc); paginated shared-object mirroring is live. Whole-phase qualification remains incomplete. Current free space may fluctuate around the unchanged dispatch floor; no dispatch is authorized below it.

The actual controller source is `7f4e1ae2b2f8b6ebb4f97dbb5b17c6417248f411055da52c6b43cf66363c7dc1`; its published metadata build is `20d07d1449d41ffc8207c448fe28552d67257c7de6603424cbdce6ed96bb1811`. Local verification passed 863 Python tests and adopted the exact reviewed hosted-native test evidence. The native Runtime99 source/build (`99a0fdc0`/`2731cf75`), worker ZIP and telemetry layer remain unchanged. This is not a fresh native compilation or a new fitted model.

The 99-member V9 source archive was preserved with five conditional PUTs and five complete SHA-256-verified GETs. Its finalized closure is `f6095e3366e606b655f3626a6a5fd13c874d23f1ca16b905ec4853bc474d0c79`. [Full preservation](capture-v10/evidence/actions/d40d402b3dd540359af7cb504332ce8e/terminal.json) and [offline finalization](capture-v10/evidence/actions/09af8ef65836485d856a1243eb534ac5/terminal.json) are complete. The actual graph preflight and package preview passed; eight integration tests covered the real 36-ref manifest and archive before activation.

The first six-document installation failed its cap-selector check after writing the files. That failure and its beforeimages remain visible. A separately reviewed three-document recovery placed the exact emitted cap bytes at the frozen Q selector and corrected its review/activation refs. [Recovery](capture-v10/evidence/actions/d2f247a994554910993f9eaf5373bf7d/terminal.json) passed all production source, bridge and 40-cell cap validators and replayed the V9 closure. The unselected evidence candidate remains retained. The subsequent [native-epoch metadata renewal](capture-v10/evidence/actions/a26f9f5a9f3949ff9c6f3e9bfc147745/terminal.json) updated only the current verifier reference and derived metadata bindings, then passed the actual full production admission context. No source, native binary, owner scope or attempt limit changed.

[Live readback](capture-v10/evidence/actions/96adc241f1ae486590746bc2fa76a920/terminal.json) verified four retained functions and their telemetry layer. The forecast and 32 archived input identities were renewed; the input checks explicitly record offline revalidation, not fresh input downloads. No new Lambda resource or research query was created by these transition steps. The recorded native-capture checkpoint remains: readiness/platform-readiness 40 current cells; calibration 47 complete and one cap-exhausted cell; stress 14 complete and two exhausted with two platform gaps retained; overhead 36 dispatched and settled. These counts do not prove current whole-phase qualification.

Next: finish ordinary qualification through its unchanged admission gates, then auxiliary measurements, discovery, fitted-model selection/freeze, confirmation, unopened reserve capture, archive closure, network-disabled reproduction, reporting and exact scoped cleanup. The completed v2 model remains the model baseline; no granular-v3 model result, overall completion percentage or defensible end-to-end ETA is established. The reserve remains unopened. All earlier charges and the global 15,584 ceiling remain unchanged.

'''.encode()
end=b'<!-- CURRENT ENGINEERING STATE END -->';padding=len(old)-len(text)-len(end)-8;assert padding>=0,(len(old),len(text))
new=text+b'<!--'+b' '*padding+b'-->\n'+end;assert len(new)==len(old)
fd=os.open(j,os.O_RDWR|getattr(os,'O_NOFOLLOW',0))
try:
 assert os.pread(fd,len(old),m.start())==old
 written=0
 while written<len(new):written+=os.pwrite(fd,new[written:],m.start()+written)
 os.fsync(fd);assert os.pread(fd,len(new),m.start())==new
finally:os.close(fd)
(q/'after-block.md').write_bytes(new)
(q/'result.json').write_text(json.dumps({'schema':'current-panel-in-place-update-v1','campaign_id':'lambda-granular-v3-capture-r10','block_offset':m.start(),'block_bytes':len(new),'before_sha256':hashlib.sha256(old).hexdigest(),'after_sha256':hashlib.sha256(new).hexdigest(),'journal_tail_offsets_preserved':True,'free_bytes_observed':free},indent=2)+'\n')
print('Current panel updated in place; full chronology and byte offsets retained')
