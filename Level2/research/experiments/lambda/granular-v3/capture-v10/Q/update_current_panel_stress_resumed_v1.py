from pathlib import Path
import json,hashlib,re,os,shutil,datetime
r=Path(__file__).resolve().parents[1];j=r.parent/'ENGINEERING-JOURNAL.md';q=r/'Q/current-panel-stress-resumed-after-recovery-v1';q.mkdir()
ids=['e072bd990fc846c8976b9cf84e446701','736994cdad3b445f98b6e220ef39b8cc','9cce6dd6bec8464ea47ff5195130643a','6c2ccd7ddd634b459ae3cfa006e592a2','d18842354fa9451d99ea601de4e2db7b','f5a834f20ac54f2c85d844ad6915072c','1edc22a68e644377b1af8ceb69bfd529','e8beea0dfedb406fa0979b829587fd18','81453f6f49044a7ea9a3094ae2f4f4fd']
for a in ids:assert json.loads((r/'evidence/actions'/a/'terminal.json').read_text())['status']=='SUCCEEDED'
with j.open('rb') as f:prefix=f.read(20000)
m=re.search(rb'<!-- CURRENT ENGINEERING STATE BEGIN -->.*?<!-- CURRENT ENGINEERING STATE END -->',prefix,re.S);assert m;old=m.group();(q/'before-block.md').write_bytes(old)
free=shutil.disk_usage(r).free;now=datetime.datetime.now(datetime.timezone.utc).isoformat()
text=f'''<!-- CURRENT ENGINEERING STATE BEGIN -->

## Current status ({now})

**ACTIVE; the full research phase is incomplete.** Current-worker readiness is verified for 40 cells with zero exhausted cells and zero new attempts ([receipt](capture-v10/evidence/actions/e072bd990fc846c8976b9cf84e446701/terminal.json)). The refreshed platform-readiness gate also passed: all 40 current attempts have REPORT, runtime completion and environment-integrity evidence; 121 recorded request joins match. Three historical runtime-done gaps remain visible, so all-recorded platform completeness is false while current-cohort completeness is true ([receipt](capture-v10/evidence/actions/736994cdad3b445f98b6e220ef39b8cc/terminal.json)). The collection mirrored 5,905 shared platform objects; that count is not a measure of full-project completion.

The normal qualification command advanced to stress and returned PAUSED_LOCAL_ARCHIVE_CACHE with zero new attempts ([receipt](capture-v10/evidence/actions/9cce6dd6bec8464ea47ff5195130643a/terminal.json)). The alias then rejected the older stress gate's campaign.py input identity. It did not admit that stale gate. Headroom recovery subsequently completed and the normal stress command is now live to obtain a current result, preserving the already completed readiness/platform gates. A running command is not a completed stress result. No source or gate is being weakened to bypass the pause.

Controller source/build remain `7f4e1ae2` / `20d07d14`; the native Runtime99 source/build remain `99a0fdc0` / `2731cf75`, with worker and layer bytes unchanged. The completed local check passed 863 Python tests and adopted exact reviewed hosted-native evidence; this is not a fresh native compilation. The source archive's five S3 objects passed complete readback, and V9 closure `f6095e33` is finalized. The reviewed cap-selector recovery and native-epoch verifier renewal passed on actual production metadata. Their original failed attempts and beforeimages remain in the chronology.

Git consolidation preserved all 220,450 known objects and removed only independently verified redundant encodings. Subsequent storage maintenance passed for both historical V2 hardlink pairs (four aliases), 15 closed frozen-source snapshots and 29 generated cache files. All original logical hashes, bytes, modes, ownership and mtimes were verified; private compressed recovery copies remain. The V2 aliases still form two shared-inode groups with nlink=2. An isolated APFS integration test and drift-refusal test passed before the actual historical replacement. Per-file allocation reduction and observed filesystem free-space change are reported separately; APFS sharing means they differ.

At this checkpoint free space is {free:,} bytes; the unchanged dispatch floor is 51,539,607,552 bytes. The exact 10 closed logs and 18 inactive singleton binaries have also been compressed and fully reverified with recovery copies retained. The inactive-binary operation reduced file allocation by 614,752,256 bytes and observed free space increased from 51,314,012,160 to 51,945,263,104 bytes; filesystem changes and per-file savings remain distinct. Current worker/helper binaries and deployment artifacts were excluded. Another 319 Git objects were preserved in an independently decoded pack before exact duplicate loose encodings were removed. Dispatch is not permitted below the floor.

Latest closed work was pushed and remote-verified as commit `99f81016d89654149bd5c54ca877e15311a87bce`; later maintenance receipts await the next checkpoint. Recorded capture totals remain calibration 47 complete/one cap-exhausted, stress 14 complete/two exhausted with two platform gaps explicitly retained, and overhead 36 dispatched/settled. These do not prove whole-phase qualification.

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
