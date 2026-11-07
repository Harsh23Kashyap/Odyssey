"""Qualification-only hosted W fixture using the previously verified build artifact."""
from __future__ import annotations
import argparse,hashlib,importlib.util,io,json,os,platform,re,shutil,signal,subprocess,sys,tarfile,time,zipfile
from pathlib import Path
from datetime import datetime,timezone
HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[2]
B='evidence/qualification/bounded-async-chunk-commit-v1/'
W=B+'hosted-native-build-v1/workflow-v1/'
PROVISION=B+'hosted-native-build-v1/toolchain-provision-v1/provision_linux_toolchain.py'
STAGER=B+'post-phase-b-admission-audit-v1/current-bootstrap-qualification-v1/stage_runtime_inputs.py'
SOURCE='99a0fdc081f4435d23820418dc2d0b8ba85c9f2a2e208ce276e8dc2f0078b084'
BUILD='2731cf75f942e937a06d874f624c940b7031f5c4836ddde087cdb0d80fa04b3b'
BASE_SOURCE='54d22f729c00594b08b956d4d877e61ef49f65678bf9c38cccebf9d9a11f458a'
OVERLAY='0818b7dcb83918e92907289b1d7e6ee18d8ef3bc6e72dba8b5b9e3c4bc26de79'
LAYER='eba0ae73fd2ec7a82d466fab5e705ae3e3a6ec94d5fdda2e679349fffe00224a'
HELPER='180feaee2d1a6281c99b9fc7b3c1fb70f69eba0ae54220e0c84d263548703430'
LAUNCHER='171b69ce291245c2585ee45546f4e2e77bdbced1dd27a58ad0c16190d269989b'
MAX_OUTPUT=512*1024**2
CANDIDATE='evidence/qualification/current-output-w-registered-qualification-v19'
WORKFLOW_REPO_REL='.github/workflows/edinburgh-granular-v3-output-w-qualification-reuse.yml'
CAP_REPO_REL=Path('Level2/research/experiments/lambda/granular-v3/capture-v10')
BUILD_RUN=42274009589
BUILD_ARTIFACT_ID=13534598697
BUILD_ARTIFACT_NAME='current-output-w-build-42274009589'
BUILD_ARTIFACT_BYTES=265828432
BUILD_ARTIFACT_SHA='88e3e95d70ec4978c75186416d6b74eec2aa094768da979d8b2eddcdc5a249dd'
HEAD_SHA='183e8f400d7b5b656030d70a8d8063fe9d73bc3a'
HANDOFF_RUNNER_SHA='51ce1d404543016a225ad2f63ab167ec96982ae0e4c3ad3a53386e139ce3d7d3'
HANDOFF_PLAN_SHA='8a8c0f61586faf5bba1f1e675daf279ca1bcfe584e5f293740ad702700483f06'
BASE_RUNNER_PLAN_SHA='3105f16745eb6cec489561b31feaf8e836540f84feb4cef04defa86e2113d868'
ORIGINAL_RUNNER_REF={'bytes':35412,'path':'evidence/qualification/current-output-w-hosted-v4/templates/fixture_runner.py','sha256':'649c21222722d5c36294ed972dcbab445c259a38b09a714482a11c9bb62a3a7f'}
class Refused(ValueError):pass
def need(v,c):
 if not v:raise Refused(c)
def digest(p):
 h=hashlib.sha256()
 with Path(p).open('rb')as f:
  for raw in iter(lambda:f.read(1024**2),b''):h.update(raw)
 return h.hexdigest()
def enc(d):return(json.dumps(d,indent=2,sort_keys=True,allow_nan=False)+'\n').encode()

def patch_fixture_runner_plan_sha(root,c,source,derivation,new_plan_sha):
 """Rebind only the runner plan digest after validating the exact build derivation."""
 need(derivation.get('runner_sha256')==HANDOFF_RUNNER_SHA,'BUILD_HANDOFF_RUNNER_SHA_EXPECTED')
 need(derivation.get('plan_sha256')==HANDOFF_PLAN_SHA,'BUILD_HANDOFF_BASE_PLAN_SHA_EXPECTED')
 need(c['fixture_runner_base_ref']==ORIGINAL_RUNNER_REF,'PINNED_ORIGINAL_RUNNER_REF_EXPECTED')
 need(derivation.get('original_runner_ref')==c['fixture_runner_base_ref'],'BUILD_HANDOFF_ORIGINAL_RUNNER_REF')
 need(derivation.get('mapping',{}).get(BASE_RUNNER_PLAN_SHA)==HANDOFF_PLAN_SHA,'BUILD_HANDOFF_PLAN_DERIVATION')
 original=pin(root,c['fixture_runner_base_ref']).read_text()
 need('EXPECTED_PLAN_SHA256 = '+repr(BASE_RUNNER_PLAN_SHA) in original,'PINNED_ORIGINAL_RUNNER_PLAN_CONSTANT')
 old_line='EXPECTED_PLAN_SHA256 = '+repr(HANDOFF_PLAN_SHA)
 new_line='EXPECTED_PLAN_SHA256 = '+repr(new_plan_sha)
 need(len(new_plan_sha)==64 and all(ch in '0123456789abcdef' for ch in new_plan_sha),'LOW_MEMORY_PLAN_SHA_FORMAT')
 need(source.count(old_line)==1,'BUILD_HANDOFF_RUNNER_PLAN_CONSTANT')
 need('if sha(args.plan)!=EXPECTED_PLAN_SHA256:' in source and "raise ValueError('PLAN_SHA256')" in source,'STRICT_PLAN_SHA_GUARD_REQUIRED')
 patched=source.replace(old_line,new_line,1)
 need(patched.count(new_line)==1 and 'if sha(args.plan)!=EXPECTED_PLAN_SHA256:' in patched and "raise ValueError('PLAN_SHA256')" in patched,'STRICT_PLAN_SHA_GUARD_PRESERVED')
 return patched
def write(p,data):
 p=Path(p);p.parent.mkdir(parents=True,exist_ok=True)
 with p.open('xb')as f:f.write(data);f.flush();os.fsync(f.fileno())
def output(p,d):write(p,enc(d))
def safe(root,rel):
 q=Path(rel);need(not q.is_absolute()and q.parts and '..'not in q.parts and not {'reserve','sealed-reserve'}.intersection(x.casefold()for x in q.parts),'UNSAFE_INPUT_PATH');p=root/q;need(not any(x.is_symlink()for x in(p,*p.parents))and p.is_file(),'REGULAR_INPUT_REQUIRED:'+rel);return p
