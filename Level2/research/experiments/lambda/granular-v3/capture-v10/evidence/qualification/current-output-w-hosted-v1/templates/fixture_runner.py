#!/usr/bin/env python3
"""Actual output-role bootstrap loopback fixture runner for the pinned AL2023 guest."""
from __future__ import annotations
import sys
sys.dont_write_bytecode = True
import argparse, copy, hashlib, importlib.util, json, os, shutil, signal, socket, ssl, subprocess, sys, tempfile, threading, time
from http.server import BaseHTTPRequestHandler
from pathlib import Path
from urllib.parse import urlsplit

MAX_TOTAL_PUT = 16 * 1024 ** 3
STREAM = 64 * 1024
EXPECTED_PLAN_SHA256 = '3105f16745eb6cec489561b31feaf8e836540f84feb4cef04defa86e2113d868'
EXPECTED_COMPAT_SHA256 = '9489cef74201da19497a12c26b05b0a648e890bbeead7219291a8ce2117108ef'
EXPECTED_PROTOCOL_MODULE_SHA256 = '689de44199893d8db64e46786e2f3588878eeadc930dfa995c08aaad30762e6e'
EXPECTED_SOURCE_MANIFEST_SHA256 = 'a796dff3405a03e1bb96571604716621f306135f97da89aa98d93b5a7c4b1482'

class MultiRuntimeState:
    def __init__(self, cases):
        self.cases = cases
        self.index = 0
        self.current = None
        self.lock = threading.Lock()
        self.responses = {}
        self.response_events = {x['request_id']: threading.Event() for x in cases}
        self.release_events = {x['request_id']: threading.Event() for x in cases}
        self.next_count = 0
        self.post_response_poll = threading.Event()
        self.release_final_poll = threading.Event()
        self.worker_terminated = threading.Event()
        self.final_poll_closed = threading.Event()


def load_compat(path, source_root):
    sys.path.insert(0, str(source_root / 'python'))
    compat = Path(path)
    spec = importlib.util.spec_from_file_location('pinned_q3_bootstrap_fixture', compat)
    module = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    spec.loader.exec_module(module)
    return module


def sha(path):
    h = hashlib.sha256()
    with Path(path).open('rb') as f:
        for block in iter(lambda: f.read(1024 * 1024), b''):
            h.update(block)
    return h.hexdigest()


def verify_candidate_module(source_root, module, relative):
    source_root=Path(source_root).resolve()
    module_path=Path(module.__file__).resolve()
    if module_path!=source_root/relative:
        raise ValueError('CANDIDATE_MODULE_ORIGIN_MISMATCH:'+relative)
    manifest=json.loads((source_root/'SOURCE-CANDIDATE-MANIFEST.json').read_bytes())
    row=next((x for x in manifest.get('files',[]) if x.get('path')==relative),None)
    if not row or row.get('bytes')!=module_path.stat().st_size or row.get('sha256')!=sha(module_path):
        raise ValueError('CANDIDATE_MODULE_MANIFEST_PIN_MISMATCH:'+relative)


def response(handler, status, body=b'', headers=()):
    handler.send_response(status)
    handler.send_header('Content-Length', str(len(body)))
    handler.send_header('Connection', 'close')
    for key, value in headers: handler.send_header(key, value)
    handler.end_headers()
    if body: handler.wfile.write(body)
    handler.close_connection = True


def runtime_handler(state, compat):
    class Handler(BaseHTTPRequestHandler):
        protocol_version = 'HTTP/1.1'
        def log_message(self, *_args): pass
        def do_GET(self):
            if self.path != '/2018-06-01/runtime/invocation/next':
                return response(self, 404, b'unknown runtime route')
            with state.lock:
                state.next_count += 1
                if state.index < len(state.cases):
                    case = state.cases[state.index]
                    state.index += 1
                    state.current = case
                else:
                    case = None
            if case is None:
                state.post_response_poll.set()
                if not state.release_final_poll.wait(180):
                    return response(self, 504, b'fixture final-poll timeout')
                state.final_poll_closed.set()
                try: self.connection.shutdown(socket.SHUT_RDWR)
                except OSError: pass
                self.connection.close()
                return
            if not state.release_events[case['request_id']].wait(180):
                return response(self, 504, b'fixture request-release timeout')
            req = case['request']; request_id = case['request_id']
            headers = (('Content-Type','application/json'),
                       ('Lambda-Runtime-Aws-Request-Id', request_id),
                       ('Lambda-Runtime-Deadline-Ms', str(int(time.time()*1000)+240000)),
                       ('Lambda-Runtime-Invoked-Function-Arn','arn:aws:lambda:us-west-1:000000000000:function:output-fixture-local'),
                       ('Lambda-Runtime-Trace-Id','Root=1-65a00000-0123456789abcdef01234567;Parent=0123456789abcdef;Sampled=1'))
            return response(self, 200, json.dumps(req,separators=(',',':')).encode(), headers)
        def do_POST(self):
            with state.lock: case = state.current
            if case is None: return response(self, 404, b'no active invocation')
            request_id = case['request_id']
            prefix = f'/2018-06-01/runtime/invocation/{request_id}/'
            tail = self.path[len(prefix):] if self.path.startswith(prefix) else ''
            if tail not in ('response','error'): return response(self,404,b'wrong request id')
            try: length = int(self.headers.get('Content-Length','-1'))
            except ValueError: length=-1
            if length < 0 or length > 8*1024*1024: return response(self,413,b'response cap')
            body=self.rfile.read(length)
            if len(body)!=length: return response(self,400,b'truncated')
            state.responses[request_id]={'path':self.path,'body':body,'sha256':hashlib.sha256(body).hexdigest(),
                                         'error_type':self.headers.get('Lambda-Runtime-Function-Error-Type')}
            state.response_events[request_id].set()
            return response(self,202)
    return Handler


