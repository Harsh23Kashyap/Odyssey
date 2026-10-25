#!/usr/bin/env python3
"""Create a bounded, immutable local packet of selected Q3/Q9/protocol/pressure/platform evidence."""
from __future__ import annotations
import gzip, hashlib, io, json, tarfile
from pathlib import Path
ROOT=Path(__file__).resolve().parents[4]
OUT=Path(__file__).resolve().parent/'selected-components-v2'
FREEZE='8b178c97e102f3bbe6390e0a07987d7525b4bd4d7d8beb4958ad6a54a8761eb3'
BUILD='058aa84b25035fde26c1d0fd7881160712b81d3eb84ea7f23eeabe03b3814976'
MAX_FILE=128*1024*1024; MAX_TOTAL=512*1024*1024; MAX_FILES=512
FILES=[
'evidence/source/freeze.json','evidence/build/manifest.json',
'evidence/build/artifacts/8b178c97e102f3bbe6390e0a07987d7525b4bd4d7d8beb4958ad6a54a8761eb3/lambda/bootstrap/bootstrap',
'evidence/build/artifacts/8b178c97e102f3bbe6390e0a07987d7525b4bd4d7d8beb4958ad6a54a8761eb3/lambda/telemetry-extension/bootstrap',
'evidence/build/artifacts/8b178c97e102f3bbe6390e0a07987d7525b4bd4d7d8beb4958ad6a54a8761eb3/telemetry-limit-launcher',
'evidence/build/artifacts/8b178c97e102f3bbe6390e0a07987d7525b4bd4d7d8beb4958ad6a54a8761eb3/telemetry-layer.zip',
'evidence/build/artifacts/8b178c97e102f3bbe6390e0a07987d7525b4bd4d7d8beb4958ad6a54a8761eb3/worker.zip',
'evidence/actions/03ebeba75d084672aa2d8708528c9261/terminal.json',
'evidence/actions/99b56859b0b6426ba838a334f8f9097b/terminal.json',
'evidence/actions/9c715f51ca624bc2af4e0326752cfd7f/terminal.json',
'evidence/qualification/platform-group-allocation-v1/worker-fixtures/q3-run004-output/full-bootstrap-1233973f-c184-421e-845a-3b1b2fbe4778.tar.gz',
'evidence/qualification/platform-group-allocation-v1/worker-fixtures/q3-run004-output/full-bootstrap-1233973f-c184-421e-845a-3b1b2fbe4778.receipt.json',
'evidence/qualification/platform-group-allocation-v1/worker-fixtures/q3-identity-lock-v3.json',
'evidence/qualification/platform-group-allocation-v1/worker-fixtures/q3-004/fixture/preparation-manifest.json',
'evidence/qualification/platform-group-allocation-v1/worker-fixtures/q3-004/fixture/materialization-receipt.json',
'evidence/qualification/platform-group-allocation-v1/worker-fixtures/q3-004/vm/preparation-receipt.json',
'evidence/qualification/platform-group-allocation-v1/worker-fixtures/q3-004/vm/host-guard-full-bootstrap-v9.json',
'evidence/actions/bd24289013024b4baddefa65265149aa/terminal.json',
'evidence/qualification/platform-group-allocation-v1/worker-fixtures/q9-run001-output/full-bootstrap-1cf139cb-45e9-4b0f-832c-b9a233c77e43.tar.gz',
'evidence/qualification/platform-group-allocation-v1/worker-fixtures/q9-run001-output/full-bootstrap-1cf139cb-45e9-4b0f-832c-b9a233c77e43.receipt.json',
'evidence/qualification/platform-group-allocation-v1/worker-fixtures/q9-identity-lock-v3.json',
'evidence/qualification/platform-group-allocation-v1/worker-fixtures/q9-001/fixture/preparation-manifest.json',
'evidence/qualification/platform-group-allocation-v1/worker-fixtures/q9-001/fixture/materialization-receipt.json',
'evidence/qualification/platform-group-allocation-v1/worker-fixtures/q9-001/vm/preparation-receipt.json',
'evidence/qualification/platform-group-allocation-v1/worker-fixtures/q9-001/vm/host-guard-full-bootstrap-v9.json',
'evidence/actions/08bbe6e6059b47f9aa7f0b18e69b7036/terminal.json',
'evidence/qualification/platform-group-allocation-v1/worker-fixtures/paired-run-archive-audit-v1.json',
'evidence/qualification/platform-group-allocation-v1/worker-fixtures/audit_paired_run_archives_v1.py',
'evidence/qualification/platform-group-allocation-v1/worker-fixtures/package-review-v1.json',
'evidence/qualification/platform-group-allocation-v1/worker-fixtures/root-prelaunch-review.json',
'evidence/qualification/platform-group-allocation-v1/worker-fixtures/ops_common.py',
'evidence/qualification/platform-group-allocation-v1/worker-fixtures/review_build.py',
'evidence/qualification/platform-group-allocation-v1/worker-fixtures/create_identity_lock.py',
'evidence/qualification/platform-group-allocation-v1/worker-fixtures/stage_q3.py',
'evidence/qualification/platform-group-allocation-v1/worker-fixtures/stage_q9.py',
'evidence/qualification/platform-group-allocation-v1/worker-fixtures/prepare_q3.py',
'evidence/qualification/platform-group-allocation-v1/worker-fixtures/prepare_q9.py',
'evidence/qualification/platform-group-allocation-v1/worker-fixtures/protocol/run003-output/remote-platform-group-protocol-v1-30a02d68-8b62-4ce0-8604-f1036c71105a.tar.gz',
'evidence/qualification/platform-group-allocation-v1/worker-fixtures/protocol/run003-output/remote-platform-group-protocol-v1-30a02d68-8b62-4ce0-8604-f1036c71105a.receipt.json',
'evidence/qualification/platform-group-allocation-v1/worker-fixtures/protocol/audit-report-run003-v2.json',
'evidence/qualification/platform-group-allocation-v1/worker-fixtures/protocol/run003-work/preparation-receipt.json',
'evidence/qualification/platform-group-allocation-v1/worker-fixtures/protocol/run003-work/host-guard-platform-group-protocol-v1.json',
'evidence/qualification/platform-group-allocation-v1/worker-fixtures/protocol/audit_protocol_sixcase_run003_v2.py',
'evidence/qualification/platform-group-allocation-v1/worker-fixtures/protocol/candidate-run003/identities/probe-reuse-input-equivalence-v1.json',
'evidence/qualification/platform-group-allocation-v1/worker-fixtures/protocol/candidate-run003/identities/x86-buffer-repair-probe-binary-identity.json',
'evidence/qualification/platform-group-allocation-v1/worker-fixtures/protocol/candidate-run003/candidate-manifest.json',
'evidence/actions/2076ac81f3694f4084434305abe7ee2c/terminal.json',
'evidence/qualification/platform-group-allocation-v1/full-pressure/run002-output/full-truststore-v1-run-002-9009e416-365f-4341-9a2b-7bce9937d66d.tar.gz',
'evidence/qualification/platform-group-allocation-v1/full-pressure/run002-output/full-truststore-v1-run-002-9009e416-365f-4341-9a2b-7bce9937d66d.receipt.json',
'evidence/qualification/platform-group-allocation-v1/full-pressure/run002-work/preparation-receipt.json',
'evidence/qualification/platform-group-allocation-v1/full-pressure/run002-work/host-guard-simultaneous-full-truststore-v1-run-002.json',
'evidence/qualification/platform-group-allocation-v1/full-pressure/candidate-run002/candidate-manifest.json',
'evidence/qualification/platform-group-allocation-v1/full-pressure/candidate-run002/supplemental/current-pressure-probe-reuse.json',
'evidence/qualification/platform-group-allocation-v1/full-pressure/candidate-run002/identities/probe-reuse-input-equivalence-v1.json',
'evidence/qualification/platform-group-allocation-v1/full-pressure/candidate-run002/identities/x86-buffer-repair-probe-binary-identity.json',
'evidence/qualification/platform-group-allocation-v1/full-pressure/strict-verification-run002-v1.json',
'evidence/qualification/platform-group-allocation-v1/full-pressure/independent-audit-run002-v1.json',
'evidence/qualification/platform-group-allocation-v1/full-pressure/postpressure-platform-events-run002-v1.json',
'evidence/qualification/platform-group-allocation-v1/full-pressure/audit_full_pressure_run002_v1.py',
'evidence/qualification/platform-group-allocation-v1/full-pressure/audit_postpressure_platform_events_run002_v1.py',
'evidence/qualification/platform-group-allocation-v1/full-pressure/probe-reuse-output-current/pressure-probe-x86_64',
'evidence/qualification/platform-group-allocation-v1/full-pressure/probe-reuse-output-current/build-receipt.json',
'evidence/qualification/platform-group-allocation-v1/full-pressure/local-reuse-preparation-report.json',
'evidence/actions/03ebeba75d084672aa2d8708528c9261/terminal.json',
'evidence/qualification/platform-group-allocation-v1/run-006-output/platform-group-allocation-v1-run-006-268fa6b1-a456-4b3b-be24-806cee7b4511.tar.gz',
'evidence/qualification/platform-group-allocation-v1/run-006-output/platform-group-allocation-v1-run-006-268fa6b1-a456-4b3b-be24-806cee7b4511.receipt.json',
'evidence/qualification/platform-group-allocation-v1/run-006-work/preparation-receipt.json',
'evidence/qualification/platform-group-allocation-v1/run-006-work/host-guard-platform-group-allocation-run-006.json',
'evidence/qualification/platform-group-allocation-v1/candidate-run-006/candidate-manifest.json',
'evidence/qualification/platform-group-allocation-v1/candidate-run-006-staging-receipt.json',
'evidence/qualification/platform-group-allocation-v1/audit-run-006.json',
'evidence/qualification/platform-group-allocation-v1/source-delta-review.json',
'evidence/qualification/platform-group-allocation-v1/source-delta-reviewed.patch',
'evidence/qualification/platform-group-allocation-v1/README.md',
'evidence/qualification/platform-group-allocation-v1/worker-fixtures/README.md',
'evidence/qualification/platform-group-allocation-v1/worker-fixtures/root_review.py',
'evidence/qualification/platform-group-allocation-v1/stage_candidate_v1.py',
'evidence/qualification/platform-group-allocation-v1/prepare_run_v1.py',
'evidence/qualification/platform-group-allocation-v1/platform_batch_export_fixture_v1.py',
'evidence/qualification/platform-group-allocation-v1/run_platform_group_fixture_v1.sh',
'evidence/qualification/platform-group-allocation-v1/selfcheck_platform_mockserver_v1.py',
]