def pin(root,row):
 p=safe(root,row['path']);need(p.stat().st_size==row['bytes']and digest(p)==row['sha256'],'INPUT_DRIFT:'+row['path']);return p
def load(root,row,name):
 p=pin(root,row);s=importlib.util.spec_from_file_location(name,p);m=importlib.util.module_from_spec(s);sys.modules[name]=m;s.loader.exec_module(m);return m
def checked(argv,cwd,logs,name,deadline,timeout,env=None):
 remaining=deadline-time.monotonic();need(remaining>5,'JOB_DEADLINE');logs.mkdir(parents=True,exist_ok=True);start=time.monotonic()
 with (logs/(name+'.stdout')).open('xb')as stdout,(logs/(name+'.stderr')).open('xb')as stderr:
  p=subprocess.Popen(argv,cwd=cwd,env=env,stdout=stdout,stderr=stderr,start_new_session=True)
  try:
   while p.poll()is None:
    need(shutil.disk_usage(cwd).free>=2*1024**3,'HOSTED_DISK_STOP_FLOOR');need(time.monotonic()-start<min(timeout,remaining-2),'COMMAND_TIMEOUT');need(stdout.tell()<=16*1024**2 and stderr.tell()<=16*1024**2,'LOG_CAP');need(sum(x.stat().st_size for x in logs.parent.rglob('*')if x.is_file())<=MAX_OUTPUT,'LIVE_RESULT_TOTAL_CAP');time.sleep(.25)
  except BaseException:
   try:os.killpg(p.pid,signal.SIGTERM);p.wait(timeout=3)
   except (ProcessLookupError,subprocess.TimeoutExpired):
    try:os.killpg(p.pid,signal.SIGKILL)
    except ProcessLookupError:pass
    p.wait()
   raise
 need(time.monotonic()-start<=min(timeout,remaining-2),'COMMAND_EXCEEDED_BOUND_AFTER_EXIT')
 output(logs/(name+'.json'),{'argv':argv,'exit_code':p.returncode,'elapsed_seconds':time.monotonic()-start});need(p.returncode==0,'COMMAND_FAILED:'+name)
def zip_member(z,name,dest,sha,sizecap,mode=0o755):
 infos=[x for x in z.infolist()if x.filename==name];need(len(infos)==1 and infos[0].file_size<=sizecap and not infos[0].is_dir(),'ZIP_MEMBER');h=hashlib.sha256();count=0;dest.parent.mkdir(parents=True,exist_ok=True)
 with z.open(infos[0])as f,dest.open('xb')as out:
  for raw in iter(lambda:f.read(1024**2),b''):count+=len(raw);need(count<=sizecap,'ZIP_SIZE');h.update(raw);out.write(raw)
 need(h.hexdigest()==sha and count==infos[0].file_size,'ZIP_MEMBER_HASH');os.chmod(dest,mode)











def original_build_binding(value):
 """Validate the string fields emitted by the original GitHub build workflow."""
 need(isinstance(value,dict),'ORIGINAL_BUILD_RUN_BINDING')
 run_id=value.get('run_id');attempt=value.get('run_attempt');head=value.get('head_sha')
 need(type(run_id)is str and run_id==str(BUILD_RUN),'ORIGINAL_BUILD_RUN_BINDING')
 need(type(attempt)is str and re.fullmatch(r'[1-9][0-9]{0,5}',attempt)is not None,'ORIGINAL_BUILD_RUN_BINDING')
 need(type(head)is str and head==HEAD_SHA,'ORIGINAL_BUILD_RUN_BINDING')
 return run_id,attempt,head


def validate_build_bindings(receipt,manifest):
 receipt_binding=original_build_binding(receipt)
 manifest_binding=original_build_binding(manifest)
 need(manifest_binding==receipt_binding,'HANDOFF_MANIFEST_ORIGINAL_RUN')
 return receipt_binding


def expected_handoff_paths(stage,writer_contract):
 """Reproduce the exact v5 exporter selection; compiled copies stay outer."""
 stage=Path(stage);src=stage/'source'
 expected={
  'binaries/bootstrap','binaries/telemetry-extension','binaries/telemetry-limit-launcher',
  'tools/fixture-plan.json','tools/fixture_runner.py','tools/compat.py',
  'source/SOURCE-CANDIDATE-MANIFEST.json',
  'results/build-manifest.json','results/worker.zip','results/telemetry-layer.zip','results/fixture-derivation.json',
 }
 sm=json.loads((src/'SOURCE-CANDIDATE-MANIFEST.json').read_bytes())
 expected.update('source/'+row['path'] for row in sm['files'] if row['path'].startswith('config/'))
 expected.update('source/'+row['path'] for row in writer_contract['fixture_source_refs'])
 expected.update('source/'+obj['fixture_local_path'] for name,obj in writer_contract['objects'].items() if name.startswith('fixture_'))
 expected.update(writer_contract['objects'][name]['filename'] for name in ('image','python_overlay'))
 actual_bin_tools={str(p.relative_to(stage)) for directory in ('binaries','tools') for p in (stage/directory).rglob('*') if p.is_file()}
 need(actual_bin_tools=={'binaries/bootstrap','binaries/telemetry-extension','binaries/telemetry-limit-launcher','tools/fixture-plan.json','tools/fixture_runner.py','tools/compat.py'},'HANDOFF_FIXED_TOOL_AND_BINARY_SET')
 return expected