def process_scope(pid):
    base=Path('/proc')/str(pid)
    try:
        status={}
        for line in (base/'status').read_text().splitlines():
            if ':' in line:
                key,value=line.split(':',1)
                if key in ('VmRSS','VmSize','VmHWM','Threads'): status[key]=value.strip()
        groups=(base/'cgroup').read_text().splitlines()
        group_path=None
        for row in groups:
            parts=row.split(':',2)
            if len(parts)==3 and parts[0]=='0' and parts[1]=='': group_path=Path('/sys/fs/cgroup')/parts[2].lstrip('/'); break
        cgroup={}
        if group_path:
            for name in ('memory.current','memory.max','memory.peak','pids.current','pids.max'):
                p=group_path/name
                if p.is_file(): cgroup[name]=p.read_text().strip()
        return {'pid':pid,'proc_status':status,'cgroup':cgroup,'cgroup_path':str(group_path) if group_path else None}
    except (FileNotFoundError,PermissionError,ProcessLookupError) as error:
        return {'pid':pid,'status':'PROCESS_GONE_OR_UNREADABLE','error':type(error).__name__}


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--plan',type=Path,required=True)
    parser.add_argument('--source-root',type=Path,required=True)
    parser.add_argument('--compat-harness',type=Path,required=True)
    parser.add_argument('--worker',type=Path,required=True)
    parser.add_argument('--launcher',type=Path,required=True)
    parser.add_argument('--extension',type=Path,required=True)
    parser.add_argument('--output',type=Path,required=True)
    parser.add_argument('--timeout-seconds',type=int,default=240)
    args=parser.parse_args()
    tls_dir=None
    plan=json.loads(args.plan.read_text())
    if sha(args.plan)!=EXPECTED_PLAN_SHA256:
        raise ValueError('PLAN_SHA256')
    if sha(args.compat_harness)!=EXPECTED_COMPAT_SHA256:
        raise ValueError('COMPAT_HARNESS_SHA256')
    if plan.get('status')!='PREPARED_NOT_EXECUTED' or plan.get('admission_eligible') is True:
        raise ValueError('PLAN_STATUS_OR_SCOPE')
    if sha(args.worker)!='77c88b976c0a032bb0cc7386863eb18ac4a33b9ca18f08bb80f94b9791f65564':
        raise ValueError('WORKER_ELF_HASH')
    if sha(args.launcher)!='13b78ffc7cca4c437eca8d863d86effc230761a7c8f14d1d5296ddccbb9875bb':
        raise ValueError('HELPER_LAUNCHER_HASH')
    if sha(args.extension)!='197369b9434606ae21c5221d56aa7a613d9122f45bd9ef048c6773e6e2702219':
        raise ValueError('HELPER_BINARY_HASH')
    installed_extension=Path('/opt/granular-telemetry/telemetry-extension')
    if (args.extension.resolve()!=installed_extension or not installed_extension.is_file() or installed_extension.is_symlink()
            or sha(installed_extension)!='197369b9434606ae21c5221d56aa7a613d9122f45bd9ef048c6773e6e2702219'):
        raise ValueError('LAUNCHER_EXECUTED_HELPER_IDENTITY')
    if sha(args.source_root.resolve()/'SOURCE-CANDIDATE-MANIFEST.json')!=EXPECTED_SOURCE_MANIFEST_SHA256:
        raise ValueError('SOURCE_CANDIDATE_MANIFEST_SHA256')
    if not args.output.is_dir() or not args.output.is_absolute(): raise ValueError('OUTPUT_DIR_REQUIRED')
    if any(args.output.iterdir()): raise ValueError('OUTPUT_DIR_MUST_BE_EMPTY')
    cases=plan['cases']
    if len(cases)!=6 or len({x['request_id'] for x in cases})!=6: raise ValueError('SIX_CASES_REQUIRED')
    # Five negative invocations exercise the real worker's preflight descriptor
    # rejection and one corrupted full GET body, without touching the catalog.
    base_case=cases[0]
    negatives=[]
    for name,mutate in (
        ('bad_bytes',lambda r:r['output_fixture'].__setitem__('bytes',r['output_fixture']['bytes']+1)),
        ('bad_rows',lambda r:r['output_fixture'].__setitem__('row_count',r['output_fixture']['row_count']+1)),
        ('bad_schema',lambda r:r['output_fixture']['schema'][0].__setitem__('name','tampered')),
        ('bad_digest',lambda r:r['output_fixture']['logical_digest'].__setitem__('ordered_sha256','0'*64)),
        ('corrupt_full_get',lambda r:None)):
        req=copy.deepcopy(base_case['request']); mutate(req)
        safe_id='linux-negative-'+name.replace('_','-')
        req['attempt_id']=safe_id
        req['artifact_prefix']=req['artifact_prefix'].rsplit('/',1)[0]+'/'+safe_id
        negatives.append({'request':req,'request_id':safe_id,'negative_case':name})
    runtime_cases=cases+negatives
    bucket=cases[0]['request']['input_bucket']
    allowed={}
    for case in cases:
        req=case['request']; d=req['output_fixture']; p=args.source_root/case['fixture_local_path']
        if req['inputs'] or req['expected_identities']['build']!=plan['output_package_sha256']:
            raise ValueError('PRODUCTION_REQUEST_IDENTITY')
        if not p.is_file() or p.is_symlink() or p.stat().st_size!=d['bytes'] or sha(p)!=d['sha256']:
            raise ValueError('LOCAL_FIXTURE_BYTES')
        if d['storage_identity_mode']!='UNVERSIONED_CONTENT_ADDRESSED' or d['version_state']!='UNVERSIONED' or d['version_id'] is not None:
            raise ValueError('UNVERSIONED_FIXTURE_CONTRACT')
        key=d['key']
        if key in allowed and allowed[key][0]!=p: raise ValueError('FIXTURE_KEY_ALIAS')
        allowed[key]=(p,d['bytes'],d['sha256'])
        import hashlib as _h
        md5=_h.md5(p.read_bytes()).hexdigest()
        if d['etag']!='"'+md5+'"': raise ValueError('FIXTURE_ETAG_NOT_LOCAL_MD5')
    output_stat=os.statvfs(args.output); free=output_stat.f_bavail*output_stat.f_frsize
    if free<512*1024**2: raise OSError('RESULT_DIRECTORY_FREE_SPACE_BELOW_512_MIB')
    (args.output/'run-plan-binding.json').write_text(json.dumps({
        'scope':'LOCAL_AL2023_ACTUAL_BOOTSTRAP_FUNCTIONAL_FIXTURE_ONLY','plan_sha256':sha(args.plan),
        'worker_sha256':sha(args.worker),'helper_launcher_sha256':sha(args.launcher),
        'helper_binary_sha256':sha(args.extension),'launcher_executed_helper_path':str(installed_extension),
        'launcher_executed_helper_sha256':sha(installed_extension),
        'six_cases':[{'request_id':x['request_id'],'cell_id':x['cell']['cell_id'],'format':x['cell']['format'],
                      'row_count':x['cell']['row_count'],'artifact_prefix':x['request']['artifact_prefix']} for x in cases],
        'negative_case_coverage':{'bad_bytes':'FROZEN_CATALOG_PREFLIGHT','bad_rows':'FROZEN_CATALOG_PREFLIGHT',
            'bad_schema':'FROZEN_CATALOG_PREFLIGHT','bad_digest':'FROZEN_CATALOG_PREFLIGHT',
            'corrupt_full_get':'PRE_DECODE_CHECKSUM_REJECTION','corrupt_ipc_payload':'NOT_EXERCISED_EXACT_ELF_EMBEDDED_CATALOG_REQUIRES_FROZEN_SHA'},
        'network':'guest loopback only; outer QEMU guest no NIC','lambda_invocation':False,
        'performance_claim':False,'main_campaign_admitted':False},indent=2,sort_keys=True)+'\n')

    compat=load_compat(args.compat_harness,args.source_root)
    if sha(args.source_root.resolve()/'python/exporter_memory_fixture.py')!=EXPECTED_PROTOCOL_MODULE_SHA256:
        raise ValueError('PROTOCOL_FIXTURE_MODULE_HASH')
    verify_candidate_module(args.source_root,compat.base,'python/exporter_memory_fixture.py')
    candidate_python=str(args.source_root.resolve()/'python')
    sys.path[:]=[candidate_python]+[p for p in sys.path if p!=candidate_python]
    for name in ('controller','output_fixture_contract'):
        sys.modules.pop(name,None)
    import controller, output_fixture_contract
    verify_candidate_module(args.source_root,controller,'python/controller.py')
    verify_candidate_module(args.source_root,output_fixture_contract,'python/output_fixture_contract.py')
    ext_state=compat.base.RuntimeState()
    rt_state=MultiRuntimeState(runtime_cases)
    extension_api=compat.base.runtime_handler(ext_state)
    invoke_api=runtime_handler(rt_state,compat)
    class CombinedHandler(extension_api):
        def log_message(self,*_a): pass
        def do_GET(self):
            return invoke_api.do_GET(self) if self.path=='/2018-06-01/runtime/invocation/next' else super().do_GET()
        def do_POST(self):
            return invoke_api.do_POST(self) if self.path.startswith('/2018-06-01/runtime/invocation/') else super().do_POST()
    api,api_thread=compat.start_server(CombinedHandler)
    # AL2023 Lambda image has no openssl CLI. Use a one-run test certificate
    # generated by the outer AL2023 guest and mounted read-only into the
    # container. The private key never enters the shared evidence directory.
    cert_env=os.environ.get('QUALIFICATION_TLS_CERTIFICATE')
    key_env=os.environ.get('QUALIFICATION_TLS_PRIVATE_KEY')
    setup_env=os.environ.get('QUALIFICATION_TLS_SETUP_RECEIPT')
    if not cert_env or not key_env or not setup_env:
        raise RuntimeError('OUTER_GUEST_TLS_FIXTURE_ASSETS_REQUIRED')
    cert,key=Path(cert_env),Path(key_env)
    setup=json.loads(Path(setup_env).read_text())
    if setup.get('classification')!='SYNTHETIC_LOCAL_TLS_FIXTURE_ASSET_ONLY' or setup.get('private_key_archived') is not False:
        raise RuntimeError('TLS_FIXTURE_SETUP_RECEIPT_INVALID')
    if hashlib.sha256(cert.read_bytes()).hexdigest()!=setup.get('public_certificate_sha256'):
        raise RuntimeError('TLS_FIXTURE_CERTIFICATE_HASH_MISMATCH')
    if hashlib.sha256(key.read_bytes()).hexdigest()!=setup.get('test_private_key_sha256'):
        raise RuntimeError('TLS_FIXTURE_PRIVATE_KEY_HASH_MISMATCH')
    tls=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER); tls.load_cert_chain(cert,key)
    s3_events=[]; artifact_root=args.output/'s3-objects'; artifact_root.mkdir(exist_ok=False)
    first_key=cases[0]['request']['output_fixture']['key']
    parent=compat.s3_handler(allowed[first_key][0],bucket,first_key,artifact_root,s3_events,
                             total_put_bytes_cap=MAX_TOTAL_PUT)
    class S3Handler(parent):
        corrupt_next=False
        def log_message(self,*_a): pass
        def send_header(self,name,value):
            if name.lower()=='x-amz-version-id': return
            return super().send_header(name,value)
        def do_GET(self):
            b,k=self.identity_from_path(); descriptor=next((x['request']['output_fixture'] for x in cases if x['request']['output_fixture']['key']==k),None)
            if b!=bucket or descriptor is None: return response(self,403,b'fixture GET not allowlisted')
            if self.headers.get('If-Match')!=descriptor['etag']: return response(self,412,b'If-Match required')
            if 'versionId=' in urlsplit(self.path).query or 'version-id=' in urlsplit(self.path).query:
                return response(self,400,b'fixture object must use the unversioned contract')
            path,size,expected_sha=allowed[k]
            body=path.read_bytes()
            corrupt=type(self).corrupt_next
            if corrupt:
                type(self).corrupt_next=False
                body=bytes([body[0]^1])+body[1:]
            if len(body)!=size: return response(self,500,b'fixture body length changed')
            self.send_response(200)
            self.send_header('Content-Length',str(size))
            self.send_header('ETag',descriptor['etag'])
            self.send_header('x-amz-meta-sha256',expected_sha)
            self.send_header('Connection','close')
            self.end_headers(); self.wfile.write(body); self.close_connection=True
            s3_events.append({'method':'GET','bucket':b,'key':k,'status':200,'bytes':len(body),
                              'sha256':hashlib.sha256(body).hexdigest(),'advertised_sha256':expected_sha,
                              'corrupted_fixture_body':corrupt})
            return
    s3,s3_thread=compat.start_server(S3Handler,tls)
    telemetry_batches=[]; telemetry_events=[]
    compat.assert_helper_listener_port_unbound()
    helper_events_url=compat.helper_listener_url()
    (Path('/tmp/granular-correlations')).mkdir(parents=True,exist_ok=True)
    for case in runtime_cases:
        req=case['request']; p=Path('/tmp/granular-correlations')/(case['request_id']+'.json')
        with p.open('x',encoding='utf-8') as stream:
            stream.write(json.dumps({'artifact_prefix':req['artifact_prefix']}))
    env={k:v for k,v in os.environ.items() if not k.startswith(('AWS_','TELEMETRY_'))
         and k.upper() not in ('HTTP_PROXY','HTTPS_PROXY','ALL_PROXY','NO_PROXY')}
    first=cases[0]['request']; ids=first['expected_identities']
    env.update({'AWS_LAMBDA_RUNTIME_API':f'127.0.0.1:{api.server_port}',
      'AWS_LAMBDA_FUNCTION_MEMORY_SIZE':'1769','AWS_LAMBDA_FUNCTION_NAME':'output-fixture-local',
      'AWS_LAMBDA_FUNCTION_VERSION':'$LATEST','AWS_LAMBDA_LOG_STREAM_NAME':'fixture-local-stream',
      'AWS_LAMBDA_LOG_GROUP_NAME':'/aws/lambda/output-fixture-local','BUILD_ID':ids['build'],
      'TELEMETRY_BUILD_ID':plan['canonical_telemetry_layer_sha256'],'CONFIG_ID':ids['config'],'DATA_ID':ids['data'],
      'CAMPAIGN_ID':first['campaign_id'],'CAMPAIGN_BUCKET':bucket,
      'AWS_ENDPOINT_URL_S3':f'https://127.0.0.1:{s3.server_port}',
      'AWS_ACCESS_KEY_ID':'fixture-access-key','AWS_SECRET_ACCESS_KEY':'fixture-secret-key',
      'AWS_REGION':'us-west-1','AWS_EC2_METADATA_DISABLED':'true','AWS_CONFIG_FILE':'/dev/null',
      'AWS_SHARED_CREDENTIALS_FILE':'/dev/null','AWS_CA_BUNDLE':str(cert),'SSL_CERT_FILE':str(cert),
      'NO_PROXY':'127.0.0.1,localhost','no_proxy':'127.0.0.1,localhost','MALLOC_ARENA_MAX':'1'})
    launcher=args.launcher; worker=args.worker
    extension_log=args.output/'helper.stderr.log'; worker_log=args.output/'worker.stderr.log'
    extension=worker_proc=None
    try:
        extension=subprocess.Popen([str(launcher)],env=env,stdout=subprocess.DEVNULL,stderr=subprocess.PIPE)
        thread=threading.Thread(target=compat.drain_capped,args=(extension.stderr,extension_log),daemon=True); thread.start()
        compat.wait_for(lambda:ext_state.registered.is_set() and ext_state.subscribed.is_set(),'helper registration',20)
        worker_proc=subprocess.Popen([str(worker)],env=env,stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.PIPE)
        worker_drain=threading.Thread(target=compat.drain_capped,args=(worker_proc.stderr,worker_log),daemon=True); worker_drain.start()
        for case_index,case in enumerate(runtime_cases):
            req=case['request']; rid=case['request_id']
            if case.get('negative_case')=='corrupt_full_get': S3Handler.corrupt_next=True
            s3_gets_before=sum(1 for event in s3_events if event.get('method')=='GET')
            ext_state.event_queue.put({'eventType':'INVOKE','requestId':rid,'deadlineMs':int(time.time()*1000)+240000})
            rt_state.release_events[rid].set()
            compat.wait_for(lambda:rt_state.response_events[rid].is_set() or worker_proc.poll() is not None,
                            'output worker response '+rid,args.timeout_seconds)
            if worker_proc.poll() is not None and not rt_state.response_events[rid].is_set():
                raise RuntimeError('worker exited before response: '+rid)
            got=rt_state.responses[rid]; raw=got['body']
            Path(args.output/(rid+'.response.json')).write_bytes(raw)
            if case.get('negative_case'):
                s3_gets_after=sum(1 for event in s3_events if event.get('method')=='GET')
                if case['negative_case']=='corrupt_full_get':
                    if got['path']!=f'/2018-06-01/runtime/invocation/{rid}/response':
                        raise AssertionError('corrupt full GET must settle as a structured worker response')
                    if s3_gets_after!=s3_gets_before+1 or not any(e.get('corrupted_fixture_body') for e in s3_events if e.get('method')=='GET'):
                        raise AssertionError('corrupt body did not reach the full GET verifier')
                    failed=json.loads(raw)
                    if failed.get('query_success') is not False or failed.get('correctness_success') is not False:
                        raise AssertionError('corrupt GET was not recorded as an ineligible query failure')
                    artifact=(failed.get('artifact') or {}).get('key')
                    meta=api_s3_metadata(s3,req['artifact_bucket'],artifact)
                    obs_raw=Path(meta['path']).read_bytes(); obs=json.loads(obs_raw)
                    if obs.get('request_id')!=rid or obs.get('attempt_id')!=req['attempt_id']:
                        raise AssertionError('corrupt GET observation identity mismatch')
                    if obs.get('query_success') is not False or obs.get('correctness_success') is not False:
                        raise AssertionError('corrupt GET observation was not preserved as ineligible')
                    failure=obs.get('failure') or {}
                    if not isinstance(failure.get('stage'),str) or not failure.get('stage') or not isinstance(failure.get('message'),str) or not failure.get('message'):
                        raise AssertionError('corrupt GET observation lacks typed failure stage/message')
                    Path(args.output/(rid+'.observation.json')).write_bytes(obs_raw)
                else:
                    if got['path']!=f'/2018-06-01/runtime/invocation/{rid}/error':
                        raise AssertionError('invalid descriptor was not rejected before execution: '+rid)
                    if s3_gets_after!=s3_gets_before:
                        raise AssertionError('invalid descriptor caused an S3 GET before rejection')
            elif got['path']!=f'/2018-06-01/runtime/invocation/{rid}/response':
                raise RuntimeError('output invocation returned Lambda error: '+got['path'])
            if case.get('negative_case'):
                batch=[{'type':'platform.runtimeDone','record':{'requestId':rid}},
                       {'type':'platform.report','record':{'requestId':rid}}]
                _raw,status,_body=compat.post_platform_batch(helper_events_url,batch,telemetry_batches,telemetry_events)
                if status!=200: raise RuntimeError('helper telemetry ACK missing on negative invocation')
                recpath=Path('/tmp/granular-correlations')/(rid+'.helper-capture.json')
                if case['negative_case']=='corrupt_full_get':
                    raw_receipt=compat.wait_for(lambda:recpath.read_bytes() if recpath.is_file() else None,'corrupt GET helper receipt '+rid,120)
                    receipt=json.loads(raw_receipt)
                    if receipt.get('attempt_id')!=req['attempt_id'] or receipt.get('aws_request_id')!=rid or receipt.get('artifact_prefix')!=req['artifact_prefix']:
                        raise AssertionError('corrupt GET helper receipt identity mismatch')
                    Path(args.output/(rid+'.helper-receipt.json')).write_bytes(raw_receipt)
                    helper_capture_status='BOUND_FAILURE_CAPTURE'
                elif recpath.is_file():
                    # Preflight descriptor failures happen before worker correlation
                    # context creation; preserve a receipt if the helper produced one,
                    # but do not wait for a trace that this path does not promise.
                    raw_receipt=recpath.read_bytes(); receipt=json.loads(raw_receipt)
                    Path(args.output/(rid+'.helper-receipt.json')).write_bytes(raw_receipt)
                    helper_capture_status='OBSERVED_PRECONTEXT_RECEIPT'
                else:
                    helper_capture_status='NOT_APPLICABLE_PRECONTEXT_REJECTION'
                Path(args.output/(rid+'.helper-capture-status.json')).write_text(json.dumps({'request_id':rid,'status':helper_capture_status},indent=2,sort_keys=True)+'\n')
                with (args.output/'process-cgroup-samples.jsonl').open('a') as samples:
                    samples.write(json.dumps({'request_id':rid,'worker':process_scope(worker_proc.pid),
                        'helper_launcher_or_extension':process_scope(extension.pid),
                        'scope':'guest Linux proc and visible container cgroup values; not Lambda process accounting'},sort_keys=True)+'\n')
                continue
            decoded=json.loads(raw)
            if decoded.get('query_success') is not True or decoded.get('correctness_success') is not True:
                raise AssertionError('output runtime response not successful: '+rid)
            observation_key=(decoded.get('artifact') or {}).get('key')
            meta=api_s3_metadata(s3, req['artifact_bucket'], observation_key)
            observation_raw=Path(meta['path']).read_bytes(); obs=json.loads(observation_raw)
            if obs.get('request_id')!=rid or obs.get('attempt_id')!=req['attempt_id']:
                raise AssertionError('observation request binding mismatch: '+rid)
            if obs.get('query_success') is not True or obs.get('correctness_success') is not True:
                raise AssertionError('worker observation not eligible success: '+rid)
            Path(args.output/(rid+'.observation.json')).write_bytes(observation_raw)
            batch=[{'type':'platform.runtimeDone','record':{'requestId':rid},
                    'status':'success'},
                   {'type':'platform.report','record':{'requestId':rid}}]
            raw_batch,status,body=compat.post_platform_batch(helper_events_url,batch,telemetry_batches,telemetry_events)
            if status!=200: raise RuntimeError('helper telemetry ACK missing')
            recpath=Path('/tmp/granular-correlations')/(rid+'.helper-capture.json')
            raw_receipt=compat.wait_for(lambda:recpath.read_bytes() if recpath.is_file() else None,'helper receipt '+rid,120)
            receipt=json.loads(raw_receipt)
            if receipt.get('attempt_id')!=req['attempt_id'] or receipt.get('aws_request_id')!=rid or receipt.get('artifact_prefix')!=req['artifact_prefix']:
                raise AssertionError('helper receipt request binding mismatch: '+rid)
            if receipt.get('status')!='COMPLETE' or receipt.get('trace_complete') is not True:
                raise AssertionError('helper trace incomplete: '+rid)
            Path(args.output/(rid+'.helper-receipt.json')).write_bytes(raw_receipt)
            trace=verify_trace_archive(s3,req,receipt,args.output,rid,args.source_root.resolve())
            if req['spec']['query'].startswith('Wparquet-'):
                need={'output.fixture.load_ipc_batch','output.parquet.writer_setup','output.parquet.batch_encode',
                      'output.parquet.finish','output.local.write','output.local.fsync','output.roundtrip.decode',
                      'parquet.codec.compress.bytes'}
            else:
                need={'output.fixture.load_ipc_batch','output.ipc.writer_setup','output.ipc.batch_encode',
                      'output.ipc.finish','output.local.write','output.local.fsync','output.roundtrip.decode'}
            missing=sorted(need-set(trace['boundary_names']))
            if missing: raise AssertionError('required actual trace boundaries absent: '+repr(missing))
            Path(args.output/(rid+'.trace-validation.json')).write_text(json.dumps(trace,indent=2,sort_keys=True)+'\n')
            with (args.output/'process-cgroup-samples.jsonl').open('a') as samples:
                samples.write(json.dumps({'request_id':rid,'worker':process_scope(worker_proc.pid),
                    'helper_launcher_or_extension':process_scope(extension.pid),
                    'scope':'guest Linux proc and visible container cgroup values; not Lambda process accounting'},sort_keys=True)+'\n')
        # Keep the exact same worker/helper alive until the real runtime enters its final next-poll.
        compat.wait_for(lambda:rt_state.post_response_poll.is_set(),'worker final poll',15)
        state={'status':'SUCCESS','scope':'ACTUAL_X86_64_AL2023_BOOTSTRAP_LOCAL_FUNCTIONAL_ONLY',
               'invocations':len(runtime_cases),'positive_cases':len(cases),'negative_cases':len(negatives),
               'negative_case_coverage':{'frozen_catalog_preflight_rejections':4,
                   'pre_decode_full_get_checksum_rejection':1,'ipc_decoder_corruption':0,
                   'ipc_decoder_corruption_status':'NOT_EXERCISED_EXACT_ELF_EMBEDDED_CATALOG_REQUIRES_FROZEN_SHA'},
               'same_worker_process':True,'same_helper_process':True,
               'trace_isolation':'each invocation has distinct request id, attempt id, artifact prefix and verified receipt',
               'runtime_host':'AL2023 amd64 guest in QEMU TCG; no NIC','lambda_memory_qualification':False,
               'performance_claim':False,'deployed_execution':'NOT_EXERCISED','s3_event_count':len(s3_events),
               'telemetry_event_count':len(telemetry_events)}
        worker_proc.terminate(); worker_proc.wait(timeout=5); rt_state.worker_terminated.set(); rt_state.release_final_poll.set()
        try: extension_state_shutdown(ext_state)
        except Exception: pass
        extension.wait(timeout=30)
        Path(args.output/'summary.json').write_text(json.dumps(state,indent=2,sort_keys=True)+'\n')
    except BaseException as e:
        Path(args.output/'failure.json').write_text(json.dumps({'status':'FAILED','error_type':type(e).__name__,'error':str(e)[:2048],
            'invocations_started':sum(x.is_set() for x in rt_state.response_events.values()),
            'scope':'local functional fixture only'},indent=2,sort_keys=True)+'\n')
        if worker_proc and worker_proc.poll() is None: worker_proc.kill(); worker_proc.wait(timeout=5)
        if extension and extension.poll() is None: extension.kill(); extension.wait(timeout=5)
        rt_state.worker_terminated.set(); rt_state.release_final_poll.set()
        raise
    finally:
        rt_state.worker_terminated.set(); rt_state.release_final_poll.set()
        for server,thread in ((api,api_thread),(s3,s3_thread)):
            server.shutdown(); server.server_close(); thread.join(timeout=3)
        if tls_dir is not None: shutil.rmtree(tls_dir,ignore_errors=True)


