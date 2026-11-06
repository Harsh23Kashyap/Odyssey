"""Finite hosted current-W build and AL2023 functional qualification. No AWS clients."""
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
class Refused(ValueError):pass
def need(v,c):
 if not v:raise Refused(c)
def digest(p):
 h=hashlib.sha256()
 with Path(p).open('rb')as f:
  for raw in iter(lambda:f.read(1024**2),b''):h.update(raw)
 return h.hexdigest()
def enc(d):return(json.dumps(d,indent=2,sort_keys=True,allow_nan=False)+'\n').encode()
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
def download(obj,dest,deadline):
 if obj.get('github_artifact'):
  origin=Path(os.environ['OUTPUT_W_GITHUB_INPUTS'])/obj['github_artifact']['directory']/obj['github_artifact']['member'];need(origin.is_file()and not origin.is_symlink()and origin.stat().st_size==obj['bytes']and digest(origin)==obj['sha256'],'GH_ARTIFACT_INNER_HASH');shutil.copyfile(origin,dest);return
 need(re.fullmatch(r'[A-Z][A-Z0-9_]+',obj['secret'])and obj['bytes']<=1024**3,'DOWNLOAD_CONTRACT');url=os.environ.get(obj['secret'],'');need(url.startswith('https://')and '\n'not in url and '"'not in url,'MISSING_SCOPED_HTTPS_URL');seconds=min(600,int(deadline-time.monotonic()));need(seconds>0,'DOWNLOAD_DEADLINE')
 # URL exists only in stdin; never argv/log/error text or persisted config.
 p=subprocess.run(['curl','--config','-','--fail','--silent','--location','--retry','0','--connect-timeout','20','--max-time',str(seconds),'--max-filesize',str(obj['bytes']),'--output',str(dest)],input=('url = "'+url+'"\n').encode(),stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=seconds+5)
 need(p.returncode==0,'SCOPED_DOWNLOAD_FAILED:'+obj['filename']);need(dest.stat().st_size==obj['bytes']and digest(dest)==obj['sha256'],'FULL_DOWNLOAD_HASH:'+obj['filename'])
def zip_member(z,name,dest,sha,sizecap,mode=0o755):
 infos=[x for x in z.infolist()if x.filename==name];need(len(infos)==1 and infos[0].file_size<=sizecap and not infos[0].is_dir(),'ZIP_MEMBER');h=hashlib.sha256();count=0;dest.parent.mkdir(parents=True,exist_ok=True)
 with z.open(infos[0])as f,dest.open('xb')as out:
  for raw in iter(lambda:f.read(1024**2),b''):count+=len(raw);need(count<=sizecap,'ZIP_SIZE');h.update(raw);out.write(raw)
 need(h.hexdigest()==sha and count==infos[0].file_size,'ZIP_MEMBER_HASH');os.chmod(dest,mode)
def source_manifest(root):
 rows=[]
 for p in sorted(root.rglob('*')):
  need(not p.is_symlink(),'SOURCE_SYMLINK')
  if p.is_file()and p.name!='SOURCE-CANDIDATE-MANIFEST.json':rows.append({'path':str(p.relative_to(root)),'bytes':p.stat().st_size,'sha256':digest(p),'mode':p.stat().st_mode&0o777})
 return {'schema':'current-output-w-materialized-source-v1','files':rows,'parent_main_source_sha256':SOURCE,'main_build_sha256':BUILD,'source54_base_sha256':BASE_SOURCE,'approved_overlay_sha256':OVERLAY,'qualification_issued':False}
def apply_source_additions(root,src,c):
 need(set(c['source_additions'])=={'config/output-fixture-catalog.json','config/w-output-interface-regression-cases-v1.json','config/w-output-event-catalog-v1.json','testdata/output-fixture/W1000.json','testdata/output-fixture/W10000.json','testdata/output-fixture/W100000.json'},'EXACT_COMPLETE_W_ADDITIONS')
 for rel,row in c['source_additions'].items():
  need(not(src/rel).exists(),'NO_ADDITION_OVERWRITE');p=pin(root,row);dest=src/rel;dest.parent.mkdir(parents=True,exist_ok=True);dest.write_bytes(p.read_bytes());os.chmod(dest,0o644)

def include_byte_targets(source_path,text):
 import posixpath
 for value in re.findall(r'include_bytes!\s*\(\s*"([^"\n]+)"\s*\)',text):
  target=posixpath.normpath(posixpath.join(str(Path(source_path).parent),value));need(not target.startswith('../')and not target.startswith('/'),'UNSAFE_COMPILE_TIME_INCLUDE');yield target

