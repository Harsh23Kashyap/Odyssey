#!/usr/bin/env python3
"""Reconcile and verify an already-created immutable qualification packet."""
from __future__ import annotations
import hashlib, json, tarfile, tempfile
from pathlib import Path
import sys

ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/'python'))
sys.path.insert(0,str(Path(__file__).resolve().parent))
from actions import run_action, atomic_create_json
from archive_telemetry_allocation_packet_v1 import BUCKET, REGION, PREFIX, sha_path, put_get

OUT=ROOT/'evidence/qualification/telemetry-allocation-x86-archive-v1'
FAILED_ACTION='dcb040e7454344d48b278c1e0d668b67'

def rel(p): return str(Path(p).resolve().relative_to(ROOT))
def verify_tar(tar_path, manifest_path):
 manifest=json.loads(manifest_path.read_text()); rows=manifest['selected_files']
 expected={'packet/'+r['path']:r for r in rows}
 expected['packet/packet-index.json']=None
 index_bytes=(json.dumps({'schema_version':1,'status':'PACKET_MEMBERS_HASHED','files':rows},indent=2,sort_keys=True)+'\n').encode()
 seen=set()
 with tarfile.open(tar_path,'r:gz') as tf:
  for member in tf:
   if member.name not in expected or member.name in seen: raise RuntimeError('TAR_MEMBER_UNEXPECTED_OR_DUPLICATE '+member.name)
   if not member.isfile(): raise RuntimeError('TAR_NONREGULAR_MEMBER '+member.name)
   f=tf.extractfile(member)
   if f is None: raise RuntimeError('TAR_MEMBER_UNREADABLE '+member.name)
   h=hashlib.sha256();n=0
   for b in iter(lambda:f.read(1<<20),b''): h.update(b);n+=len(b)
   if member.name=='packet/packet-index.json':
    if n!=len(index_bytes) or h.hexdigest()!=hashlib.sha256(index_bytes).hexdigest(): raise RuntimeError('TAR_PACKET_INDEX_MISMATCH')
   else:
    row=expected[member.name]
    if n!=row['bytes'] or h.hexdigest()!=row['sha256']: raise RuntimeError('TAR_MEMBER_HASH_MISMATCH '+member.name)
   seen.add(member.name)
 if seen!=set(expected): raise RuntimeError('TAR_MEMBER_SET_MISMATCH')
 return {'members':len(seen),'source_files':len(rows),'archive_sha256':sha_path(tar_path),'archive_bytes':tar_path.stat().st_size}

