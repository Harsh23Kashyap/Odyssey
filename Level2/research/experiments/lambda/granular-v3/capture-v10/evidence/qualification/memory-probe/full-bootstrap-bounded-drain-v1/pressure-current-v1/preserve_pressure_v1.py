#!/usr/bin/env python3
"""Ops-only immutable preservation of current pressure component evidence.

The selected packet retains the original failed verifier and corrected passing
independent audit as separate results, along with candidate source/probe closure,
build/run identities and bounded VM receipts. It makes no combined qualification
or admission claim. Running main performs create-only S3 writes and full GET
hash/length verification; preparation does not contact AWS.
"""
from __future__ import annotations
import gzip, hashlib, importlib.util, io, json, os, sys, tarfile, tempfile
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath

ROOT = Path('/Users/harshkashyap/Projects/Research/University of Edinburgh/Level2/research/experiments/lambda/granular-v3/capture-v10')
HERE = Path(__file__).resolve().parent
TMP = Path('/tmp/edinburgh-qual/pressure-current-v1')
CANDIDATE = HERE / 'candidate-001'
VM = TMP / 'run001/vm'
RUN = TMP / 'run001-output'
OUT = HERE / 'pressure-preservation-v1'
FREEZE = 'a1e6b5b1be3556b473d8ab41e8d658ef2fc79d39b7fc33c7b9719c7b38f5fac1'
BUILD = 'b994bc8910adb65464bffa6423f941521fa26aafcc7bfd4cdccff79761b928da'
CANDIDATE_SHA = 'fc6f6dea65aff26386c99fa2021eccbb234aa6b6f70e568bb35f0d21e08a68ae'
RAW = RUN / 'pressure-current-v1-run-001-73e495ad-b024-4e07-be82-1b8d3eef94dc.tar.gz'
RAW_RECEIPT = RUN / 'pressure-current-v1-run-001-73e495ad-b024-4e07-be82-1b8d3eef94dc.receipt.json'
RAW_SHA = 'de6db92f058828d7a01d579750a2d6e966d20b401f10382ac9be75e3d775f3b9'
RAW_BYTES = 1244779
RAW_RECEIPT_SHA = '102b7a530d1b34564f0e725b56eb3806635b76b0c7c097d8dd67d57376534a08'
AUDIT = HERE / 'verification-run001.json'
AUDIT_SHA = '0651af99b97a3ac28b0ac151ac861b4c10d425a5a8f9e7405ee7884bbbc13f93'
AUDIT_TOOL = CANDIDATE / 'supplemental/verify_pressure_v4_archive.py'
AUDIT_TOOL_SHA = 'bf1c6d74c3c80602dd870f9bd1ae8f08609ec0ef672f667d1d335d37370ae4c3'
BUILD_ACTION = 'a3c01e2645a64422910a93c0a5e0fba6'
PROBE_ACTION = '9faf2652c789455bb0c49b2848a5e032'
HOST_ACTION = 'f4217fd2ab9a407aa41bed84dd661c42'
FAILED_AUDIT_ACTION = '2712a6282d564b40bd64e7d881aed0ba'
FAILED_AUDIT_PARSE_ACTION = '8f75682966c641819b26df2db591be8d'
INDEPENDENT_AUDIT_ACTION = '13ff967283954377a672892c24fd9ed9'
IDENTITY_TEST_ACTION = 'efea9eacc0d9468d8c005ce591546a66'
CANDIDATE_ACTION = 'ccb0e19fe14e4adf9b5cd97f227cbac8'
PREPARE_VM_ACTION = '7b491569204749dea38d634e67b250ec'
INDEPENDENT_AUDIT = HERE / 'independent-audit-run001-v1.json'
INDEPENDENT_AUDIT_SHA = 'ff67d43f7b48e9eeab895e3c6fff7b134f29a86b7fad01454e16c96ccf592bab'
INDEPENDENT_AUDITOR = HERE / 'audit_pressure_current_v1_independent.py'
INDEPENDENT_AUDITOR_SHA = 'b21f4de6fb8661d7c1c8148015b8a1aeda9fd929a69fb715ec276d824276b5e8'
IDENTITY_TEST = HERE / 'test_identity_mapping_v1.py'
IDENTITY_TEST_SHA = '51e90750952634d4f82a9aac3400d2b4e1c2711f895743c6cc1ef0a82da6904e'
CANON = ROOT / 'evidence/qualification/memory-probe/full-bootstrap-bounded-drain-v1/archive-paired-raw-v2'
CANON_RECEIPT = CANON / 'preservation-receipt.json'
CANON_RECEIPT_SHA = '91b270558a7c7b68a8b5a86f5df38add623470421d38d800ecfa9f22e3b878b2'
CANON_INDEX = CANON / 'selection-index.json'
CANON_INDEX_SHA = 'e6084bec6e11cb322da026b57e1b2c975ec4b2396c99dba5a47828712240b2bd'
CANON_VERIFY = CANON / 'preservation-verification.json'
CANON_VERIFY_SHA = 'df6bbfda90b2a2e40d1a83a9b26217fa772acb6246e88fd12ee9aab7c1cfa851'
CANON_ARCHIVE_SHA = '1f0602beb278c4b8ec1fd14a9f92e0633dd3f604ee26b73cafd658d5678a4cc7'
CANON_ARCHIVE_BYTES = 86548451
CANON_PREFIX = ('campaigns/lambda-granular-v3-capture-r10/qualification-host/'
 'full-bootstrap-bounded-drain-v1/a1e6b5b1be3556b473d8ab41e8d658ef2fc79d39b7fc33c7b9719c7b38f5fac1/'
 'b994bc8910adb65464bffa6423f941521fa26aafcc7bfd4cdccff79761b928da/archive-paired-raw-v2')
