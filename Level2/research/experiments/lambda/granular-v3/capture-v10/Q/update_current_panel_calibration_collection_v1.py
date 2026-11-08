from pathlib import Path
import json,hashlib,re,os,shutil,datetime
r=Path(__file__).resolve().parents[1];j=r.parent/'ENGINEERING-JOURNAL.md';q=r/'Q/current-panel-calibration-collection-v1';q.mkdir()
ids=['e072bd990fc846c8976b9cf84e446701','736994cdad3b445f98b6e220ef39b8cc','87aec80f3ac14abebbdd5f1251dc1add','31c9b7f025a0407bb57ca0d410a58f5b']
for a in ids:assert json.loads((r/'evidence/actions'/a/'terminal.json').read_text())['status']=='SUCCEEDED'
with j.open('rb') as f:prefix=f.read(20000)
m=re.search(rb'<!-- CURRENT ENGINEERING STATE BEGIN -->.*?<!-- CURRENT ENGINEERING STATE END -->',prefix,re.S);assert m;old=m.group();(q/'before-block.md').write_bytes(old)
free=shutil.disk_usage(r).free;now=datetime.datetime.now(datetime.timezone.utc).isoformat()
text=f'''<!-- CURRENT ENGINEERING STATE BEGIN -->

## Current status ({now})

**ACTIVE; the full research phase is incomplete.** Current-worker readiness is verified for 40 cells with zero exhausted cells and zero new attempts ([receipt](capture-v10/evidence/actions/e072bd990fc846c8976b9cf84e446701/terminal.json)). The refreshed platform-readiness gate also passed: all 40 current attempts have REPORT, runtime completion and environment-integrity evidence; 121 recorded request joins match. Three historical runtime-done gaps remain visible, so all-recorded platform completeness is false while current-cohort completeness is true ([receipt](capture-v10/evidence/actions/736994cdad3b445f98b6e220ef39b8cc/terminal.json)). The collection mirrored 5,905 shared platform objects; that count is not a measure of full-project completion.

Stress recertification completed with 14 complete cells, two exhausted cells and no new attempts. Its strict frozen expected-failure accounting route preserves both current platform gaps and excludes those failures from accepted scientific observations. It does not claim platform completeness. Calibration recertification also completed: 47 complete cells, one exhausted cell, no new attempts, and archive audit CLOSED ([receipt](capture-v10/evidence/actions/31c9b7f025a0407bb57ca0d410a58f5b/terminal.json)). The normal platform-calibration collector is currently live, writing to capture `b1036dc471b548baa77d89d52a01e14f`; a running collection is not a passed gate. Its source-bound current gate must pass before dependent work advances.

Controller source/build remain `7f4e1ae2` / `20d07d14`; the native Runtime99 source/build remain `99a0fdc0` / `2731cf75`, with worker and layer bytes unchanged. The completed local check passed 863 Python tests and adopted exact reviewed hosted-native evidence; this is not a fresh native compilation. The source archive's five S3 objects passed complete readback, and V9 closure `f6095e33` is finalized. The reviewed cap-selector recovery and native-epoch verifier renewal passed on actual production metadata. Their original failed attempts and beforeimages remain in the chronology.

Git consolidation preserved all 220,450 known objects and removed only independently verified redundant encodings. Subsequent storage maintenance passed for both historical V2 hardlink pairs (four aliases), 15 closed frozen-source snapshots and 29 generated cache files. All original logical hashes, bytes, modes, ownership and mtimes were verified; private compressed recovery copies remain. The V2 aliases still form two shared-inode groups with nlink=2. An isolated APFS integration test and drift-refusal test passed before the actual historical replacement. Per-file allocation reduction and observed filesystem free-space change are reported separately; APFS sharing means they differ.

At this checkpoint free space is {free:,} bytes; the unchanged dispatch floor is 51,539,607,552 bytes. The exact 10 closed logs and 18 inactive singleton binaries have also been compressed and fully reverified with recovery copies retained. The inactive-binary operation reduced file allocation by 614,752,256 bytes and observed free space increased from 51,314,012,160 to 51,945,263,104 bytes; filesystem changes and per-file savings remain distinct. Current worker/helper binaries and deployment artifacts were excluded. Another 319 Git objects were preserved in an independently decoded pack before exact duplicate loose encodings were removed. Dispatch is not permitted below the floor.

Latest closed storage work was pushed and remote-verified as commit `97bec0a6a3e6516e2fea39735c1fe6b20f819cec`; later maintenance receipts await the next checkpoint. Recorded capture totals remain calibration 47 complete/one cap-exhausted, stress 14 complete/two exhausted with two platform gaps explicitly retained, and overhead 36 dispatched/settled. These do not prove whole-phase qualification.

Next: finish ordinary qualification and auxiliary measurements, collect discovery, fit/select/freeze models without leakage, run confirmation, capture the reserve without opening it, verify archive closure and network-disabled reproduction, report, and perform exact scoped cleanup. The completed v2 baseline remains 7.9602% handler MAPE and 28.23% query-execution MAPE. No granular-v3 fitted-model result, defensible overall percentage or end-to-end ETA is established. The reserve remains unopened, all prior attempt charges remain, and the global 15,584 ceiling is unchanged.

'''.encode();end=b'<!-- CURRENT ENGINEERING STATE END -->';pad=len(old)-len(text)-len(end)-8;assert pad>=0
new=text+b'<!--'+b' '*pad+b'-->\n'+end;assert len(new)==len(old)
fd=os.open(j,os.O_RDWR|getattr(os,'O_NOFOLLOW',0))
try:
 assert os.pread(fd,len(old),m.start())==old
 pos=0
 while pos<len(new):pos+=os.pwrite(fd,new[pos:],m.start()+pos)
 os.fsync(fd);assert os.pread(fd,len(new),m.start())==new
finally:os.close(fd)
(q/'after-block.md').write_bytes(new);(q/'result.json').write_text(json.dumps({'status':'CURRENT_PANEL_UPDATED_IN_PLACE_FROM_TERMINAL_EVIDENCE','offset':m.start(),'bytes':len(new),'before_sha256':hashlib.sha256(old).hexdigest(),'after_sha256':hashlib.sha256(new).hexdigest(),'tail_offsets_preserved':True,'free_bytes_observed':free},indent=2)+'\n');print('Current checkpoint updated')
