#!/usr/bin/env python3
"""Exercise the derived local S3 mock's successful normalized PUT gate."""
import hashlib
import http.client
import importlib.util
import json
import ssl
import subprocess
import sys
import tempfile
import threading
import time
from http.server import ThreadingHTTPServer
from pathlib import Path

ROOT=Path(__file__).resolve().parents[3]
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT/'python'))
spec=importlib.util.spec_from_file_location('platform_batch_fixture',HERE/'platform_batch_export_fixture_v1.py')
fixture=importlib.util.module_from_spec(spec)
spec.loader.exec_module(fixture)

def main():
    with tempfile.TemporaryDirectory(prefix='platform-mock-selfcheck-') as temporary:
        output=Path(temporary);objects={};events=[]
        cert=output/'server.crt';keyfile=output/'server.key'
        subprocess.run(['openssl','req','-x509','-newkey','rsa:2048','-nodes','-days','1','-subj','/CN=127.0.0.1',
                        '-addext','subjectAltName=IP:127.0.0.1','-keyout',str(keyfile),'-out',str(cert)],
                       check=True,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=20)
        gate={'entered':threading.Event(),'release':threading.Event(),'used':False,'released':False,
              'timeout_seconds':3,'started_ns':None,'held_ns':None,'key':None}
        server=ThreadingHTTPServer(('127.0.0.1',0),fixture.gate_platform_s3_handler(objects,events,output,gate))
        tls=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER);tls.load_cert_chain(cert,keyfile)
        server.socket=tls.wrap_socket(server.socket,server_side=True)
        server.daemon_threads=True
        thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
        body=b'{"events":[{"type":"platform.report"}]}'
        key=f'campaigns/{fixture.CAMPAIGN}/requests/mock/platform/batch.json'
        error=[];response=[]
        def send():
            try:
                conn=http.client.HTTPSConnection('127.0.0.1',server.server_port,timeout=5,
                    context=ssl._create_unverified_context())
                conn.request('PUT',f'/{fixture.BUCKET}/{key}',body=body,headers={
                    'Content-Type':'application/json','Content-Length':str(len(body)),
                    'If-None-Match':'*','x-amz-meta-sha256':hashlib.sha256(body).hexdigest()})
                r=conn.getresponse();response.append((r.status,r.read()));conn.close()
            except Exception as exc:error.append(f'{type(exc).__name__}: {exc}')
        sender=threading.Thread(target=send,daemon=True);sender.start()
        if not gate['entered'].wait(5):raise RuntimeError('normalized mock PUT did not enter response gate')
        before=next((e for e in events if e.get('key')==key),None)
        if before is None or before.get('response_completed') is True:raise RuntimeError('gate did not hold response after recording PUT')
        time.sleep(0.15)
        gate['release'].set();sender.join(5)
        if sender.is_alive():raise RuntimeError('mock PUT sender did not finish after gate release')
        server.shutdown();server.server_close();thread.join(3)
        after=next((e for e in events if e.get('key')==key),None)
        saved=Path(after['body_path']).read_bytes() if after and Path(after.get('body_path','')).is_file() else None
        if error or response!=[(200,b'')] or after is None or saved!=body or after.get('sha256')!=hashlib.sha256(body).hexdigest():
            raise RuntimeError(f'mock PUT acceptance failed: errors={error}, response={response}, event={after}')
        if after.get('response_completed') is not True or gate.get('released') is not True or gate.get('held_ns',0)<100_000_000:
            raise RuntimeError('response completion/release metadata failed')
        print(json.dumps({'status':'PASS','key':key,'body_bytes':len(body),'sha256':hashlib.sha256(body).hexdigest(),
                          'response_status':response[0][0],'gate_released':gate['released'],
                          'held_ns':gate['held_ns'],'response_completed':after['response_completed']},sort_keys=True))
    return 0

if __name__=='__main__':raise SystemExit(main())