BUCKET='harsh-lambda-full-v1-356764711652'; REGION='us-west-1'; OWNER='356764711652'; PROFILE='edinburgh-shyam'
PREFIX = f'campaigns/lambda-granular-v3-capture-r10/qualification-host/pressure-current-v1/{FREEZE}/{BUILD}/preservation-v1'
MAX_FILES=2048; MAX_BYTES=256*1024*1024; BLOCK=1024*1024
PUT_GET = ROOT / 'evidence/qualification/memory-probe/full-bootstrap-sf1-q9-v2b/archive-v1/archive-q9-v2b-success.py'
PUT_GET_SHA='8efa3d88f4e608eeb7e8b147ffc9e7ffda11778e5eece713baf6b0f7ff4ba578'
PREP = HERE / 'preserve_pressure_v1-preparation.json'
DERIVATION_SOURCE = HERE.parent / 'protocol-current-v1/preserve_protocol_v1.py'
DERIVATION_SOURCE_SHA = '5c67a6e1a0f2b873b64667cc8db3572020c6653c97c3a74453dc3115d913bbfa'
DERIVATION_DIFF = HERE / 'preserve_pressure_v1.py.diff'
# These exact candidate files already live in the fully verified canonical packet.
OMIT_CANON = {
 'binaries/bootstrap':'build-artifacts/bootstrap',
 'binaries/telemetry-extension':'build-artifacts/telemetry-extension',
 'binaries/telemetry-limit-launcher':'build-artifacts/telemetry-limit-launcher',
 'binaries/worker':'build-artifacts/worker',
 'binaries/telemetry-layer':'build-artifacts/telemetry-layer',
}

def digest(path: Path):
 h=hashlib.sha256(); n=0
 with path.open('rb') as f:
  while b:=f.read(BLOCK): h.update(b); n+=len(b)
 return h.hexdigest(),n

def regular(path: Path):
 path=Path(path)
 if path.is_symlink() or not path.is_file(): raise ValueError(f'EXPECTED_REGULAR_NON_SYMLINK_FILE:{path}')
 if path.stat().st_size>MAX_BYTES: raise ValueError(f'SINGLE_FILE_LIMIT:{path}')
 resolved=path.resolve(strict=True)
 if not (resolved.is_relative_to(ROOT.resolve()) or resolved.is_relative_to(TMP.resolve())): raise ValueError(f'OUTSIDE_ALLOWED_ROOTS:{path}')
 return path

def readjson(path):
 p=regular(path)
 if p.stat().st_size>32*1024*1024: raise ValueError('CONTROL_FILE_SIZE_LIMIT')
 d=json.loads(p.read_text())
 if not isinstance(d,dict): raise ValueError('CONTROL_JSON_NOT_OBJECT')
 return d

def add(rows,name,path,sha=None,size=None):
 pp=PurePosixPath(name)
 if pp.is_absolute() or '..' in pp.parts or '\\' in name or name in rows: raise ValueError(f'UNSAFE_OR_DUPLICATE_MEMBER:{name}')
 path=regular(path); actual,n=digest(path)
 if sha is not None and actual!=sha: raise ValueError(f'SHA_MISMATCH:{name}')
 if size is not None and n!=size: raise ValueError(f'SIZE_MISMATCH:{name}')
 if len(rows)>=MAX_FILES: raise ValueError('FILE_COUNT_LIMIT')
 rows[name]={'path':name,'source':path,'sha256':actual,'bytes':n}