def verify_overlay_include_closure(root,c):
 base=json.loads(pin(root,c['base_manifest_ref']).read_bytes());paths={row['path']for row in base['members']}|set(c['source_additions'])|{row['path']for row in c['fixture_source_refs']}|{obj['fixture_local_path']for name,obj in c['objects'].items()if name.startswith('fixture_')};checked=[]
 for rel,row in c['source_overrides'].items():
  if rel.endswith('.rs'):
   for target in include_byte_targets(rel,pin(root,row).read_text()):need(target in paths,'MISSING_COMPILE_TIME_INPUT:'+target);checked.append({'source':rel,'target':target})
 return checked

def verify_materialized_include_closure(src):
 checked=[]
 for directory in ('src','crates'):
  for source in (src/directory).rglob('*.rs'):
   for target in include_byte_targets(str(source.relative_to(src)),source.read_text()):need((src/target).is_file()and not(src/target).is_symlink(),'MISSING_MATERIALIZED_COMPILE_TIME_INPUT:'+target);checked.append({'source':str(source.relative_to(src)),'target':target})
 return checked

def materialize(root,stage,c):
 verifier=load(root,c['control_refs']['source_verifier'],'w_source_verifier');baseobj=c['objects']['source'];src=stage/'source';proof=verifier.extract_source_bundle(stage/baseobj['filename'],src,{'bytes':baseobj['bytes'],'sha256':baseobj['sha256']},BASE_SOURCE)
 base=json.loads(pin(root,c['base_manifest_ref']).read_bytes());rows={r['path']:r for r in base['members']};need(len(rows)==24408,'SOURCE54_MEMBER_COUNT');freeze=json.loads(pin(root,c['freeze_ref']).read_bytes());current={r['path']:r for r in freeze['artifacts']};need(c['freeze_ref']['sha256']==SOURCE,'SOURCE99_FREEZE_PIN')
 allowed={'config/model-protocol.json','src/auxiliary.rs','src/bin/bootstrap.rs','src/s3.rs'};need(set(c['source_overrides'])==allowed,'EXACT_COMPLETE_W_OVERRIDE_SET')
 for rel,row in rows.items():
  actual=current.get(rel);need(actual is not None,'CURRENT_NATIVE_PATH_MISSING:'+rel)
  if rel!='config/model-protocol.json':need((actual['bytes'],actual['sha256'])==(row['bytes'],row['sha256']),'CURRENT_NATIVE_INPUT_DRIFT:'+rel)
  need((src/rel).stat().st_mode&0o777==row['mode'],'BASE_MODE_DRIFT')
 for rel in sorted(c['source_overrides']):
  row=c['source_overrides'][rel];p=pin(root,row);need(rel in allowed,'SOURCE_OVERRIDE_SCOPE');need(row['sha256']==c['approved_native_override_shas'][rel]and(rel!='config/model-protocol.json'or row['sha256']==current[rel]['sha256']),'SOURCE_OVERRIDE_IDENTITY');target=src/rel;target.write_bytes(p.read_bytes());os.chmod(target,rows[rel]['mode'])
 apply_source_additions(root,src,c)
 # The fixture Python/config is exact current frozen controller source, separately
 # represented in the output source manifest. No old Python source is relabelled.
 for row in c['fixture_source_refs']:
  rel=row['path'];need(rel.startswith(('python/','config/')),'FIXTURE_SOURCE_SCOPE');need(current.get(rel,{}).get('sha256')==row['sha256']and current[rel]['bytes']==row['bytes'],'CURRENT_FIXTURE_SOURCE_DRIFT');p=pin(root,c['fixture_source_body_refs'][rel]);need(p.stat().st_size==row['bytes']and digest(p)==row['sha256'],'IMMUTABLE_FIXTURE_BODY_IDENTITY');dest=src/rel;dest.parent.mkdir(parents=True,exist_ok=True);dest.write_bytes(p.read_bytes());os.chmod(dest,0o644)
 for name,obj in c['objects'].items():
  if name.startswith('fixture_'):
   dest=src/obj['fixture_local_path'];need(not dest.exists()and '..'not in Path(obj['fixture_local_path']).parts,'FIXTURE_DESTINATION');dest.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(stage/obj['filename'],dest)
 # Recheck every original native member against the exact approved overlays.
 for rel,row in rows.items():
  expected=c['source_overrides'].get(rel,row);need(digest(src/rel)==expected['sha256'],'FINAL_NATIVE_SOURCE_DRIFT:'+rel)
 verify_materialized_include_closure(src)
 manifest=source_manifest(src);need(len(manifest['files'])==c['expected_source_members'],'FULL_SOURCE_MEMBER_COUNT');output(src/'SOURCE-CANDIDATE-MANIFEST.json',manifest);output(stage/'results/source-materialization.json',{'source54_extraction':proof,'source_manifest_sha256':digest(src/'SOURCE-CANDIDATE-MANIFEST.json'),'members':len(manifest['files']),'native_base_source_rows':24408,'W_added_source_rows':6,'source_overrides':c['source_overrides'],'main_source_edited':False});return src

