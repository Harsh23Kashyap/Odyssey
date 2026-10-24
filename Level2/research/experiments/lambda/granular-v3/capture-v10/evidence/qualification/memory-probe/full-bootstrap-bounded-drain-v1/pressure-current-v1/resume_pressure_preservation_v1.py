#!/usr/bin/env python3
"""Upload and verify the already-built pressure packet without rebuilding it.

This resume path accepts only the exact immutable archive and index created by
preserve_pressure_v1.py. It streams the tar members against the index before any
S3 call, then invokes the reviewed utility's put_get function. It never edits,
recreates, or retags the pre-existing packet.
"""
from __future__ import annotations
import hashlib, importlib.util, json, sys, tarfile, tempfile
from pathlib import Path, PurePosixPath

ROOT=Path('/Users/harshkashyap/Projects/Research/University of Edinburgh/Level2/research/experiments/lambda/granular-v3/capture-v10')
HERE=Path(__file__).resolve().parent
OUT=HERE/'pressure-preservation-v1'
ARCHIVE=OUT/'pressure-component-evidence.tar.gz'
INDEX=OUT/'selection-index.json'
RECEIPT=OUT/'preservation-receipt.json'
VERIFICATION=OUT/'preservation-verification.json'
SCRIPT=HERE/'preserve_pressure_v1.py'
SCRIPT_SHA='0152fceb8bbe4954acd2ce83676afd97eb1853c529d311e11445d57d6068e7dc'
PREPARATION=HERE/'preserve_pressure_v1-preparation.json'
PREPARATION_SHA='1773175e7bc540399e94b2b468cbc4148de4e0c46e1296654d3f41faacaa1f6c'
ARCHIVE_SHA='9ef584e336dfdb593975fc5568625c1534a9beeca5514c7c9fb68062318c7a43'
ARCHIVE_BYTES=37470364
INDEX_SHA='eea496e23ad83dbad5502dc3f9fb25b2c1cd8147f4c98928aa5c058f4298eecf'
INDEX_BYTES=232209
FREEZE='a1e6b5b1be3556b473d8ab41e8d658ef2fc79d39b7fc33c7b9719c7b38f5fac1'
BUILD='b994bc8910adb65464bffa6423f941521fa26aafcc7bfd4cdccff79761b928da'
BUCKET='harsh-lambda-full-v1-356764711652'; REGION='us-west-1'; OWNER='356764711652'; PROFILE='edinburgh-shyam'
PREFIX=f'campaigns/lambda-granular-v3-capture-r10/qualification-host/pressure-current-v1/{FREEZE}/{BUILD}/preservation-v1'
PUT_GET=ROOT/'evidence/qualification/memory-probe/full-bootstrap-sf1-q9-v2b/archive-v1/archive-q9-v2b-success.py'
PUT_GET_SHA='8efa3d88f4e608eeb7e8b147ffc9e7ffda11778e5eece713baf6b0f7ff4ba578'
PRIOR_ACTION=ROOT/'evidence/actions/3c22d73462734897ab7d20990301850b'
PRIOR_TERMINAL_SHA='ee29f2663cb8c328af1629fd671ad213ca6b229a90c3d917ed2b70dea6dcd914'
RESUME_PREPARATION=HERE/'resume_pressure_preservation_v1-preparation.json'
BLOCK=1024*1024; MAX_FILES=2048; MAX_BYTES=256*1024*1024

def sha_size(path:Path):
 h=hashlib.sha256(); n=0
 with path.open('rb') as f:
  while b:=f.read(BLOCK): h.update(b); n+=len(b)
 return h.hexdigest(),n

def regular(path:Path):
 if path.is_symlink() or not path.is_file(): raise ValueError(f'EXPECTED_REGULAR_NON_SYMLINK_FILE:{path}')
 resolved=path.resolve(strict=True)
 if not resolved.is_relative_to(ROOT.resolve()): raise ValueError(f'PATH_OUTSIDE_PROJECT:{path}')
 return path