def add_action(rows,action,label,expected_status='SUCCEEDED'):
 if len(action)!=32 or any(c not in '0123456789abcdef' for c in action): raise ValueError('BAD_ACTION_ID')
 d=ROOT/'evidence/actions'/action; terminal=readjson(d/'terminal.json')
 if terminal.get('status')!=expected_status: raise ValueError(f'ACTION_STATUS_MISMATCH:{action}')
 required=('started.json','terminal.json'); optional=('command-started.json','command-exit.json','command.stdout.log','command.stderr.log','input-snapshots.json')
 for name in required: add(rows,f'actions/{label}/{name}',d/name)
 record={'action_id':action,'label':label,'required':list(required),'optional_present':[],'optional_missing':[]}
 for name in optional:
  p=d/name
  if p.exists() or p.is_symlink(): add(rows,f'actions/{label}/{name}',p); record['optional_present'].append(name)
  else: record['optional_missing'].append(name)
 record['terminal_status']=expected_status
 return record

def canonical_bytes(obj): return (json.dumps(obj,sort_keys=True,indent=2,ensure_ascii=False,allow_nan=False)+'\n').encode()

def put_get_module():
 if digest(regular(PUT_GET))[0]!=PUT_GET_SHA: raise ValueError('PUT_GET_TOOL_HASH_MISMATCH')
 spec=importlib.util.spec_from_file_location('reviewed_conditional_s3_put_get',PUT_GET)
 if spec is None or spec.loader is None: raise ValueError('PUT_GET_IMPORT_FAILED')
 m=importlib.util.module_from_spec(spec); spec.loader.exec_module(m); return m