def restore_tools(root,stage,c):
 raw=stage/c['objects']['toolchain']['filename'];archive=stage/'toolchain.tar.gz'
 if c['objects']['toolchain'].get('github_artifact'):archive=raw
 else:
  with zipfile.ZipFile(raw)as z:zip_member(z,'hosted-native-toolchain.tar.gz',archive,c['toolchain_tar_sha256'],1024**3,0o600)
 need(digest(archive)==c['toolchain_tar_sha256'],'TOOLCHAIN_TAR_HASH')
 provision=load(root,c['control_refs']['provisioner'],'w_toolchain_provision');dest=stage/'toolchain-extract';provision.safe_extract(archive,dest,max_expanded=8*1024**3,max_members=200000);prefix=Path('/home/runner/work/_temp/edinburgh-granular-v3-toolchain');need(not prefix.exists(),'TOOLCHAIN_DESTINATION_EXISTS');os.replace(dest/prefix.name,prefix)
 driver=load(root,c['control_refs']['native_driver'],'w_native_driver');tool=driver.validate_toolchain(pin(root,c['toolchain_manifest_ref']),c['toolchain_manifest_ref']['sha256'],pin(root,c['toolchain_review_ref']),c['toolchain_review_ref']['sha256']);return driver,tool

def prepare_fixture(root,stage,c,src,worker_sha,package_sha,manifest_sha):
 plan=json.loads(pin(root,c['control_refs']['fixture_plan']).read_bytes());original=json.loads(json.dumps(plan));mapping={original['output_bootstrap_sha256']:worker_sha,original['output_package_sha256']:package_sha,original['source_candidate_manifest_sha256']:manifest_sha,original['canonical_helper_binary_sha256']:HELPER,original['canonical_telemetry_layer_sha256']:LAYER}
 text=json.dumps(plan,sort_keys=True,indent=2)
 for a,b in mapping.items():text=text.replace(a,b)
 plan=json.loads(text);plan['al2023_loaded_image_id']=c['image_id'];plan['al2023_image_config_digest']=c['image_id'];plan['canonical_helper_source_freeze_sha256']=SOURCE;plan['source_freeze_sha256']=manifest_sha;plan['output_build_manifest_sha256']=digest(stage/'results/build-manifest.json');plan['main_worker_sha256']=c['current_worker_sha256'];need(len(plan['cases'])==6 and len(plan['negative_cases'])==5,'FIXTURE_CASES_CHANGED');pp=stage/'tools/fixture-plan.json';output(pp,plan)
 runner=pin(root,c['control_refs']['fixture_runner']).read_text();mapping.update({'13b78ffc7cca4c437eca8d863d86effc230761a7c8f14d1d5296ddccbb9875bb':LAUNCHER,'3105f16745eb6cec489561b31feaf8e836540f84feb4cef04defa86e2113d868':digest(pp),'689de44199893d8db64e46786e2f3588878eeadc930dfa995c08aaad30762e6e':digest(src/'python/exporter_memory_fixture.py')})
 for a,b in mapping.items():runner=runner.replace(a,b)
 runner=runner.replace('guest loopback only; outer QEMU guest no NIC','container loopback only; native hosted container network=none').replace('AL2023 amd64 guest in QEMU TCG; no NIC','native hosted AL2023 amd64 container; network=none');compile(runner,'derived-fixture-runner.py','exec');rp=stage/'tools/fixture_runner.py';write(rp,runner.encode());shutil.copyfile(pin(root,c['control_refs']['compat_harness']),stage/'tools/compat.py');output(stage/'results/fixture-derivation.json',{'plan_sha256':digest(pp),'runner_sha256':digest(rp),'original_runner_ref':c['control_refs']['fixture_runner'],'mapping':mapping,'worker_sha256':worker_sha,'helper_sha256':HELPER,'launcher_sha256':LAUNCHER,'layer_sha256':LAYER,'source_manifest_sha256':manifest_sha,'qualification_issued':False})
