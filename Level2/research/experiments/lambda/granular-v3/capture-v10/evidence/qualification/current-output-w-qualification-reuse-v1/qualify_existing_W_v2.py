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
OVERLAY='62ce62875ff00947dc10fbf4435ed34b88800d7ab7c5a762164bb36f192c1715'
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
def zip_member(z,name,dest,sha,sizecap,mode=0o755):
 infos=[x for x in z.infolist()if x.filename==name];need(len(infos)==1 and infos[0].file_size<=sizecap and not infos[0].is_dir(),'ZIP_MEMBER');h=hashlib.sha256();count=0;dest.parent.mkdir(parents=True,exist_ok=True)
 with z.open(infos[0])as f,dest.open('xb')as out:
  for raw in iter(lambda:f.read(1024**2),b''):count+=len(raw);need(count<=sizecap,'ZIP_SIZE');h.update(raw);out.write(raw)
 need(h.hexdigest()==sha and count==infos[0].file_size,'ZIP_MEMBER_HASH');os.chmod(dest,mode)


def verify_materialized_source(src,expected_manifest_sha):
 need(digest(src/'SOURCE-CANDIDATE-MANIFEST.json')==expected_manifest_sha,'SOURCE_MANIFEST_CHANGED');manifest=json.loads((src/'SOURCE-CANDIDATE-MANIFEST.json').read_bytes());expected={x['path']for x in manifest['files']}|{'SOURCE-CANDIDATE-MANIFEST.json'};actual={str(p.relative_to(src))for p in src.rglob('*')if p.is_file()};need(actual==expected,'SOURCE_PATHSET_CHANGED')
 for row in manifest['files']:
  p=safe(src,row['path']);need(p.stat().st_size==row['bytes']and digest(p)==row['sha256']and p.stat().st_mode&0o777==row['mode'],'SOURCE_BYTES_OR_MODE_CHANGED:'+row['path'])





def restore_handoff(stage,artifact,c):
 receipt=json.loads((artifact/'handoff.json').read_bytes());archive=artifact/'build-fixture-handoff.tar.gz';need(archive.stat().st_size==receipt['archive_bytes']and digest(archive)==receipt['archive_sha256']and archive.stat().st_size<=256*1024**2,'HANDOFF_ARCHIVE_IDENTITY')
 for key,value in c['_original_parent'].items():need(receipt[key]==value,'HANDOFF_ORIGINAL_PARENT_REVIEW_BINDING')
 with tarfile.open(archive,'r:gz')as tf:
  first=tf.next();need(first is not None and first.name=='handoff-manifest.json'and first.isfile()and first.size<=1024**2,'HANDOFF_MANIFEST');raw=tf.extractfile(first).read(first.size+1);need(hashlib.sha256(raw).hexdigest()==receipt['manifest_sha256'],'HANDOFF_MANIFEST_HASH');manifest=json.loads(raw)
  for key,value in c['_original_parent'].items():need(manifest[key]==value,'INNER_HANDOFF_ORIGINAL_PARENT_BINDING')
  need(len(manifest['rows'])<=1000 and sum(x['bytes']for x in manifest['rows'])<=384*1024**2,'HANDOFF_BOUNDS')
  for row in manifest['rows']:
   member=tf.next();rel=Path(row['path']);need(not rel.is_absolute()and '..'not in rel.parts and (rel.parts[0]in ('source','tools','binaries','results')or row['path']in {c['objects'][n]['filename']for n in ('image','python_overlay')}),'HANDOFF_PATH');need(member is not None and member.name==row['path']and member.isfile()and member.size==row['bytes'],'HANDOFF_EXACT_MEMBER');target=stage/rel;target.parent.mkdir(parents=True,exist_ok=True);h=hashlib.sha256();count=0
   with tf.extractfile(member)as source,target.open('xb')as dest:
    for block in iter(lambda:source.read(1024**2),b''):count+=len(block);need(count<=row['bytes'],'HANDOFF_MEMBER_CAP');h.update(block);dest.write(block)
   need(count==row['bytes']and h.hexdigest()==row['sha256'],'HANDOFF_MEMBER_HASH');os.chmod(target,row['mode'])
  need(tf.next()is None,'HANDOFF_EXTRA_MEMBER')
 need(digest(stage/'binaries/telemetry-extension')==HELPER and digest(stage/'binaries/telemetry-limit-launcher')==LAUNCHER and digest(stage/'results/telemetry-layer.zip')==LAYER,'HANDOFF_NATIVE_IDENTITY');output(stage/'results/handoff-verification.json',receipt)

