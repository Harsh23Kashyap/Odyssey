"""Prepare a bounded V8 source-package candidate from root-reviewed future refs.

Default invocation refuses. --plan-only performs read-only validation; --prepare
writes only a new Q candidate directory. It never performs network, AWS, Git,
canonical evidence, activation, deployment, admission, or query operations.
"""
from __future__ import annotations
import argparse, ast, gzip, hashlib, io, json, os, stat, sys, tarfile
from pathlib import Path, PurePosixPath

CAP=Path(__file__).resolve().parents[2]
BASE='Q/runtime99-source-delta-v1'
OUTPUT_REL=BASE+'/package-v8-candidate'
INPUT_PREFIX=BASE+'/package-v8-inputs/'
WRITER_REL=BASE+'/prepare_runtime99_source_delta_v9_controller_candidate.py'
CURRENT_WRITER_REL=BASE+'/prepare_runtime99_source_delta_v10_controller_candidate.py'
CURRENT_TEST_REL=BASE+'/test_prepare_runtime99_source_delta_v10_controller_candidate.py'
V9_WRITER_REL=BASE+'/prepare_runtime99_source_delta_v9_controller_candidate.py'
V9_TEST_REL=BASE+'/test_prepare_runtime99_source_delta_v9_controller_candidate.py'
V7_WRITER_REL=BASE+'/prepare_runtime99_source_delta_v7_candidate.py'
V7_COLLISION_REL=BASE+'/v7-path-collision-reconciliation-v1.json'
V8_PRESERVER_REL=BASE+'/package-v8-preservation-candidate/preserve_runtime99_source_package_v8_candidate.py'
WRITE_JOURNAL_REL=BASE+'/package-v8-candidate-write-v1.jsonl'
MIN_FREE_BYTES=48*1024*1024*1024
FREE_MARGIN_BYTES=64*1024*1024
BRIDGE='evidence/qualification/readiness-budget-epoch-v1/cell-cap-extension-three-cells-v1/controller-runtime99-bridge-candidate-v2'
V6_ARCHIVE_REL=BASE+'/package-v6-candidate/runtime99-source-delta-v6-candidate.tar.gz'
V6_MANIFEST_REL=BASE+'/package-v6-candidate/manifest-v6-candidate.json'
V6_AUDIT_REL=BASE+'/package-v6-candidate/local-audit-v6-candidate.json'
V6_DESCRIPTOR_REL=BASE+'/package-v6-candidate/descriptor-v6-candidate.json'
V6_CLOSURE_REL=BASE+'/composite-remote-closure-v7-candidate.json'
V6_ACTUAL_AUDIT_REL=BASE+'/package-v6-actual-audit-v1.json'
V6_REVIEW_REL=BASE+'/package-v6-preservation-candidate/root-s3-preservation-review-v6.json'
V6_UPLOADER_REL=BASE+'/package-v6-preservation-candidate/preserve_runtime99_source_package_v6_candidate.py'
V6_ARCHIVE_BYTES=32092753
V6_ARCHIVE_SHA='6e5244224d2098e22964dc06b8fb4c443f9a99faa15a9596cf1ec3062a8a617b'
V6_MEMBER_COUNT=153
V6_RAW_BYTES=53753994
V6_CLOSURE_SHA='5f6ef77c6846b322001cc6e2a57b90d2866b94695165a7e987c81aa3ca3873c1'
V6_MANIFEST_SHA='836eb809ef1c28a00364122b42d3c5240c3d44d4751b560cd3e963a16533d146'
V6_AUDIT_SHA='8d375f2496f6a21d2a9e5fcf4759a3e616883b9ab7ca77fc28bfc7c2866739be'
V6_DESCRIPTOR_SHA='c63960fc30f60187b7fa1896b77a29d7805ee46c63a6f8ebcac11612c546bc5b'
V6_ACTUAL_AUDIT_SHA='f8f3994666b2c828f3352119d8166f980349c53b38656b550873e6e180d91e89'
V6_REVIEW_SHA='ddee27d720861cc33d43c367fcd1457bcef0cc609e0b7d85edaef2f1aa015b2f'
V6_UPLOADER_SHA='9e0b0b6f49f6a7f0aba7a47d3e49b005635aa8773f3abdf05384dbdc7447d933'
MAX_FILE=128*1024*1024
MAX_JSON=4*1024*1024
MAX_ARCHIVE=128*1024*1024
MAX_RAW=256*1024*1024
MAX_MEMBERS=256
NATIVE_ARTIFACT_ROLES=('worker_package','telemetry_layer','worker_elf','helper_elf','launcher_elf')
NATIVE_ARTIFACTS={
 'worker_package':('worker_package_path','package_sha256','native/worker-package.zip',64*1024*1024,False),
 'telemetry_layer':('telemetry_layer_path','telemetry_layer_sha256','native/telemetry-layer.zip',64*1024*1024,False),
 'worker_elf':('lambda_dir/bootstrap/bootstrap','bootstrap_sha256','native/bootstrap/bootstrap',128*1024*1024,True),
 'helper_elf':('lambda_dir/telemetry-extension/bootstrap','extension_sha256','native/telemetry-extension/bootstrap',128*1024*1024,True),
 'launcher_elf':('launcher_path','launcher_sha256','native/telemetry-limit-launcher',64*1024*1024,True),
}
EXPECTED_NATIVE_ARTIFACT_SHA256={
 'package_sha256':'abb21034d154c6129e7dd73bfd63cc4e29f4f91759c0ac7245ac3daa375d1aad',
 'telemetry_layer_sha256':'eba0ae73fd2ec7a82d466fab5e705ae3e3a6ec94d5fdda2e679349fffe00224a',
 'bootstrap_sha256':'52069d3bb97e1eaca3722fbbcf03eac34f348957a03b76ac2199fa6c20807ccf',
 'extension_sha256':'180feaee2d1a6281c99b9fc7b3c1fb70f69eba0ae54220e0c84d263548703430',
 'launcher_sha256':'171b69ce291245c2585ee45546f4e2e77bdbced1dd27a58ad0c16190d269989b',
}
EXPECTED_ACTIVE_RUNTIME_PARENT={
 'source_freeze_sha256':'99a0fdc081f4435d23820418dc2d0b8ba85c9f2a2e208ce276e8dc2f0078b084',
 'build_manifest_sha256':'2731cf75f942e937a06d874f624c940b7031f5c4836ddde087cdb0d80fa04b3b',
 'deployment_index_sha256':'ee0745761bfaf68125cf4051736e0e11ea2b5455d81b5fc21cee3af650ef7fee',
 'worker_package_sha256':'abb21034d154c6129e7dd73bfd63cc4e29f4f91759c0ac7245ac3daa375d1aad',
 'telemetry_layer_sha256':'eba0ae73fd2ec7a82d466fab5e705ae3e3a6ec94d5fdda2e679349fffe00224a',
 'function_prefix':'harsh-lambda-granular-v3-r10-g99a0fdc081f4-2731cf75',
}
REQUIRED_RECIPE_REFS={
 'current_writer':CURRENT_WRITER_REL,
 'current_tests':CURRENT_TEST_REL,
 'prior_v9_writer':V9_WRITER_REL,
 'prior_v9_tests':V9_TEST_REL,
 'prior_v8_writer':BASE+'/prepare_runtime99_source_delta_v8_controller_candidate.py',
 'prior_v8_tests':BASE+'/test_prepare_runtime99_source_delta_v8_controller_candidate.py',
 'prior_v7_writer':V7_WRITER_REL,
 'prior_v7_tests':BASE+'/test_prepare_runtime99_source_delta_v7_candidate.py',
 'v7_collision_reconciliation':V7_COLLISION_REL,
 'v4_rekey_verifier':'Q/runtime99-v8-controller-transition-v1/metadata-publisher/prepare_runtime99_build_rekey_v4.py',
 'v4_rekey_publisher':'Q/runtime99-v8-controller-transition-v1/metadata-publisher/publish_runtime99_build_rekey_v4_candidate.py',
 'v4_rekey_tests':'Q/runtime99-v8-controller-transition-v1/metadata-publisher/test_runtime99_build_rekey_v4.py',
 'v5_rekey_publisher':'Q/runtime99-v8-controller-transition-v1/metadata-publisher/publish_runtime99_build_rekey_v5_candidate.py',
 'v5_rekey_tests':'Q/runtime99-v8-controller-transition-v1/metadata-publisher/test_runtime99_build_rekey_v5.py',
 'v24_packet_helper':'Q/runtime99-controller-allowlist-v24/prepare_v24_packet_v4.py',
 'v24_postfreeze_issuer':'Q/runtime99-controller-allowlist-v24/issue_actual_postfreeze_inputs_v3.py',
 'v24_packet_tests':'Q/runtime99-controller-allowlist-v24/test_prepare_v24_packet_v4.py',
 'graph_pack_preflight_v4':'Q/runtime99-v8-controller-transition-v1/graph-issuer/preflight_v4.py',
 'graph_pack_emitter_v5':'Q/runtime99-v8-controller-transition-v1/graph-issuer/emit_graph_pack_v5.py',
 'graph_pack_issuer_v3':'Q/runtime99-v8-controller-transition-v1/graph-issuer/issue_graph_input_manifest_v3.py',
 'graph_pack_preflight_tests':'Q/runtime99-v8-controller-transition-v1/graph-issuer/test_preflight_v4.py',
 'graph_pack_emitter_tests':'Q/runtime99-v8-controller-transition-v1/graph-issuer/test_emit_graph_pack_v5.py',
 'graph_pack_issuer_tests':'Q/runtime99-v8-controller-transition-v1/graph-issuer/test_issue_graph_input_manifest_v3.py',
 'v8_preserver':V8_PRESERVER_REL,
}
FALSE_FLAGS=('campaign_admission','deployment_authorized','dispatch_authorized','full_qualification_claim','query_invoked','lambda_invoked','reserve_access','cloud_calls_performed')
NATIVE_FIELDS=('bootstrap_sha256','extension_sha256','launcher_sha256','remote_trace_memory_identity','build_toolchain','architecture','bootstrap_build_profile','extension_build_profile','extension_profile_override','extension_payload_install_path','launcher_rlimit_as_bytes')
class V8Error(ValueError): pass
def need(ok,code):
 if not ok: raise V8Error(code)