def api_s3_metadata(server,bucket,key):
    if not isinstance(key,str): raise ValueError('worker response missing observation key')
    meta=server.RequestHandlerClass.object_metadata.get((bucket,key))
    if not meta: raise ValueError('observation upload missing from local S3 fixture')
    return meta


def verify_trace_archive(server,request,receipt,out,rid,source_root):
    bucket=request['artifact_bucket']; prefix=request['artifact_prefix']
    metadata=server.RequestHandlerClass.object_metadata
    index_key=prefix+'/trace/trace-index.json'
    index_meta=metadata.get((bucket,index_key))
    if not index_meta: raise ValueError('trace index was not durably uploaded')
    index=json.loads(Path(index_meta['path']).read_bytes())
    boundaries=index.get('boundaries')
    chunks=index.get('chunks')
    if not isinstance(boundaries,dict) or not isinstance(chunks,list) or not chunks: raise ValueError('trace index lacks boundary/chunk tables')
    by_id={int(k):v for k,v in boundaries.items()}
    names=set(); events=0
    for chunk in chunks:
        key=prefix+'/trace/'+chunk['filename']; meta=metadata.get((bucket,key))
        if not meta: raise ValueError('indexed trace chunk is missing')
        data=Path(meta['path']).read_bytes()
        if hashlib.sha256(data).hexdigest()!=chunk['sha256'] or len(data)!=chunk['bytes'] or data[:8]!=b'GTRACE3\0':
            raise ValueError('trace chunk bytes/hash/magic mismatch')
        payload=data[8:]
        if len(payload)%176: raise ValueError('trace chunk record framing mismatch')
        for offset in range(0,len(payload),176):
            words=[int.from_bytes(payload[offset+i*8:offset+(i+1)*8],'little') for i in range(22)]
            boundary=by_id.get(words[5])
            if boundary is None: raise ValueError('trace event boundary has no dictionary entry')
            names.add(boundary); events+=1
    artifacts=receipt.get('artifacts')
    if not isinstance(artifacts,list) or not artifacts or any(
            not isinstance(x,dict) or not isinstance(x.get('key'),str) or not x['key'].startswith(prefix+'/')
            for x in artifacts):
        raise ValueError('helper receipt has missing or cross-attempt artifact identities')
    same_prefix=True
    if not same_prefix: raise ValueError('helper receipt includes a cross-attempt artifact')
    # Reuse the production streaming trace reader for sequence, span, event-count,
    # and chunk integrity checks in addition to the local boundary presence checks.
    trace_dir=out/(rid+'.trace-reader-input'); trace_dir.mkdir(exist_ok=False)
    (trace_dir/'trace-index.json').write_bytes(Path(index_meta['path']).read_bytes())
    for chunk in chunks:
        key=prefix+'/trace/'+chunk['filename']; meta=metadata.get((bucket,key))
        (trace_dir/chunk['filename']).write_bytes(Path(meta['path']).read_bytes())
    import trace_reader
    verify_candidate_module(source_root,trace_reader,'python/trace_reader.py')
    audit=trace_reader.inspect(trace_dir,integrity_only=False)
    if audit.get('complete') is not True:
        raise ValueError('PRODUCTION_TRACE_READER_INCOMPLETE:'+repr(audit.get('errors')))
    return {'status':'TRACE_ARCHIVE_DECODED','request_id':rid,'trace_index_key':index_key,
            'trace_index_sha256':index_meta['sha256'],'chunk_count':len(chunks),'event_count':events,
            'boundary_names':sorted(names),'same_attempt_prefix':same_prefix,
            'production_trace_reader':audit}


def extension_state_shutdown(state):
    state.event_queue.put({'eventType':'SHUTDOWN','deadlineMs':int(time.time()*1000)+15000})


if __name__=='__main__': main()
