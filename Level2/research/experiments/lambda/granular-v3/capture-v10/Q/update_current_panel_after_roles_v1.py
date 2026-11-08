from pathlib import Path
import json,hashlib,re,os,datetime
r=Path(__file__).resolve().parents[1];q=r/'Q/current-panel-after-role-install-v1';q.mkdir();j=r.parent/'ENGINEERING-JOURNAL.md'
ids=['c0c9d79c12684050badf86bc9247f756','0f064d3ecf5d49e1aaadbcb9d0f20d0d','d1bbd800a6a1404c81acfcb9d48a8ec8','91d1ab375504495db41ef76176a0db88']
for identity in ids: assert json.loads((r/'evidence/actions'/identity/'terminal.json').read_text())['status']=='SUCCEEDED'
with j.open('rb') as f: raw=f.read(20000)
m=re.search(rb'<!-- CURRENT ENGINEERING STATE BEGIN -->.*?<!-- CURRENT ENGINEERING STATE END -->',raw,re.S);assert m;old=m.group();(q/'before-block.md').write_bytes(old)
text=f"""<!-- CURRENT ENGINEERING STATE BEGIN -->

## Current status ({datetime.datetime.now(datetime.timezone.utc).isoformat()})

**ACTIVE; the full approved research phase remains incomplete.** Current native-worker readiness covers all 40 cells with no exhausted cells, and platform-readiness is complete for the current cohort. Stress recertification has 14 complete/two exhausted cells; strict expected-failure accounting preserves two platform gaps and excludes those failures from scientific samples. Calibration has 47 complete/one exhausted cell. Its refreshed platform gate now PASSED: all 261 current-cohort attempts have complete REPORT, runtime-done and environment-integrity evidence. Across historical and current records there are 526 joins, 524 joined and two missing; historical gaps remain visible and all-recorded completeness is false. [Calibration platform receipt](capture-v10/evidence/actions/c0c9d79c12684050badf86bc9247f756/terminal.json).

The normal overhead command completed one additional budgeted attempt, archived and audited CLOSED. The block is PARTIAL with five completed cells, zero exhausted cells and one new attempt in that action. It is not a full overhead gate. [Receipt](capture-v10/evidence/actions/0f064d3ecf5d49e1aaadbcb9d0f20d0d/terminal.json). Normal operator mapping has been launched against accepted readiness evidence; its terminal outcome must be checked separately.

The exact current output W manifest c98da22f and corrected T manifest cb685465 are now installed at their fixed paths and both pass the active strict loaders, with 12 W cells and 112 T bindings. Two fresh qualified GetFunctionConfiguration readbacks passed for the published 1769/10240 MB version-1 functions, with zero function invocations. The installation preserved the pending W beforeimage, absent-T initial state, intent and per-file progress. Its original helper failed before mutation on Path handling; the one-line v2 successor succeeded. [Installation receipt](capture-v10/evidence/actions/d1bbd800a6a1404c81acfcb9d48a8ec8/terminal.json). This is metadata adoption, not auxiliary campaign admission: ordinary qualification must bind both manifests before any auxiliary dispatch.

The T correction changes only a stale historical source evidence pointer to the preserved identical c0c07209 bytes, plus the derived qualification path/hash. The original candidate and failed active-loader preflight remain intact. Both active W/T loaders and altered-path/hash refusal checks passed. [Correction receipt](capture-v10/evidence/actions/91d1ab375504495db41ef76176a0db88/terminal.json).

Controller source/build remain 7f4e1ae2/20d07d14, deliberately separate from the reviewed native Runtime99 source/build 99a0fdc0/2731cf75. The auxiliary operation resolver verifies their runtime99 bridge; no new native build or controller source change was made for role adoption. Current worker ZIP abb21034, helper180feaee, launcher171b69ce and layerEba remain unchanged. The completed local check passed 863 Python tests and adopted exact hosted-native evidence; it was not a fresh local native compilation.

Real accepted Q3 and Q6 readiness examples are archived. The Q3 walkthrough includes fetch/verification/query boundaries and native join metrics. Its identified lineitem/l_extendedprice page records SNAPPY in the same invocation's native column metadata, 44,521 compressed bytes, 44,515 uncompressed bytes, 9,194 ns codec elapsed duration and 4,416 non-null values requested/decoded. This is one page, not aggregate decompression time or CPU. No separate footer reopening was claimed. [Versioned example](capture-v10/Q/real-readiness-worked-examples-v2/real-readiness-worked-examples-v2.json).

Evidence storage remains S3-primary with bounded local cache and the unchanged 51,539,607,552-byte dispatch free-space floor. Byte-preserving historical APFS compression and independently decoded Git encoding compaction retain logical evidence and source/native identities. Current Git loose-object compaction is a separate maintenance operation; its completion and actual savings must be read from its terminal receipt, never inferred from its inventory.

Latest remote-verified research checkpoint is 74dc62158fb4157243884a650783322c0eef3221; later calibration/role adoption receipts await the next checkpoint. Next: complete overhead/faults/operator mapping and ordinary qualification, bind the adopted roles, collect auxiliary and discovery, fit/select/freeze primary and query-stage models, run confirmation, capture reserve without inspecting results, verify full archive and network-disabled replay, report and perform exact scoped cleanup. V2 baseline remains 7.9602% handler MAPE and 28.23% query-execution MAPE. No granular-v3 fitted-model result, verified total completion percentage or defensible end-to-end ETA exists yet. Reserve remains unopened and the global 15,584 attempt ceiling is unchanged.

""".encode();end=b'<!-- CURRENT ENGINEERING STATE END -->';pad=len(old)-len(text)-len(end)-8;assert pad>=0
new=text+b'<!--'+b' '*pad+b'-->\n'+end;assert len(new)==len(old)
fd=os.open(j,os.O_RDWR|getattr(os,'O_NOFOLLOW',0))
try:
 assert os.pread(fd,len(old),m.start())==old
 pos=0
 while pos<len(new):pos+=os.pwrite(fd,new[pos:],m.start()+pos)
 os.fsync(fd);assert os.pread(fd,len(new),m.start())==new
finally:os.close(fd)
(q/'after-block.md').write_bytes(new);(q/'result.json').write_text(json.dumps({'status':'CURRENT_PANEL_UPDATED_FROM_TERMINAL_EVIDENCE','offset':m.start(),'bytes':len(new),'before_sha256':hashlib.sha256(old).hexdigest(),'after_sha256':hashlib.sha256(new).hexdigest(),'tail_offsets_preserved':True},indent=2)+'\n')
print('Current journal panel updated')