def verify_materialized_source(src,expected_manifest_sha):
 need(digest(src/'SOURCE-CANDIDATE-MANIFEST.json')==expected_manifest_sha,'SOURCE_MANIFEST_CHANGED');manifest=json.loads((src/'SOURCE-CANDIDATE-MANIFEST.json').read_bytes());expected={x['path']for x in manifest['files']}|{'SOURCE-CANDIDATE-MANIFEST.json'};actual={str(p.relative_to(src))for p in src.rglob('*')if p.is_file()};need(actual==expected,'SOURCE_PATHSET_CHANGED')
 for row in manifest['files']:
  p=safe(src,row['path']);need(p.stat().st_size==row['bytes']and digest(p)==row['sha256']and p.stat().st_mode&0o777==row['mode'],'SOURCE_BYTES_OR_MODE_CHANGED:'+row['path'])

def bounded_download_deadline(job_deadline,effective_expiry_epoch,now_mono=None,now_epoch=None):
 now_mono=time.monotonic()if now_mono is None else now_mono;now_epoch=datetime.now(timezone.utc).timestamp()if now_epoch is None else now_epoch
 need(effective_expiry_epoch-now_epoch>=480,'SCOPED_READ_URL_EXPIRY_TOO_SHORT');deadline=min(job_deadline,now_mono+420,now_mono+(effective_expiry_epoch-now_epoch)-30);need(deadline>now_mono,'DOWNLOAD_JOB_WINDOW_EXPIRED');return deadline

def configured_read_expiry():return datetime.fromisoformat(os.environ.get('OUTPUT_W_READ_EXPIRY_UTC','').replace('Z','+00:00')).timestamp()

def execute_build(root,stage,c,deadline):
 results=stage/'results';results.mkdir(parents=True);toolsdir=stage/'tools';toolsdir.mkdir();download_deadline=bounded_download_deadline(deadline,configured_read_expiry())
 for name,obj in c['objects'].items():
  download(obj,stage/obj['filename'],download_deadline);need(time.monotonic()<=download_deadline and datetime.now(timezone.utc).timestamp()<=configured_read_expiry()-30,'DOWNLOAD_AGGREGATE_DEADLINE_EXCEEDED')
 need(time.monotonic()<=download_deadline and datetime.now(timezone.utc).timestamp()<=configured_read_expiry()-30,'DOWNLOAD_AGGREGATE_DEADLINE_EXCEEDED')
 output(results/'download-proof.json',{'objects':[{k:v for k,v in o.items()if k!='secret'}for o in c['objects'].values()],'all_full_bytes_sha256_verified':True,'aws_clients_created':False})
 driver,tool=restore_tools(root,stage,c);src=materialize(root,stage,c);initial_source_sha=digest(src/'SOURCE-CANDIDATE-MANIFEST.json');out=stage/'build';out.mkdir();need(shutil.disk_usage(stage).free>=10*1024**3,'HOSTED_BUILD_START_10GIB');env=driver.sanitized_build_env(os.environ,tool['tools'],out)
 commands=[{'name':'bootstrap-request-native-preflight-regressions','argv':[tool['tools']['cargo']['path'],'test','--release','--offline','--locked','--features','lambda','--bin','bootstrap','output_fixture_interface_','-j','2']},{'name':'focused-release-rust-tests','argv':[tool['tools']['cargo']['path'],'test','--release','--offline','--locked','--features','lambda','--lib','auxiliary::tests::','-j','2']},driver.build_commands(src,out,tool['tools'])[0]]
 for row in commands:checked(row['argv'],src,results/'build-logs',row['name'],deadline,5100,env)
 verify_materialized_source(src,initial_source_sha)
 worker=out/'lambda/bootstrap/bootstrap';need(worker.is_file(),'BUILT_BOOTSTRAP_MISSING');elf=driver.elf_identity(worker);worker_sha=digest(worker);shutil.copyfile(worker,results/'compiled-bootstrap');os.chmod(results/'compiled-bootstrap',0o755);output(results/'compiled-bootstrap-receipt.json',{'status':'NATIVE_TESTS_PASSED_ELF_BUILT_PACKAGING_PENDING_NOT_QUALIFIED','worker_elf':elf,'worker_sha256':worker_sha,'source_manifest_sha256':initial_source_sha,'native_tests_precede_worker_build':True,'qualification_issued':False});workerzip=results/'worker.zip'
 with zipfile.ZipFile(workerzip,'x',compression=zipfile.ZIP_DEFLATED,compresslevel=9)as z:
  for name,p in [('bootstrap',worker)]:
   info=zipfile.ZipInfo(name,date_time=(1980,1,1,0,0,0));info.compress_type=zipfile.ZIP_DEFLATED;info.external_attr=(0o100755 if name=='bootstrap'else 0o100644)<<16
   with p.open('rb')as f,z.open(info,'w')as dst:shutil.copyfileobj(f,dst,1024**2)
 # Extract exact current Eba helper and launcher, never compile replacements.
 layer=results/'telemetry-layer.zip'
 if c['objects']['native_package'].get('github_artifact'):
  shutil.copyfile(stage/c['objects']['native_package']['filename'],layer);need(digest(layer)==LAYER,'EXACT_GH_LAYER_BYTES')
 else:
  with zipfile.ZipFile(stage/c['objects']['native_package']['filename'])as z:zip_member(z,'telemetry-layer.zip',layer,LAYER,32*1024**2,0o644)
 binaries=stage/'binaries';binaries.mkdir();shutil.copyfile(worker,binaries/'bootstrap');os.chmod(binaries/'bootstrap',0o755)
 with zipfile.ZipFile(layer)as z:
  zip_member(z,'granular-telemetry/telemetry-extension',binaries/'telemetry-extension',HELPER,32*1024**2);zip_member(z,'extensions/granular-telemetry',binaries/'telemetry-limit-launcher',LAUNCHER,1024**2)
 manifest_sha=digest(src/'SOURCE-CANDIDATE-MANIFEST.json');output(results/'build-manifest.json',{'schema':'isolated-current-output-w-build-v1','status':'BUILT_TESTED_NOT_QUALIFIED','parent_main_source_sha256':SOURCE,'parent_main_build_sha256':BUILD,'output_source_manifest_sha256':manifest_sha,'overlay_sha256':OVERLAY,'worker_elf':elf,'worker_sha256':worker_sha,'worker_zip_sha256':digest(workerzip),'helper_sha256':HELPER,'launcher_sha256':LAUNCHER,'layer_sha256':LAYER,'toolchain_manifest_ref':c['toolchain_manifest_ref'],'helper_recompiled':False,'main_source_mutated':False})
 prepare_fixture(root,stage,c,src,worker_sha,digest(workerzip),manifest_sha)
 export_handoff(root,stage,c,src)
 output(results/'terminal.json',{'status':'OUTPUT_W_BUILT_TESTED_HANDOFF_READY_NOT_QUALIFIED','worker_sha256':worker_sha,'helper_sha256':HELPER,'launcher_sha256':LAUNCHER,'layer_sha256':LAYER,'source_manifest_sha256':manifest_sha,'main_source_mutated':False,'lambda_invoked':False})