def execute_qualification(root,stage,c,deadline,artifact):
 restore_handoff(stage,artifact,c);results=stage/'results';toolsdir=stage/'tools';src=stage/'source';binaries=stage/'binaries';worker_sha=digest(binaries/'bootstrap');manifest_sha=digest(src/'SOURCE-CANDIDATE-MANIFEST.json')
 if '_actual_W_build'in c:
  actual=c['_actual_W_build'];need(worker_sha==actual['worker_sha256']and (binaries/'bootstrap').stat().st_size==actual['worker_bytes']and manifest_sha==actual['source_manifest_sha256']and digest(results/'worker.zip')==actual['worker_zip_sha256'],'EXACT_ORIGINAL_W_NATIVE_SOURCE_REQUIRED');shutil.copyfile(src/'SOURCE-CANDIDATE-MANIFEST.json',results/'W-source-manifest.json')
 for name in ('image','python_overlay'):
  obj=c['objects'][name];need((stage/obj['filename']).stat().st_size==obj['bytes']and digest(stage/obj['filename'])==obj['sha256'],'HANDOFF_RUNTIME_OBJECT_IDENTITY')
 stager=load(root,c['control_refs']['runtime_stager'],'w_runtime_stager');stager.extract_overlay_tar(stage/c['objects']['python_overlay']['filename'],stage/'python-runtime',pin(root,c['overlay_manifest_ref']))
 checked(['docker','load','--input',str(stage/c['objects']['image']['filename'])],stage,results/'runtime-logs','docker-load',deadline,180);checked(['docker','image','inspect',c['image_id']],stage,results/'runtime-logs','docker-image-inspect',deadline,30)
 tls=stage/'private-tls';tls.mkdir(mode=0o700);key=tls/'test.key';cert=tls/'test.crt';checked(['openssl','req','-x509','-newkey','rsa:2048','-nodes','-days','1','-keyout',str(key),'-out',str(cert),'-subj','/CN=127.0.0.1','-addext','subjectAltName=IP:127.0.0.1,DNS:localhost'],stage,results/'runtime-logs','tls-setup',deadline,30);os.chmod(key,0o600);output(tls/'setup.json',{'classification':'SYNTHETIC_LOCAL_TLS_FIXTURE_ASSET_ONLY','private_key_archived':False,'public_certificate_sha256':digest(cert),'test_private_key_sha256':digest(key)})
 fixture=results/'fixture';fixture.mkdir();name='current-output-w-'+os.environ['GITHUB_RUN_ID'];docker=['docker','run','--name',name,'--rm','--platform','linux/amd64','--network','none','--read-only','--memory=2g','--memory-swap=2g','--cpus=2','--pids-limit=96','--cap-drop=ALL','--security-opt=no-new-privileges','--user',str(os.getuid())+':'+str(os.getgid()),'--tmpfs','/tmp:rw,nosuid,nodev,size=96m','--tmpfs','/var/tmp:rw,nosuid,nodev,size=32m']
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
 summary=json.loads((fixture/'summary.json').read_bytes());need(summary['status']=='SUCCESS'and summary['positive_cases']==6 and summary['negative_cases']==5 and summary['lambda_memory_qualification']is False,'FUNCTIONAL_MATRIX_NOT_QUALIFIED');need(sum(p.stat().st_size for p in results.rglob('*')if p.is_file())<=MAX_OUTPUT,'RESULT_TOTAL_CAP');output(results/'terminal.json',{'status':'ISOLATED_CURRENT_W_NATIVE_BUILD_AND_LOCAL_FUNCTIONAL_MATRIX_PASSED','worker_sha256':worker_sha,'helper_sha256':HELPER,'launcher_sha256':LAUNCHER,'layer_sha256':LAYER,'output_source_manifest_sha256':manifest_sha,'qualification_scope':'LOCAL_FUNCTIONAL_ONLY_NOT_LAMBDA_MEMORY_OR_PERFORMANCE','main_source_mutated':False,'aws_called':bool(c.get('_archive_preservation_attempted')),'qualification_aws_calls':0,'lambda_invoked':False,'root_qualification_issued':False,'original_build_parent':c['_original_parent'],'qualification_execution':{'run_id':os.environ['GITHUB_RUN_ID'],'run_attempt':os.environ['GITHUB_RUN_ATTEMPT'],'head_sha':os.environ['GITHUB_SHA'],'reuse_contract_sha256':c['_reuse_contract_sha256'],'reuse_review_sha256':c['_reuse_review_sha256']},'native_rebuilt':False})