def validate_outer_compiled_build(artifact,stage,build,source_manifest_sha):
 """Bind the two compiled-build outputs kept beside, not inside, the inner tar."""
 artifact=Path(artifact)
 compiled=artifact/'compiled-bootstrap'
 receipt_path=artifact/'compiled-bootstrap-receipt.json'
 for p in (compiled,receipt_path):
  need(not p.is_symlink() and p.is_file(),'OUTER_COMPILED_BUILD_MEMBER:'+p.name)
 need(compiled.stat().st_size>0 and compiled.stat().st_size<=128*1024**2,'OUTER_COMPILED_BUILD_SIZE')
 need(receipt_path.stat().st_size<=64*1024,'OUTER_COMPILED_RECEIPT_SIZE')
 receipt=json.loads(receipt_path.read_bytes())
 worker_sha=digest(compiled)
 need(set(receipt)=={'status','worker_elf','worker_sha256','source_manifest_sha256','native_tests_precede_worker_build','qualification_issued'},'NATIVE_BUILD_RECEIPT_FIELDS')
 need(receipt.get('status')=='NATIVE_TESTS_PASSED_ELF_BUILT_PACKAGING_PENDING_NOT_QUALIFIED','NATIVE_BUILD_RECEIPT_STATUS')
 need(isinstance(receipt.get('worker_sha256'),str) and re.fullmatch(r'[0-9a-f]{64}',receipt['worker_sha256']) and isinstance(receipt.get('source_manifest_sha256'),str) and re.fullmatch(r'[0-9a-f]{64}',receipt['source_manifest_sha256']),'NATIVE_BUILD_RECEIPT_HASH_FIELDS')
 need(receipt.get('worker_sha256')==worker_sha==build.get('worker_sha256')==digest(stage/'binaries/bootstrap'),'BUILD_WORKER_BINDING')
 need(receipt.get('source_manifest_sha256')==source_manifest_sha==build.get('output_source_manifest_sha256'),'NATIVE_BUILD_SOURCE_BINDING')
 need(receipt.get('native_tests_precede_worker_build') is True and receipt.get('qualification_issued') is False,'NATIVE_BUILD_RECEIPT_SCOPE')
 need(receipt.get('worker_elf')==build.get('worker_elf') and isinstance(build.get('worker_elf'),dict),'NATIVE_BUILD_ELF_BINDING')
 return receipt


def restore_handoff(stage,artifact,c,root):
 need(not (artifact/'handoff.json').is_symlink() and not (artifact/'build-fixture-handoff.tar.gz').is_symlink(),'HANDOFF_RECEIPT_SYMLINK');receipt=json.loads((artifact/'handoff.json').read_bytes());archive=artifact/'build-fixture-handoff.tar.gz';need(set(receipt)=={'schema','archive_bytes','archive_sha256','manifest_sha256','run_id','run_attempt','head_sha','contract_sha256','root_review_sha256'},'HANDOFF_RECEIPT_FIELDS');need(receipt.get('schema')=='current-w-build-handoff-receipt-v1','HANDOFF_RECEIPT_SCHEMA');need(type(receipt.get('archive_bytes'))is int and not isinstance(receipt.get('archive_bytes'),bool) and 0<receipt['archive_bytes']<=256*1024**2 and isinstance(receipt.get('archive_sha256'),str) and re.fullmatch(r'[0-9a-f]{64}',receipt['archive_sha256']) and isinstance(receipt.get('manifest_sha256'),str) and re.fullmatch(r'[0-9a-f]{64}',receipt['manifest_sha256']),'HANDOFF_RECEIPT_FIELDS');need(archive.stat().st_size==receipt['archive_bytes']and digest(archive)==receipt['archive_sha256'],'HANDOFF_ARCHIVE_IDENTITY')
 original_build_binding(receipt)
 need(receipt.get('contract_sha256')==c['source_build_contract_ref']['sha256'] and receipt.get('root_review_sha256')==c['source_build_review_ref']['sha256'],'ORIGINAL_BUILD_REVIEW_BINDING')
 with tarfile.open(archive,'r:gz')as tf:
  first=tf.next();need(first is not None and first.name=='handoff-manifest.json'and first.isfile()and first.size<=1024**2,'HANDOFF_MANIFEST');raw=tf.extractfile(first).read(first.size+1);need(hashlib.sha256(raw).hexdigest()==receipt['manifest_sha256'],'HANDOFF_MANIFEST_HASH');manifest=json.loads(raw);need(manifest.get('schema')=='current-w-build-fixture-handoff-v1','HANDOFF_MANIFEST_SCHEMA');need(set(manifest)=={'schema','rows','run_id','run_attempt','head_sha','contract_sha256','root_review_sha256','source54_and_current99_compiler_parity_verified','fixture_source_projection_only'},'HANDOFF_MANIFEST_FIELDS');need(isinstance(manifest.get('rows'),list) and len(manifest['rows'])<=1000,'HANDOFF_BOUNDS');need(all(isinstance(x,dict) and set(x)=={'path','bytes','sha256','mode'} and type(x['bytes'])is int and not isinstance(x['bytes'],bool) and x['bytes']>=0 and type(x['mode'])is int and not isinstance(x['mode'],bool) and 0<=x['mode']<=0o777 and isinstance(x['sha256'],str) and re.fullmatch(r'[0-9a-f]{64}',x['sha256']) and isinstance(x['path'],str) for x in manifest['rows']),'HANDOFF_ROW_SCHEMA');need([x['path'] for x in manifest['rows']]==sorted({x['path'] for x in manifest['rows']}) and sum(x['bytes']for x in manifest['rows'])<=384*1024**2,'HANDOFF_BOUNDS')
  validate_build_bindings(receipt,manifest)
  need(manifest.get('contract_sha256')==c['source_build_contract_ref']['sha256'] and manifest.get('root_review_sha256')==c['source_build_review_ref']['sha256'],'HANDOFF_MANIFEST_ROOT_BINDING')
  need(manifest.get('source54_and_current99_compiler_parity_verified') is True and manifest.get('fixture_source_projection_only') is True,'HANDOFF_MANIFEST_SCOPE')
  for row in manifest['rows']:
   member=tf.next();rel=Path(row['path']);need(not rel.is_absolute()and '..'not in rel.parts and (rel.parts[0]in ('source','tools','binaries','results')or row['path']in {c['objects'][n]['filename']for n in ('image','python_overlay')}),'HANDOFF_PATH');need(member is not None and member.name==row['path']and member.isfile()and member.size==row['bytes'] and member.mode==row['mode'],'HANDOFF_EXACT_MEMBER');target=stage/rel;target.parent.mkdir(parents=True,exist_ok=True);h=hashlib.sha256();count=0
   with tf.extractfile(member)as source,target.open('xb')as dest:
    for block in iter(lambda:source.read(1024**2),b''):count+=len(block);need(count<=row['bytes'],'HANDOFF_MEMBER_CAP');h.update(block);dest.write(block)
   need(count==row['bytes']and h.hexdigest()==row['sha256'],'HANDOFF_MEMBER_HASH');os.chmod(target,row['mode'])
  need(tf.next()is None,'HANDOFF_EXTRA_MEMBER')
  writer_contract=json.loads(pin(root,c['source_build_contract_ref']).read_bytes())
  need({row['path'] for row in manifest['rows']}==expected_handoff_paths(stage,writer_contract),'HANDOFF_EXACT_WRITER_SELECTION')
 need(digest(stage/'binaries/telemetry-extension')==HELPER and digest(stage/'binaries/telemetry-limit-launcher')==LAUNCHER and digest(stage/'results/telemetry-layer.zip')==LAYER,'HANDOFF_NATIVE_IDENTITY');output(stage/'results/handoff-verification.json',receipt)
 required=['source/SOURCE-CANDIDATE-MANIFEST.json','tools/fixture-plan.json','tools/fixture_runner.py','tools/compat.py','binaries/bootstrap','binaries/telemetry-extension','binaries/telemetry-limit-launcher','results/build-manifest.json','results/worker.zip','results/telemetry-layer.zip','results/fixture-derivation.json']
 for rel in required:need((stage/rel).is_file()and not(stage/rel).is_symlink(),'REQUIRED_HANDOFF_MEMBER:'+rel)
 build=json.loads((stage/'results/build-manifest.json').read_bytes());sm=json.loads((stage/'source/SOURCE-CANDIDATE-MANIFEST.json').read_bytes())
 need(build.get('schema')=='isolated-current-output-w-build-v1'and build.get('status')=='BUILT_TESTED_NOT_QUALIFIED','BUILD_MANIFEST_STATUS')
 need(build.get('parent_main_source_sha256')==c['source_freeze_sha256'] and build.get('parent_main_build_sha256')==c['source_build_sha256'],'BUILD_PARENT_IDENTITY')
 need(sm.get('parent_main_source_sha256')==c['source_freeze_sha256'] and sm.get('main_build_sha256')==c['source_build_sha256'] and sm.get('qualification_issued') is False,'SOURCE_MANIFEST_IDENTITY')
 need(digest(stage/'source/SOURCE-CANDIDATE-MANIFEST.json')==build.get('output_source_manifest_sha256'),'BUILD_SOURCE_MANIFEST_BINDING')
 need(build.get('worker_sha256')==digest(stage/'binaries/bootstrap'),'BUILD_WORKER_BINDING')
 need(build.get('worker_zip_sha256')==digest(stage/'results/worker.zip'),'BUILD_WORKER_PACKAGE_BINDING')
 need(build.get('helper_sha256')==HELPER and build.get('launcher_sha256')==LAUNCHER and build.get('layer_sha256')==LAYER and build.get('overlay_sha256')==OVERLAY,'BUILD_NATIVE_DEPENDENCY_BINDING');need(build.get('helper_recompiled') is False and build.get('main_source_mutated') is False,'BUILD_SCOPE_FLAGS')
 validate_outer_compiled_build(artifact,stage,build,build.get('output_source_manifest_sha256'))
 with zipfile.ZipFile(stage/'results/worker.zip') as wz:
  members=wz.infolist();need(len(members)==1 and members[0].filename=='bootstrap' and not members[0].is_dir(),'WORKER_ZIP_MEMBER_SET');need(hashlib.sha256(wz.read(members[0])).hexdigest()==build.get('worker_sha256'),'WORKER_ZIP_ELF_BINDING')
 for key,obj in c['objects'].items():
  p=stage/obj['filename'];need(p.is_file()and not p.is_symlink()and p.stat().st_size==obj['bytes']and digest(p)==obj['sha256'],'BUILD_HANDOFF_RUNTIME_OBJECT:'+key)
 need(digest(stage/'results/telemetry-layer.zip')==c['layer_sha256'],'BUILD_HANDOFF_LAYER_IDENTITY')