def export_handoff(root,stage,c,src):
 selected=[]
 for directory in ('binaries','tools'):
  selected += [p for p in (stage/directory).rglob('*')if p.is_file()]
 selected += [src/'SOURCE-CANDIDATE-MANIFEST.json']
 selected += [src/row['path']for row in c['fixture_source_refs']]
 selected += [p for p in (src/'config').rglob('*')if p.is_file()]
 selected += [src/o['fixture_local_path']for n,o in c['objects'].items()if n.startswith('fixture_')]
 selected += [stage/c['objects'][n]['filename']for n in ('image','python_overlay')]
 selected += [stage/'results/build-manifest.json',stage/'results/worker.zip',stage/'results/telemetry-layer.zip',stage/'results/fixture-derivation.json']
 selected=sorted(set(selected));rows=[{'path':str(p.relative_to(stage)),'bytes':p.stat().st_size,'sha256':digest(p),'mode':p.stat().st_mode&0o777}for p in selected];need(sum(x['bytes']for x in rows)<384*1024**2,'HANDOFF_RAW_CAP');manifest={'schema':'current-w-build-fixture-handoff-v1','rows':rows,'run_id':os.environ['GITHUB_RUN_ID'],'run_attempt':os.environ['GITHUB_RUN_ATTEMPT'],'head_sha':os.environ['GITHUB_SHA'],'contract_sha256':c['_contract_sha256'],'root_review_sha256':c['_review_sha256'],'source54_and_current99_compiler_parity_verified':True,'fixture_source_projection_only':True}
 archive=stage/'results/build-fixture-handoff.tar.gz'
 with tarfile.open(archive,'w:gz')as tf:
  body=enc(manifest);info=tarfile.TarInfo('handoff-manifest.json');info.size=len(body);info.mode=0o600;tf.addfile(info,io.BytesIO(body))
  for row,p in zip(rows,selected):tf.add(p,arcname=row['path'],recursive=False)
 need(archive.stat().st_size<=256*1024**2,'HANDOFF_ARCHIVE_CAP');output(stage/'results/handoff.json',{'schema':'current-w-build-handoff-receipt-v1','archive_bytes':archive.stat().st_size,'archive_sha256':digest(archive),'manifest_sha256':hashlib.sha256(enc(manifest)).hexdigest(),'run_id':os.environ['GITHUB_RUN_ID'],'run_attempt':os.environ['GITHUB_RUN_ATTEMPT'],'head_sha':os.environ['GITHUB_SHA'],'contract_sha256':c['_contract_sha256'],'root_review_sha256':c['_review_sha256']})