# Raw original artifact download is full-body bounded and verified before reuse.
def full_artifact(root,stage,c,deadline):
 helper=load(root,c['bounded_gh_ref'],'W_full_artifact_downloader');artifact=c['artifact'];metadata=stage/'artifact-metadata.json';run=stage/'parent-run.json';jobs=stage/'parent-jobs.json';repo=c['repository'];need(repo==os.environ.get('GITHUB_REPOSITORY'),'EXACT_REPOSITORY_REQUIRED')
 helper.bounded_gh(['repos/'+repo+'/actions/artifacts/'+str(artifact['id'])],metadata,1024**2,30,deadline);a=json.loads(metadata.read_bytes());need(a.get('id')==artifact['id']and a.get('name')==artifact['name']and a.get('size_in_bytes')==artifact['bytes']and a.get('digest')=='sha256:'+artifact['sha256']and a.get('expired')is False and str(a.get('workflow_run',{}).get('id'))==c['original_parent']['run_id'],'ACTUAL_ORIGINAL_BUILD_ARTIFACT_IDENTITY')
 helper.bounded_gh(['repos/'+repo+'/actions/runs/'+c['original_parent']['run_id']],run,2*1024**2,30,deadline);r=json.loads(run.read_bytes());need(r.get('status')=='completed'and r.get('head_sha')==c['original_parent']['head_sha']and r.get('conclusion')==c['original_parent_run_conclusion'],'ORIGINAL_PARENT_TERMINAL_IDENTITY')
 helper.bounded_gh(['repos/'+repo+'/actions/runs/'+c['original_parent']['run_id']+'/jobs?per_page=100'],jobs,4*1024**2,30,deadline);rows=json.loads(jobs.read_bytes());need(rows.get('total_count',101)<=100 and any(x.get('id')==c['original_build_job_id']and x.get('name')=='build'and x.get('conclusion')=='success'for x in rows.get('jobs',[])),'ORIGINAL_BUILD_JOB_SUCCESS_REQUIRED')
 archive=stage/'original-W-build-artifact.zip';helper.bounded_gh(['repos/'+repo+'/actions/artifacts/'+str(artifact['id'])+'/zip'],archive,artifact['bytes'],240,deadline);need(archive.stat().st_size==artifact['bytes']and digest(archive)==artifact['sha256'],'FULL_ORIGINAL_ARTIFACT_ZIP_SHA_REQUIRED');dest=stage/'artifact';dest.mkdir();seen=set();count=0
 with zipfile.ZipFile(archive)as z:
  need(len(z.infolist())<=1000 and sum(x.file_size for x in z.infolist())<=512*1024**2,'OUTER_ZIP_CAP')
  for info in z.infolist():
   rel=Path(info.filename);need(not rel.is_absolute()and '..'not in rel.parts and info.filename not in seen and ((info.external_attr>>16)&0o170000)not in (0o120000,0o020000,0o060000),'OUTER_ZIP_SAFE_MEMBER');seen.add(info.filename)
   if info.is_dir():continue
   target=dest/rel;target.parent.mkdir(parents=True,exist_ok=True)
   with z.open(info)as src,target.open('xb')as out:
    for raw in iter(lambda:src.read(1024**2),b''):count+=len(raw);need(count<=512*1024**2,'OUTER_EXPANDED_CAP');out.write(raw)
 need(digest(dest/'handoff.json')==c['handoff_receipt_sha256'],'EXACT_HANDOFF_RECEIPT_SHA');receipt=json.loads((dest/'handoff.json').read_bytes());need(receipt['archive_sha256']==c['handoff_sha256']and receipt['archive_bytes']==c['handoff_bytes'],'EXACT_REVIEWED_INNER_HANDOFF')
 return dest,archive

