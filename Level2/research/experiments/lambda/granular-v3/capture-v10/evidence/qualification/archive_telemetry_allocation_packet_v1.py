#!/usr/bin/env python3
"""Create and immutably archive the final local telemetry allocation packet."""
from __future__ import annotations
import base64, gzip, hashlib, json, os, subprocess, tarfile, tempfile, time
from pathlib import Path
import sys

ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/'python'))
from actions import run_action, atomic_create_json

OUT=ROOT/'evidence/qualification/telemetry-allocation-x86-archive-v1'
BUCKET='harsh-lambda-full-v1-356764711652'
REGION='us-west-1'
OWNER='356764711652'
PREFIX='campaigns/lambda-granular-v3-capture-r10/qualification-host/telemetry-allocation-x86-final-v1'
ADMISSION=ROOT/'evidence/qualification/telemetry-allocation-x86.json'
ACTION_IDS=['3a763962aa8941029905be93dfb54a3e','bf293164b3764cb0becf351dee978158','e0e58688b96e4d7080f9472721e1c7dd','726eb246d2864d0eb2682b2f6596f3bc']

def sha_bytes(b): return hashlib.sha256(b).hexdigest()
def sha_path(p):
 h=hashlib.sha256()
 with Path(p).open('rb') as f:
  for b in iter(lambda:f.read(1<<20),b''): h.update(b)
 return h.hexdigest()
def rel(p): return str(Path(p).resolve().relative_to(ROOT))
def aws(args):
 p=subprocess.run(['aws',*args,'--profile','edinburgh-shyam','--region',REGION,'--no-cli-pager','--output','json'],text=True,capture_output=True,check=False)
 if p.returncode: raise RuntimeError(f'AWS_COMMAND_FAILED exit={p.returncode} args={args[:5]} stderr={p.stderr[-1200:]}')
 return json.loads(p.stdout) if p.stdout.strip() else {}
def get_verify(key,digest,size,scratch):
 out=scratch/(hashlib.sha256(key.encode()).hexdigest()+'.get')
 aws(['s3api','get-object','--bucket',BUCKET,'--key',key,'--expected-bucket-owner',OWNER,'--checksum-mode','ENABLED',str(out)])
 actual=sha_path(out); n=out.stat().st_size; out.unlink()
 if (actual,n)!=(digest,size): raise RuntimeError(f'FULL_GET_SHA_MISMATCH key={key} bytes={n} sha256={actual}')
 return {'bytes':n,'sha256':actual,'verified':True}
def put_get(path,key,digest,size,scratch):
 checksum=base64.b64encode(bytes.fromhex(digest)).decode()
 try:
  r=aws(['s3api','put-object','--bucket',BUCKET,'--key',key,'--body',str(path),'--expected-bucket-owner',OWNER,'--if-none-match','*','--checksum-algorithm','SHA256','--checksum-sha256',checksum,'--metadata',json.dumps({'sha256':digest,'bytes':str(size)},separators=(',',':'))])
  state='CREATED_IF_NONE_MATCH'; version=r.get('VersionId')
 except RuntimeError:
  h=aws(['s3api','head-object','--bucket',BUCKET,'--key',key,'--expected-bucket-owner',OWNER,'--checksum-mode','ENABLED'])
  if h.get('ContentLength')!=size or h.get('Metadata',{}).get('sha256')!=digest or h.get('ChecksumSHA256')!=checksum: raise RuntimeError('IMMUTABLE_S3_IDENTITY_CONFLICT '+key)
  state='EXISTING_IDENTITY_RECONCILED'; version=h.get('VersionId')
 verified=get_verify(key,digest,size,scratch)
 return {'s3_key':key,'bytes':size,'sha256':digest,'put_state':state,'version_id':version,'full_get':verified}

def selected_files():
 admission=json.loads(ADMISSION.read_text())
 if admission.get('outcome')!='PASS' or admission.get('main_campaign_admitted') is not False: raise RuntimeError('ADMISSION_CLASSIFICATION_MISMATCH')
 selected={}
 def add(path,expected=None):
  p=Path(path) if Path(path).is_absolute() else ROOT/path
  if not p.is_file() or p.is_symlink() or not p.resolve().is_relative_to(ROOT): raise RuntimeError('UNSAFE_OR_MISSING_INPUT '+str(p))
  d=sha_path(p); n=p.stat().st_size
  if expected and d!=expected: raise RuntimeError('INPUT_HASH_MISMATCH '+str(p))
  selected[rel(p)]={'path':rel(p),'sha256':d,'bytes':n}
 for row in admission['evidence']: add(row['path'],row['sha256'])
 add('evidence/qualification/telemetry-allocation-x86.json')
 for p in (ROOT/'evidence/design/telemetry-allocation-ownership-current-v5').iterdir():
  if p.is_file(): add(p)
 for aid in ACTION_IDS:
  d=ROOT/'evidence/actions'/aid
  for p in d.rglob('*'):
   if p.is_file() and not p.is_symlink(): add(p)
 # Admission/replay source and the direct policy implementations it invokes.
 for p in [
  'evidence/qualification/memory-probe/allocation-proof-candidate-v1/admit_local_readiness.py',
  'evidence/qualification/memory-probe/allocation-proof-candidate-v1/audit_fullbootstrap_v9.py',
  'evidence/qualification/memory-probe/allocation-proof-candidate-v1/audit_protocol_run003.py',
  'evidence/qualification/memory-probe/allocation-proof-candidate-v1/assemble_candidate.py',
  'evidence/qualification/memory-probe/allocation-proof-candidate-v1/assemble_candidate_v2.py',
  'python/actions.py','python/campaign.py','python/qualification.py',
  'evidence/qualification/memory-probe/candidate-helper-retest-x86-v3/candidate_process_sampler.py',
  'evidence/design/telemetry-allocation-ownership-current-v4/review-receipt.json',
 ]: add(p)
 # Include the local admission proof directory's JSON results, omitting caches.
 proof=ROOT/'evidence/qualification/memory-probe/allocation-proof-candidate-v1'
 for p in proof.iterdir():
  if p.is_file() and p.suffix=='.json': add(p)
 return admission, [selected[k] for k in sorted(selected)]