def selection():
 if digest(regular(AUDIT))[0]!=AUDIT_SHA or digest(regular(AUDIT_TOOL))[0]!=AUDIT_TOOL_SHA: raise ValueError('FAILED_AUDIT_IDENTITY_CHANGED')
 audit=readjson(AUDIT)
 if audit.get('status')!='SUPPLEMENTAL_VERIFICATION_FAILED' or audit.get('narrow_pass') is not False or audit.get('admission_eligible') is not False: raise ValueError('FAILED_AUDIT_STATE_MISMATCH')
 if audit.get('checks',{}).get('helper_process_maps_files_present_and_bounded') is not False or audit.get('checks',{}).get('helper_process_namespace_identity_binary_and_vmsize') is not False: raise ValueError('EXPECTED_OBSERVED_FAILURE_FLAGS_CHANGED')
 # Retain the original failed verdict and the later corrected independent
 # coordinate audit as distinct records; the latter does not upgrade admission.
 if digest(regular(INDEPENDENT_AUDIT))[0]!=INDEPENDENT_AUDIT_SHA or digest(regular(INDEPENDENT_AUDITOR))[0]!=INDEPENDENT_AUDITOR_SHA or digest(regular(IDENTITY_TEST))[0]!=IDENTITY_TEST_SHA: raise ValueError('CORRECTED_AUDIT_ARTIFACT_IDENTITY_CHANGED')
 corrected=readjson(INDEPENDENT_AUDIT); corrected_checks=corrected.get('checks',{})
 mapping=corrected.get('identity_mapping',{}); corrected_id=corrected.get('independent_audit',{})
 if (corrected.get('status')!='SUPPLEMENTAL_PRESSURE_PROTOCOL_PASS_NOT_ADMISSION'
     or corrected.get('narrow_pass') is not True or corrected.get('admission_eligible') is not False
     or corrected.get('combined_64_mib_qualified') is not False
     or len(corrected_checks)!=24 or not all(value is True for value in corrected_checks.values())
     or corrected_id.get('archive_sha256')!=RAW_SHA or corrected_id.get('candidate_manifest_sha256')!=CANDIDATE_SHA
     or corrected_id.get('build_manifest_sha256')!=BUILD
     or corrected_id.get('original_failed_report_sha256')!=AUDIT_SHA
     or mapping.get('status')!='MAPPED_UNIQUE_OUTER_PROCESS'
     or mapping.get('target_leaf_pid_rows')!=104 or mapping.get('distinct_outer_samples_during_held_put')!=9
     or mapping.get('maps_snapshot_rows')!=8 or mapping.get('max_vmsize_kib')!=39840):
  raise ValueError('CORRECTED_AUDIT_SCOPE_OR_IDENTITY_MISMATCH')
 if digest(regular(RAW))[0]!=RAW_SHA or digest(regular(RAW))[1]!=RAW_BYTES or digest(regular(RAW_RECEIPT))[0]!=RAW_RECEIPT_SHA: raise ValueError('RAW_ARCHIVE_IDENTITY_MISMATCH')
 rr=readjson(RAW_RECEIPT)
 if rr.get('status')!='RESULTS_ARCHIVED' or rr.get('guest_exit_code')!=0 or rr.get('admission_eligible') is not False or rr.get('archive_sha256')!=RAW_SHA or rr.get('archive_bytes')!=RAW_BYTES: raise ValueError('RAW_RECEIPT_SCOPE_MISMATCH')
 cm_path=CANDIDATE/'candidate-manifest.json'
 if digest(regular(cm_path))[0]!=CANDIDATE_SHA: raise ValueError('CANDIDATE_MANIFEST_IDENTITY_MISMATCH')
 cm=readjson(cm_path)
 if cm.get('source_freeze_sha256')!=FREEZE or cm.get('canonical_build_manifest_sha256')!=BUILD or cm.get('admission_eligible') is not False or len(cm.get('files',[]))!=1016: raise ValueError('CANDIDATE_BINDING_MISMATCH')
 candidate_receipt=readjson(CANDIDATE/'candidate-receipt.json')
 if (candidate_receipt.get('status')!='CANDIDATE_ASSEMBLED_NOT_LAUNCHED'
     or candidate_receipt.get('candidate_manifest_sha256')!=CANDIDATE_SHA
     or candidate_receipt.get('canonical_build_manifest_sha256')!=BUILD
     or candidate_receipt.get('source_freeze_sha256')!=FREEZE
     or candidate_receipt.get('admission_eligible') is not False
     or candidate_receipt.get('vm_launched') is not False
     or candidate_receipt.get('docker_started') is not False): raise ValueError('CANDIDATE_RECEIPT_BINDING_OR_SCOPE_MISMATCH')
 if digest(regular(ROOT/'evidence/source/freeze.json'))[0]!=FREEZE or digest(regular(ROOT/'evidence/build/manifest.json'))[0]!=BUILD or digest(regular(ROOT/'config/build-toolchain.json'))[0]!='f220ef2cc2482f98621dc9f1fe2987ffef5cd075a1b8340ea38db6e424d4f258': raise ValueError('SOURCE_BUILD_CONTROL_IDENTITY_MISMATCH')
 prep=readjson(PREP)
 if (prep.get('status')!='PREPARED_NOT_EXECUTED' or prep.get('cloud_calls_performed') is not False
     or prep.get('script',{}).get('sha256')!=digest(regular(Path(__file__).resolve()))[0]
     or prep.get('raw_archive',{}).get('sha256')!=RAW_SHA or prep.get('original_failed_verdict',{}).get('sha256')!=AUDIT_SHA
     or prep.get('corrected_independent_audit',{}).get('sha256')!=INDEPENDENT_AUDIT_SHA
     or prep.get('identity_mapping_test',{}).get('sha256')!=IDENTITY_TEST_SHA
     or prep.get('derived_from',{}).get('source_sha256')!=DERIVATION_SOURCE_SHA
     or prep.get('derived_from',{}).get('diff_sha256')!=digest(regular(DERIVATION_DIFF))[0]):
  raise ValueError('PRESERVATION_PREPARATION_STALE_OR_INVALID')
 build_receipt=readjson(HERE/'build-output-001/build-receipt.json')
 if (digest(regular(HERE/'build-output-001/build-receipt.json'))[0]!='346ff9e16ec3ad087b8e3ad3e5b4b274cd106106b1e1d6ed7368c5fafe86fdb4'
     or build_receipt.get('canonical_build_manifest',{}).get('sha256')!=BUILD
     or build_receipt.get('source_freeze_sha256')!=FREEZE): raise ValueError('PRESSURE_BUILD_RECEIPT_BINDING_MISMATCH')
 canon_r=readjson(CANON_RECEIPT); canon_i=readjson(CANON_INDEX); canon_v=readjson(CANON_VERIFY)
 if (digest(regular(CANON_RECEIPT))[0]!=CANON_RECEIPT_SHA or digest(regular(CANON_INDEX))[0]!=CANON_INDEX_SHA or digest(regular(CANON_VERIFY))[0]!=CANON_VERIFY_SHA or canon_r.get('status')!='BOUNDED_DRAIN_PRESERVATION_FULL_GET_VERIFIED' or canon_r.get('archive',{}).get('sha256')!=CANON_ARCHIVE_SHA or canon_r.get('archive',{}).get('bytes')!=CANON_ARCHIVE_BYTES or canon_r.get('destination',{}).get('prefix')!=CANON_PREFIX or canon_r.get('destination',{}).get('bucket')!=BUCKET or canon_r.get('destination',{}).get('account')!=OWNER or not all(isinstance(o,dict) and o.get('full_get_sha256_verified') is True for o in canon_r.get('objects',[])) or canon_v.get('status')!='PRESERVATION_RECEIPT_FULL_GET_VERIFIED' or canon_v.get('receipt_sha256')!=CANON_RECEIPT_SHA or canon_i.get('source_freeze_sha256')!=FREEZE or canon_i.get('build_manifest_sha256')!=BUILD): raise ValueError('CANONICAL_REFERENCE_INVALID')
 prior={row.get('path'):row.get('sha256') for row in canon_i.get('files',[]) if isinstance(row,dict)}
 rows={}
 add(rows,'pressure/raw/pressure-current-v1-run-001.tar.gz',RAW,RAW_SHA,RAW_BYTES)
 add(rows,'pressure/raw/pressure-current-v1-run-001.receipt.json',RAW_RECEIPT,RAW_RECEIPT_SHA)
 add(rows,'pressure/audit/verification-run001.json',AUDIT,AUDIT_SHA)
 add(rows,'pressure/audit/verify_pressure_v4_archive.py',AUDIT_TOOL,AUDIT_TOOL_SHA)
 add(rows,'pressure/audit/independent-audit-run001-v1.json',INDEPENDENT_AUDIT,INDEPENDENT_AUDIT_SHA)
 add(rows,'pressure/audit/audit_pressure_current_v1_independent.py',INDEPENDENT_AUDITOR,INDEPENDENT_AUDITOR_SHA)
 add(rows,'pressure/audit/test_identity_mapping_v1.py',IDENTITY_TEST,IDENTITY_TEST_SHA)
 # Preserve candidate source and probe closure, excluding only seed material and
 # exact canonical binaries whose byte identities are independently referenced.
 omitted=[]; expected_canonical={
  'binaries/bootstrap':'09627366ec21bf9b0b3dd0427ed9fd928d3afeb871c477dc68af5ea61588e14f',
  'binaries/telemetry-extension':'420612739ee0c0aa3234d5c0128a84f4ed59dee15ae0b42db2af6609849bf263',
  'binaries/telemetry-limit-launcher':'13b78ffc7cca4c437eca8d863d86effc230761a7c8f14d1d5296ddccbb9875bb',
  'binaries/worker':'360f1aab8c5c88406e13edb7bd87c86c6355a971fa72f96fef401cfff9c2f687',
  'binaries/telemetry-layer':'28ceb340f805bd893bb45d17f8e447d33bdafa2c9b1bce12e44a4f0532b17201'}
 for row in cm.get('files',[]):
  if not isinstance(row,dict) or not isinstance(row.get('path'),str): raise ValueError('CANDIDATE_ROW_INVALID')
  rel=PurePosixPath(row['path'])
  if rel.is_absolute() or '..' in rel.parts or '\\' in row['path']: raise ValueError('CANDIDATE_PATH_UNSAFE')
  if row['path']=='seed-user-data.yaml': omitted.append({'path':row['path'],'reason':'credential-capable seed content excluded'}); continue
  if row['path'] in OMIT_CANON:
   if row.get('sha256')!=expected_canonical[row['path']] or prior.get(OMIT_CANON[row['path']])!=row['sha256']: raise ValueError('CANONICAL_BINARY_REFERENCE_MISMATCH:'+row['path'])
   omitted.append({'path':row['path'],'sha256':row['sha256'],'reason':'exact bytes in verified canonical paired preservation','canonical_member':OMIT_CANON[row['path']]}); continue
  add(rows,'candidate/'+rel.as_posix(),CANDIDATE/Path(*rel.parts),row.get('sha256'),row.get('bytes'))
 # Include preparation/build recipe and explicit source/build/probe identities.
 for member,path in [
  ('pressure/candidate-manifest.json',cm_path),('pressure/candidate-receipt.json',CANDIDATE/'candidate-receipt.json'),
  ('pressure/preparation-script.py',HERE/'prepare_current_run001.py'),('pressure/candidate-preparer.py',HERE/'prepare_current_candidate.py'),
  ('pressure/build-probe-script.py',HERE/'build_pressure_probe.py'),('pressure/adaptation-provenance.json',HERE/'adaptation-provenance-v1.json'),
  ('pressure/input-diff.json',HERE/'input-diff-v1.json'),('pressure/README.md',HERE/'README.md'),
  ('pressure/build-receipt.json',HERE/'build-output-001/build-receipt.json'),('pressure/build-command.json',HERE/'build-output-001/build-command.json'),
  ('pressure/build-source-snapshot-manifest.json',HERE/'build-output-001/source-snapshot/snapshot-manifest.json'),
  ('pressure/build-source-worker-chunk-ipc.rs',HERE/'build-output-001/source-snapshot/src/worker_chunk_ipc.rs'),
  ('pressure/build.log',HERE/'build-output-001/build.log'),
  ('pressure/source-freeze.json',ROOT/'evidence/source/freeze.json'),
  ('pressure/canonical-build-manifest.json',ROOT/'evidence/build/manifest.json'),
  ('pressure/build-toolchain.json',ROOT/'config/build-toolchain.json'),
  ('pressure/source-hashes-before.json',HERE/'build-output-001/source-hashes-before.json'),('pressure/source-hashes-after.json',HERE/'build-output-001/source-hashes-after.json'),
  ('pressure/failed-verification.json',AUDIT),('pressure/canonical-preservation-receipt.json',CANON_RECEIPT),
  ('pressure/canonical-preservation-index.json',CANON_INDEX),('pressure/canonical-preservation-verification.json',CANON_VERIFY),
  ('pressure/preservation-script.py',Path(__file__).resolve()),('pressure/preservation-preparation.json',PREP)]:
  add(rows,member,path)
 add(rows,'pressure/preservation-script.diff',DERIVATION_DIFF)
 add(rows,'pressure/derivation-source-protocol-preserver.py',DERIVATION_SOURCE,DERIVATION_SOURCE_SHA)
 # Include host lifecycle and logs; exclude the consumed overlay, seed ISO/data.
 for rel in ('host-guard-simultaneous-pressure-current-v1-run-001.json','host-guard-simultaneous-pressure-current-v1-run-001.stdout.log','host-guard-simultaneous-pressure-current-v1-run-001.stderr.log','launch-through-guard.sh','preparation-receipt.json','qmp-path.txt','run-pressure-current-v1-no-nic.sh','serial.log','tools/candidate_process_sampler.py','tools/guest_pressure_current_v1.sh','tools/verify_pressure_v4_archive.py','tools/vm_guard.py'):
  add(rows,'host-run/'+rel,VM/rel)
 guard=readjson(VM/'host-guard-simultaneous-pressure-current-v1-run-001.json')
 if guard.get('status')!='PROCESS_EXITED' or guard.get('process_exit_code')!=0 or guard.get('process_reaped') is not True: raise ValueError('HOST_GUARD_TERMINAL_INVALID')
 build_terminal=ROOT/'evidence/actions'/BUILD_ACTION/'terminal.json'
 probe_terminal=ROOT/'evidence/actions'/PROBE_ACTION/'terminal.json'
 if (digest(regular(build_terminal))[0]!=cm.get('canonical_build_action_sha256')
         or digest(regular(probe_terminal))[0]!=cm.get('probe_build_action_sha256')):
  raise ValueError('CANDIDATE_BUILD_ACTION_TERMINAL_HASH_MISMATCH')
 actions=[add_action(rows,BUILD_ACTION,'canonical-build'),add_action(rows,PROBE_ACTION,'probe-build'),
          add_action(rows,CANDIDATE_ACTION,'candidate-assembly'),add_action(rows,PREPARE_VM_ACTION,'guest-preparation'),
          add_action(rows,HOST_ACTION,'pressure-host-run'),
          add_action(rows,FAILED_AUDIT_ACTION,'original-failed-verifier','FAILED'),
          add_action(rows,FAILED_AUDIT_PARSE_ACTION,'initial-corrected-audit-clock-parse-failure','FAILED'),
          add_action(rows,INDEPENDENT_AUDIT_ACTION,'corrected-independent-audit'),
          add_action(rows,IDENTITY_TEST_ACTION,'identity-mapping-focused-tests')]
 total=sum(row['bytes'] for row in rows.values())
 if total>MAX_BYTES: raise ValueError('SELECTION_BYTE_BOUND_EXCEEDED')
 index={'schema_version':1,'status':'SUPPLEMENTAL_PRESSURE_COMPONENT_EVIDENCE_SELECTED_NOT_ADMISSION','source_freeze_sha256':FREEZE,'canonical_build_manifest_sha256':BUILD,'candidate_manifest_sha256':CANDIDATE_SHA,'raw_archive':{'sha256':RAW_SHA,'bytes':RAW_BYTES,'guest_exit_code':0,'classification':'NOT_CANONICAL_NOT_ADMISSION'},'original_verdict':{'sha256':AUDIT_SHA,'status':'SUPPLEMENTAL_VERIFICATION_FAILED','narrow_pass':False,'admission_eligible':False,'failed_checks':['helper_process_maps_files_present_and_bounded','helper_process_namespace_identity_binary_and_vmsize']},'corrected_independent_verdict':{'sha256':INDEPENDENT_AUDIT_SHA,'status':'SUPPLEMENTAL_PRESSURE_PROTOCOL_PASS_NOT_ADMISSION','true_checks':24,'all_checks_true':True,'admission_eligible':False,'combined_64_mib_qualified':False,'identity_mapping_status':'MAPPED_UNIQUE_OUTER_PROCESS','mapped_target_rows':104,'held_put_outer_samples':9,'maps_snapshots':8,'max_vmsize_kib':39840},'canonical_worker_bytes_referenced':{'receipt_sha256':CANON_RECEIPT_SHA,'index_sha256':CANON_INDEX_SHA,'verification_sha256':CANON_VERIFY_SHA,'archive_sha256':CANON_ARCHIVE_SHA,'destination_prefix':CANON_PREFIX,'omitted_candidate_binaries':omitted},'actions':actions,'destination':{'account':OWNER,'profile':PROFILE,'region':REGION,'bucket':BUCKET,'prefix':PREFIX},'bounds':{'max_files':MAX_FILES,'max_selected_bytes':MAX_BYTES,'stream_block_bytes':BLOCK},'exclusions':['seed ISO and user-data','consumed pressure overlay qcow2','credentials and host environment'],'qualification_status':'SUPPLEMENTAL_COMPONENT_ONLY_NOT_COMBINED_QUALIFIED','qualification_upgrade_claimed':False,'admission_eligible':False,'selected_file_count':len(rows),'selected_member_bytes':total,'files':[{'path':r['path'],'sha256':r['sha256'],'bytes':r['bytes']} for r in sorted(rows.values(),key=lambda x:x['path'])]}
 return rows,index