def preflight_reuse(root,contract,review,reviewsha):
 need(digest(review)==reviewsha,'ROOT_REUSE_REVIEW_SHA');c=json.loads(contract.read_bytes());r=json.loads(review.read_bytes());need(c.get('schema')=='current-W-qualification-only-reuse-inputs-v1'and c.get('status')=='ACTUAL_SUCCESSFUL_BUILD_BOUND'and r.get('status')=='ROOT_REVIEWED_CURRENT_W_QUALIFICATION_ONLY_REUSE'and r.get('contract_sha256')==digest(contract)and r.get('driver_sha256')==digest(Path(__file__))and r.get('native_rebuild_authorized')is False and r.get('aws_invocations')==0 and r.get('reviewed_by')and r.get('reviewed_utc'),'ROOT_REVIEWED_EXACT_BUILD_REUSE_REQUIRED');need(c['original_parent']['run_id']=='42231803352'and c['original_parent']['head_sha']=='2b0975c5abb9583f13c87b654f16a506d24d3855'and c['artifact']['id']==13512313460,'EXACT_SUCCESSFUL_W_BUILD_REQUIRED');need(all(c.get(k)is not None for k in ('artifact','handoff_receipt_sha256','handoff_sha256','handoff_bytes','original_build_job_id')),'UNBOUND_REUSE_REFUSED');need(os.environ.get('GITHUB_REF')=='refs/heads/codex/lambda-granular-v3-r10'and platform.system()=='Linux'and platform.machine()=='x86_64','APPROVED_HOSTED_PLATFORM_REQUIRED');need(r.get('workflow_sha256')==digest(Path(os.environ['GITHUB_WORKSPACE'])/c['canonical_workflow_path']),'EXACT_REUSE_WORKFLOW_REQUIRED')
 for row in r['files']:pin(root,row)
 old=json.loads(pin(root,c['original_contract_ref']).read_bytes());need(digest(pin(root,c['original_contract_ref']))==c['original_parent']['contract_sha256'],'ORIGINAL_CONTRACT_PRESERVED');need(digest(pin(root,c['original_review_ref']))==c['original_parent']['root_review_sha256'],'ORIGINAL_REVIEW_PRESERVED');pin(root,old['control_refs']['runtime_stager']);pin(root,old['overlay_manifest_ref']);old['_original_parent']=c['original_parent'];old['_reuse_contract_sha256']=digest(contract);old['_reuse_review_sha256']=reviewsha;old['_actual_W_build']=c['actual_W_build'];return c,old