def reconstruct_writer_fixture_plan(root,c,build,source_manifest_sha,build_manifest_sha):
 """Replay the pinned v5 writer with no cell-memory projection."""
 source_contract=json.loads(pin(root,c['source_build_contract_ref']).read_bytes())
 original=json.loads(pin(root,source_contract['control_refs']['fixture_plan']).read_bytes())
 base_matrix_sha=matrix_sha(original)
 need(len(original.get('cases',[]))==6 and len(original.get('negative_cases',[]))==5,'PINNED_BASE_FIXTURE_MATRIX_SHAPE')
 need(base_matrix_sha==c['base_fixture_matrix_sha256']==c['build_fixture_matrix_sha256'],'PINNED_BASE_FIXTURE_MATRIX_BINDING')
 mapping={
  original['output_bootstrap_sha256']:build['worker_sha256'],
  original['output_package_sha256']:build['worker_zip_sha256'],
  original['source_candidate_manifest_sha256']:source_manifest_sha,
  original['canonical_helper_binary_sha256']:HELPER,
  original['canonical_telemetry_layer_sha256']:LAYER,
 }
 need(all(isinstance(old,str) and old and isinstance(new,str) for old,new in mapping.items()),'FIXTURE_PLAN_REWRITE_BINDING_TYPES')
 text=json.dumps(original,sort_keys=True,indent=2)
 for before,after in mapping.items():text=text.replace(before,after)
 expected=json.loads(text)
 expected['al2023_loaded_image_id']=c['image_id']
 expected['al2023_image_config_digest']=c['image_id']
 expected['canonical_helper_source_freeze_sha256']=SOURCE
 expected['source_freeze_sha256']=source_manifest_sha
 expected['output_build_manifest_sha256']=build_manifest_sha
 expected['main_worker_sha256']=source_contract['current_worker_sha256']
 return expected


def verify_built_fixture_plan(root,c,build,source_manifest_sha,build_manifest_sha,actual):
 expected=reconstruct_writer_fixture_plan(root,c,build,source_manifest_sha,build_manifest_sha)
 need(actual==expected,'BUILD_ARTIFACT_FIXTURE_PLAN_BINDING')
 return actual