def sha(raw): return hashlib.sha256(raw).hexdigest()
def canonical(obj): return (json.dumps(obj,sort_keys=True,indent=2,ensure_ascii=False)+'\n').encode()
def safe_rel(rel):
 need(isinstance(rel,str) and rel and '\\' not in rel,'PATH_TYPE')
 q=PurePosixPath(rel); need(not q.is_absolute() and q.as_posix()==rel and all(x not in ('','.','..') for x in q.parts),'PATH_INVALID:'+rel)
 need(not ({x.casefold() for x in q.parts}&{'reserve','sealed','sealed-reserve','confirmation','sealed-confirmation'}),'PATH_RESERVED:'+rel)
 return rel
def read_file(rel,cap=MAX_FILE,root=CAP):
 rel=safe_rel(rel); path=root; parts=PurePosixPath(rel).parts
 for i,part in enumerate(parts):
  path=path/part; st=path.lstat(); need(not stat.S_ISLNK(st.st_mode) and (i==len(parts)-1 or stat.S_ISDIR(st.st_mode)),'PATH_SYMLINK_OR_TYPE:'+rel)
 need(stat.S_ISREG(st.st_mode) and st.st_size<=cap,'FILE_CAP_OR_TYPE:'+rel)
 body=path.read_bytes(); after=path.stat(); need(len(body)==st.st_size and (st.st_dev,st.st_ino,st.st_mtime_ns)==(after.st_dev,after.st_ino,after.st_mtime_ns),'FILE_CHANGED:'+rel)
 return body,stat.S_IMODE(st.st_mode)
def actual_ref(rel,cap=MAX_FILE,root=CAP):
 body,mode=read_file(rel,cap,root); return {'path':rel,'bytes':len(body),'sha256':sha(body)},body,mode
def check_ref(value,name,cap=MAX_FILE,root=CAP):
 need(isinstance(value,dict) and set(value)=={'path','bytes','sha256'},'REF_SHAPE:'+name)
 ref,body,mode=actual_ref(value.get('path'),cap,root); need(value==ref,'REF_IDENTITY:'+name); return ref,body,mode

def expected_native_paths(build):
 lambda_dir=build.get('lambda_dir')
 need(isinstance(lambda_dir,str) and lambda_dir,'NATIVE_LAMBDA_DIR')
 return {
  'worker_package':build.get('worker_package_path'),
  'telemetry_layer':build.get('telemetry_layer_path'),
  'worker_elf':lambda_dir+'/bootstrap/bootstrap',
  'helper_elf':lambda_dir+'/telemetry-extension/bootstrap',
  'launcher_elf':str(PurePosixPath(lambda_dir).parent/'telemetry-limit-launcher'),
 }

def verify_active_runtime_identity(native,index_ref,generation):
 need(native==EXPECTED_ACTIVE_RUNTIME_PARENT,'ACTIVE_RUNTIME_PARENT_IDENTITY')
 need(isinstance(index_ref,dict) and index_ref.get('sha256')==native['deployment_index_sha256'],'ACTIVE_RUNTIME_INDEX_REF')
 need(isinstance(generation,dict)
  and generation.get('source_freeze_sha256')==native['source_freeze_sha256']
  and generation.get('build_manifest_sha256')==native['build_manifest_sha256']
  and generation.get('worker_package_sha256')==native['worker_package_sha256']
  and generation.get('telemetry_layer_sha256')==native['telemetry_layer_sha256']
  and generation.get('function_prefix')==native['function_prefix'],'ACTIVE_RUNTIME_GENERATION_IDENTITY')

def verify_native_artifact_refs(root,build,rows,expected_hashes=None):
 """Bind all five native bodies to the published native-preserving build."""
 expected_hashes=EXPECTED_NATIVE_ARTIFACT_SHA256 if expected_hashes is None else expected_hashes
 need(isinstance(rows,list) and len(rows)==5,'NATIVE_ARTIFACT_ROW_COUNT')
 paths=expected_native_paths(build); by_role={}
 for i,row in enumerate(rows):
  need(isinstance(row,dict) and set(row)=={'role','archive_member','ref','mode'},'NATIVE_ARTIFACT_ROW:'+str(i))
  role=row['role']; need(role in NATIVE_ARTIFACTS and role not in by_role,'NATIVE_ARTIFACT_ROLE:'+str(i))
  field_key,hash_field,member,max_bytes,is_elf=NATIVE_ARTIFACTS[role]
  ref,body,mode=check_ref(row['ref'],'native_'+role,max_bytes,root)
  need(row['mode']==mode and ref['path']==paths[role] and row['archive_member']==member,'NATIVE_ARTIFACT_PATH_MODE:'+role)
  need(ref['sha256']==build.get(hash_field)==expected_hashes[hash_field],'NATIVE_ARTIFACT_BUILD_SHA:'+role)
  if is_elf:
   need(body[:6]==b'\x7fELF\x02\x01' and int.from_bytes(body[18:20],'little')==62,'NATIVE_ARTIFACT_ELF_ID:'+role)
  else:
   need(body[:4]==b'PK\x03\x04','NATIVE_ARTIFACT_ZIP_ID:'+role)
  by_role[role]={'role':role,'archive_member':member,'ref':ref,'mode':mode,'body':body}
 need(set(by_role)==set(NATIVE_ARTIFACT_ROLES),'NATIVE_ARTIFACT_ROLE_SET')
 return [by_role[role] for role in NATIVE_ARTIFACT_ROLES]

def validate_required_recipe_refs(evidence):
 """Require critical historical/current writers and publication recipes in closure."""
 need(isinstance(evidence,list) and evidence,'ADDITIONAL_EVIDENCE')
 found={}
 for i,row in enumerate(evidence):
  need(isinstance(row,dict) and set(row)=={'archive_member','ref','kind'} and isinstance(row.get('kind'),str) and row['kind'],'ADDITIONAL_EVIDENCE_ROW:'+str(i))
  ref=row.get('ref'); need(isinstance(ref,dict),'ADDITIONAL_EVIDENCE_REF:'+str(i))
  for role,path in REQUIRED_RECIPE_REFS.items():
   if ref.get('path')==path:
    need(role not in found,'RECIPE_REF_DUPLICATE:'+role)
    found[role]=row
 need(set(found)==set(REQUIRED_RECIPE_REFS),'RECIPE_REF_SET')
 for role,row in found.items():
  check_ref(row['ref'],'required_recipe_'+role,MAX_FILE)
  if role=='v8_preserver':
   need(row['archive_member']=='proofs/v8-preservation/preserve_runtime99_source_package_v8_candidate.py','PRESERVER_SOURCE_ARCHIVE_MEMBER')
 return found

def check_package_caps(member_count,raw_bytes,archive_bytes):
 need(type(member_count) is int and 0<member_count<=MAX_MEMBERS,'PACKAGE_MEMBER_CAP')
 need(type(raw_bytes) is int and 0<=raw_bytes<=MAX_RAW,'PACKAGE_RAW_CAP')
 need(type(archive_bytes) is int and 0<=archive_bytes<=MAX_ARCHIVE,'PACKAGE_COMPRESSED_CAP')