def execute(_action_dir):
 out=OUT; mpath=out/'selected-files.json'; tarpath=out/'telemetry-allocation-x86-final-packet.tar.gz'
 if not mpath.is_file() or not tarpath.is_file(): raise RuntimeError('PACKET_INPUT_MISSING')
 manifest=json.loads(mpath.read_text()); admission=json.loads((ROOT/'evidence/qualification/telemetry-allocation-x86.json').read_text())
 if manifest.get('source_freeze_sha256')!=admission.get('source_freeze_sha256') or manifest.get('build_manifest_sha256')!=admission.get('build_manifest_sha256'):
  raise RuntimeError('PACKET_IDENTITY_MISMATCH')
 tar_audit=verify_tar(tarpath,mpath)
 objects=[]
 # Keep temporary download targets alive for both existing objects and the
 # final archive receipt verification. The first failed attempt's tar+manifest
 # PUTs are reconciled by their content address and independently full-GETed.
 with tempfile.TemporaryDirectory(prefix='telemetry-alloc-packet-v1-reconcile-') as td:
  scratch=Path(td)
  for path in [mpath,tarpath]:
   digest=sha_path(path);size=path.stat().st_size;key=f'{PREFIX}/{digest}/{path.name}'
   objects.append({'source_path':rel(path),**put_get(path,key,digest,size,scratch)})
  receipt={
   'schema_version':1,'status':'ALL_PACKET_OBJECTS_AND_RECEIPT_FULL_GET_VERIFIED',
   'qualification_outcome':admission['outcome'],'qualification_stage':admission['qualification_stage'],
   'main_campaign_admitted':False,'deployment_action_status':'DENIED','deployment_error':'AWS denied lambda:PublishLayerVersion for the telemetry layer; no query was invoked.',
   'source_freeze_sha256':admission['source_freeze_sha256'],'build_manifest_sha256':admission['build_manifest_sha256'],
   'worker_package_sha256':admission['worker_package_sha256'],'telemetry_layer_sha256':admission['telemetry_layer_sha256'],
   'packet_archive_sha256':tar_audit['archive_sha256'],'packet_archive_bytes':tar_audit['archive_bytes'],
   'selected_file_count':manifest['selected_file_count'],'tar_member_count':tar_audit['members'],
   's3_bucket':BUCKET,'region':REGION,'prefix':PREFIX,'objects':objects,
   'reconciled_failed_attempt_action_id':FAILED_ACTION,
   'supersedes_local_unpublished_receipt_sha256':sha_path(out/'archive-receipt.json') if (out/'archive-receipt.json').exists() else None,
   'limitations':['Local pinned x86 readiness qualification only; no main campaign admission.','AWS Lambda layer publication was denied; no Lambda query was invoked.','No physical RSS hard cap is claimed.']}
  rpath=out/'archive-receipt-v2.json'
  encoded=(json.dumps(receipt,indent=2,sort_keys=True)+'\n').encode()
  if rpath.exists() and rpath.read_bytes()!=encoded: raise RuntimeError('IMMUTABLE_ARCHIVE_RECEIPT_CONFLICT')
  if not rpath.exists(): atomic_create_json(rpath,receipt)
  rd=sha_path(rpath);rn=rpath.stat().st_size;rkey=f'{PREFIX}/{rd}/{rpath.name}'
  rremote=put_get(rpath,rkey,rd,rn,scratch)
  verification={
   'schema_version':1,'status':'ARCHIVE_RECEIPT_FULL_GET_VERIFIED',
   'receipt_path':rel(rpath),'receipt_sha256':rd,'receipt_bytes':rn,'receipt_s3':rremote,
   'packet_archive_sha256':tar_audit['archive_sha256'],'packet_archive_bytes':tar_audit['archive_bytes'],
   'selected_file_count':manifest['selected_file_count'],'tar_member_count':tar_audit['members'],
   'qualification_outcome':admission['outcome'],'main_campaign_admitted':False,
   'deployment_action_status':'DENIED_NO_QUERY'}
  vpath=out/'archive-verification-v2.json';venc=(json.dumps(verification,indent=2,sort_keys=True)+'\n').encode()
  if vpath.exists() and vpath.read_bytes()!=venc: raise RuntimeError('IMMUTABLE_VERIFICATION_CONFLICT')
  if not vpath.exists(): atomic_create_json(vpath,verification)
 return {'artifact_paths':[rpath,vpath],'status':'ALL_PACKET_OBJECTS_AND_RECEIPT_FULL_GET_VERIFIED','selected_file_count':manifest['selected_file_count'],'tar_member_count':tar_audit['members'],'archive_sha256':tar_audit['archive_sha256'],'archive_bytes':tar_audit['archive_bytes'],'receipt_sha256':sha_path(rpath),'qualification_outcome':admission['outcome'],'main_campaign_admitted':False,'deployment_action_status':'DENIED_NO_QUERY','s3_prefix':PREFIX}

if __name__=='__main__':
 script=Path(__file__).resolve()
 result=run_action(ROOT,'finalize-telemetry-allocation-packet-v1-after-failed-receipt-get',['python3',str(script)],execute,inputs=[script,OUT/'selected-files.json',OUT/'telemetry-allocation-x86-final-packet.tar.gz',ROOT/'evidence/qualification/telemetry-allocation-x86.json',ROOT/'evidence/actions'/FAILED_ACTION/'terminal.json'],why='Preserve the prior failed archiver action. Reconcile content-addressed qualification packet objects, full-GET and SHA verify each, then immutably publish and full-GET verify the archive receipt with the temp directory alive. No source/package rebuild, query, VM, or reserve activity.')
 print(json.dumps(result,sort_keys=True))