def sha(b): return hashlib.sha256(b).hexdigest()
def main():
 if OUT.exists(): raise FileExistsError(f'preserve packet; output exists: {OUT}')
 unique=list(dict.fromkeys(FILES)); rows=[]; total=0
 for rel in unique:
  p=ROOT/rel
  if p.is_symlink() or not p.is_file(): raise ValueError(f'expected regular selected file: {rel}')
  n=p.stat().st_size
  if n>MAX_FILE: raise ValueError(f'file exceeds bound: {rel} {n}')
  b=p.read_bytes(); h=sha(b)
  rows.append({'path':'evidence/'+rel,'source_path':rel,'bytes':n,'sha256':h}); total+=n
  if total>MAX_TOTAL: raise ValueError('selected source total exceeds 512 MiB')
 if len(rows)>MAX_FILES: raise ValueError('selected file count exceeds bound')
 fr=ROOT/'evidence/source/freeze.json'; br=ROOT/'evidence/build/manifest.json'
 if sha(fr.read_bytes())!=FREEZE or sha(br.read_bytes())!=BUILD: raise ValueError('current freeze/build pins differ')
 expected_artifacts={
 'evidence/build/artifacts/8b178c97e102f3bbe6390e0a07987d7525b4bd4d7d8beb4958ad6a54a8761eb3/lambda/bootstrap/bootstrap':'e47d96429f37121969611045fbccb0778668fabd841d65fa6840263bda272e33',
 'evidence/build/artifacts/8b178c97e102f3bbe6390e0a07987d7525b4bd4d7d8beb4958ad6a54a8761eb3/lambda/telemetry-extension/bootstrap':'5a6c9f40a8ae6466e74f60515051fe88843dde3ae4acede1b5072a269f6332b2',
 'evidence/build/artifacts/8b178c97e102f3bbe6390e0a07987d7525b4bd4d7d8beb4958ad6a54a8761eb3/telemetry-limit-launcher':'13b78ffc7cca4c437eca8d863d86effc230761a7c8f14d1d5296ddccbb9875bb',
 'evidence/build/artifacts/8b178c97e102f3bbe6390e0a07987d7525b4bd4d7d8beb4958ad6a54a8761eb3/telemetry-layer.zip':'92fe600af0b297c76dd25cdd26d3e79003665def9847be27af55167669f72dba',
 'evidence/build/artifacts/8b178c97e102f3bbe6390e0a07987d7525b4bd4d7d8beb4958ad6a54a8761eb3/worker.zip':'eef900621130f138f19a8b3c45730bb2320ea5c2cff59d380671e12b5e0ed304'}
 for rel,expected in expected_artifacts.items():
  if sha((ROOT/rel).read_bytes())!=expected: raise ValueError('runtime artifact pin mismatch: '+rel)
 OUT.mkdir(parents=True)
 archive=OUT/'selected-component-evidence.tar.gz'
 with archive.open('wb') as raw:
  with gzip.GzipFile(fileobj=raw,mode='wb',mtime=0,filename='') as gz:
   with tarfile.open(fileobj=gz,mode='w|') as tf:
    for row in rows:
     p=ROOT/row['source_path']; data=p.read_bytes()
     if len(data)!=row['bytes'] or sha(data)!=row['sha256']: raise ValueError('input changed during packet creation: '+row['source_path'])
     ti=tarfile.TarInfo(row['path']); ti.size=len(data); ti.mode=0o644; ti.mtime=0; ti.uid=0;ti.gid=0;ti.uname='';ti.gname=''
     tf.addfile(ti,io.BytesIO(data))
 ar=archive.read_bytes()
 index={'schema_version':1,'status':'LOCAL_SELECTED_COMPONENT_PACKET_PREPARED_NOT_UPLOADED','scope':'Selected Q3/Q9, six-case protocol, current full-truststore pressure, and platform batch evidence only. This is not full campaign closure, canonical qualification, or admission.','admission_eligible':False,'full_campaign_closure_claimed':False,'canonical_qualification_claimed':False,'source_freeze_sha256':FREEZE,'canonical_build_manifest_sha256':BUILD,'selection_count':len(rows),'selected_source_bytes':total,'archive':{'path':archive.name,'bytes':len(ar),'sha256':sha(ar)},'bounds':{'max_files':MAX_FILES,'max_file_bytes':MAX_FILE,'max_selected_source_bytes':MAX_TOTAL},'exclusions':['VM disks and overlays','seed media','QMP socket and live socket state','full duplicated source trees','datasets and bulk raw inputs','downloaded Docker images/toolchains','reserve evidence','model results'],'files':rows}
 idx=OUT/'selection-index.json'; idx.write_text(json.dumps(index,indent=2,sort_keys=True)+'\n')
 check=json.loads(idx.read_text()); assert check['archive']['sha256']==sha(archive.read_bytes())
 print(json.dumps({'status':index['status'],'archive_bytes':len(ar),'archive_sha256':sha(ar),'index_path':str(idx),'index_sha256':sha(idx.read_bytes()),'files':len(rows),'selected_source_bytes':total},sort_keys=True))
if __name__=='__main__': main()