def restore_handoff(stage,artifact,c):
 receipt=json.loads((artifact/'handoff.json').read_bytes());archive=artifact/'build-fixture-handoff.tar.gz';need(archive.stat().st_size==receipt['archive_bytes']and digest(archive)==receipt['archive_sha256']and archive.stat().st_size<=256*1024**2,'HANDOFF_ARCHIVE_IDENTITY')
 for key,value in [('run_id',os.environ['GITHUB_RUN_ID']),('run_attempt',os.environ['GITHUB_RUN_ATTEMPT']),('head_sha',os.environ['GITHUB_SHA']),('contract_sha256',c['_contract_sha256']),('root_review_sha256',c['_review_sha256'])]:need(receipt[key]==value,'HANDOFF_SAME_RUN_REVIEW_BINDING')
 with tarfile.open(archive,'r:gz')as tf:
  first=tf.next();need(first is not None and first.name=='handoff-manifest.json'and first.isfile()and first.size<=1024**2,'HANDOFF_MANIFEST');raw=tf.extractfile(first).read(first.size+1);need(hashlib.sha256(raw).hexdigest()==receipt['manifest_sha256'],'HANDOFF_MANIFEST_HASH');manifest=json.loads(raw);need(len(manifest['rows'])<=1000 and sum(x['bytes']for x in manifest['rows'])<=384*1024**2,'HANDOFF_BOUNDS')
  for row in manifest['rows']:
   member=tf.next();rel=Path(row['path']);need(not rel.is_absolute()and '..'not in rel.parts and (rel.parts[0]in ('source','tools','binaries','results')or row['path']in {c['objects'][n]['filename']for n in ('image','python_overlay')}),'HANDOFF_PATH');need(member is not None and member.name==row['path']and member.isfile()and member.size==row['bytes'],'HANDOFF_EXACT_MEMBER');target=stage/rel;target.parent.mkdir(parents=True,exist_ok=True);h=hashlib.sha256();count=0
   with tf.extractfile(member)as source,target.open('xb')as dest:
    for block in iter(lambda:source.read(1024**2),b''):count+=len(block);need(count<=row['bytes'],'HANDOFF_MEMBER_CAP');h.update(block);dest.write(block)
   need(count==row['bytes']and h.hexdigest()==row['sha256'],'HANDOFF_MEMBER_HASH');os.chmod(target,row['mode'])
  need(tf.next()is None,'HANDOFF_EXTRA_MEMBER')
 need(digest(stage/'binaries/telemetry-extension')==HELPER and digest(stage/'binaries/telemetry-limit-launcher')==LAUNCHER and digest(stage/'results/telemetry-layer.zip')==LAYER,'HANDOFF_NATIVE_IDENTITY');output(stage/'results/handoff-verification.json',receipt)