def patch_fixture_runner_next_barrier(source):
 """Require runtime and extension Next polls before each local INVOKE release."""
 helper_marker='\ndef main():\n'
 helper='''\ndef wait_for_invocation_next_barrier(runtime_state, extension_state, expected_count, timeout_seconds):
    deadline=time.monotonic()+timeout_seconds
    while True:
        with runtime_state.lock:
            runtime_next_count=runtime_state.next_count
        with extension_state.lock:
            extension_next_calls=extension_state.next_calls
        if runtime_next_count>=expected_count and extension_next_calls>=expected_count:
            return {"status":"BOTH_RUNTIME_AND_EXTENSION_NEXT_POLLED",
                    "expected_poll_count":expected_count,
                    "runtime_next_count":runtime_next_count,
                    "extension_next_calls":extension_next_calls,
                    "observed_monotonic_ns":time.monotonic_ns()}
        remaining=deadline-time.monotonic()
        if remaining<=0:
            raise RuntimeError("INVOCATION_NEXT_BARRIER_TIMEOUT:"+str(expected_count))
        time.sleep(min(0.005,remaining))
'''
 loop_marker="        for case_index,case in enumerate(runtime_cases):\n            req=case['request']; rid=case['request_id']\n"
 loop_insert="""        for case_index,case in enumerate(runtime_cases):
            req=case['request']; rid=case['request_id']
            barrier=wait_for_invocation_next_barrier(rt_state,ext_state,case_index+1,args.timeout_seconds)
            with (args.output/'invocation-next-barriers.jsonl').open('a') as barriers:
                barriers.write(json.dumps({'request_id':rid,'case_index':case_index,
                    'release_ordinal':case_index+1,**barrier},sort_keys=True)+'\\n')
"""
 need(source.count(helper_marker)==1,'FIXTURE_RUNNER_BARRIER_HELPER_ANCHOR')
 need(source.count(loop_marker)==1,'FIXTURE_RUNNER_BARRIER_LOOP_ANCHOR')
 need('wait_for_invocation_next_barrier' not in source,'FIXTURE_RUNNER_BARRIER_ALREADY_PATCHED')
 patched=source.replace(helper_marker,helper+helper_marker,1).replace(loop_marker,loop_insert,1); old="'AWS_LAMBDA_FUNCTION_MEMORY_SIZE':'1769'"; new="'AWS_LAMBDA_FUNCTION_MEMORY_SIZE':str(cases[0]['cell']['memory_mb'])"; need(patched.count(old)==1,'FUNCTIONAL_MEMORY_ENV_ANCHOR'); return patched.replace(old,new,1)


def validate_next_barrier_receipts(path,runtime_cases):
 rows=[]
 for raw in Path(path).read_bytes().splitlines():
  need(raw,'INVOCATION_NEXT_BARRIER_EMPTY_LINE')
  rows.append(json.loads(raw))
 need(len(rows)==len(runtime_cases),'INVOCATION_NEXT_BARRIER_ROW_COUNT')
 for index,(row,case) in enumerate(zip(rows,runtime_cases,strict=True)):
  ordinal=index+1
  need(row.get('request_id')==case['request_id'] and row.get('case_index')==index
       and row.get('release_ordinal')==ordinal,'INVOCATION_NEXT_BARRIER_CASE_ORDER')
  need(row.get('status')=='BOTH_RUNTIME_AND_EXTENSION_NEXT_POLLED'
       and row.get('expected_poll_count')==ordinal
       and type(row.get('runtime_next_count'))is int and row['runtime_next_count']>=ordinal
       and type(row.get('extension_next_calls'))is int and row['extension_next_calls']>=ordinal
       and type(row.get('observed_monotonic_ns'))is int and row['observed_monotonic_ns']>0,
       'INVOCATION_NEXT_BARRIER_NOT_PROVEN')
 return rows


def expected_runtime_cases(plan):
 need(isinstance(plan.get('cases'),list) and len(plan['cases'])==6
      and isinstance(plan.get('negative_cases'),list) and len(plan['negative_cases'])==5,
      'INVOCATION_NEXT_BARRIER_MATRIX_SHAPE')
 ids=[row.get('request_id') for row in plan['cases']]
 ids.extend('linux-negative-'+name.replace('_','-') for name in
            ('bad_bytes','bad_rows','bad_schema','bad_digest','corrupt_full_get'))
 need(all(isinstance(x,str) and x for x in ids) and len(ids)==11 and len(set(ids))==11,
      'INVOCATION_NEXT_BARRIER_REQUEST_IDS')
 return [{'request_id':rid} for rid in ids]