def available_bytes(root):
 statv=os.statvfs(root)
 return statv.f_bavail*statv.f_frsize

def check_prepare_headroom(free_bytes,archive_bytes):
 need(type(free_bytes) is int and free_bytes>=0 and type(archive_bytes) is int and archive_bytes>=0,'PREPARE_HEADROOM_INPUT')
 need(free_bytes>=MIN_FREE_BYTES+archive_bytes+FREE_MARGIN_BYTES,'PREPARE_HEADROOM')

def _append_write_event(journal,event):
 raw=(json.dumps(event,sort_keys=True,separators=(',',':'))+'\n').encode()
 with journal.open('ab') as stream:
  stream.write(raw); stream.flush(); os.fsync(stream.fileno())

def _write_one_output(out,name,body):
 need(isinstance(name,str) and name==PurePosixPath(name).name and name not in ('','.','..'),'OUTPUT_NAME_INVALID')
 path=out/name
 with path.open('xb') as stream:
  view=memoryview(body)
  for start in range(0,len(view),1024*1024): stream.write(view[start:start+1024*1024])
  stream.flush(); os.fsync(stream.fileno())
 return {'name':name,'bytes':len(body),'sha256':sha(body)}

def _observe_partial_outputs(out,outputs):
 observed=[]
 for name,body in outputs:
  path=out/name
  try:
   st=path.lstat()
  except FileNotFoundError:
   observed.append({'name':name,'state':'ABSENT'}); continue
  if stat.S_ISLNK(st.st_mode) or not stat.S_ISREG(st.st_mode):
   observed.append({'name':name,'state':'UNSAFE_TYPE','mode':st.st_mode}); continue
  h=hashlib.sha256(); count=0
  with path.open('rb') as stream:
   while True:
    chunk=stream.read(1024*1024)
    if not chunk: break
    count+=len(chunk); h.update(chunk)
  observed.append({'name':name,'state':'COMPLETE' if count==len(body) and h.hexdigest()==sha(body) else 'PARTIAL_OR_MISMATCH','bytes':count,'sha256':h.hexdigest()})
 return observed

def _verify_output_parent(root,rel):
 rel=safe_rel(rel); path=root
 for part in PurePosixPath(rel).parts[:-1]:
  path=path/part; st=path.lstat()
  need(stat.S_ISDIR(st.st_mode) and not stat.S_ISLNK(st.st_mode),'OUTPUT_PARENT_UNSAFE:'+part)

_PREPARE_STATE={'started':False,'output_dir_created':False,'journal_ref':None}
def write_package_outputs(root,outputs,input_ref,archive_ref,write_one=_write_one_output,free_bytes=None):
 root=root.resolve(strict=True); out=root/OUTPUT_REL; journal=root/WRITE_JOURNAL_REL
 _PREPARE_STATE.update({'started':False,'output_dir_created':False,'journal_ref':None})
 _verify_output_parent(root,OUTPUT_REL); _verify_output_parent(root,WRITE_JOURNAL_REL)
 need(not out.exists() and not out.is_symlink(),'OUTPUT_ALREADY_EXISTS')
 need(not journal.exists() and not journal.is_symlink(),'OUTPUT_WRITE_JOURNAL_ALREADY_EXISTS')
 free=available_bytes(root) if free_bytes is None else free_bytes
 check_prepare_headroom(free,archive_ref['bytes'])
 journal.parent.mkdir(parents=True,exist_ok=True)
 started={'schema':'runtime99-source-delta-v8-package-write-v1','status':'STARTED',
  'input_manifest_ref':input_ref,'archive_ref':archive_ref,'output_rel':OUTPUT_REL,
  'free_bytes_before':free,'required_free_bytes':MIN_FREE_BYTES+archive_ref['bytes']+FREE_MARGIN_BYTES,
  'output_intents':[{'name':name,'bytes':len(body),'sha256':sha(body)} for name,body in outputs],
  'network_used':False,'campaign_admission':False,'deployment_authorized':False}
 with journal.open('xb') as stream:
  stream.write((json.dumps(started,sort_keys=True,separators=(',',':'))+'\n').encode()); stream.flush(); os.fsync(stream.fileno())
 _PREPARE_STATE.update({'started':True,'output_dir_created':False,'journal_ref':{'path':WRITE_JOURNAL_REL,'bytes':journal.stat().st_size,'sha256':sha(journal.read_bytes())}})
 try:
  out.mkdir(parents=False,exist_ok=False); _PREPARE_STATE['output_dir_created']=True
  fd=os.open(out.parent,os.O_RDONLY); os.fsync(fd); os.close(fd)
  _append_write_event(journal,{'status':'OUTPUT_DIRECTORY_CREATED','output_rel':OUTPUT_REL})
  written=[]
  for name,body in outputs:
   _append_write_event(journal,{'status':'OUTPUT_INTENT','name':name,'bytes':len(body),'sha256':sha(body)})
   row=write_one(out,name,body); written.append(row)
   _append_write_event(journal,{'status':'OUTPUT_WRITTEN','output':row})
  fd=os.open(out,os.O_RDONLY); os.fsync(fd); os.close(fd)
  final={'schema':'runtime99-source-delta-v8-package-write-v1','status':'SUCCEEDED',
   'output_rel':OUTPUT_REL,'outputs':written,'files_written':True,'partial_output_state':False,
   'network_used':False,'campaign_admission':False,'deployment_authorized':False}
  _append_write_event(journal,final)
  return {'files_written':True,'partial_output_state':False,'output':OUTPUT_REL,
   'write_journal_ref':{'path':WRITE_JOURNAL_REL,'bytes':journal.stat().st_size,'sha256':sha(journal.read_bytes())},
   'write_status':'SUCCEEDED'}
 except BaseException as exc:
  partial=_observe_partial_outputs(out,outputs) if out.exists() else []
  failure={'schema':'runtime99-source-delta-v8-package-write-v1','status':'FAILED_PARTIAL_OUTPUT_STATE',
   'output_rel':OUTPUT_REL,'error_type':type(exc).__name__,'error':str(exc),
   'files_written':None if _PREPARE_STATE['output_dir_created'] else False,
   'partial_output_state':_PREPARE_STATE['output_dir_created'],'outputs':partial,
   'automatic_cleanup_performed':False,'automatic_retry_performed':False,
   'network_used':False,'campaign_admission':False,'deployment_authorized':False}
  try: _append_write_event(journal,failure)
  except BaseException: pass
  return {'files_written':failure['files_written'],'partial_output_state':failure['partial_output_state'],
   'output':OUTPUT_REL if _PREPARE_STATE['output_dir_created'] else None,
   'write_journal_ref':{'path':WRITE_JOURNAL_REL,'bytes':journal.stat().st_size,'sha256':sha(journal.read_bytes())} if journal.exists() else None,
   'write_status':failure['status'],'error_type':failure['error_type'],'error':failure['error'],'outputs':partial}
def ast_constant(body,name):
 for node in ast.parse(body.decode('utf-8')).body:
  if isinstance(node,(ast.Assign,ast.AnnAssign)):
   targets=node.targets if isinstance(node,ast.Assign) else [node.target]
   if any(isinstance(t,ast.Name) and t.id==name for t in targets): return ast.literal_eval(node.value)
 raise V8Error('SOURCE_CONSTANT_MISSING:'+name)
def obj(body,label):
 try: result=json.loads(body)
 except (UnicodeDecodeError,json.JSONDecodeError): raise V8Error('JSON_INVALID:'+label) from None
 need(isinstance(result,dict),'JSON_NOT_OBJECT:'+label); return result
def verify_transition_pair(source,review,refs,contract,patch,paths):
 need(source.get('schema')=='runtime99-controller-source-transition-candidate-v2' and source.get('status')=='RUNTIME99_CONTROLLER_SOURCE_TRANSITION_CANDIDATE_V2_NOT_ADMISSION' and source.get('source_contract_ref')==refs['source_contract_ref'] and source.get('source_patch_map')==patch and source.get('source_patch_paths')==paths and source.get('runtime_parent')==contract.get('parent_runtime') and source.get('controller_source_parent')==contract.get('controller_source_parent') and source.get('successor_freeze_ref')==refs['source_freeze_ref'] and source.get('successor_build_ref')==refs['build_candidate_ref'],'SOURCE_CANDIDATE_CONTRACT_BINDING')
 need(review.get('schema')=='native-readiness-epoch-source-review-v2' and review.get('status')=='ROOT_REVIEWED_NATIVE_READINESS_SOURCE_TRANSITION_V2' and review.get('candidate_ref')==refs['source_candidate_ref'] and review.get('source_contract_ref')==refs['source_contract_ref'] and review.get('runtime_parent')==contract.get('parent_runtime') and review.get('controller_source_parent')==contract.get('controller_source_parent') and review.get('successor_freeze_ref')==refs['source_freeze_ref'] and review.get('successor_build_ref')==refs['build_candidate_ref'],'SOURCE_REVIEW_BINDING')
