"""Refresh the canonical current panel from actual receipts, preserving prior text."""
import datetime,os,re
from pathlib import Path
r=Path(__file__).resolve().parents[1];journal=r.parent/'ENGINEERING-JOURNAL.md';raw=journal.read_bytes();pattern=rb'<!-- CURRENT ENGINEERING STATE BEGIN -->.*?<!-- CURRENT ENGINEERING STATE END -->';m=re.search(pattern,raw,re.S);assert m
out=r/'Q/actual-published-controller-status-v2';out.mkdir(exist_ok=False);(out/'prior-current-state-block.txt').write_bytes(m.group())
now=datetime.datetime.now(datetime.timezone.utc).isoformat()
block=f'''<!-- CURRENT ENGINEERING STATE BEGIN -->

## Current status ({now})

ACTIVE; the complete research phase is not finished. Query dispatch is paused for the reviewed controller-source transition, with no unresolved current invocation. Readiness and platform-readiness verify all 40 current cells. Calibration capture has 47 complete cells and one cap-exhausted cell; its retained-repeat requirement remains unmet. Stress capture has 14 complete cells and two exhausted cells. Stress platform completeness remains false for two runtime-done records; its exact separate failure-accounting route preserves those gaps. Overhead has 36 dispatched and 36 settled attempts; its interrupted archive check was reconciled using the original response without reinvoking the query. All earlier charges remain retained.

The final controller correction is installed and locally verified. [Normal verification 8b99073ce22f4d24969f38fa0b49ed12](capture-v10/evidence/actions/8b99073ce22f4d24969f38fa0b49ed12/terminal.json) passed 863 Python tests and validated the reviewed hosted-native evidence and independent references. This is adoption of exact hosted-native test evidence, not a claim of fresh local Rust execution. Earlier failed tests, inconclusive temporary-fixture runs and the incorrect old-native-reuse attempt remain in the action history. The correction scopes platform completeness to the current cohort while retaining historical incompleteness, reuses only the declared historical stress accounting in cumulative qualification, requires an exact public-Q archive index, and binds the historical T01 freeze through its preserved snapshot and provenance receipt.

[Source freeze 89cbb7f337e94c41ab5f6e3f80b03967](capture-v10/evidence/actions/89cbb7f337e94c41ab5f6e3f80b03967/terminal.json) archived actual source bytes as `7f4e1ae2b2f8b6ebb4f97dbb5b17c6417248f411055da52c6b43cf66363c7dc1`. The metadata-only controller build `20d07d1449d41ffc8207c448fe28552d67257c7de6603424cbdce6ed96bb1811` was actually published by action [9c16ef3071364fbeb57a8a7c9045dbf4](capture-v10/evidence/actions/9c16ef3071364fbeb57a8a7c9045dbf4/terminal.json). Its historical predecessor is retained; this is not a fresh native compilation. [Strict source-transition verification 1aafb293c40d4516b33554760d76640b](capture-v10/evidence/actions/1aafb293c40d4516b33554760d76640b/terminal.json) passed for the actual source and candidate. This is not campaign admission. Deployed native runtime source `99a0fdc0`, build `2731cf75`, worker ZIP `abb21034` and telemetry layer `eba0ae73` remain unchanged; no new native build or deployment is claimed.

Platform-calibration's saved collection remains non-admitted. Offline reconstruction verified 261 current REPORT/runtime joins and 52 current environments; the frozen correction must still be exercised by the ordinary collector. The old all-history incompleteness is preserved. The V8 source archive remains fully preserved on S3 and was rehydrated locally with conditional full GET and SHA-256 verification (archive `f9b1a261`, 105,896,037 bytes; closure `416fb627`). The V9 archive was prepared and all 99 members locally verified: 189,374,454 encoded bytes, SHA-256 `fc16050b41bc298be91636ca61dcdba38094d8b90e1c3394a0f553855030e8cb`. The reviewed five-object S3 preservation operation is running after successful STS identity verification. Its full-GET closure is still pending; upload initiation does not establish remote archive closure. The final public-Q selector inventory and coverage audit also remain required before close.

Next dependencies: complete and verify preservation of the new actual-byte source package, issue and activate the strict controller bridge, and perform required readbacks. Then resume ordinary platform/overhead/fault qualification, auxiliary measurements, discovery, fitted-model selection and freeze, confirmation, sealed reserve capture without opening results, complete archive closure, network-disabled reproduction, final reporting and exact scoped cleanup. No fitted granular model, overall completion percentage or defensible total ETA is established. The reserve remains unopened. The 48 GiB local floor, owner-approved allocations and global 15,584 attempt ceiling remain unchanged.

The preceding current panel is preserved in [prior-current-state-block.txt](capture-v10/Q/actual-published-controller-status-v2/prior-current-state-block.txt). The full chronological body and receipts below are retained.

<!-- CURRENT ENGINEERING STATE END -->'''.encode()
new=raw[:m.start()]+block+raw[m.end():];tmp=journal.with_name(journal.name+'.current-panel-tmp');assert not tmp.exists()
with tmp.open('xb') as stream:stream.write(new);stream.flush();os.fsync(stream.fileno())
assert journal.read_bytes()==raw,'CONCURRENT_JOURNAL_CHANGE_REFUSE_REPLACE';os.replace(tmp,journal)
fd=os.open(journal.parent,os.O_RDONLY);os.fsync(fd);os.close(fd)
print('Canonical current panel updated; original panel and complete chronology preserved')