def json_object(path:Path):
 path=regular(path)
 value=json.loads(path.read_text(encoding='utf-8'))
 if not isinstance(value,dict): raise ValueError(f'EXPECTED_JSON_OBJECT:{path}')
 return value

def validate_existing_packet():
 if sha_size(regular(SCRIPT))[0]!=SCRIPT_SHA or sha_size(regular(PREPARATION))[0]!=PREPARATION_SHA:
  raise ValueError('ORIGINAL_PACKET_PREPARATION_IDENTITY_CHANGED')
 prep=json_object(PREPARATION)
 if (prep.get('status')!='PREPARED_NOT_EXECUTED'
     or prep.get('script',{}).get('sha256')!=SCRIPT_SHA
     or prep.get('source_freeze_sha256')!=FREEZE
     or prep.get('build_manifest_sha256')!=BUILD
     or prep.get('qualification_status')!='SUPPLEMENTAL_COMPONENT_ONLY_NOT_COMBINED_QUALIFIED'):
  raise ValueError('ORIGINAL_PACKET_PREPARATION_BINDING_MISMATCH')
 resume_prep=json_object(RESUME_PREPARATION)
 if (resume_prep.get('status')!='PREPARED_NOT_EXECUTED'
     or resume_prep.get('script',{}).get('sha256')!=sha_size(regular(Path(__file__).resolve()))[0]
     or resume_prep.get('existing_archive',{}).get('sha256')!=ARCHIVE_SHA
     or resume_prep.get('existing_index',{}).get('sha256')!=INDEX_SHA
     or resume_prep.get('prior_failed_action',{}).get('terminal_sha256')!=PRIOR_TERMINAL_SHA):
  raise ValueError('RESUME_PREPARATION_BINDING_MISMATCH')
 if sha_size(regular(ARCHIVE))!=(ARCHIVE_SHA,ARCHIVE_BYTES) or sha_size(regular(INDEX))!=(INDEX_SHA,INDEX_BYTES):
  raise ValueError('EXISTING_PACKET_HASH_OR_SIZE_MISMATCH')
 if RECEIPT.exists() or RECEIPT.is_symlink() or VERIFICATION.exists() or VERIFICATION.is_symlink():
  raise FileExistsError('IMMUTABLE_RECEIPT_OR_VERIFICATION_ALREADY_EXISTS')
 idx=json_object(INDEX)
 if (idx.get('schema_version')!=1
     or idx.get('status')!='SUPPLEMENTAL_PRESSURE_COMPONENT_EVIDENCE_SELECTED_NOT_ADMISSION'
     or idx.get('source_freeze_sha256')!=FREEZE
     or idx.get('canonical_build_manifest_sha256')!=BUILD
     or idx.get('qualification_status')!='SUPPLEMENTAL_COMPONENT_ONLY_NOT_COMBINED_QUALIFIED'
     or idx.get('qualification_upgrade_claimed') is not False
     or idx.get('admission_eligible') is not False
     or idx.get('destination',{}).get('account')!=OWNER
     or idx.get('destination',{}).get('bucket')!=BUCKET
     or idx.get('destination',{}).get('profile')!=PROFILE
     or idx.get('destination',{}).get('region')!=REGION
     or idx.get('destination',{}).get('prefix')!=PREFIX):
  raise ValueError('EXISTING_INDEX_IDENTITY_OR_SCOPE_MISMATCH')
 original=idx.get('original_verdict',{}); corrected=idx.get('corrected_independent_verdict',{})
 if (original.get('status')!='SUPPLEMENTAL_VERIFICATION_FAILED'
     or original.get('narrow_pass') is not False
     or corrected.get('status')!='SUPPLEMENTAL_PRESSURE_PROTOCOL_PASS_NOT_ADMISSION'
     or corrected.get('true_checks')!=24 or corrected.get('all_checks_true') is not True
     or corrected.get('admission_eligible') is not False
     or corrected.get('combined_64_mib_qualified') is not False):
  raise ValueError('SEPARATE_VERDICT_RECORDS_OR_NONADMISSION_SCOPE_MISMATCH')
 prior_terminal=PRIOR_ACTION/'terminal.json'
 if sha_size(regular(prior_terminal))[0]!=PRIOR_TERMINAL_SHA: raise ValueError('PRIOR_FAILED_PRESERVATION_ACTION_CHANGED')
 prior=json_object(prior_terminal)
 if (prior.get('status')!='FAILED' or prior.get('operation')!='preserve-current-pressure-component-evidence-run001'
     or prior.get('error',{}).get('type')!='TypeError' or prior.get('error',{}).get('message')!="'module' object is not callable"):
  raise ValueError('PRIOR_PRESERVATION_FAILURE_MISMATCH')
 rows=idx.get('files')
 if not isinstance(rows,list) or len(rows)!=idx.get('selected_file_count') or len(rows)>MAX_FILES:
  raise ValueError('INDEX_MEMBER_COUNT_INVALID')
 expected={}; total=0
 for row in rows:
  if not isinstance(row,dict) or not isinstance(row.get('path'),str): raise ValueError('INDEX_ROW_INVALID')
  name=row['path']; rel=PurePosixPath(name); size=row.get('bytes'); digest=row.get('sha256')
  if rel.is_absolute() or '..' in rel.parts or '\\' in name or name in expected: raise ValueError('INDEX_MEMBER_PATH_INVALID')
  if not isinstance(size,int) or isinstance(size,bool) or size<0 or size>MAX_BYTES or not isinstance(digest,str) or len(digest)!=64: raise ValueError('INDEX_MEMBER_IDENTITY_INVALID')
  if any(c not in '0123456789abcdef' for c in digest): raise ValueError('INDEX_MEMBER_SHA_INVALID')
  expected[name]=(digest,size); total+=size
 if total!=idx.get('selected_member_bytes') or total>MAX_BYTES: raise ValueError('INDEX_TOTAL_MEMBER_BYTES_INVALID')
 expected['selection-index.json']=(INDEX_SHA,INDEX_BYTES)
 seen=set(); expanded=0
 with tarfile.open(ARCHIVE,'r:gz') as tf:
  for member in tf:
   name=member.name; rel=PurePosixPath(name)
   if (not member.isfile() or member.issym() or member.islnk() or name in seen
       or name not in expected or rel.is_absolute() or '..' in rel.parts):
    raise ValueError('ARCHIVE_MEMBER_TYPE_OR_PATH_INVALID')
   seen.add(name); stream=tf.extractfile(member)
   if stream is None: raise ValueError('ARCHIVE_MEMBER_UNREADABLE')
   h=hashlib.sha256(); size=0
   with stream:
    while block:=stream.read(BLOCK):
     size+=len(block); expanded+=len(block)
     if size>expected[name][1] or expanded>MAX_BYTES+INDEX_BYTES: raise ValueError('ARCHIVE_EXPANDED_SIZE_LIMIT')
     h.update(block)
   if (h.hexdigest(),size)!=expected[name]: raise ValueError(f'ARCHIVE_MEMBER_HASH_OR_LENGTH_MISMATCH:{name}')
 if seen!=set(expected): raise ValueError('ARCHIVE_MEMBER_SET_MISMATCH')
 return idx

