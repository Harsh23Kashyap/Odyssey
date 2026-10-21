#!/usr/bin/env python3
"""Read-only verification for newly archived Q3 v8b, protocol v9, pressure v6 duplicates."""
import hashlib,json,pathlib,subprocess,sys
ROOT=pathlib.Path(__file__).resolve().parents[3]
MEM=ROOT/'evidence/qualification/memory-probe'
OUT=ROOT/'evidence/qualification/local-cache-pruning-v2/pruning-manifest.json'
# group, local candidate, receipt path, index path, member path or None
items=[
('q3-v8b','evidence/qualification/memory-probe/full-bootstrap-sf1-q3-v8b/archive-v1/q3-v8b-success-evidence.tar.gz','full-bootstrap-sf1-q3-v8b/archive-v1/archive-receipt.json','full-bootstrap-sf1-q3-v8b/archive-v1/selection-index.json',None),
('q3-v8b','/tmp/edinburgh-qual/full-bootstrap-sf1-q3-v8b-prepared/run-001/fresh-overlay.qcow2','full-bootstrap-sf1-q3-v8b/archive-v1/archive-receipt.json','full-bootstrap-sf1-q3-v8b/archive-v1/selection-index.json','prepared-run-001/fresh-overlay.qcow2'),
('q3-v8b','/tmp/edinburgh-qual/full-bootstrap-sf1-q3-v8b-output-share/full-bootstrap-04ad8cb9-bcb1-4d3b-bb7e-4c4dcf50e510.tar.gz','full-bootstrap-sf1-q3-v8b/archive-v1/archive-receipt.json','full-bootstrap-sf1-q3-v8b/archive-v1/selection-index.json','output-share/full-bootstrap-04ad8cb9-bcb1-4d3b-bb7e-4c4dcf50e510.tar.gz'),
('protocol-v9','evidence/qualification/memory-probe/archive-protocol-v9-run001-packet-v1/protocol-v9-run001-component-integration-only-not-admission.tar.gz','archive-protocol-v9-run001-packet-v1/archive-receipt.json','archive-protocol-v9-run001-packet-v1/selection-index.json',None),
('protocol-v9','evidence/qualification/memory-probe/remote-protocol-x86-v9/run-001-prepared/fresh-overlay.qcow2','archive-protocol-v9-run001-packet-v1/archive-receipt.json','archive-protocol-v9-run001-packet-v1/selection-index.json','protocol/run-001-prepared/fresh-overlay.qcow2'),
('protocol-v9','evidence/qualification/memory-probe/remote-protocol-x86-v9/run-001-output-share/remote-protocol-v9-2336bf87-1f0f-4503-b90f-7aeb21e5e251.tar.gz','archive-protocol-v9-run001-packet-v1/archive-receipt.json','archive-protocol-v9-run001-packet-v1/selection-index.json','protocol/run-001-output-share/remote-protocol-v9-2336bf87-1f0f-4503-b90f-7aeb21e5e251.tar.gz'),
('pressure-v6-pair','evidence/qualification/memory-probe/archive-pressure-v6-run001-run002-pair-packet-v1/pressure-v6-run001-failed-run002-passed-paired-local-component-evidence-not-admission.tar.gz','archive-pressure-v6-run001-run002-pair-packet-v1/archive-receipt.json','archive-pressure-v6-run001-run002-pair-packet-v1/selection-index.json',None),
('pressure-v6-pair','evidence/qualification/memory-probe/simultaneous-pressure-x86-v6/run-001-prepared/pressure-v6-overlay.qcow2','archive-pressure-v6-run001-run002-pair-packet-v1/archive-receipt.json','archive-pressure-v6-run001-run002-pair-packet-v1/selection-index.json','pressure/run-001-prepared/pressure-v6-overlay.qcow2'),
('pressure-v6-pair','evidence/qualification/memory-probe/simultaneous-pressure-x86-v6/run-002-prepared/pressure-v6-overlay.qcow2','archive-pressure-v6-run001-run002-pair-packet-v1/archive-receipt.json','archive-pressure-v6-run001-run002-pair-packet-v1/selection-index.json','pressure/run-002-prepared/pressure-v6-overlay.qcow2'),
('pressure-v6-pair','evidence/qualification/memory-probe/simultaneous-pressure-x86-v6/run-001-output-share/pressure-v6-run-001-17dd954c-7c86-4cc2-a1df-a75e628f0b14.tar.gz','archive-pressure-v6-run001-run002-pair-packet-v1/archive-receipt.json','archive-pressure-v6-run001-run002-pair-packet-v1/selection-index.json','pressure/run-001-output-share/pressure-v6-run-001-17dd954c-7c86-4cc2-a1df-a75e628f0b14.tar.gz'),
('pressure-v6-pair','evidence/qualification/memory-probe/simultaneous-pressure-x86-v6/run-002-output-share/pressure-v6-run-002-9e6b10a7-7208-4b2b-b74e-e34c2e210c2c.tar.gz','archive-pressure-v6-run001-run002-pair-packet-v1/archive-receipt.json','archive-pressure-v6-run001-run002-pair-packet-v1/selection-index.json','pressure/run-002-output-share/pressure-v6-run-002-9e6b10a7-7208-4b2b-b74e-e34c2e210c2c.tar.gz'),
]
def sha(path):
 h=hashlib.sha256(); n=0
 with path.open('rb') as f:
  for b in iter(lambda:f.read(8*1024*1024),b''): n+=len(b); h.update(b)
 st=path.stat();return n,h.hexdigest(),getattr(st,'st_blocks',0)*512