def execute_qualification(root,stage,c,deadline,artifact):
 restore_handoff(stage,artifact,c,root);results=stage/'results';toolsdir=stage/'tools';src=stage/'source';binaries=stage/'binaries';worker_sha=digest(binaries/'bootstrap');manifest_sha=digest(src/'SOURCE-CANDIDATE-MANIFEST.json')
 plan_path=toolsdir/'fixture-plan.json'
 base_plan=json.loads(plan_path.read_bytes())
 build=json.loads((results/'build-manifest.json').read_bytes())
 source_manifest_sha=digest(src/'SOURCE-CANDIDATE-MANIFEST.json')
 build_manifest_sha=digest(results/'build-manifest.json')
 plan=verify_built_fixture_plan(root,c,build,source_manifest_sha,build_manifest_sha,base_plan)
 write(toolsdir/'fixture-plan-original-build.json',enc(base_plan))
 tmp=toolsdir/'.fixture-plan-low-memory.tmp'
 write(tmp,enc(plan))
 os.replace(tmp,plan_path)
 for name in ('image','python_overlay'):
  obj=c['objects'][name];need((stage/obj['filename']).stat().st_size==obj['bytes']and digest(stage/obj['filename'])==obj['sha256'],'HANDOFF_RUNTIME_OBJECT_IDENTITY')
 stager=load(root,c['runtime_stager_ref'],'w_runtime_stager');stager.extract_overlay_tar(stage/c['objects']['python_overlay']['filename'],stage/'python-runtime',pin(root,c['overlay_manifest_ref']))
 checked(['docker','load','--input',str(stage/c['objects']['image']['filename'])],stage,results/'runtime-logs','docker-load',deadline,180);checked(['docker','image','inspect',c['image_id']],stage,results/'runtime-logs','docker-image-inspect',deadline,30)
 tls=stage/'private-tls';fixture=results/'fixture';fixture.mkdir();name='current-output-w-'+os.environ['GITHUB_RUN_ID'];key=tls/'server-leaf.key'
 tls_module=load(root,c['tls_helper_ref'],'w_tls_fixture_v1')
 try:
  cert_receipt=tls_module.generate(tls);ca=tls/'test-ca.crt';key=tls/'server-leaf.key';cert=tls/'server-leaf.crt'
  output(tls/'setup.json',cert_receipt)
  runner=toolsdir/'fixture_runner.py';base_runner=runner.read_text();derivation=json.loads((results/'fixture-derivation.json').read_bytes())
  need(digest(runner)==derivation.get('runner_sha256'),'BUILD_HANDOFF_RUNNER_BINDING')
  need(digest(runner)==HANDOFF_RUNNER_SHA,'BUILD_HANDOFF_RUNNER_SHA_EXPECTED')
  need(derivation.get('plan_sha256')==HANDOFF_PLAN_SHA,'BUILD_HANDOFF_BASE_PLAN_SHA_EXPECTED')
  low_plan_sha=hashlib.sha256(enc(plan)).hexdigest()
  patched=tls_module.patch_fixture_runner(base_runner);patched=patch_fixture_runner_next_barrier(patched);output_module=load(root,c['candidate_refs']['output_roundtrip_module'],'w_output_roundtrip_v1');patched=output_module.patch_runner(patched)
  patched=patch_fixture_runner_plan_sha(root,c,patched,derivation,low_plan_sha)
  patched_runner=toolsdir/'fixture_runner-v8.py';write(patched_runner,patched.encode())
  output(results/'tls-runner-patch.json',{'schema':'w-tls-runner-patch-v3','base_runner_sha256':digest(runner),'derivation_runner_sha256':derivation['runner_sha256'],'derivation_base_plan_sha256':derivation['plan_sha256'],'candidate_plan_sha256':low_plan_sha,'candidate_runner_sha256':digest(patched_runner),'tls_helper_ref':c['tls_helper_ref'],'matrix_case_counts_unchanged':True,'runtime_extension_next_barrier':True,'strict_plan_sha_guard_preserved':True,'private_keys_archived':False})
  docker=['docker','run','--name',name,'--rm','--platform','linux/amd64','--network','none','--read-only','--memory=2g','--memory-swap=2g','--cpus=2','--pids-limit=96','--cap-drop=ALL','--security-opt=no-new-privileges','--user',str(os.getuid())+':'+str(os.getgid()),'--tmpfs','/tmp:rw,nosuid,nodev,size=2g','--tmpfs','/var/tmp:rw,nosuid,nodev,size=32m']
  for host,dest,ro in [(src,'/sources',True),(toolsdir,'/tools',True),(binaries,'/bin-input',True),(binaries,'/opt/granular-telemetry',True),(stage/'python-runtime','/var/lang',True),(tls,'/tls',True),(fixture,'/results',False)]:docker+=['--mount','type=bind,src='+str(host)+',dst='+dest+(',readonly'if ro else '')]
  for value in ['PYTHONDONTWRITEBYTECODE=1','PYTHONPATH=/sources/python','QUALIFICATION_TLS_CA_CERTIFICATE=/tls/test-ca.crt','QUALIFICATION_TLS_SERVER_CERTIFICATE=/tls/server-leaf.crt','QUALIFICATION_TLS_PRIVATE_KEY=/tls/server-leaf.key','QUALIFICATION_TLS_SETUP_RECEIPT=/tls/setup.json']:docker+=['--env',value]
  docker+=['--entrypoint','/var/lang/bin/python3.12',c['image_id'],'-B','/tools/fixture_runner-v8.py','--plan','/tools/fixture-plan.json','--source-root','/sources','--compat-harness','/tools/compat.py','--worker','/bin-input/bootstrap','--launcher','/bin-input/telemetry-limit-launcher','--extension','/opt/granular-telemetry/telemetry-extension','--output','/results','--timeout-seconds','120']
  try:checked(docker,stage,results/'runtime-logs','functional-W-matrix',deadline,1500)
  finally:subprocess.run(['docker','rm','--force',name],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=20)
  output_module.validate_saved_output_roundtrips(fixture,plan)
 finally:
  secret=key.read_bytes() if key.exists() else b''
  shutil.rmtree(tls,ignore_errors=True)
  for p in results.rglob('*'):
   if p.is_file():
    need(p.stat().st_size<=128*1024**2,'RESULT_MEMBER_CAP');tail=b''
    with p.open('rb')as f:
     for raw in iter(lambda:f.read(1024**2),b''):
      data=tail+raw;need(not(secret and secret in data)and not re.search(rb'-----BEGIN (?:RSA |EC )?PRIVATE KEY-----\r?\n',data),'PRIVATE_KEY_IN_RESULTS');tail=data[-4096:]
 summary=json.loads((fixture/'summary.json').read_bytes());need(summary['status']=='SUCCESS'and summary['positive_cases']==6 and summary['negative_cases']==5 and summary.get('output_roundtrip_cases')==6 and summary['lambda_memory_qualification']is False,'FUNCTIONAL_MATRIX_NOT_QUALIFIED');barriers=validate_next_barrier_receipts(fixture/'invocation-next-barriers.jsonl',expected_runtime_cases(plan));need(len(barriers)==11,'INVOCATION_NEXT_BARRIER_MATRIX_COUNT');need(sum(p.stat().st_size for p in results.rglob('*')if p.is_file())<=MAX_OUTPUT,'RESULT_TOTAL_CAP');output(results/'terminal.json',{'status':'PREBUILT_WORKER_AND_LOCAL_FUNCTIONAL_MATRIX_PASSED_NOT_NATIVE_OR_LAMBDA_QUALIFICATION','source_build_run_id':BUILD_RUN,'source_build_artifact_id':BUILD_ARTIFACT_ID,'worker_sha256':worker_sha,'helper_sha256':HELPER,'launcher_sha256':LAUNCHER,'layer_sha256':LAYER,'output_source_manifest_sha256':manifest_sha,'qualification_scope':'LOCAL_AL2023_LOW_MEMORY_CONFIGURATION_FUNCTIONAL_ONLY_NOT_RESOURCE_ENVELOPE_OR_LAMBDA_MEMORY_OR_PERFORMANCE','next_poll_barrier':'RUNTIME_AND_EXTENSION_NEXT_BEFORE_EACH_INVOKE','next_poll_barrier_rows':len(barriers),'native_rebuild':False,'main_source_mutated':False,'aws_called':False,'lambda_invoked':False,'root_qualification_issued':False,'simulated_lambda_memory_mb':1769,'local_container_memory_limit_bytes':2*1024**3,'resource_envelope_claim':False})

def matrix_sha(plan):
 return hashlib.sha256(json.dumps({'cases':plan.get('cases'),'negative_cases':plan.get('negative_cases')},sort_keys=True,separators=(',',':'),ensure_ascii=False).encode()).hexdigest()

def reviewed_workflow_path(root,workflow_file):
 root=root.resolve();given=Path(workflow_file)
 need(not given.is_absolute()and given.as_posix()==WORKFLOW_REPO_REL and '..'not in given.parts,'WORKFLOW_PATH_BINDING')
 need(len(root.parents)>5,'CAP_REPOSITORY_ROOT_REQUIRED')
 repo_root=root.parents[5]
 need(root==(repo_root/CAP_REPO_REL).resolve(),'CAP_REPOSITORY_ROOT_BINDING')
 return safe(repo_root,WORKFLOW_REPO_REL)