def make_archive(rows,index_bytes,path):
 expected={n:(r['sha256'],r['bytes']) for n,r in rows.items()}; expected['selection-index.json']=(hashlib.sha256(index_bytes).hexdigest(),len(index_bytes))
 with path.open('xb') as raw:
  with gzip.GzipFile(filename='',fileobj=raw,mode='wb',compresslevel=1,mtime=0) as gz:
   with tarfile.open(fileobj=gz,mode='w|',format=tarfile.PAX_FORMAT) as tf:
    for name,row in sorted(rows.items()):
     info=tarfile.TarInfo(name); info.size=row['bytes']; info.mode=0o600; info.uid=info.gid=0; info.uname=info.gname=''; info.mtime=0
     with row['source'].open('rb') as stream: tf.addfile(info,stream)
    info=tarfile.TarInfo('selection-index.json'); info.size=len(index_bytes); info.mode=0o600; info.uid=info.gid=0; info.uname=info.gname=''; info.mtime=0
    tf.addfile(info,io.BytesIO(index_bytes))
  raw.flush(); os.fsync(raw.fileno())
 if path.stat().st_size>MAX_BYTES: raise ValueError('ARCHIVE_BYTE_BOUND_EXCEEDED')
 seen=set()
 with tarfile.open(path,'r:gz') as tf:
  for m in tf:
   if not m.isfile() or m.name in seen or m.name not in expected or PurePosixPath(m.name).is_absolute() or '..' in PurePosixPath(m.name).parts: raise ValueError('TAR_MEMBER_INVALID')
   seen.add(m.name); stream=tf.extractfile(m); h=hashlib.sha256(); size=0
   with stream:
    while b:=stream.read(BLOCK): h.update(b); size+=len(b)
   if (h.hexdigest(),size)!=expected[m.name]: raise ValueError('TAR_MEMBER_IDENTITY_MISMATCH')
 if seen!=set(expected): raise ValueError('TAR_MEMBER_SET_MISMATCH')