def scoped_archive_urls(c):
 from urllib.parse import urlsplit,parse_qs,unquote
 key='campaigns/lambda-granular-v3-capture-r10/qualification/current-output-W-build-results/run-42231803352/artifact-13512313460.zip';need(c.get('archive_s3_key')==key,'EXACT_ORIGINAL_BUILD_RETENTION_KEY');urls=[]
 for variable,required in [('CURRENT_W_BUILD_ARCHIVE_PUT_URL',{'host','if-none-match','x-amz-checksum-sha256','x-amz-expected-bucket-owner'}),('CURRENT_W_BUILD_ARCHIVE_GET_URL',{'host','x-amz-expected-bucket-owner'})]:
  value=os.environ.get(variable,'');need('\n'not in value and '\r'not in value and '"'not in value,'NO_URL_CONFIG_INJECTION');u=urlsplit(value);q=parse_qs(u.query);signed=set(q.get('X-Amz-SignedHeaders',[''])[0].split(';'));need(u.scheme=='https'and u.netloc=='harsh-lambda-full-v1-356764711652.s3.us-west-1.amazonaws.com'and unquote(u.path)=='/'+key and not u.fragment and required<=signed and q.get('X-Amz-Algorithm')==['AWS4-HMAC-SHA256'],'FRESH_EXACT_SCOPED_ARCHIVE_URL_REQUIRED');urls.append(value)
 return urls

def bounded_curl(argv,url,cap,deadline,consume,header_path=None):
 import selectors
 end=min(deadline,time.monotonic()+180);need(end-time.monotonic()>5,'ARCHIVE_PRESERVATION_DEADLINE');p=subprocess.Popen(['curl','--config','-','--fail','--silent','--retry','0','--connect-timeout','20','--max-time',str(int(end-time.monotonic())),*argv],stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE,start_new_session=True);sel=selectors.DefaultSelector();sel.register(p.stdout,selectors.EVENT_READ,'out');sel.register(p.stderr,selectors.EVENT_READ,'err');count=0;err=0
 try:
  p.stdin.write(('url = "'+url+'"\n').encode());p.stdin.close()
  while sel.get_map():
   need(time.monotonic()<end,'ARCHIVE_HTTP_DEADLINE')
   if header_path is not None and header_path.exists():need(header_path.stat().st_size<=65536,'GET_RESPONSE_HEADER_CAP')
   for entry,_ in sel.select(.25):
    block=os.read(entry.fileobj.fileno(),65536)
    if not block:sel.unregister(entry.fileobj);continue
    if entry.data=='out':count+=len(block);need(count<=cap,'ARCHIVE_HTTP_OUTPUT_CAP');consume(block)
    else:err+=len(block);need(err<=65536,'ARCHIVE_HTTP_STDERR_CAP')
  need(p.wait(timeout=max(.1,end-time.monotonic()))==0 and time.monotonic()<=end,'ARCHIVE_HTTP_FAILED_NO_RETRY')
 except BaseException:
  try:os.killpg(p.pid,signal.SIGKILL)
  except ProcessLookupError:pass
  p.wait(timeout=5);raise
 finally:sel.close();p.stdout.close();p.stderr.close()
 return count

def effective_archive_expiry(urls):
 from urllib.parse import urlsplit,parse_qs
 credential=datetime.fromisoformat(os.environ.get('CURRENT_W_BUILD_ARCHIVE_CREDENTIAL_EXPIRY_UTC','').replace('Z','+00:00'));declared=datetime.fromisoformat(os.environ.get('CURRENT_W_BUILD_ARCHIVE_EFFECTIVE_EXPIRY_UTC','').replace('Z','+00:00'));need(credential.tzinfo is not None and declared.tzinfo is not None,'ACTUAL_AWARE_CREDENTIAL_AND_EFFECTIVE_EXPIRY_REQUIRED');limits=[credential.timestamp()]
 for url in urls:
  query=parse_qs(urlsplit(url).query);signed=datetime.strptime(query.get('X-Amz-Date',[''])[0],'%Y%m%dT%H%M%SZ').replace(tzinfo=timezone.utc);seconds=int(query.get('X-Amz-Expires',['0'])[0]);need(0<seconds<=3600,'BOUNDED_SIGNED_URL_LIFETIME');limits.append(signed.timestamp()+seconds)
 actual=min(limits);need(abs(declared.timestamp()-actual)<=2,'EFFECTIVE_EXPIRY_MUST_MATCH_MIN_CREDENTIAL_AND_URL_TTL');return min(actual,declared.timestamp())