def verify_publication_chain(terminal,result,pubreview,pubmanifest,strict,refs,root=CAP):
 status='RUNTIME99_CONTROLLER_REKEY_PUBLISHED_NOT_FRESH_NATIVE_BUILD'
 need(terminal.get('operation')=='runtime99-native-build-rekey-v4' and terminal.get('status')=='SUCCEEDED' and terminal.get('exit_code')==0 and result.get('status')==status and terminal.get('result',{}).get('status')==status and pubreview.get('reviewed_by')=='root','PUBLICATION_TERMINAL')
 need(pubmanifest.get('schema')=='runtime99-build-rekey-v4-input-ref-manifest-v1' and pubmanifest.get('status')=='ROOT_REVIEWED_RUNTIME99_BUILD_REKEY_V4_INPUT_REFS' and pubmanifest.get('reviewed_by')=='root','PUBLICATION_INPUT_MANIFEST_STATE')
 for flag in ('campaign_admission','deployment_authorized','dispatch_authorized','query_invoked','reserve_opened'):
  need(pubmanifest.get(flag) is False,'PUBLICATION_INPUT_FALSE_FLAG:'+flag)
 successor=pubmanifest.get('successor',{})
 need(successor=={'build_candidate':refs['build_candidate_ref'],'source_candidate':refs['source_candidate_ref'],'source_contract':refs['source_contract_ref'],'source_freeze':refs['source_freeze_ref'],'source_review':refs['source_review_ref'],'strict_source_result':refs['strict_result_ref']},'PUBLICATION_INPUT_SUCCESSOR_REFS')
 need(result.get('source_transition')==strict and result.get('source_transition',{}).get('status')=='QUALIFIED_NATIVE_RUNTIME99_CONTROLLER_SOURCE_TRANSITION','PUBLICATION_STRICT_TRANSITION_BINDING')
 for field,refkey in (('source_contract_ref','source_contract_ref'),('source_candidate_ref','source_candidate_ref'),('source_transition_review_ref','source_review_ref'),('successor_build_ref','build_candidate_ref'),('input_manifest_ref','publication_input_manifest_ref'),('publisher_ref','publication_source_ref')):
  need(result.get(field)==refs[refkey],'PUBLICATION_RESULT_REF:'+field)
 for field,refkey in (('source_contract_ref','source_contract_ref'),('source_candidate_ref','source_candidate_ref'),('source_transition_review_ref','source_review_ref'),('source_freeze_ref','source_freeze_ref'),('strict_source_result_ref','strict_result_ref'),('build_candidate_ref','build_candidate_ref'),('input_manifest_ref','publication_input_manifest_ref'),('publisher_ref','publication_source_ref')):
  need(pubreview.get(field)==refs[refkey],'PUBLICATION_ROOT_REVIEW_REF:'+field)
 need(pubreview.get('schema')=='runtime99-native-preserving-build-rekey-publication-v4' and pubreview.get('status')=='ROOT_REVIEWED_RUNTIME99_NATIVE_PRESERVING_BUILD_REKEY_WITH_V6_PREDECESSOR_CLOSURE' and pubreview.get('strict_gate_status')=='QUALIFIED_NATIVE_RUNTIME99_CONTROLLER_SOURCE_TRANSITION','PUBLICATION_ROOT_REVIEW_STATUS')
 need(pubreview.get('successor_source_freeze_sha256')==refs['source_freeze_ref']['sha256'] and pubreview.get('successor_build_manifest_sha256')==refs['build_candidate_ref']['sha256'] and pubreview.get('actual_preflight_ref')==refs['publication_preflight_ref'],'PUBLICATION_ROOT_REVIEW_SUCCESSOR')
 predecessor=pubreview.get('canonical_predecessor_build_ref',{}); snapshot=refs['controller_source_build_snapshot_ref']
 need(predecessor.get('path')=='evidence/build/manifest.json' and predecessor.get('bytes')==snapshot.get('bytes') and predecessor.get('sha256')==snapshot.get('sha256'),'PUBLICATION_CANONICAL_PREDECESSOR')
 argv=terminal.get('argv'); need(isinstance(argv,list) and len(argv)>=2 and Path(argv[1]).resolve()==(root/refs['publication_source_ref']['path']).resolve(),'PUBLICATION_TERMINAL_EXECUTABLE')
 def argv_value(flag):
  hits=[i for i,v in enumerate(argv) if v==flag]; need(len(hits)==1 and hits[0]+1<len(argv),'PUBLICATION_TERMINAL_ARG:'+flag); return argv[hits[0]+1]
 need(argv_value('--input-ref-manifest')==refs['publication_input_manifest_ref']['path'] and argv_value('--input-ref-manifest-sha256')==refs['publication_input_manifest_ref']['sha256'] and argv_value('--decision')==refs['publication_review_ref']['path'],'PUBLICATION_TERMINAL_ARGS')
 outputs=terminal.get('outputs'); need(isinstance(outputs,list),'PUBLICATION_TERMINAL_OUTPUTS')
 output_by_path={row.get('path'):row for row in outputs if isinstance(row,dict)}
 need(len(output_by_path)==len(outputs),'PUBLICATION_TERMINAL_OUTPUT_DUPLICATE')
 for refkey in ('publication_result_ref','canonical_build_ref'):
  expected=refs[refkey]; actual=output_by_path.get(expected['path']); need(isinstance(actual,dict) and actual.get('bytes')==expected['bytes'] and actual.get('sha256')==expected['sha256'],'PUBLICATION_TERMINAL_OUTPUT:'+refkey)
 for flag in ('campaign_admission','deployment_authorized','dispatch_authorized','query_invoked','reserve_opened','fresh_native_build_performed','generation_index_created'):
  need(result.get(flag) is False and pubreview.get(flag) is False,'PUBLICATION_FALSE_FLAG:'+flag)
 return status
def verify_archive(archive,expected_rows,max_raw):
 expected={r['archive_member']:r for r in expected_rows}; need(len(expected)==len(expected_rows)<=MAX_MEMBERS,'ARCHIVE_EXPECTED_NAMES')
 seen=set(); raw_total=0
 with tarfile.open(fileobj=io.BytesIO(archive),mode='r:gz') as tf:
  infos=tf.getmembers(); need(len(infos)==len(expected_rows),'ARCHIVE_MEMBER_COUNT')
  for info in infos:
   name=safe_rel(info.name); need(name not in seen and name in expected and info.isfile() and not info.issym() and not info.islnk() and not info.isdev() and 0<=info.size<=MAX_FILE,'ARCHIVE_TYPE_NAME:'+name)
   seen.add(name); row=expected[name]; need(info.size==row['bytes'] and info.mode==row['mode'],'ARCHIVE_SIZE_MODE:'+name)
   stream=tf.extractfile(info); need(stream is not None,'ARCHIVE_STREAM:'+name); h=hashlib.sha256(); count=0
   while True:
    chunk=stream.read(1024*1024)
    if not chunk: break
    count+=len(chunk); raw_total+=len(chunk); need(count<=MAX_FILE and raw_total<=max_raw,'ARCHIVE_RAW_CAP'); h.update(chunk)
   need(count==row['bytes'] and h.hexdigest()==row['sha256'],'ARCHIVE_HASH:'+name)
 need(seen==set(expected),'ARCHIVE_MEMBER_SET'); return raw_total