def execute(action_dir):
 if OUT.exists() or OUT.is_symlink(): raise FileExistsError(f'IMMUTABLE_OUTPUT_EXISTS:{OUT}')
 rows,index=selection(); OUT.mkdir(mode=0o700); ib=canonical_bytes(index)
 ip=OUT/'selection-index.json'
 with ip.open('xb') as f: f.write(ib); f.flush(); os.fsync(f.fileno())
 archive=OUT/'pressure-component-evidence.tar.gz'; make_archive(rows,ib,archive)
 ash,asz=digest(archive); ish=hashlib.sha256(ib).hexdigest()
 receipt={'schema_version':1,'status':'PRESSURE_COMPONENT_EVIDENCE_FULL_GET_VERIFIED','source_freeze_sha256':FREEZE,'build_manifest_sha256':BUILD,'archive':{'path':archive.name,'sha256':ash,'bytes':asz},'index':{'path':ip.name,'sha256':ish,'bytes':len(ib)},'destination':{'account':OWNER,'profile':PROFILE,'region':REGION,'bucket':BUCKET,'prefix':PREFIX},'objects':[],'qualification_status':'SUPPLEMENTAL_COMPONENT_ONLY_NOT_COMBINED_QUALIFIED','qualification_upgrade_claimed':False,'admission_eligible':False}
 put=put_get_module()
 with tempfile.TemporaryDirectory(prefix='pressure-preservation-full-get-') as td:
  scratch=Path(td)
  for p,sha,n in ((archive,ash,asz),(ip,ish,len(ib))): receipt['objects'].append(put(p,f'{PREFIX}/{sha}/{p.name}',sha,n,scratch))
  rb=canonical_bytes(receipt); rp=OUT/'preservation-receipt.json'
  with rp.open('xb') as f:f.write(rb);f.flush();os.fsync(f.fileno())
  rsha=hashlib.sha256(rb).hexdigest(); uploaded=put(rp,f'{PREFIX}/{rsha}/{rp.name}',rsha,len(rb),scratch)
  verify={'schema_version':1,'status':'PRESERVATION_RECEIPT_FULL_GET_VERIFIED','receipt_sha256':rsha,'receipt_bytes':len(rb),'receipt_s3':uploaded}
  vp=OUT/'preservation-verification.json'
  with vp.open('xb') as f:f.write(canonical_bytes(verify));f.flush();os.fsync(f.fileno())
 return {'artifact_paths':[archive,ip,rp,vp],'archive_sha256':ash,'archive_bytes':asz,'index_sha256':ish,'receipt_sha256':rsha,'file_count':len(rows),'selected_bytes':index['selected_member_bytes'],'admission_eligible':False}