def require_archive_lifetime(expiry,seconds):need(expiry-time.time()>=seconds,'ARCHIVE_PRESERVATION_EFFECTIVE_EXPIRY_TOO_SHORT')
def response_headers(raw):
 need(len(raw)<=65536,'GET_RESPONSE_HEADER_CAP');rows={}
 for line in raw.splitlines():
  if b':'in line:
   key,value=line.split(b':',1);name=key.strip().lower().decode('ascii');rows.setdefault(name,[]).append(value.strip().decode('ascii'))
 return rows
def one_header(rows,name):
 values=rows.get(name,[]);need(len(values)==1 and bool(values[0]),'OBSERVED_RESPONSE_HEADER_REQUIRED:'+name);return values[0]
def preservation_failure_fields(results):
 attempted=(results/'original-archive-preservation-started.json').is_file();proofpath=results/'original-archive-preservation.json';verified=False;status='UNKNOWN_OR_NOT_VERIFIED'if attempted else'NOT_ATTEMPTED'
 if proofpath.is_file():
  need(proofpath.stat().st_size<=65536,'PRESERVATION_RECEIPT_CAP');proof=json.loads(proofpath.read_bytes());verified=proof.get('status')=='ORIGINAL_BUILD_RAW_ZIP_FULL_S3_READBACK_VERIFIED'and proof.get('full_get_verified')is True;status='FULL_READBACK_VERIFIED'if verified else proof.get('status','UNKNOWN_OR_NOT_VERIFIED')
 return {'aws_called':attempted,'aws_preservation_attempted':attempted,'aws_preservation_status':status,'aws_preservation_full_get_verified':verified,'qualification_aws_calls':0,'lambda_invoked':False}