def v6_parent():
 ar,archive,_=actual_ref(V6_ARCHIVE_REL,MAX_ARCHIVE); mr,mraw,_=actual_ref(V6_MANIFEST_REL,MAX_JSON); au,araw,_=actual_ref(V6_AUDIT_REL,MAX_JSON); dr,draw,_=actual_ref(V6_DESCRIPTOR_REL,MAX_JSON); cr,craw,_=actual_ref(V6_CLOSURE_REL,MAX_JSON); xr,xraw,_=actual_ref(V6_ACTUAL_AUDIT_REL,MAX_JSON); review_ref,rraw,_=actual_ref(V6_REVIEW_REL,MAX_JSON); ur,uraw,_=actual_ref(V6_UPLOADER_REL,MAX_FILE)
 need(ar=={'path':V6_ARCHIVE_REL,'bytes':V6_ARCHIVE_BYTES,'sha256':V6_ARCHIVE_SHA},'V6_ARCHIVE_PIN')
 need(mr['sha256']==V6_MANIFEST_SHA and au['sha256']==V6_AUDIT_SHA and dr['sha256']==V6_DESCRIPTOR_SHA and cr['sha256']==V6_CLOSURE_SHA and xr['sha256']==V6_ACTUAL_AUDIT_SHA and review_ref['sha256']==V6_REVIEW_SHA and ur['sha256']==V6_UPLOADER_SHA,'V6_CONTROL_PIN')
 manifest=obj(mraw,V6_MANIFEST_REL); audit=obj(araw,V6_AUDIT_REL); closure=obj(craw,V6_CLOSURE_REL); actual=obj(xraw,V6_ACTUAL_AUDIT_REL); review=obj(rraw,V6_REVIEW_REL)
 need(manifest.get('schema')=='runtime99-source-delta-v6-manifest-v1' and manifest.get('status')=='LOCAL_ONLY_UNPUBLISHED_CANDIDATE_NOT_ADMISSION' and manifest.get('member_count')==V6_MEMBER_COUNT and manifest.get('raw_bytes')==V6_RAW_BYTES and manifest.get('archive',{}).get('sha256')==V6_ARCHIVE_SHA,'V6_MANIFEST_STATE')
 need(audit.get('status')=='ALL_ARCHIVE_MEMBERS_HASHED_MODE_AND_TYPE_VERIFIED' and audit.get('archive',{}).get('sha256')==V6_ARCHIVE_SHA and audit.get('member_count')==V6_MEMBER_COUNT and len(audit.get('members',[]))==V6_MEMBER_COUNT and audit.get('raw_bytes')==V6_RAW_BYTES,'V6_LOCAL_AUDIT_STATE')
 need(closure.get('schema')=='runtime99-source-package-v6-remote-closure-candidate-v1' and closure.get('status')=='V6_SOURCE_PACKAGE_AND_SIX_OBJECTS_FULL_GET_VERIFIED_NOT_FULL_QUALIFICATION','V6_CLOSURE_STATE')
 for flag in FALSE_FLAGS:
  if flag in closure: need(closure[flag] is False,'V6_CLOSURE_AUTHORITY:'+flag)
 src=closure.get('source_archive',{}); members=src.get('member_audit',{}).get('members',[])
 need(src.get('full_get_sha256_verified') is True and src.get('bytes')==V6_ARCHIVE_BYTES and src.get('sha256')==V6_ARCHIVE_SHA and src.get('member_audit',{}).get('member_count')==V6_MEMBER_COUNT and src.get('member_audit',{}).get('raw_bytes')==V6_RAW_BYTES and len(members)==V6_MEMBER_COUNT and all(x.get('verified') is True for x in members),'V6_REMOTE_MEMBER_CLOSURE')
 need(actual.get('status')=='ACTUAL_V6_ARCHIVE_AND_NESTED_CLOSURE_VERIFIED' and actual.get('archive',{}).get('sha256')==V6_ARCHIVE_SHA and actual.get('outer_member_count')==V6_MEMBER_COUNT and actual.get('outer_raw_bytes')==V6_RAW_BYTES,'V6_INDEPENDENT_AUDIT')
 approved=review.get('approved_object_refs',[])
 need(review.get('status')=='ROOT_APPROVED_RUNTIME99_V6_SOURCE_PACKAGE_S3_PRESERVATION_ONLY' and any(x.get('path')==V6_ARCHIVE_REL and x.get('bytes')==V6_ARCHIVE_BYTES and x.get('sha256')==V6_ARCHIVE_SHA for x in approved if isinstance(x,dict)),'V6_ROOT_REVIEW')
 # Both local audit and independently full-GET-verified closure must enumerate the exact same members.
 rows=audit['members']; remote={x['archive_member']:x for x in members}; need(len(remote)==V6_MEMBER_COUNT,'V6_REMOTE_MEMBER_DUPLICATE')
 for row in rows:
  r=remote.get(row.get('archive_member')); need(r and all(r.get(k)==row.get(k) for k in ('bytes','mode','sha256')) and r.get('verified') is True,'V6_LOCAL_REMOTE_MEMBER_JOIN:'+str(row.get('archive_member')))
 raw_size=verify_archive(archive,rows,MAX_RAW); need(raw_size==V6_RAW_BYTES,'V6_ARCHIVE_RAW_TOTAL')
 with tarfile.open(fileobj=io.BytesIO(archive),mode='r:gz') as tf:
  outer={x.name:x for x in tf.getmembers()}
  base_name='proofs/v5-base/runtime99-source-delta-v5.tar.gz'
  need(base_name in outer,'V6_V5_NESTED_PARENT_MISSING')
  nested=tf.extractfile(outer[base_name]).read()
  need(len(nested)==27230756 and sha(nested)=='ed066900429dfe43da844c24f31451da18626d441071b4598589b3fc4b32fb00','V6_V5_NESTED_PARENT_IDENTITY')
  v5_closure_member='proofs/v5-base/remote-closure-v6.json'; need(v5_closure_member in outer,'V5_CLOSURE_BODY_MISSING')
  v5_body=tf.extractfile(outer[v5_closure_member]).read(); v5ref=closure.get('parent_v5_closure_ref',{})
  need(len(v5_body)==v5ref.get('bytes') and sha(v5_body)==v5ref.get('sha256'),'V5_CLOSURE_BODY_BINDING')
  v5=obj(v5_body,'inherited-v5-closure'); v5src=v5.get('source_archive',{})
  need(v5.get('status')=='V5_SOURCE_PACKAGE_AND_SIX_OBJECTS_FULL_GET_VERIFIED_NOT_FULL_QUALIFICATION' and v5src.get('full_get_sha256_verified') is True and v5src.get('sha256')=='ed066900429dfe43da844c24f31451da18626d441071b4598589b3fc4b32fb00' and v5src.get('member_audit',{}).get('member_count')==76 and len(v5.get('objects',[]))==6,'V5_INHERITED_FULL_GET_CHAIN')
  freeze_body=tf.extractfile(outer['controls/evidence/source/freeze.json']).read(); build_body=tf.extractfile(outer['controls/evidence/build/manifest.json']).read()
  need(sha(freeze_body)=='c0c072092a217efc6bf4edbcf8cbc90fcc6d0f4d18358edf190321114ae66e4c' and sha(build_body)=='38aa24566e350c42ff88837f3419070cc0ab6c65f3adaf0ad7af179b8534ed0a','V6_C0_PARENT_CONTROLS')
  parent_manifest=obj(build_body,'V6_C0_PARENT_BUILD')
  need(parent_manifest.get('package_sha256')=='abb21034d154c6129e7dd73bfd63cc4e29f4f91759c0ac7245ac3daa375d1aad' and parent_manifest.get('telemetry_layer_sha256')=='eba0ae73fd2ec7a82d466fab5e705ae3e3a6ec94d5fdda2e679349fffe00224a','V6_PARENT_NATIVE_ARTIFACTS')
 need(len(closure.get('objects',[]))==6 and closure.get('request_counts',{}).get('complete_get_attempts')==6 and closure.get('request_counts',{}).get('conditional_put_attempts')==6,'V6_OBJECT_COUNTS')
 for i,o in enumerate(closure['objects']):
  g=o.get('get',{}); need(o.get('status')=='FULL_GET_SHA256_VERIFIED' and g.get('http_status')==200 and g.get('body_bytes')==o.get('bytes') and g.get('body_sha256')==o.get('sha256'),'V6_FULL_GET:'+str(i))
 need(closure['objects'][0].get('sha256')==V6_ARCHIVE_SHA and closure['objects'][0].get('bytes')==V6_ARCHIVE_BYTES,'V6_ARCHIVE_OBJECT_JOIN')
 sidecars=[]
 for i,o in enumerate(closure['objects'][1:],1):
  rr,body,mode=actual_ref(o['path'],MAX_FILE); need(rr['bytes']==o['bytes'] and rr['sha256']==o['sha256'],'V6_SIDECAR_BODY:'+str(i)); sidecars.append((i,rr,body,mode))
 return {'archive_ref':ar,'archive':archive,'manifest_ref':mr,'audit_ref':au,'descriptor_ref':dr,'closure_ref':cr,'actual_audit_ref':xr,'review_ref':review_ref,'uploader_ref':ur,'sidecars':sidecars,'members':rows,'objects':closure['objects'],'raw_bytes':raw_size,'parent_freeze_body':freeze_body,'parent_build_body':build_body}