def resolve_reviewed_workflow(root,workflow_file,workflow_ref):
 actual=reviewed_workflow_path(root,workflow_file)
 need(actual.stat().st_size==workflow_ref['bytes']and digest(actual)==workflow_ref['sha256'],'WORKFLOW_BYTES_BINDING')
 return actual

def validate_workflow_binding(root,contract,workflow_file):
 # The runner passes CAP/capture-v10 as --root. The candidate copy is CAP-relative,
 # while workflow_ref.path intentionally names the file from the repository root.
 root=Path(root).resolve()
 candidate=pin(root,contract['candidate_refs']['workflow'])
 actual=resolve_reviewed_workflow(root,workflow_file,contract['workflow_ref'])
 need(digest(actual)==digest(candidate),'WORKFLOW_CANDIDATE_BYTES_BINDING')
 return candidate,actual

def cell_matrix_sha(plan):
 payload={'cases':[{'request_id':row['request_id'],'cell':row['cell']} for row in plan.get('cases',[])],
          'negative_cases':plan.get('negative_cases')}
 return hashlib.sha256(json.dumps(payload,sort_keys=True,separators=(',',':'),ensure_ascii=False).encode()).hexdigest()


def validate_low_memory_matrix(root,c,base,actual):
 workload=json.loads(pin(root,c['workload_catalog_ref']).read_bytes())
 expected_ids={f"W{fmt}-{n}-m1769" for fmt in ('ipc','parquet') for n in (1000,10000,100000)}
 need(len(actual.get('cases',[]))==6 and {row['cell'].get('cell_id') for row in actual['cases']}==expected_ids,'LOW_MEMORY_CELL_SET')
 need(actual.get('negative_cases')==base.get('negative_cases') and len(actual['negative_cases'])==5,'NEGATIVE_MATRIX_CHANGED')
 need([row['request_id'] for row in actual['cases']]==[row['request_id'] for row in base['cases']],'LOW_MEMORY_REQUEST_ID_ORDER')
 catalog_by_id={row['cell_id']:row for row in workload['output_cells']}
 for base_case,case in zip(base['cases'],actual['cases'],strict=True):
  cell=case['cell'];need(cell==base_case['cell'],'LOW_MEMORY_ORIGINAL_CELL_CHANGED')
  target=catalog_by_id.get(cell.get('cell_id'));need(target is not None,'LOW_MEMORY_CELL_NOT_IN_CATALOG')
  for key in ('memory_mb','format','row_count','scale_factor','target_partitions'):
   need(cell.get(key)==target.get(key),("LOW_MEMORY_CATALOG_BINDING:"+key))
  need(cell.get('memory_mb')==1769 and cell.get('query')==cell.get('cell_id'),'LOW_MEMORY_CONFIG_BINDING')
  need(case['request'].get('preinvoke_snapshot',{}).get('values',{}).get('memory_mb')==1769,'LOW_MEMORY_REQUEST_CONFIG_BINDING')
 need(cell_matrix_sha(actual)==cell_matrix_sha(base),'ORIGINAL_CELL_MATRIX_CHANGED')
 return actual


