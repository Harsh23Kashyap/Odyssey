#!/usr/bin/env python3
"""Create a fresh local v3 snapshot: prior component selection plus all promoted-readiness evidence refs."""
from __future__ import annotations
import gzip,hashlib,io,json,tarfile
from pathlib import Path
ROOT=Path(__file__).resolve().parents[4]
HERE=Path(__file__).resolve().parent
V2=HERE/'selected-components-v2'
OUT=HERE/'selected-components-v3'
APPROVED=ROOT/'evidence/qualification/platform-group-allocation-v1/local-readiness/local-readiness-approved-v1.json'
EXPECTED_FREEZE='8b178c97e102f3bbe6390e0a07987d7525b4bd4d7d8beb4958ad6a54a8761eb3'
EXPECTED_BUILD='058aa84b25035fde26c1d0fd7881160712b81d3eb84ea7f23eeabe03b3814976'
EXPECTED_CANDIDATE='66162fa8be35d67326b50d9c32bd67670e18c61867dd46b7888582872747a23c'
EXPECTED_APPROVED='2b2261bb94cb8476c89b5c1a1f9f8b2cdaa0adac77c8fa25b5154845bbd1c1e9'
MAX_FILE=128*1024*1024; MAX_TOTAL=512*1024*1024; MAX_FILES=512
EXTRAS=[
'evidence/qualification/platform-group-allocation-v1/local-readiness/local-readiness-approved-v1.json',
'evidence/qualification/platform-group-allocation-v1/local-readiness/local-readiness-candidate-v1.json',
'evidence/qualification/platform-group-allocation-v1/local-readiness/local-readiness-promotion-v1.json',
'evidence/qualification/platform-group-allocation-v1/local-readiness/prepare_local_readiness_candidate_v1.py',
'evidence/qualification/platform-group-allocation-v1/local-readiness/promote_local_readiness_v1.py',
'evidence/qualification/platform-group-allocation-v1/local-readiness/run_issuer_reviewed.py',
'evidence/qualification/platform-group-allocation-v1/local-readiness/README.md',
'evidence/actions/b5ebcb46826b46afabbb14c4117040e5/started.json',
'evidence/actions/b5ebcb46826b46afabbb14c4117040e5/command-started.json',
'evidence/actions/b5ebcb46826b46afabbb14c4117040e5/command-exit.json',
'evidence/actions/b5ebcb46826b46afabbb14c4117040e5/command.stdout.log',
'evidence/actions/b5ebcb46826b46afabbb14c4117040e5/command.stderr.log',
'evidence/actions/b5ebcb46826b46afabbb14c4117040e5/input-snapshots.json',
'evidence/actions/b5ebcb46826b46afabbb14c4117040e5/terminal.json',
'evidence/qualification/platform-group-allocation-v1/preservation/selected-components-v2/selection-index.json',
'evidence/qualification/platform-group-allocation-v1/preservation/selected-components-v2/preservation-verification.json',
]
def sha(b): return hashlib.sha256(b).hexdigest()
def main():
 if OUT.exists(): raise FileExistsError(f'preserve existing v3 snapshot: {OUT}')
 v2=json.loads((V2/'selection-index.json').read_text())
 if v2.get('status')!='LOCAL_SELECTED_COMPONENT_PACKET_PREPARED_NOT_UPLOADED' or v2.get('source_freeze_sha256')!=EXPECTED_FREEZE or v2.get('canonical_build_manifest_sha256')!=EXPECTED_BUILD: raise ValueError('v2 selection identity/scope mismatch')
 approved_raw=APPROVED.read_bytes(); approved=json.loads(approved_raw)
 if sha(approved_raw)!=EXPECTED_APPROVED or approved.get('source_freeze_sha256')!=EXPECTED_FREEZE or approved.get('build_manifest_sha256')!=EXPECTED_BUILD or len(approved.get('evidence',[]))!=56: raise ValueError('approved receipt identity/evidence count mismatch')
 promotion=ROOT/'evidence/qualification/platform-group-allocation-v1/local-readiness/local-readiness-promotion-v1.json'
 promo=json.loads(promotion.read_text())
 if promo.get('canonical_sha256')!=EXPECTED_APPROVED or promo.get('candidate_sha256')!=EXPECTED_CANDIDATE or promo.get('main_campaign_admitted') is not False: raise ValueError('promotion record does not bind accepted local readiness')
 selected={row['source_path'] for row in v2['files']}
 # Require and independently validate every canonical evidence reference.
 canonical_refs=approved['evidence']
 for row in canonical_refs:
  rel=row['path']; p=ROOT/rel
  if p.is_symlink() or not p.is_file() or p.stat().st_size!=row['bytes'] or sha(p.read_bytes())!=row['sha256']:
   raise ValueError('canonical evidence reference changed: '+rel)
  selected.add(rel)
 selected.update(EXTRAS)
 # Include the five current build runtime artifacts even where the promoted receipt references four of them.
 selected.update([
'evidence/build/artifacts/8b178c97e102f3bbe6390e0a07987d7525b4bd4d7d8beb4958ad6a54a8761eb3/lambda/bootstrap/bootstrap',
'evidence/build/artifacts/8b178c97e102f3bbe6390e0a07987d7525b4bd4d7d8beb4958ad6a54a8761eb3/lambda/telemetry-extension/bootstrap',
'evidence/build/artifacts/8b178c97e102f3bbe6390e0a07987d7525b4bd4d7d8beb4958ad6a54a8761eb3/telemetry-limit-launcher',
'evidence/build/artifacts/8b178c97e102f3bbe6390e0a07987d7525b4bd4d7d8beb4958ad6a54a8761eb3/telemetry-layer.zip',
'evidence/build/artifacts/8b178c97e102f3bbe6390e0a07987d7525b4bd4d7d8beb4958ad6a54a8761eb3/worker.zip'])
 if not selected.issubset({r['source_path'] for r in v2['files']}|{r['path'] for r in canonical_refs}|set(EXTRAS)): raise AssertionError('selection union inconsistent')
 if len(selected)>MAX_FILES: raise ValueError('selection count exceeds bound')
 rows=[]; total=0
 for rel in sorted(selected):
  p=ROOT/rel
  if p.is_symlink() or not p.is_file(): raise ValueError('selected path is not a regular file: '+rel)
  n=p.stat().st_size
  if n>MAX_FILE: raise ValueError('selected file exceeds bound: '+rel)
  b=p.read_bytes(); digest=sha(b); total+=n
  if total>MAX_TOTAL: raise ValueError('selected expanded bytes exceed 512 MiB')
  rows.append({'path':'inputs/'+rel,'source_path':rel,'bytes':n,'sha256':digest})
 # Ensure v2 source selection and all 56 approved canonical refs are exactly represented.
 rowmap={r['source_path']:r for r in rows}
 for r in v2['files']:
  now=rowmap[r['source_path']]
  if now['bytes']!=r['bytes'] or now['sha256']!=r['sha256']: raise ValueError('v2 source changed since snapshot: '+r['source_path'])
 for r in canonical_refs:
  now=rowmap[r['path']]
  if now['bytes']!=r['bytes'] or now['sha256']!=r['sha256']: raise ValueError('canonical evidence ref changed during snapshot: '+r['path'])
 OUT.mkdir(parents=True)
 archive=OUT/'selected-component-readiness-evidence.tar.gz'
 with archive.open('wb') as raw:
  with gzip.GzipFile(fileobj=raw,mode='wb',mtime=0,filename='') as gz:
   with tarfile.open(fileobj=gz,mode='w|') as tf:
    for row in rows:
     data=(ROOT/row['source_path']).read_bytes()
     if len(data)!=row['bytes'] or sha(data)!=row['sha256']: raise ValueError('source changed while archiving: '+row['source_path'])
     ti=tarfile.TarInfo(row['path']);ti.size=len(data);ti.mode=0o644;ti.mtime=0;ti.uid=0;ti.gid=0;ti.uname='';ti.gname=''
     tf.addfile(ti,io.BytesIO(data))
 archive_data=archive.read_bytes()
 index={'schema_version':1,'status':'LOCAL_SELECTED_COMPONENT_AND_READINESS_PACKET_PREPARED_NOT_UPLOADED','source_freeze_sha256':EXPECTED_FREEZE,'canonical_build_manifest_sha256':EXPECTED_BUILD,'promoted_candidate_sha256':EXPECTED_CANDIDATE,'accepted_local_readiness_sha256':EXPECTED_APPROVED,'main_campaign_admitted':False,'full_campaign_closure_claimed':False,'canonical_lambda_qualification_claimed':False,'scope':'Union of the prior selected component packet and all 56 exact evidence references in the promoted local-readiness receipt, plus the accepted candidate/promotion record and final issuer/promoter/run-issuer scripts and promotion action logs. Local pinned x86 readiness only; not full source/campaign closure or main admission.','v2_selection_index_sha256':sha((V2/'selection-index.json').read_bytes()),'accepted_receipt_evidence_reference_count':len(canonical_refs),'selected_file_count':len(rows),'selected_expanded_bytes':total,'bounds':{'max_files':MAX_FILES,'max_file_bytes':MAX_FILE,'max_expanded_bytes':MAX_TOTAL},'archive':{'path':archive.name,'bytes':len(archive_data),'sha256':sha(archive_data)},'exclusions':['VM disks and overlays','seed media','QMP socket/live socket state','datasets and bulk raw inputs','downloaded Docker images/toolchains','reserve evidence','model results'],'files':rows}
 (OUT/'selection-index.json').write_text(json.dumps(index,indent=2,sort_keys=True)+'\n')
 print(json.dumps({'status':index['status'],'files':len(rows),'canonical_refs':len(canonical_refs),'expanded_bytes':total,'archive_bytes':len(archive_data),'archive_sha256':sha(archive_data),'index_sha256':sha((OUT/'selection-index.json').read_bytes())},sort_keys=True))
if __name__=='__main__':main()