def execute_qualification(root,stage,c,deadline,artifact):
 restore_handoff(stage,artifact,c);results=stage/'results';toolsdir=stage/'tools';src=stage/'source';binaries=stage/'binaries';worker_sha=digest(binaries/'bootstrap');manifest_sha=digest(src/'SOURCE-CANDIDATE-MANIFEST.json')
 for name in ('image','python_overlay'):
  obj=c['objects'][name];need((stage/obj['filename']).stat().st_size==obj['bytes']and digest(stage/obj['filename'])==obj['sha256'],'HANDOFF_RUNTIME_OBJECT_IDENTITY')
 stager=load(root,c['control_refs']['runtime_stager'],'w_runtime_stager');stager.extract_overlay_tar(stage/c['objects']['python_overlay']['filename'],stage/'python-runtime',pin(root,c['overlay_manifest_ref']))
 checked(['docker','load','--input',str(stage/c['objects']['image']['filename'])],stage,results/'runtime-logs','docker-load',deadline,180);checked(['docker','image','inspect',c['image_id']],stage,results/'runtime-logs','docker-image-inspect',deadline,30)
 tls=stage/'private-tls';tls.mkdir(mode=0o700);key=tls/'test.key';cert=tls/'test.crt';checked(['openssl','req','-x509','-newkey','rsa:2048','-nodes','-days','1','-keyout',str(key),'-out',str(cert),'-subj','/CN=127.0.0.1','-addext','subjectAltName=IP:127.0.0.1,DNS:localhost'],stage,results/'runtime-logs','tls-setup',deadline,30);os.chmod(key,0o600);output(tls/'setup.json',{'classification':'SYNTHETIC_LOCAL_TLS_FIXTURE_ASSET_ONLY','private_key_archived':False,'public_certificate_sha256':digest(cert),'test_private_key_sha256':digest(key)})
 fixture=results/'fixture';fixture.mkdir();name='current-output-w-'+os.environ['GITHUB_RUN_ID'];docker=['docker','run','--name',name,'--rm','--platform','linux/amd64','--network','none','--read-only','--memory=2g','--memory-swap=2g','--cpus=2','--pids-limit=96','--cap-drop=ALL','--security-opt=no-new-privileges','--user',str(os.getuid())+':'+str(os.getgid()),'--tmpfs','/tmp:rw,nosuid,nodev,size=2g','--tmpfs','/var/tmp:rw,nosuid,nodev,size=32m']
 for host,dest,ro in [(src,'/sources',True),(toolsdir,'/tools',True),(binaries,'/bin-input',True),(binaries,'/opt/granular-telemetry',True),(stage/'python-runtime','/var/lang',True),(tls,'/tls',True),(fixture,'/results',False)]:docker+=['--mount','type=bind,src='+str(host)+',dst='+dest+(',readonly'if ro else '')]
 for value in ['PYTHONDONTWRITEBYTECODE=1','PYTHONPATH=/sources/python','QUALIFICATION_TLS_CERTIFICATE=/tls/test.crt','QUALIFICATION_TLS_PRIVATE_KEY=/tls/test.key','QUALIFICATION_TLS_SETUP_RECEIPT=/tls/setup.json','QUALIFICATION_DEFAULT_CA_BUNDLE=/etc/pki/ca-trust/extracted/pem/tls-ca-bundle.pem']:docker+=['--env',value]
 docker+=['--entrypoint','/var/lang/bin/python3.12',c['image_id'],'-B','/tools/fixture_runner.py','--plan','/tools/fixture-plan.json','--source-root','/sources','--compat-harness','/tools/compat.py','--worker','/bin-input/bootstrap','--launcher','/bin-input/telemetry-limit-launcher','--extension','/opt/granular-telemetry/telemetry-extension','--output','/results','--timeout-seconds','120']
 try:checked(docker,stage,results/'runtime-logs','functional-W-matrix',deadline,1500)
 finally:
  subprocess.run(['docker','rm','--force',name],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=20);secret=key.read_bytes()if key.exists()else b'';shutil.rmtree(tls)
  for p in results.rglob('*'):
   if p.is_file():
    need(p.stat().st_size<=128*1024**2,'RESULT_MEMBER_CAP');tail=b''
    with p.open('rb')as f:
     for raw in iter(lambda:f.read(1024**2),b''):
      data=tail+raw;need(not(secret and secret in data)and not re.search(rb'-----BEGIN (?:RSA |EC )?PRIVATE KEY-----\r?\n',data),'PRIVATE_KEY_IN_RESULTS');tail=data[-4096:]
 summary=json.loads((fixture/'summary.json').read_bytes());need(summary['status']=='SUCCESS'and summary['positive_cases']==6 and summary['negative_cases']==5 and summary['lambda_memory_qualification']is False,'FUNCTIONAL_MATRIX_NOT_QUALIFIED');need(sum(p.stat().st_size for p in results.rglob('*')if p.is_file())<=MAX_OUTPUT,'RESULT_TOTAL_CAP');output(results/'terminal.json',{'status':'ISOLATED_CURRENT_W_NATIVE_BUILD_AND_LOCAL_FUNCTIONAL_MATRIX_PASSED','worker_sha256':worker_sha,'helper_sha256':HELPER,'launcher_sha256':LAUNCHER,'layer_sha256':LAYER,'output_source_manifest_sha256':manifest_sha,'qualification_scope':'LOCAL_FUNCTIONAL_ONLY_NOT_LAMBDA_MEMORY_OR_PERFORMANCE','main_source_mutated':False,'aws_called':False,'lambda_invoked':False,'root_qualification_issued':False})