def canonical(obj): return (json.dumps(obj,sort_keys=True,indent=2,ensure_ascii=False,allow_nan=False)+'\n').encode()

def get_utility():
 if sha_size(regular(PUT_GET))[0]!=PUT_GET_SHA: raise ValueError('REVIEWED_PUT_GET_TOOL_HASH_MISMATCH')
 spec=importlib.util.spec_from_file_location('reviewed_conditional_s3_put_get',PUT_GET)
 if spec is None or spec.loader is None: raise ValueError('REVIEWED_PUT_GET_IMPORT_FAILED')
 module=importlib.util.module_from_spec(spec); spec.loader.exec_module(module)
 put= getattr(module,'put_get',None)
 if not callable(put): raise ValueError('REVIEWED_PUT_GET_FUNCTION_UNAVAILABLE')
 return put

def execute(_action_dir):
 idx=validate_existing_packet()
 # Invoke the module function; do not call the returned module object.
 put=get_utility(); receipt={'schema_version':1,'status':'PRESSURE_COMPONENT_EVIDENCE_FULL_GET_VERIFIED','source_freeze_sha256':FREEZE,'build_manifest_sha256':BUILD,'archive':{'path':ARCHIVE.name,'sha256':ARCHIVE_SHA,'bytes':ARCHIVE_BYTES},'index':{'path':INDEX.name,'sha256':INDEX_SHA,'bytes':INDEX_BYTES},'destination':{'account':OWNER,'profile':PROFILE,'region':REGION,'bucket':BUCKET,'prefix':PREFIX},'objects':[],'qualification_status':'SUPPLEMENTAL_COMPONENT_ONLY_NOT_COMBINED_QUALIFIED','qualification_upgrade_claimed':False,'admission_eligible':False,'original_verdict':idx['original_verdict'],'corrected_independent_verdict':idx['corrected_independent_verdict'],'resumed_after_prior_local_failure':{'action_id':PRIOR_ACTION.name,'terminal_sha256':PRIOR_TERMINAL_SHA,'status':'FAILED','error':'TypeError: module object is not callable'}}
 with tempfile.TemporaryDirectory(prefix='pressure-preservation-resume-get-') as scratch:
  scratch=Path(scratch)
  for path,digest,size in ((ARCHIVE,ARCHIVE_SHA,ARCHIVE_BYTES),(INDEX,INDEX_SHA,INDEX_BYTES)):
   key=f'{PREFIX}/{digest}/{path.name}'; receipt['objects'].append(put(path,key,digest,size,scratch))
  rb=canonical(receipt); rsha=hashlib.sha256(rb).hexdigest()
  with RECEIPT.open('xb') as f: f.write(rb); f.flush(); __import__('os').fsync(f.fileno())
  uploaded=put(RECEIPT,f'{PREFIX}/{rsha}/{RECEIPT.name}',rsha,len(rb),scratch)
  verification={'schema_version':1,'status':'PRESERVATION_RECEIPT_FULL_GET_VERIFIED','receipt_sha256':rsha,'receipt_bytes':len(rb),'receipt_s3':uploaded}
  vb=canonical(verification)
  with VERIFICATION.open('xb') as f: f.write(vb); f.flush(); __import__('os').fsync(f.fileno())
 return {'artifact_paths':[RECEIPT,VERIFICATION],'receipt_sha256':rsha,'status':'PRESSURE_COMPONENT_EVIDENCE_FULL_GET_VERIFIED','qualification_status':'SUPPLEMENTAL_COMPONENT_ONLY_NOT_COMBINED_QUALIFIED','admission_eligible':False,'archive_sha256':ARCHIVE_SHA,'index_sha256':INDEX_SHA}

def main():
 sys.path.insert(0,str(ROOT/'python')); from actions import run_action
 inputs=[Path(__file__).resolve(),RESUME_PREPARATION,SCRIPT,PREPARATION,ARCHIVE,INDEX,PUT_GET,PRIOR_ACTION/'terminal.json']
 for name in ('started.json','terminal.json','command-started.json','command-exit.json','command.stdout.log','command.stderr.log','input-snapshots.json'):
  path=PRIOR_ACTION/name
  if (path.exists() or path.is_symlink()) and path not in inputs: inputs.append(path)
 result=run_action(ROOT,'resume-pressure-component-preservation-run001',['python3',str(Path(__file__).resolve())],execute,inputs=inputs,why='Resume only the verified S3 PUT/GET phase for the exact pre-existing pressure packet and index after the prior helper failed before any AWS request. Never rebuild or overwrite the archive/index; preserve original and corrected audits as separate non-admission component evidence.')
 print(json.dumps({'action_id':result['action_id'],'status':result['status'],'result':result.get('result',{})},sort_keys=True))
if __name__=='__main__': main()
