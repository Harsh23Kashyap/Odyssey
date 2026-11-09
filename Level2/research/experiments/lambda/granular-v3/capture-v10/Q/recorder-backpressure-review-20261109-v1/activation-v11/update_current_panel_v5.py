from pathlib import Path
import json,datetime,hashlib,os
cap=Path('/Users/harshkashyap/Projects/Research/University of Edinburgh/Level2/research/experiments/lambda/granular-v3/capture-v10');out=cap/'Q/recorder-backpressure-review-20261109-v1/activation-v11/current-panel-v5';out.mkdir(exist_ok=False);p=cap.parent/'ENGINEERING-JOURNAL.md';now=datetime.datetime.now(datetime.timezone.utc).isoformat();(out/'STARTED.json').write_text(json.dumps({'started_utc':now,'purpose':'Update fixed current-state journal panel only, preserve chronological history'},indent=2)+'\n');raw=p.read_bytes();begin=b'<!-- CURRENT ENGINEERING STATE BEGIN -->';end=b'<!-- CURRENT ENGINEERING STATE END -->';a=raw.index(begin)+len(begin);z=raw.index(end,a);old=raw[a:z];(out/'before.bin').write_bytes(old)
s=f'''

## Current status ({now})

**ACTIVE; full phase incomplete. Overhead capture has resumed under current gates; a bounded 30-attempt batch is running.**

The installed controller recovery passed all 890 Python tests, fresh Rust workspace tests and the separate fixed-heap/shared-ring/recorder suites. Normal verify-local and freeze-source gates passed. The actual normal freeze is `b53adbfc`; the native-preserving build rekey is `ac937530`. Earlier draft ordering `a916c742` is superseded, with exact old bytes retained. Native worker source/build remain `99a0fdc0`/`2731cf75`; four deployed functions and the same layer passed live readback.

The source/native base archive and final metadata delta are remotely preserved: four S3 objects, 354,060,131 total verified GET bytes. The base contains all 46,015 source entries and five unchanged native artifacts; the delta binds the final metadata. This is not full campaign evidence closure. The revised native-reuse publisher passed independent review, exact-ref preflight and build-evidence publication.

At the first resumed success, overhead had 109 dispatches / 109 outcomes, none unresolved. New attempt `bc639b2a-54f4-4992-bf19-bdcd8fafd00f` passed every capture check at the same cell; it is conditioning, not a warm model sample. The correct-query/incomplete-trace attempt `2f495869-014d-4cc3-a224-35f142190820` remains excluded and charged. Its explicit review receipt was published and validated against the current source and all seven raw evidence hashes; ledger bytes stayed unchanged. It cannot promote data, refund charges, change caps or automatically acknowledge a future failure. The interrupted stale-draft publication remains recorded; it created no live receipt.

Readiness previously completed 40/40; faults/platform joins 16/16, stress 14 complete / 2 exhausted, calibration 47 complete / 1 exhausted. A separate readiness epoch review still pinned old controller-gate bytes. The exact three-document metadata renewal passed full production-context validation before and after installation. Normal readiness refresh completed 40/40 with zero new attempts and CLOSED archive audit. All attempt ceilings and previous charges remain unchanged.

Official pricing evidence and forecast are refreshed. All 32 input identities and prior HEAD records revalidated offline against the unchanged manifest; no fresh input transfer is claimed. Every worker still hashes its downloaded inputs.

A real Q3 trace has 407,948 events, no integrity errors, 3,740 Snappy calls and 220.047873 ms summed codec elapsed work. All disjoint stages reconcile across 80 selected prior observations. These examples are not fitted or validated v3 model results.

Provisional full-scope estimate remains approximately 35% done / 65% left. The older 5-8 day range needs revalidation after resumed capture. Auxiliary measurements, discovery, fitting/validation/freeze, confirmation, reserve capture, final archive/replay/reporting and cleanup remain incomplete. Reserve results remain unopened.

'''.encode();assert len(s)+10<len(old);new=s+b'<!--'+b' '*(len(old)-len(s)-9)+b' -->\n';assert len(new)==len(old)
with p.open('r+b') as f:f.seek(a);f.write(new);f.flush();os.fsync(f.fileno())
after=p.read_bytes();assert after[:a]==raw[:a] and after[z:]==raw[z:];(out/'result.json').write_text(json.dumps({'status':'CURRENT_PANEL_UPDATED_HISTORY_UNCHANGED','finished_utc':datetime.datetime.now(datetime.timezone.utc).isoformat(),'panel_bytes':len(old),'before_sha256':hashlib.sha256(old).hexdigest(),'after_sha256':hashlib.sha256(new).hexdigest(),'outside_bytes_preserved':True},indent=2)+'\n');print((out/'result.json').read_text())