def preserve_original_archive(archive,c,results,deadline):
 import base64
 put,get=scoped_archive_urls(c);expiry=effective_archive_expiry([put,get]);require_archive_lifetime(expiry,480);a=c['artifact'];need(archive.stat().st_size==a['bytes']and digest(archive)==a['sha256'],'VERIFIED_RAW_ZIP_REQUIRED_BEFORE_PUT');receipt=results/'original-archive-preservation.json';checksum=base64.b64encode(bytes.fromhex(a['sha256'])).decode();output(results/'original-archive-preservation-started.json',{'status':'CONDITIONAL_ORIGINAL_ZIP_PUT_STARTED','archive_sha256':a['sha256'],'archive_bytes':a['bytes'],'key':c['archive_s3_key'],'retries':0});headers=bytearray()
 try:
  bounded_curl(['--request','PUT','--upload-file',str(archive),'--output','/dev/null','--dump-header','-','--header','If-None-Match: *','--header','x-amz-expected-bucket-owner: 356764711652','--header','x-amz-checksum-sha256: '+checksum],put,65536,deadline,headers.extend)
 except BaseException:
  output(receipt,{'status':'PUT_AMBIGUOUS_OR_REFUSED_NO_RETRY','archive_sha256':a['sha256'],'archive_bytes':a['bytes'],'key':c['archive_s3_key'],'full_get_verified':False});raise
 put_headers=response_headers(bytes(headers));put_etag=one_header(put_headers,'etag');require_archive_lifetime(expiry,210);get_header_path=results/'original-archive-GET-response-headers.txt';need(not get_header_path.exists(),'FRESH_GET_HEADER_FILE_REQUIRED');h=hashlib.sha256();count=bounded_curl(['--header','x-amz-expected-bucket-owner: 356764711652','--dump-header',str(get_header_path)],get,a['bytes'],deadline,h.update,header_path=get_header_path);need(get_header_path.is_file()and not get_header_path.is_symlink()and get_header_path.stat().st_size<=65536,'BOUNDED_OBSERVED_GET_HEADERS_REQUIRED');observed=response_headers(get_header_path.read_bytes());get_etag=one_header(observed,'etag');request_id=one_header(observed,'x-amz-request-id');extended_request_id=one_header(observed,'x-amz-id-2');need(get_etag==put_etag,'ACTUAL_GET_ETAG_DIFFERS_FROM_PUT');need(count==a['bytes']and h.hexdigest()==a['sha256']and digest(archive)==a['sha256'],'FULL_S3_READBACK_ARCHIVE_SHA_REQUIRED');proof={'schema':'current-W-build-raw-archive-preservation-v1','status':'ORIGINAL_BUILD_RAW_ZIP_FULL_S3_READBACK_VERIFIED','bucket':'harsh-lambda-full-v1-356764711652','key':c['archive_s3_key'],'etag':put_etag,'archive_bytes':count,'archive_sha256':h.hexdigest(),'full_get_verified':True,'observed_GET_etag':get_etag,'GET_request_id':request_id,'GET_extended_request_id':extended_request_id,'effective_expiry_utc':datetime.fromtimestamp(expiry,timezone.utc).isoformat(),'put_condition':'If-None-Match:*','put_attempts':1,'get_attempts':1,'lambda_invocations':0,'remote':{'bucket':'harsh-lambda-full-v1-356764711652','key':c['archive_s3_key'],'etag':put_etag,'full_get':{'bytes':count,'sha256':h.hexdigest(),'etag':get_etag,'request_id':request_id,'extended_request_id':extended_request_id,'digest_origin':'LOCALLY_COMPUTED_FULL_RESPONSE_BODY_SHA256'}}};output(receipt,proof);return proof

if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('--root',type=Path,required=True);p.add_argument('--contract',type=Path,required=True);p.add_argument('--review',type=Path,required=True);p.add_argument('--review-sha256',required=True);p.add_argument('--stage',type=Path,required=True);p.add_argument('--execute',action='store_true');a=p.parse_args();root=a.root.resolve();c,old=preflight_reuse(root,a.contract,a.review,a.review_sha256)
 if not a.execute:print('EXACT_NATIVE_REUSE_PREFLIGHT_ONLY_NO_BUILD_OR_INVOCATION')
 else:
  need(not a.stage.exists(),'FRESH_QUALIFICATION_STAGE_REQUIRED');a.stage.mkdir(parents=True);deadline=float(os.environ['CURRENT_W_REUSE_START_MONOTONIC'])+1500
  try:
   artifact,raw=full_artifact(root,a.stage,c,deadline)
   need(digest(artifact/'build-manifest.json')==c['build_manifest_sha256'],'EXACT_ORIGINAL_BUILD_MANIFEST');need(digest(artifact/'terminal.json')==c['build_terminal_sha256'],'EXACT_ORIGINAL_BUILD_TERMINAL')
   if c.get('preserve_original_archive')is True:
    (a.stage/'results').mkdir();preserve_original_archive(raw,c,a.stage/'results',deadline);old['_archive_preservation_attempted']=True
   execute_qualification(root,a.stage,old,deadline,artifact)
  except BaseException as error:
   results=a.stage/'results';results.mkdir(exist_ok=True);output(results/'failure.json',{'status':'FAILED_NOT_QUALIFIED','error_class':type(error).__name__,'reason':str(error)[:200]if isinstance(error,Refused)else'EXTERNAL_FAILURE_SEE_BOUNDED_LOGS','native_rebuilt':False,**preservation_failure_fields(results)});raise