def execute(action_dir):
 admission,rows=selected_files()
 OUT.mkdir(parents=True,exist_ok=True)
 manifest={'schema_version':1,'status':'SELECTED_PACKET_INPUTS_HASH_VERIFIED','qualification_outcome':admission['outcome'],'main_campaign_admitted':False,'source_freeze_sha256':admission['source_freeze_sha256'],'build_manifest_sha256':admission['build_manifest_sha256'],'selected_file_count':len(rows),'selected_files':rows}
 mpath=OUT/'selected-files.json'; atomic_create_json(mpath,manifest)
 tarpath=OUT/'telemetry-allocation-x86-final-packet.tar.gz'
 if tarpath.exists() or tarpath.is_symlink(): raise RuntimeError('PACKET_ARCHIVE_ALREADY_EXISTS')
 packet_index={'schema_version':1,'status':'PACKET_MEMBERS_HASHED','files':rows}
 with tarpath.open('xb') as raw:
  with gzip.GzipFile(fileobj=raw,mode='wb',compresslevel=6,mtime=0) as gz:
   with tarfile.open(fileobj=gz,mode='w|') as tf:
    for row in rows:
     path=ROOT/row['path']; info=tf.gettarinfo(str(path),arcname='packet/'+row['path']); info.uid=0;info.gid=0;info.uname='';info.gname='';info.mtime=0
     with path.open('rb') as f: tf.addfile(info,f)
    data=(json.dumps(packet_index,indent=2,sort_keys=True)+'\n').encode(); info=tarfile.TarInfo('packet/packet-index.json');info.size=len(data);info.uid=0;info.gid=0;info.uname='';info.gname='';info.mtime=0;info.mode=0o644;tf.addfile(info,__import__('io').BytesIO(data))
  raw.flush();os.fsync(raw.fileno())
 archive_hash=sha_path(tarpath); archive_size=tarpath.stat().st_size
 objects=[]
 with tempfile.TemporaryDirectory(prefix='telemetry-alloc-packet-get-') as td:
  scratch=Path(td)
  for path in [mpath,tarpath]:
   digest=sha_path(path);size=path.stat().st_size;key=f'{PREFIX}/{digest}/{path.name}'
   objects.append({'source_path':rel(path),**put_get(path,key,digest,size,scratch)})
  receipt={'schema_version':1,'status':'ALL_PACKET_OBJECTS_FULL_GET_VERIFIED','qualification_outcome':admission['outcome'],'main_campaign_admitted':False,'deployment_status':'DENIED_LAMBDA_PUBLISH_LAYER_VERSION_NO_QUERY','source_freeze_sha256':admission['source_freeze_sha256'],'build_manifest_sha256':admission['build_manifest_sha256'],'worker_package_sha256':admission['worker_package_sha256'],'telemetry_layer_sha256':admission['telemetry_layer_sha256'],'packet_archive_sha256':archive_hash,'packet_archive_bytes':archive_size,'selected_file_count':len(rows),'s3_bucket':BUCKET,'region':REGION,'prefix':PREFIX,'objects':objects,'limitations':['Local x86 readiness qualification only; no main campaign admission.','AWS Lambda layer publication was denied; no Lambda query was invoked.','No physical RSS cap is claimed.']}
 rpath=OUT/'archive-receipt.json';atomic_create_json(rpath,receipt)
 rd=sha_path(rpath);rn=rpath.stat().st_size;rkey=f'{PREFIX}/{rd}/{rpath.name}'
 remote=put_get(rpath,rkey,rd,rn,scratch)
 verification={'schema_version':1,'status':'ARCHIVE_RECEIPT_FULL_GET_VERIFIED','receipt_path':rel(rpath),'receipt_sha256':rd,'receipt_bytes':rn,'receipt_s3':remote,'qualification_outcome':admission['outcome'],'main_campaign_admitted':False,'deployment_status':'DENIED_LAMBDA_PUBLISH_LAYER_VERSION_NO_QUERY'}
 vpath=OUT/'archive-verification.json';atomic_create_json(vpath,verification)
 return {'artifact_paths':[mpath,tarpath,rpath,vpath],'s3_status':'ALL_PACKET_OBJECTS_AND_RECEIPT_FULL_GET_VERIFIED','selected_file_count':len(rows),'archive_bytes':archive_size,'archive_sha256':archive_hash,'receipt_sha256':rd,'s3_prefix':PREFIX,'qualification_outcome':admission['outcome'],'main_campaign_admitted':False,'deployment_status':'DENIED_LAMBDA_PUBLISH_LAYER_VERSION_NO_QUERY'}

if __name__=='__main__':
 script=Path(__file__).resolve()
 inputs=[script,ADMISSION,ROOT/'evidence/source/freeze.json',ROOT/'evidence/build/manifest.json']
 result=run_action(ROOT,'archive-final-telemetry-allocation-qualification-packet-v1',['python3',str(script)],execute,inputs=inputs,why='Preserve the final local x86 telemetry-allocation qualification packet, supporting source/audits/replays, v5 ownership review, admission and denied deployment receipts in the approved immutable S3 campaign prefix with conditional writes and full GET SHA verification. No query, source mutation, VM, or reserve activity.')
 print(json.dumps(result,sort_keys=True))