def preflight(root,contract,review,reviewsha):
 raw=contract.read_bytes();c=json.loads(raw);rraw=review.read_bytes();need(hashlib.sha256(rraw).hexdigest()==reviewsha,'ROOT_REVIEW_SHA');r=json.loads(rraw);need(r.get('status')=='ROOT_APPROVED_COMPLETE_CURRENT_OUTPUT_W_V5_BUILD_AND_FUNCTIONAL_TESTS'and r.get('contract_sha256')==hashlib.sha256(raw).hexdigest()and r.get('driver_sha256')==digest(Path(__file__))and r.get('main_source_sha256')==SOURCE and r.get('main_build_sha256')==BUILD and r.get('aws_invocation_authorized')is False,'ROOT_EXECUTION_REVIEW_REQUIRED');need(c['schema']=='current-output-w-hosted-inputs-v1'and c['overlay_sha256']==OVERLAY and c['layer_sha256']==LAYER,'FINITE_W_CONTRACT_REQUIRED');need(os.environ.get('GITHUB_REF')=='refs/heads/codex/lambda-granular-v3-r10'and platform.system()=='Linux'and platform.machine()=='x86_64','HOSTED_BRANCH_ARCH_REQUIRED');need(r.get('allow_hosted_sdk_cleanup')is True and r.get('headroom_cleanup_paths')==['/usr/local/lib/android','/usr/share/dotnet'],'ROOT_HEADROOM_REVIEW_REQUIRED');need(c['fixture_timeout_seconds']==120 and c['job_seconds']==7200 and c['finalization_seconds']==600,'BOUNDED_RECIPE_REQUIRED')
 need(r.get('workflow_sha256')==digest(Path(os.environ['GITHUB_WORKSPACE'])/'.github/workflows/edinburgh-granular-v3-output-w-native-v5.yml'),'ROOT_REVIEW_WORKFLOW_BINDING')
 for row in r['files']:pin(root,row)
 def allrefs(value):
  if isinstance(value,dict):
   if {'path','bytes','sha256'}.issubset(value):pin(root,value)
   else:
    for child in value.values():allrefs(child)
  elif isinstance(value,list):
   for child in value:allrefs(child)
 allrefs({k:v for k,v in c.items()if k!='fixture_source_refs'});verify_overlay_include_closure(root,c);need(c['parent_source_sha256']==SOURCE and c['parent_build_sha256']==BUILD and c['build_ref']['sha256']==BUILD,'CONTRACT_PARENT_BINDING')
 need({obj['secret']for obj in c['objects'].values()if not obj.get('github_artifact')}==set(c['required_secret_names']),'SCOPED_DOWNLOAD_SECRET_SET');return c
if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('--root',type=Path,required=True);p.add_argument('--contract',type=Path,required=True);p.add_argument('--review',type=Path,required=True);p.add_argument('--review-sha256',required=True);p.add_argument('--stage',type=Path,required=True);p.add_argument('--execute',action='store_true');p.add_argument('--phase',choices=['build','qualify'],required=True);p.add_argument('--build-artifact',type=Path);a=p.parse_args();root=a.root.resolve();c=preflight(root,a.contract,a.review,a.review_sha256);c['_contract_sha256']=digest(a.contract);c['_review_sha256']=a.review_sha256
 if not a.execute:print('ISOLATED_W_HOSTED_PREFLIGHT_ONLY')
 else:
  need(not a.stage.exists(),'FRESH_STAGE_REQUIRED');a.stage.mkdir(parents=True);start=float(os.environ['OUTPUT_W_JOB_START_MONOTONIC']);deadline=start+(6600 if a.phase=='build'else 1500);need(deadline>time.monotonic(),'HOSTED_JOB_WINDOW_EXPIRED')
  try:
   if a.phase=='build':
    from datetime import datetime,timezone
    expiry=datetime.fromisoformat(os.environ.get('OUTPUT_W_READ_EXPIRY_UTC','').replace('Z','+00:00'));need((expiry-datetime.now(timezone.utc)).total_seconds()>=480,'SCOPED_READ_URL_EXPIRY_TOO_SHORT');execute_build(root,a.stage.resolve(),c,deadline)
   else:need(a.build_artifact is not None,'BUILD_ARTIFACT_REQUIRED');execute_qualification(root,a.stage.resolve(),c,deadline,a.build_artifact)
  except BaseException as e:
   (a.stage/'results').mkdir(exist_ok=True);output(a.stage/'results/failure.json',{'status':'FAILED_NO_QUALIFICATION','error_class':type(e).__name__,'reason':str(e)[:200]if isinstance(e,Refused)else 'EXTERNAL_FAILURE_SEE_BOUNDED_LOGS','aws_called':False,'lambda_invoked':False});raise