def plan_future(input_rel,input_sha,prepare=False):
 need(input_rel.startswith(INPUT_PREFIX),'INPUT_PATH')
 base=v6_parent(); raw,mode=read_file(input_rel,MAX_JSON); need(sha(raw)==input_sha,'INPUT_SHA'); inp=obj(raw,input_rel)
 need(inp.get('schema')=='runtime99-source-delta-v8-input-manifest-v1' and inp.get('status')=='ROOT_REVIEWED_RUNTIME99_SOURCE_DELTA_V8_INPUTS' and inp.get('reviewed_by')=='root' and inp.get('campaign_id')=='lambda-granular-v3-capture-r10','ROOT_INPUT_STATE')
 for flag in FALSE_FLAGS:
  if flag in inp: need(inp[flag] is False,'INPUT_AUTHORITY:'+flag)
 need(inp.get('parent_v6_archive_ref')==base['archive_ref'] and inp.get('parent_v6_closure_ref')==base['closure_ref'] and inp.get('parent_v6_actual_audit_ref')==base['actual_audit_ref'],'V6_PARENT_INPUT_BINDING')
 required=('controller_source_freeze_snapshot_ref','controller_source_build_snapshot_ref','active_runtime_index_ref','source_contract_ref','source_candidate_ref','source_review_ref','strict_result_ref','source_freeze_ref','build_candidate_ref','canonical_build_ref','publication_review_ref','publication_terminal_ref','publication_result_ref','publication_input_manifest_ref','publication_source_ref','publication_preflight_ref','graph_pack_descriptor_ref','graph_pack_root_decision_ref')
 refs={}; bodies={}; modes={}
 for key in required:
  refs[key],bodies[key],modes[key]=check_ref(inp.get(key),key,MAX_FILE)
 contract=obj(bodies['source_contract_ref'],'source-contract'); source=obj(bodies['source_candidate_ref'],'source-candidate'); review=obj(bodies['source_review_ref'],'source-review'); strict=obj(bodies['strict_result_ref'],'strict-result')
 snapshots=contract.get('immutable_controller_source_parent_snapshots',{})
 need(refs['controller_source_freeze_snapshot_ref']==snapshots.get('source_freeze_ref') and refs['controller_source_build_snapshot_ref']==snapshots.get('build_manifest_ref'),'C0_SNAPSHOT_CONTRACT_BINDING')
 c0=contract.get('controller_source_parent',{})
 need(c0.get('source_freeze_ref',{}).get('sha256')=='c0c072092a217efc6bf4edbcf8cbc90fcc6d0f4d18358edf190321114ae66e4c' and c0.get('build_manifest_ref',{}).get('sha256')=='38aa24566e350c42ff88837f3419070cc0ab6c65f3adaf0ad7af179b8534ed0a' and sha(base['parent_freeze_body'])==c0['source_freeze_ref']['sha256'] and len(base['parent_freeze_body'])==c0['source_freeze_ref']['bytes'] and sha(base['parent_build_body'])==c0['build_manifest_ref']['sha256'] and len(base['parent_build_body'])==c0['build_manifest_ref']['bytes'],'C0_PARENT_BODY_BINDING')
 patch=contract.get('source_patch_map'); paths=contract.get('source_patch_paths')
 need(isinstance(paths,list) and paths==sorted(set(paths)) and len(paths)==25 and isinstance(patch,dict) and sorted(patch)==paths and set(paths)==set(contract.get('allowed_source_paths',[])),'EXACT_25_PATCH_MAP')
 need(contract.get('parent_runtime')==inp.get('active_runtime_parent') and source.get('runtime_parent')==inp.get('active_runtime_parent') and review.get('runtime_parent')==inp.get('active_runtime_parent'),'RUNTIME_PARENT_CONTRACT_BINDING')
 verify_transition_pair(source,review,refs,contract,patch,paths)
 binding=strict.get('binding',{}); need(strict.get('status')=='QUALIFIED_NATIVE_RUNTIME99_CONTROLLER_SOURCE_TRANSITION' and binding.get('source_contract_ref')==refs['source_contract_ref'] and binding.get('source_candidate_ref')==refs['source_candidate_ref'] and binding.get('source_review_ref')==refs['source_review_ref'] and binding.get('source_patch_paths')==paths and binding.get('successor')=={'source_freeze_sha256':refs['source_freeze_ref']['sha256'],'build_manifest_sha256':refs['build_candidate_ref']['sha256']},'STRICT_RESULT_BINDING')
 freeze=obj(bodies['source_freeze_ref'],'successor-freeze'); build=obj(bodies['build_candidate_ref'],'successor-build'); published_build=obj(bodies['canonical_build_ref'],'canonical-build'); parent_snapshot=obj(bodies['controller_source_build_snapshot_ref'],'C0-parent-build')
 need(published_build==build and build.get('source_freeze_sha256')==refs['source_freeze_ref']['sha256'],'PUBLISHED_BUILD_BINDING')
 need(all(parent_snapshot.get(k)==build.get(k) for k in NATIVE_FIELDS),'NATIVE_FIELDS_NOT_PRESERVED')
 native=inp.get('active_runtime_parent'); need(isinstance(native,dict),'ACTIVE_RUNTIME_PARENT_MISSING')
 idx=obj(bodies['active_runtime_index_ref'],'runtime-index'); gen=idx.get('generation',{})
 active_index_ref=refs['active_runtime_index_ref']
 need(active_index_ref==inp.get('active_runtime_index_ref'),'ACTIVE_RUNTIME_INPUT_INDEX_REF')
 verify_active_runtime_identity(native,active_index_ref,gen)
 freeze_rows={r['path']:{'bytes':r['bytes'],'sha256':r['sha256']} for r in freeze.get('artifacts',[]) if isinstance(r,dict) and isinstance(r.get('path'),str)}
 source_rows=inp.get('source_body_refs'); need(isinstance(source_rows,list) and len(source_rows)==25,'SOURCE_BODY_LIST')
 got={}
 for i,row in enumerate(source_rows):
  need(isinstance(row,dict) and set(row)=={'path','archive_member','ref'},'SOURCE_BODY_ROW:'+str(i))
  path=row['path']; need(path in patch and path not in got and row['archive_member']=='source-delta/v8/'+path,'SOURCE_BODY_PATH:'+str(path))
  ref,body,mode=check_ref(row['ref'],'source_'+path,MAX_FILE)
  expected=patch[path].get('after'); need(isinstance(expected,dict) and expected.get('bytes')==len(body) and expected.get('sha256')==sha(body),'SOURCE_PATCH_BODY:'+path)
  need(freeze_rows.get(path)=={'bytes':len(body),'sha256':sha(body)},'SOURCE_FREEZE_BODY:'+path)
  need(ref['path']==path,'SOURCE_BODY_ACTUAL_PATH:'+path)
  got[path]={'archive_member':row['archive_member'],'ref':ref,'mode':mode}
 need(set(got)==set(paths),'SOURCE_BODY_SET')
 terminal=obj(bodies['publication_terminal_ref'],'publication-terminal'); result=obj(bodies['publication_result_ref'],'publication-result'); pubreview=obj(bodies['publication_review_ref'],'publication-review'); pubmanifest=obj(bodies['publication_input_manifest_ref'],'publication-input-manifest')
 verify_publication_chain(terminal,result,pubreview,pubmanifest,strict,refs)
 packdesc=obj(bodies['graph_pack_descriptor_ref'],'graph-pack-descriptor')
 need(packdesc.get('status')=='Q_ONLY_PLANNED_NOT_INSTALLED' and packdesc.get('campaign_admission') is False and packdesc.get('deployment_authorized') is False and packdesc.get('canonical_writes_performed') is False,'GRAPH_PACK_STATE')
 graph_decision=obj(bodies['graph_pack_root_decision_ref'],'graph-pack-root-decision')
 need(packdesc.get('root_decision_ref')==refs['graph_pack_root_decision_ref'] and graph_decision.get('schema')=='runtime99-v8-controller-graph-pack-root-decision-v2' and graph_decision.get('status')=='ROOT_REVIEWED_Q_ONLY_GRAPH_PACK_EMISSION_V2' and graph_decision.get('manifest_ref') is not None and graph_decision.get('planned_target_paths') is not None,'GRAPH_PACK_DECISION_BINDING')
 graph_docs=inp.get('graph_pack_document_refs'); target_map=packdesc.get('planned_targets',{})
 need(isinstance(graph_docs,list) and len(graph_docs)==6 and isinstance(target_map,dict) and len(target_map)==6,'GRAPH_PACK_DOCUMENT_SET')
 graph_doc_rows=[]
 for i,row in enumerate(graph_docs):
  need(isinstance(row,dict) and set(row)=={'canonical_target_path','ref'},'GRAPH_PACK_DOCUMENT_ROW:'+str(i))
  target=row['canonical_target_path']; planned=next((v for v in target_map.values() if v.get('canonical_path')==target),None)
  need(planned is not None and target not in {x['canonical_target_path'] for x in graph_doc_rows},'GRAPH_PACK_TARGET:'+str(target))
  docref,docbody,docmode=check_ref(row['ref'],'graph_doc_'+str(i),MAX_FILE)
  need(docref['path']==planned.get('package_member') and docref['bytes']==planned.get('bytes') and docref['sha256']==planned.get('sha256'),'GRAPH_PACK_DOC_IDENTITY:'+str(target))
  graph_doc_rows.append({'canonical_target_path':target,'ref':docref,'mode':docmode,'body':docbody})
 doc_by_target={row['canonical_target_path']:obj(row['body'],'graph-doc') for row in graph_doc_rows}
 bridge_doc=doc_by_target.get('evidence/qualification/readiness-budget-epoch-v1/cell-cap-extension-three-cells-v1/controller-runtime99-bridge-candidate-v2/bridge-candidate-v2.json',{})
 bridge_review=doc_by_target.get('evidence/qualification/readiness-budget-epoch-v1/cell-cap-extension-three-cells-v1/controller-runtime99-bridge-candidate-v2/root-review-v2.json',{})
 bridge_activation=doc_by_target.get('evidence/qualification/readiness-budget-epoch-v1/cell-cap-extension-three-cells-v1/controller-runtime99-bridge-candidate-v2/activation-v2.json',{})
 cap_doc=doc_by_target.get('evidence/qualification/readiness-budget-epoch-v1/cell-cap-extension-three-cells-v1/candidate-v5.json',{})
 cap_review=doc_by_target.get('evidence/qualification/readiness-budget-epoch-v1/cell-cap-extension-three-cells-v1/root-review-v5.json',{})
 cap_activation=doc_by_target.get('evidence/qualification/readiness-budget-epoch-v1/cell-cap-extension-three-cells-v1/activation-v5.json',{})
 for document in graph_doc_rows:
  parsed=obj(document['body'],'graph-doc'); need(parsed.get('campaign_admission') is False and parsed.get('deployment_authorized') is False,'GRAPH_DOC_AUTHORITY')
 need(bridge_doc.get('schema')=='runtime99-controller-bridge-candidate-v2' and bridge_doc.get('status')=='RUNTIME99_CONTROLLER_SUCCESSOR_BRIDGE_CANDIDATE_V2_NOT_ACTIVE' and bridge_review.get('schema')=='runtime99-controller-bridge-root-review-v2' and bridge_review.get('status')=='ROOT_REVIEWED_RUNTIME99_CONTROLLER_SUCCESSOR_BRIDGE_V2' and bridge_activation.get('schema')=='runtime99-controller-bridge-activation-v2' and bridge_activation.get('status')=='ACTIVE_RUNTIME99_CONTROLLER_SUCCESSOR_BRIDGE_V2' and bridge_doc.get('source_package_closure_ref')==base['closure_ref'] and bridge_doc.get('source_package_closure_review_ref')==base['review_ref'] and bridge_review.get('source_package_closure_ref')==base['closure_ref'] and bridge_review.get('source_package_closure_review_ref')==base['review_ref'],'BRIDGE_DOC_SCHEMA_AND_V6_CLOSURE')
 need(cap_doc.get('schema')=='readiness-cell-cap-extension-three-cell-candidate-v5' and cap_doc.get('status')=='OWNER_APPROVED_ROOT_REVIEW_PENDING' and cap_review.get('schema')=='readiness-cell-cap-extension-three-cell-root-review-v5' and cap_review.get('status')=='ROOT_REVIEWED_READINESS_THREE_CELL_CAP_EXTENSION_V5' and cap_activation.get('schema')=='readiness-cell-cap-extension-three-cell-activation-v5' and cap_activation.get('status')=='ACTIVE_FOR_THREE_CELL_CAP_EXTENSION_V5' and cap_doc.get('source_package_closure_ref')==base['closure_ref'] and cap_doc.get('source_package_closure_review_ref')==base['review_ref'] and cap_review.get('source_package_closure_ref')==base['closure_ref'] and cap_review.get('source_package_closure_review_ref')==base['review_ref'],'CAP_DOC_SCHEMA_AND_V6_CLOSURE')
 source_cap={row['path']:row for row in source_rows}.get('python/readiness_cell_cap_extension.py'); need(source_cap is not None and cap_doc.get('source_pins')==ast_constant(check_ref(source_cap['ref'],'source_cap_module',MAX_FILE)[1],'TRI_EXPECTED_SOURCE_PINS') and cap_doc.get('scope')==ast_constant(check_ref(source_cap['ref'],'source_cap_module_scope',MAX_FILE)[1],'TRI_EXPECTED_SCOPE'),'CAP_DOC_SOURCE_BINDING')
 # Hashes in the proposed cap's bridge pointers must resolve to the actual staged Q doc bytes.
 proposed_bridge_refs=cap_doc.get('runtime99_bridge_refs',{})
 expected_bridge_refs={}
 for role,target in [('candidate_ref',BRIDGE+'/bridge-candidate-v2.json'),('root_review_ref',BRIDGE+'/root-review-v2.json'),('activation_ref',BRIDGE+'/activation-v2.json')]:
  row=next((x for x in graph_doc_rows if x['canonical_target_path']==target),None); need(row is not None,'BRIDGE_DOC_MISSING:'+role); expected_bridge_refs[role]={'path':target,'bytes':len(row['body']),'sha256':sha(row['body'])}
 need(proposed_bridge_refs==expected_bridge_refs and bridge_review.get('candidate_ref')==expected_bridge_refs['candidate_ref'] and bridge_activation.get('candidate_ref')==expected_bridge_refs['candidate_ref'] and bridge_activation.get('root_review_ref')==expected_bridge_refs['root_review_ref'] and cap_review.get('runtime99_bridge_refs')==expected_bridge_refs and cap_activation.get('runtime99_bridge_refs')==expected_bridge_refs,'CAP_BRIDGE_DOC_BINDING')
 evidence=inp.get('additional_evidence_refs'); required_recipe_refs=validate_required_recipe_refs(evidence)
 native_rows=inp.get('native_artifact_refs'); native_artifacts=verify_native_artifact_refs(CAP,published_build,native_rows)
 actual_native=pubreview.get('actual_native_artifacts'); need(isinstance(actual_native,list) and len(actual_native)==5 and result.get('actual_native_artifacts')==actual_native,'PUBLICATION_ACTUAL_NATIVE_ARTIFACTS')
 for role,row,actual in zip(NATIVE_ARTIFACT_ROLES,native_artifacts,actual_native,strict=True):
  ref=row['ref']; need(isinstance(actual,dict) and actual.get('role')==role and actual.get('path')==ref['path'] and actual.get('bytes')==ref['bytes'] and actual.get('sha256')==ref['sha256'] and actual.get('mode')==row['mode'],'PUBLICATION_NATIVE_ARTIFACT:'+role)
 # Every actual future ref and source row is carried once as package content.
 plan=[]; names=set()
 def add(member,refrow,kind):
  member=safe_rel(member); need(len(member.encode())<=99 and member not in names,'MEMBER_DUPLICATE_OR_NAME:'+member)
  r,body,mode=check_ref(refrow,'member:'+member,MAX_FILE); names.add(member)
  plan.append({'archive_member':member,'source_ref':r,'bytes':len(body),'sha256':sha(body),'mode':mode,'body':body,'kind':kind})
 input_ref={'path':input_rel,'bytes':len(raw),'sha256':sha(raw)}
 add('controls/package-input-manifest.json',input_ref,'root-reviewed-input')
 add('proofs/v6-base/runtime99-source-delta-v6.tar.gz',base['archive_ref'],'verified-nested-parent-v6')
 fixed=(('manifest.json',base['manifest_ref']),('local-audit.json',base['audit_ref']),('descriptor.json',base['descriptor_ref']),('remote-closure.json',base['closure_ref']),('independent-actual-audit.json',base['actual_audit_ref']),('root-preservation-review.json',base['review_ref']),('uploader-source.py',base['uploader_ref']))
 for name,r in fixed: add('proofs/v6-base/'+name,r,'v6-closure-proof')
 for i,r,body,mode in base['sidecars']: add(f'proofs/v6-base/readback-sidecar-{i:02d}.bin',r,'v6-full-get-sidecar')
 controls=(('controls/evidence/source/freeze.json',refs['source_freeze_ref']),('controls/evidence/build/manifest.json',refs['canonical_build_ref']),('controls/published-build-candidate.json',refs['build_candidate_ref']))
 for name,r in controls: add(name,r,'successor-control')
 proof_names={'controller_source_freeze_snapshot_ref':'proofs/controller-parent/c0-source-freeze-snapshot.json',
  'controller_source_build_snapshot_ref':'proofs/controller-parent/c0-source-build-snapshot.json',
  'active_runtime_index_ref':'proofs/runtime-parent/deployment-index.json','source_contract_ref':'proofs/successor/source-contract.json',
  'source_candidate_ref':'proofs/successor/source-candidate.json','source_review_ref':'proofs/successor/source-review.json',
  'strict_result_ref':'proofs/successor/strict-source-result.json','build_candidate_ref':'proofs/successor/build-candidate.json',
  'publication_review_ref':'proofs/successor/publication-review.json','publication_terminal_ref':'proofs/successor/publication-terminal.json',
  'publication_result_ref':'proofs/successor/publication-result.json','publication_input_manifest_ref':'proofs/successor/publication-input-manifest.json',
  'publication_source_ref':'proofs/successor/publication-source.py','publication_preflight_ref':'proofs/successor/publication-preflight.json',
  'graph_pack_descriptor_ref':'proofs/graph-pack/descriptor.json','graph_pack_root_decision_ref':'proofs/graph-pack/root-decision.json'}
 for k,name in proof_names.items():
  if k in ('controller_source_freeze_snapshot_ref','controller_source_build_snapshot_ref'):
   continue  # Exact C0 bodies are already carried in the nested V6 archive controls.
  add(name,refs[k],'successor-proof')
 for i,row in enumerate(graph_doc_rows,1): add(f"proofs/graph-pack/document-{i:02d}.json",row['ref'],'root-reviewed-q-only-graph-doc')
 for row in source_rows: add(row['archive_member'],row['ref'],'actual-current-source-body')
 for row in native_artifacts:
  add(row['archive_member'],row['ref'],'published-native-artifact:'+row['role'])
 for i,row in enumerate(evidence):
  need(isinstance(row,dict) and set(row)=={'archive_member','ref','kind'} and isinstance(row.get('kind'),str) and row['kind'],'ADDITIONAL_EVIDENCE_ROW:'+str(i))
  need(row['ref'].get('sha256')!=base['archive_ref']['sha256'],'V6_ARCHIVE_MUST_OCCUR_ONCE')
  add(row['archive_member'],row['ref'],'additional:'+row['kind'])
 need(sum(1 for x in plan if x['sha256']==V6_ARCHIVE_SHA)==1 and sum(1 for x in plan if x['archive_member']=='proofs/v6-base/runtime99-source-delta-v6.tar.gz')==1,'V6_ARCHIVE_DEDUP')
 raw_total=sum(x['bytes'] for x in plan); need(len(plan)<=MAX_MEMBERS and raw_total<=MAX_RAW,'PACKAGE_CAPS')
 tar_io=io.BytesIO()
 with tarfile.open(fileobj=tar_io,mode='w',format=tarfile.USTAR_FORMAT) as tf:
  for row in sorted(plan,key=lambda x:x['archive_member']):
   info=tarfile.TarInfo(row['archive_member']); info.size=row['bytes']; info.mode=row['mode']&0o777; info.mtime=0; info.uid=info.gid=0; info.uname=info.gname=''; tf.addfile(info,io.BytesIO(row['body']))
 archive=gzip.compress(tar_io.getvalue(),compresslevel=9,mtime=0); check_package_caps(len(plan),raw_total,len(archive))
 verified=verify_archive(archive,plan,MAX_RAW); need(verified==raw_total,'ARCHIVE_RAW_TOTAL')
 archive_ref={'path':'runtime99-source-delta-v8-candidate.tar.gz','bytes':len(archive),'sha256':sha(archive)}
 members=[{k:r[k] for k in ('archive_member','bytes','sha256','mode')}|{'kind':r['kind']} for r in sorted(plan,key=lambda x:x['archive_member'])]
 audit={'schema':'runtime99-source-delta-v8-local-audit-v1','status':'ALL_V8_OUTER_MEMBERS_HASHED_MODE_AND_TYPE_VERIFIED',
  'archive':archive_ref,'member_count':len(plan),'raw_bytes':raw_total,'nested_v6':{'bytes':base['archive_ref']['bytes'],'sha256':base['archive_ref']['sha256'],'remote_full_get_verified':True,'member_count':V6_MEMBER_COUNT},'native_artifacts':[{'role':r['role'],'archive_member':r['archive_member'],'source_ref':r['ref'],'mode':r['mode']} for r in native_artifacts],'members':members}
 audit_raw=canonical(audit)
 manifest_out={'schema':'runtime99-source-delta-v8-manifest-v1','status':'LOCAL_ONLY_UNPUBLISHED_CANDIDATE_NOT_ADMISSION',
  'campaign_id':'lambda-granular-v3-capture-r10','schema_version':8,'input_manifest_ref':input_ref,
  'parent_v6_archive_ref':base['archive_ref'],'parent_v6_closure_ref':base['closure_ref'],'parent_v6_member_count':V6_MEMBER_COUNT,
  'controller_source_parent':contract.get('controller_source_parent'),'active_runtime_parent':native,
  'successor_source_freeze_ref':refs['source_freeze_ref'],'successor_build_candidate_ref':refs['build_candidate_ref'],
  'source_patch_paths':paths,'source_body_count':len(source_rows),'native_artifact_refs':[{'role':r['role'],'archive_member':r['archive_member'],'ref':r['ref'],'mode':r['mode']} for r in native_artifacts],'archive':archive_ref,'member_count':len(plan),'raw_bytes':raw_total,
  'local_audit_sha256':sha(audit_raw),'campaign_admission':False,'deployment_authorized':False,'dispatch_authorized':False,
  'full_qualification_claim':False,'query_invoked':False,'lambda_invoked':False,'reserve_access':False,'cloud_calls_performed':False}
 manifest_raw=canonical(manifest_out)
 descriptor={'schema':'runtime99-source-delta-v8-descriptor-v1','status':'LOCAL_ONLY_UNPUBLISHED_CANDIDATE_NOT_ADMISSION',
  'campaign_id':manifest_out['campaign_id'],'schema_version':8,'archive':archive_ref,
  'manifest':{'path':'manifest-v8-candidate.json','bytes':len(manifest_raw),'sha256':sha(manifest_raw)},
  'local_audit':{'path':'local-audit-v8-candidate.json','bytes':len(audit_raw),'sha256':sha(audit_raw)},
  'parent_v6_archive_ref':base['archive_ref'],'source_body_count':len(source_rows),
  'campaign_admission':False,'deployment_authorized':False,'full_qualification_claim':False,'network_used':False}
 desc_raw=canonical(descriptor)
 report={'status':'ROOT_REVIEWED_V8_INPUTS_VALIDATED_PACKAGE_PREPARED' if prepare else 'ROOT_REVIEWED_V8_INPUTS_VALIDATED_NOT_WRITTEN','input_manifest_ref':input_ref,'parent_v6_archive_ref':base['archive_ref'],
  'archive':archive_ref,'member_count':len(plan),'raw_bytes':raw_total,'source_body_count':len(source_rows),'native_artifact_count':len(native_artifacts),
  'files_written':False,'network_used':False,'campaign_admission':False,'deployment_authorized':False,'full_qualification_claim':False}
 if prepare:
  outputs=(('runtime99-source-delta-v8-candidate.tar.gz',archive),('local-audit-v8-candidate.json',audit_raw),('manifest-v8-candidate.json',manifest_raw),('descriptor-v8-candidate.json',desc_raw))
  write_result=write_package_outputs(CAP,outputs,input_ref,archive_ref)
  report.update(write_result)
  if write_result.get('write_status')!='SUCCEEDED': report['status']=write_result.get('write_status','FAILED_PARTIAL_OUTPUT_STATE')
 return report

def main():
 p=argparse.ArgumentParser(description=__doc__); p.add_argument('--plan-only',action='store_true'); p.add_argument('--prepare',action='store_true'); p.add_argument('--input-manifest'); p.add_argument('--input-manifest-sha256'); a=p.parse_args()
 try:
  need(a.plan_only != a.prepare,'CHOOSE_PLAN_ONLY_OR_PREPARE'); need(a.input_manifest and a.input_manifest_sha256,'ROOT_REVIEWED_INPUT_REQUIRED')
  result=plan_future(a.input_manifest,a.input_manifest_sha256,a.prepare)
 except (OSError,V8Error,ValueError,KeyError,TypeError,tarfile.TarError) as exc:
  print(json.dumps({'status':'REFUSED','reason':str(exc),'files_written':False,'network_used':False},sort_keys=True)); return 2
 print(json.dumps(result,sort_keys=True)); return 0 if result.get('write_status') in (None,'SUCCEEDED') else 3
if __name__=='__main__': raise SystemExit(main())