rows=[]; overlays=[]
for group,rel,rec_rel,idx_rel,member in items:
 path=pathlib.Path(rel); path=path if path.is_absolute() else ROOT/path
 if not path.is_file(): raise SystemExit('candidate missing: '+str(path))
 size,digest,allocated=sha(path)
 rec_path=MEM/rec_rel; idx_path=MEM/idx_rel
 rec=json.loads(rec_path.read_text()); idx=json.loads(idx_path.read_text())
 archive_obj_sha=rec.get('archive_sha256')
 archive_obj=next((o for o in rec['objects'] if o.get('full_get_sha256_verified') and o.get('sha256')==archive_obj_sha and o.get('bytes')==rec.get('archive_bytes')),None)
 if not archive_obj: raise SystemExit('archive body missing a full-GET receipt: '+group)
 idxsha=hashlib.sha256(idx_path.read_bytes()).hexdigest(); idxbytes=idx_path.stat().st_size
 idx_obj=next((o for o in rec['objects'] if o.get('full_get_sha256_verified') and o.get('sha256')==idxsha and o.get('bytes')==idxbytes),None)
 if not idx_obj: raise SystemExit('selection index missing a full-GET receipt: '+group)
 if member is None:
  expected=(rec['archive_bytes'],rec['archive_sha256'])
  coverage='remote_archive_object'
  remote=archive_obj
 else:
  entries=idx.get('selected_files',idx.get('files',[]))
  ent=next((e for e in entries if e.get('path')==member),None)
  if not ent: raise SystemExit('member absent from remote selection index: '+group+' '+member)
  expected=(ent['bytes'],ent['sha256'])
  if (size,digest)!=expected: raise SystemExit(f'local/member mismatch {path}: {(size,digest)} != {expected}')
  coverage='selected_member:'+member
  remote=archive_obj
 if (size,digest)!=expected: raise SystemExit(f'local/archive mismatch {path}: {(size,digest)} != {expected}')
 chain=[]
 if path.suffix=='.qcow2':
  info=json.loads(subprocess.check_output(['qemu-img','info','--output=json','--backing-chain',str(path)],text=True))
  chain=[x.get('filename') for x in info]
  if not chain or pathlib.Path(chain[0]).resolve()!=path.resolve(): raise SystemExit('unexpected qcow backing-chain root '+str(path))
  if any(path.resolve()==pathlib.Path(q).resolve() for q in chain[1:]): raise SystemExit('candidate overlay repeats in its own backing chain')
  overlays.append(str(path.resolve()))
 rows.append({'group':group,'path':str(path),'bytes':size,'sha256':digest,'allocated_bytes_estimate':allocated,'coverage_kind':coverage,'member_path':member,'remote_archive':{'bucket':rec.get('s3_bucket',rec.get('bucket')),'region':rec.get('region'),'key':archive_obj['key'],'version_id':archive_obj.get('version_id'),'sha256':archive_obj['sha256'],'bytes':archive_obj['bytes'],'full_get_sha256_verified':archive_obj['full_get_sha256_verified'],'write_state':archive_obj.get('put_state',archive_obj.get('write_status'))},'receipt':{'path':str(rec_path),'sha256':hashlib.sha256(rec_path.read_bytes()).hexdigest()},'selection_index':{'path':str(idx_path),'sha256':idxsha,'bytes':idxbytes,'remote_key':idx_obj['key'],'remote_version_id':idx_obj.get('version_id'),'full_get_sha256_verified':idx_obj['full_get_sha256_verified']},'backing_chain':chain,'safe_pruning_reason':'This exact packet or member is already retained by the immutable full-GET-verified remote archive. Keep its receipt/index, source/build identities, audit material, and every listed backing-chain ancestor.'})
# The listed overlays are leaf files; no candidate is an ancestor in another candidate chain.
if set(overlays)&{str(pathlib.Path(a).resolve()) for r in rows for a in r['backing_chain'][1:]}: raise SystemExit('a candidate is also a backing-chain ancestor')
total=sum(r['bytes'] for r in rows); allocated=sum(r['allocated_bytes_estimate'] for r in rows)
report={'schema_version':1,'classification':'READ_ONLY_VERIFIED_PRUNING_CANDIDATES_NOT_DELETED','scope':'New Q3 v8b, protocol v9 and pressure v6 pair packet copies, exact archived consumed guest overlays, and exact archived raw result tar copies.','preserve':['All canonical source trees, build manifests, frozen packages, current audit copies/reports/tools, package binaries, and all QEMU backing-chain ancestors.','All local receipts and indexes, action records, and the sealed parent/base images.','Active/new run artifacts and unarchived outputs. No request is made to delete anything.'],'candidate_verification':'Each packet local copy is compared to the receipt object full-GET SHA/size; every selection index is independently verified against its receipt full-GET object; member local paths are checked against exact index path/hash/size. QEMU backing chains were read with qemu-img info; only child overlays selected in the archive are listed, not ancestors.','candidates':rows,'totals':{'files':len(rows),'logical_bytes':total,'logical_gib':round(total/1024**3,3),'allocated_bytes_estimate':allocated,'allocated_gib_estimate':round(allocated/1024**3,3)},'limitations':['No files were removed. This is an evidence-backed candidate list for later explicit human pruning.','The archive classes remain component/local evidence, not overall admission or AWS performance evidence.','APFS clone/shared-block semantics can make allocated-byte estimates differ from actual reclaimed free space.','S3 VersionId is null in recorded receipts; identity is content-addressed key plus successful full-GET SHA/size.']}
OUT.write_text(json.dumps(report,indent=2,sort_keys=True)+'\n')
print(json.dumps({'totals':report['totals'],'builder_sha256':hashlib.sha256(pathlib.Path(__file__).read_bytes()).hexdigest(),'report_sha256':hashlib.sha256(OUT.read_bytes()).hexdigest()},sort_keys=True))