def main():
 sys.path.insert(0,str(ROOT/'python')); from actions import run_action
 paths=[Path(__file__).resolve(),PREP,DERIVATION_DIFF,DERIVATION_SOURCE,PUT_GET,RAW,RAW_RECEIPT,AUDIT,AUDIT_TOOL,INDEPENDENT_AUDIT,INDEPENDENT_AUDITOR,IDENTITY_TEST,CANDIDATE/'candidate-manifest.json',CANDIDATE/'candidate-receipt.json',ROOT/'evidence/source/freeze.json',ROOT/'evidence/build/manifest.json',ROOT/'config/build-toolchain.json',CANON_RECEIPT,CANON_INDEX,CANON_VERIFY]
 candidate_manifest=readjson(CANDIDATE/'candidate-manifest.json')
 for row in candidate_manifest.get('files',[]):
  if not isinstance(row,dict) or not isinstance(row.get('path'),str): raise ValueError('CANDIDATE_INPUT_ROW_INVALID')
  rel=PurePosixPath(row['path'])
  if rel.is_absolute() or '..' in rel.parts or '\\' in row['path']: raise ValueError('CANDIDATE_INPUT_PATH_UNSAFE')
  if row['path']!='seed-user-data.yaml': paths.append(CANDIDATE/Path(*rel.parts))
 paths.extend(VM/rel for rel in ('host-guard-simultaneous-pressure-current-v1-run-001.json','host-guard-simultaneous-pressure-current-v1-run-001.stdout.log','host-guard-simultaneous-pressure-current-v1-run-001.stderr.log','launch-through-guard.sh','preparation-receipt.json','qmp-path.txt','run-pressure-current-v1-no-nic.sh','serial.log','tools/candidate_process_sampler.py','tools/guest_pressure_current_v1.sh','tools/verify_pressure_v4_archive.py','tools/vm_guard.py'))
 for action in (BUILD_ACTION,PROBE_ACTION,CANDIDATE_ACTION,PREPARE_VM_ACTION,HOST_ACTION,FAILED_AUDIT_ACTION,FAILED_AUDIT_PARSE_ACTION,INDEPENDENT_AUDIT_ACTION,IDENTITY_TEST_ACTION):
  d=ROOT/'evidence/actions'/action
  paths.extend(d/n for n in ('started.json','terminal.json'))
  paths.extend(d/n for n in ('command-started.json','command-exit.json','command.stdout.log','command.stderr.log','input-snapshots.json') if (d/n).exists() or (d/n).is_symlink())
 result=run_action(ROOT,'preserve-current-pressure-component-evidence-run001',['python3',str(Path(__file__).resolve())],execute,inputs=paths,why='Preserve the pressure component raw archive, original failed verifier and corrected independent audit as separate outcomes, together with candidate/source/probe closure and run receipts using create-only S3 writes plus full GET verification. The packet remains supplemental and does not claim combined qualification or admission; no reserve action, Lambda invocation, or deployment.')
 print(json.dumps({'action_id':result['action_id'],'status':result['status'],'result':result.get('result',{})},sort_keys=True))
if __name__=='__main__': main()