def preflight(root,contract,review,reviewsha,workflow_file):
 raw=contract.read_bytes();c=json.loads(raw);rraw=review.read_bytes();need(hashlib.sha256(rraw).hexdigest()==reviewsha,'ROOT_REVIEW_SHA');r=json.loads(rraw)
 need(str(Path(review).resolve().relative_to(root))==c.get('root_review_path'),'ROOT_REVIEW_PATH_BINDING')
 need(c.get('schema')=='current-output-w-low-memory-qualification-inputs-v1' and c.get('qualification_only') is True,'LOW_MEMORY_QUALIFICATION_ONLY_CONTRACT_REQUIRED')
 need(os.environ.get('GITHUB_EVENT_NAME')=='workflow_dispatch' and os.environ.get('GITHUB_REF')=='refs/heads/codex/lambda-granular-v3-r10','MANUAL_DISPATCH_BRANCH_ONLY')
 need(platform.system()=='Linux' and platform.machine()=='x86_64','HOSTED_LINUX_AMD64_REQUIRED')
 need(r.get('schema')=='current-output-w-low-memory-qualification-root-review-v1' and r.get('status')=='ROOT_REVIEWED_W_LOW_MEMORY_LOCAL_FUNCTIONAL_QUALIFICATION_ONLY','ROOT_LOW_MEMORY_QUALIFICATION_REVIEW_REQUIRED')
 need(r.get('contract_sha256')==hashlib.sha256(raw).hexdigest() and r.get('driver_sha256')==digest(Path(__file__)),'ROOT_REVIEW_CANDIDATE_BINDING')
 need(r.get('tls_helper_sha256')==digest(pin(root,c['tls_helper_ref'])),'ROOT_REVIEW_TLS_HELPER_BINDING')
 need(r.get('base_fixture_runner_sha256')==c['fixture_runner_base_ref']['sha256'] and r.get('runner_patch_method')==c['runner_patch_method'],'ROOT_REVIEW_FIXTURE_PATCH_BINDING')
 workflow,actual_workflow=validate_workflow_binding(root,c,workflow_file)
 need(r.get('workflow_sha256')==digest(workflow),'ROOT_REVIEW_WORKFLOW_BINDING')
 need(r.get('source_build_contract_sha256')==c['source_build_contract_ref']['sha256'] and r.get('source_build_review_sha256')==c['source_build_review_ref']['sha256'],'ROOT_REVIEW_ORIGINAL_BUILD_REVIEW')
 need(r.get('build_artifact')==c['build_artifact'],'ROOT_REVIEW_BUILD_ARTIFACT_BINDING')
 expected_artifact={'id':BUILD_ARTIFACT_ID,'name':BUILD_ARTIFACT_NAME,'bytes':BUILD_ARTIFACT_BYTES,'sha256':BUILD_ARTIFACT_SHA,'run_id':BUILD_RUN,'head_sha':HEAD_SHA}
 need({k:c['build_artifact'].get(k) for k in expected_artifact}==expected_artifact and c['build_artifact'].get('expired') is False,'FIXED_SUCCESSFUL_BUILD_ARTIFACT_REQUIRED')
 need(c['build_artifact'].get('created_at')=='2026-11-06T19:34:14Z' and c['build_artifact'].get('expires_at')=='2026-11-13T19:34:10Z','BUILD_ARTIFACT_LIFETIME_BINDING')
 need(c.get('native_rebuild') is False and c.get('lambda_invoked') is False and c.get('aws_called') is False and c.get('deployment') is False,'NO_BUILD_OR_CLOUD_SCOPE')
 need(r.get('native_rebuild') is False and r.get('lambda_invoked') is False and r.get('aws_called') is False and r.get('deployment') is False,'ROOT_REVIEW_SCOPE_FLAGS')
 need(r.get('matrix_positive_cases')==6 and r.get('matrix_negative_cases')==5 and r.get('fixture_matrix_sha256')==c['fixture_matrix_sha256'] and r.get('memory_mb')==1769,'ROOT_REVIEW_MATRIX_BINDING')
 need(r.get('base_fixture_matrix_sha256')==c['base_fixture_matrix_sha256'] and r.get('cell_matrix_sha256')==c['cell_matrix_sha256'],'ROOT_REVIEW_ORIGINAL_MATRIX_BINDING')
 need(c.get('fixture_matrix_sha256')==c.get('low_memory_fixture_matrix_sha256'),'LOW_MEMORY_PLAN_BINDING')
 candidate_rows=sorted(c.get('candidate_refs',{}).values(),key=lambda x:x['path'])
 reviewed_rows=sorted(r.get('candidate_files',[]),key=lambda x:x.get('path',''))
 need(reviewed_rows==candidate_rows,'ROOT_REVIEW_EXACT_CANDIDATE_FILE_SET')
 for row in candidate_rows:pin(root,row)
 for row in (c['source_build_contract_ref'],c['source_build_review_ref'],c['fixture_runner_base_ref'],c['runtime_stager_ref'],c['overlay_manifest_ref']):pin(root,row)
 source_contract=json.loads(pin(root,c['source_build_contract_ref']).read_bytes())
 base_fixture_plan=json.loads(pin(root,source_contract['control_refs']['fixture_plan']).read_bytes())
 need(matrix_sha(base_fixture_plan)==c['base_fixture_matrix_sha256']==c['build_fixture_matrix_sha256'],'PINNED_BASE_FIXTURE_MATRIX_BINDING')
 need(cell_matrix_sha(base_fixture_plan)==c['cell_matrix_sha256'],'PINNED_ORIGINAL_CELL_MATRIX_BINDING')
 build_ref=c['candidate_refs']['output_build_manifest'];build_raw=pin(root,build_ref).read_bytes();build=json.loads(build_raw)
 need(build.get('schema')=='isolated-current-output-w-build-v1' and build.get('status')=='BUILT_TESTED_NOT_QUALIFIED','LOW_MEMORY_BUILD_MANIFEST_STATUS')
 need(build.get('parent_main_source_sha256')==c['source_freeze_sha256'] and build.get('parent_main_build_sha256')==c['source_build_sha256'],'LOW_MEMORY_BUILD_PARENT')
 need(build.get('worker_sha256')==build.get('worker_elf',{}).get('sha256')==c['worker_sha256'] and build.get('worker_zip_sha256')==c['worker_zip_sha256'],'LOW_MEMORY_BUILD_WORKER_BINDING')
 need(build.get('output_source_manifest_sha256')==c['output_source_manifest_sha256'],'LOW_MEMORY_BUILD_SOURCE_BINDING')
 need(build.get('helper_sha256')==HELPER and build.get('launcher_sha256')==LAUNCHER and build.get('layer_sha256')==LAYER and build.get('overlay_sha256')==OVERLAY,'LOW_MEMORY_BUILD_DEPENDENCIES')
 need(build.get('helper_recompiled') is False and build.get('main_source_mutated') is False,'LOW_MEMORY_BUILD_SCOPE')
 low_expected=reconstruct_writer_fixture_plan(root,c,build,build['output_source_manifest_sha256'],hashlib.sha256(build_raw).hexdigest())
 static=json.loads(pin(root,c['candidate_refs']['low_memory_fixture_plan']).read_bytes())
 need(low_expected==static,'LOW_MEMORY_STATIC_PLAN_BINDING')
 validate_low_memory_matrix(root,c,base_fixture_plan,static)
 need(matrix_sha(static)==c['fixture_matrix_sha256'],'LOW_MEMORY_FULL_PLAN_HASH')
 for name,row in c.get('candidate_refs',{}).items():pin(root,row)
 need(c['source_build_contract_ref']['sha256']==hashlib.sha256(pin(root,c['source_build_contract_ref']).read_bytes()).hexdigest(),'SOURCE_BUILD_CONTRACT_SHA')
 need(c['source_build_review_ref']['sha256']==hashlib.sha256(pin(root,c['source_build_review_ref']).read_bytes()).hexdigest(),'SOURCE_BUILD_REVIEW_SHA')
 return c

if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('--root',type=Path,required=True);p.add_argument('--contract',type=Path,required=True);p.add_argument('--review',type=Path,required=True);p.add_argument('--review-sha256',required=True);p.add_argument('--workflow-file',type=Path,required=True);p.add_argument('--stage',type=Path,required=True);p.add_argument('--build-artifact',type=Path,required=True);p.add_argument('--preflight-only',action='store_true');p.add_argument('--execute',action='store_true');a=p.parse_args();root=a.root.resolve();c=preflight(root,a.contract,a.review,a.review_sha256,a.workflow_file)
 if not a.execute:
  need(a.preflight_only and not a.stage.exists(),'PREFLIGHT_ONLY_MODE');print('W_TLS_QUALIFICATION_PREFLIGHT_ONLY')
 else:
  need(not a.preflight_only and not a.stage.exists(),'FRESH_QUALIFICATION_STAGE_REQUIRED');a.stage.mkdir(parents=True);c['_contract_sha256']=digest(a.contract);c['_review_sha256']=a.review_sha256
  try:
   start=float(os.environ['OUTPUT_W_JOB_START_MONOTONIC']);deadline=start+1500;need(deadline>time.monotonic(),'HOSTED_JOB_WINDOW_EXPIRED');execute_qualification(root,a.stage.resolve(),c,deadline,a.build_artifact.resolve())
  except BaseException as e:
   (a.stage/'results').mkdir(exist_ok=True);output(a.stage/'results/failure.json',{'status':'FAILED_NO_QUALIFICATION','error_class':type(e).__name__,'reason':str(e)[:200]if isinstance(e,Refused)else 'EXTERNAL_FAILURE_SEE_BOUNDED_LOGS','aws_called':False,'lambda_invoked':False,'native_rebuild':False});raise
