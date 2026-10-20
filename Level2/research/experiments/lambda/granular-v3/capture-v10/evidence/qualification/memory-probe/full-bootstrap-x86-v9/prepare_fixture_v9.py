#!/usr/bin/env python3
"""Create a fresh v9 fixture with a blocked post-response Runtime API long poll."""
from __future__ import annotations
import hashlib, json, shutil
from pathlib import Path
ROOT=Path(__file__).resolve().parents[4]
FIXTURE=Path(__file__).resolve().parent
V8=FIXTURE.parent/'full-bootstrap-x86-v9'
FILES=('full_bootstrap_fixture.py','full_bootstrap_container.py','prepare_second_boot.py',
       'guest_second_run.sh','materialize_bundle.py','seed-user-data.yaml','fixture-plan.json',
       'source-identity-receipt.json','input-copy-receipt.json','runtime-contract-receipt.json',
       'fixture-v8-patch-receipt.json','input')

def sha(p): return hashlib.sha256(p.read_bytes()).hexdigest()
def replace_once(text,old,new,label):
    n=text.count(old)
    if n!=1: raise ValueError(f'{label}: expected 1 match, found {n}')
    return text.replace(old,new,1)
def patch_container(path):
    s=path.read_text()
    old='''        self.next_count = 0
        self.request_headers = {}
'''
    new='''        self.next_count = 0
        self.request_headers = {}
        self.post_response_poll = threading.Event()
        self.release_post_response_poll = threading.Event()
        self.worker_terminated = threading.Event()
        self.post_response_poll_closed = threading.Event()
'''
    s=replace_once(s,old,new,'container runtime state')
    old='''            if not first:
                state.responded.wait(60)
                response(self, 500, b"fixture has no second invocation"); return
'''
    new='''            if not first:
                state.post_response_poll.set()
                if not state.release_post_response_poll.wait(300):
                    response(self, 504, b"fixture timed out waiting for controlled worker termination"); return
                if not state.worker_terminated.is_set():
                    response(self, 500, b"post-response poll released before worker termination"); return
                # The worker has been explicitly stopped after a successful response.
                # Close the long-poll socket without inventing another Runtime API response.
                state.post_response_poll_closed.set()
                self.close_connection = True
                try: self.connection.shutdown(socket.SHUT_RDWR)
                except OSError: pass
                self.connection.close()
                return
'''
    s=replace_once(s,old,new,'container second next poll long-poll')
    old='''        extension_state.event_queue.put({"eventType": "SHUTDOWN",
                                         "deadlineMs": int(time.time() * 1000) + 15_000})
        try: extension.wait(timeout=30)
        except subprocess.TimeoutExpired: extension.terminate(); extension.wait(timeout=5)
        if worker_process.poll() is None: worker_process.terminate()
        try: worker_process.wait(timeout=5)
        except subprocess.TimeoutExpired: worker_process.kill(); worker_process.wait(timeout=5)
        transcript["worker_exit_code_after_response"] = worker_process.returncode
'''
    new='''        def worker_waiting_for_next_invocation():
            if worker_process.poll() is not None:
                raise RuntimeError(f"bootstrap exited before fixture-controlled termination: {worker_process.returncode}")
            return runtime_state.post_response_poll.is_set()
        wait_for(worker_waiting_for_next_invocation, "post-response Runtime API long poll", 15)
        time.sleep(0.25)
        if worker_process.poll() is not None:
            raise RuntimeError(f"bootstrap exited or panicked before fixture-controlled termination: {worker_process.returncode}")
        transcript["post_response_worker_alive_before_controlled_stop"] = True
        transcript["worker_termination"] = {"mode": "CONTROLLED_SIGTERM_AFTER_SUCCESSFUL_RESPONSE_AND_HELPER_RECEIPT",
                                              "trigger": "fixture verified response, helper receipt, and second long poll",
                                              "unexpected_early_exit": False}
        worker_process.terminate()
        try: worker_process.wait(timeout=5)
        except subprocess.TimeoutExpired: worker_process.kill(); worker_process.wait(timeout=5)
        runtime_state.worker_terminated.set()
        runtime_state.release_post_response_poll.set()
        if worker_process.returncode != -signal.SIGTERM:
            raise RuntimeError(f"worker did not exit via expected controlled SIGTERM: {worker_process.returncode}")
        transcript["worker_exit_code_after_response"] = worker_process.returncode
        worker_err = worker_log.read_bytes() if worker_log.exists() else b""
        if b"panicked at" in worker_err or b"thread 'main' panicked" in worker_err:
            raise RuntimeError("worker stderr contains a panic before controlled termination")
        transcript["worker_panic_marker_absent"] = True
        wait_for(lambda: runtime_state.post_response_poll_closed.is_set(), "closed post-response long-poll socket", 5)
        transcript["second_next_poll"] = {"pending_until_controlled_stop": True,
                                           "fixture_sent_second_invoke_response": False,
                                           "socket_closed_after_worker_stop": True}
        extension_state.event_queue.put({"eventType": "SHUTDOWN",
                                         "deadlineMs": int(time.time() * 1000) + 15_000})
        try: extension.wait(timeout=30)
        except subprocess.TimeoutExpired: extension.terminate(); extension.wait(timeout=5)
'''
    s=replace_once(s,old,new,'controlled worker shutdown sequence')
    old='''        if worker_process is not None and worker_process.poll() is None:
            worker_process.kill(); worker_process.wait(timeout=5)
'''
    new='''        if worker_process is not None and worker_process.poll() is None:
            worker_process.kill(); worker_process.wait(timeout=5)
        runtime_state.worker_terminated.set()
        runtime_state.release_post_response_poll.set()
'''
    s=replace_once(s,old,new,'failure cleanup releases blocked poll')
    old='''    finally:
        for server, thread in ((lambda_api, lambda_thread), (s3_api, s3_thread)):
'''
    new='''    finally:
        runtime_state.worker_terminated.set()
        runtime_state.release_post_response_poll.set()
        for server, thread in ((lambda_api, lambda_thread), (s3_api, s3_thread)):
'''
    s=replace_once(s,old,new,'finally releases blocked poll')
    # The fixture-controlled process check uses signal.SIGTERM.
    s=s.replace('import shutil\n','import shutil\nimport signal\n',1)
    # Mark the test contract and expected lifecycle in plan transcript.
    s=s.replace('''"expected_runtime_flow": ["runtime invocation response", "matching telemetry runtimeDone",
                                      "helper receipt settlement", "extension SHUTDOWN"],''','''"expected_runtime_flow": ["runtime invocation response", "matching telemetry runtimeDone",
                                      "helper receipt settlement", "worker remains alive in next long poll",
                                      "fixture sends SIGTERM after all response/archive checks", "extension SHUTDOWN"],
            "post_response_worker_termination": "CONTROLLED_SIGTERM_AFTER_SUCCESSFUL_RESPONSE_AND_HELPER_RECEIPT",''')
    path.write_text(s)

def patch_fixture(path):
    s=path.read_text()
    old='''        self.polls = 0
'''
    new='''        self.polls = 0
        self.post_response_poll = threading.Event()
        self.release_post_response_poll = threading.Event()
        self.worker_terminated = threading.Event()
        self.post_response_poll_closed = threading.Event()
'''
    s=replace_once(s,old,new,'fixture runtime state')
    old='''            if not first:
                state.response.wait(90)
                self._send(500, b"fixture complete")
                return
'''
    new='''            if not first:
                state.post_response_poll.set()
                if not state.release_post_response_poll.wait(10):
                    self._send(504, b"test timed out waiting for controlled worker termination")
                    return
                if not state.worker_terminated.is_set():
                    self._send(500, b"post-response poll released before worker termination")
                    return
                state.post_response_poll_closed.set()
                self.close_connection = True
                try: self.connection.shutdown(socket.SHUT_RDWR)
                except OSError: pass
                self.connection.close()
                return
'''
    s=replace_once(s,old,new,'fixture second next poll long-poll')
    # Replace v8 fixture self-test's tail to test a blocked second poll and close after simulated worker stop.
    old='''        assert state.response_body == b'{"ok":true}'
    finally:
        server.shutdown(); server.server_close(); thread.join(timeout=2)
    return {"mock_route_tests": 4, "large_input_stream_chunk_bytes": STREAM_BYTES,
            "runtime_next_context_headers": 4, "optional_mobile_context_headers": "omitted_on_ordinary_invoke", "unauthorized_get": "403",
            "worker_or_container_started": False}
'''
    new='''        assert state.response_body == b'{"ok":true}'
        poll_errors = []
        def second_poll():
            try: urlopen(f"http://127.0.0.1:{server.server_port}/2018-06-01/runtime/invocation/next", timeout=5)
            except Exception as error: poll_errors.append(type(error).__name__)
        poll_thread = threading.Thread(target=second_poll, daemon=True); poll_thread.start()
        assert state.post_response_poll.wait(2), "second Runtime API poll did not start"
        time.sleep(0.1)
        assert poll_thread.is_alive(), "second poll did not remain pending after response"
        state.worker_terminated.set()
        state.release_post_response_poll.set()
        poll_thread.join(timeout=2)
        assert not poll_thread.is_alive() and state.post_response_poll_closed.is_set()
        assert poll_errors, "second poll unexpectedly received an HTTP response"
    finally:
        state.worker_terminated.set(); state.release_post_response_poll.set()
        server.shutdown(); server.server_close(); thread.join(timeout=2)
    return {"mock_route_tests": 4, "large_input_stream_chunk_bytes": STREAM_BYTES,
            "runtime_next_context_headers": 4, "optional_mobile_context_headers": "omitted_on_ordinary_invoke",
            "second_next_poll": "pending_until_controlled_worker_stop_no_fake_http_response",
            "unauthorized_get": "403", "worker_or_container_started": False}
'''
    s=replace_once(s,old,new,'fixture self-test validates long poll')
    # Container imports signal via patch; fixture's self-test uses socket shutdown.
    path.write_text(s)

def main():
    if {p.name for p in FIXTURE.iterdir()} != {'prepare_fixture_v9.py'}:
        raise ValueError('v9 output path is nonempty; preserve prior material and choose a new version')
    for name in FILES:
        source,target=V8/name,FIXTURE/name
        if source.is_dir(): shutil.copytree(source,target,ignore=shutil.ignore_patterns('__pycache__'))
        elif source.is_file(): shutil.copy2(source,target)
        else: raise FileNotFoundError(source)
    for p in FIXTURE.rglob('*'):
        if p.is_file() and not p.is_symlink() and p.suffix in {'.py','.sh','.md','.yaml','.json'}:
            try: s=p.read_text()
            except UnicodeDecodeError: continue
            s=s.replace('full-bootstrap-x86-v9','full-bootstrap-x86-v9').replace('full-bootstrap-v9','full-bootstrap-v9')
            s=s.replace('fixture-full-bootstrap-q6-sf1-v9-001','fixture-full-bootstrap-q6-sf1-v9-001')
            s=s.replace('fixture-full-bootstrap-request-v9-001','fixture-full-bootstrap-request-v9-001')
            p.write_text(s)
    patch_container(FIXTURE/'full_bootstrap_container.py')
    patch_fixture(FIXTURE/'full_bootstrap_fixture.py')
    (FIXTURE/'fixture-v9-patch-receipt.json').write_text(json.dumps({
      'schema_version':1,'status':'STAGED_NOT_EXECUTED','scope':'POST_RESPONSE_RUNTIME_API_LONG_POLL_AND_CONTROLLED_WORKER_STOP',
      'copied_from':'full-bootstrap-x86-v9','prior_success_raw_archive_sha256':'fbfc0f15f50d7e7d4659a1bcfbfd3eeb942e40838d58db72f175b2ff89f76caa',
      'prior_issue':'query/correctness/trace/archive/helper succeeded; a fake second-poll HTTP 500 caused a post-response runtime panic',
      'changes':['second runtime next poll remains pending instead of returning fake 500','assert worker remains alive after successful response and helper receipt','controlled SIGTERM occurs only after query, correctness, archive, and second-poll checks','assert no panic marker and no second-invocation response'],
      'vm_launched':False},indent=2,sort_keys=True)+'\n')
    rows=[]
    for p in sorted(FIXTURE.rglob('*')):
        if p.is_file() and not p.is_symlink() and p.name!='preparation-manifest.json':
            rows.append({'path':p.relative_to(FIXTURE).as_posix(),'bytes':p.stat().st_size,'sha256':sha(p)})
    manifest={'schema_version':1,'fixture_version':'full-bootstrap-x86-v9','execution_status':'NOT_RUN',
              'qualification_state':'PREPARED_NOT_EXECUTED','copied_from_fixture_manifest_sha256':sha(V8/'preparation-manifest.json'),
              'patch_receipt_sha256':sha(FIXTURE/'fixture-v9-patch-receipt.json'),'files':rows}
    (FIXTURE/'preparation-manifest.json').write_text(json.dumps(manifest,indent=2,sort_keys=True)+'\n')
    print(json.dumps({'status':'PREPARED_NOT_EXECUTED','fixture':str(FIXTURE),'file_count':len(rows),
                      'manifest_sha256':sha(FIXTURE/'preparation-manifest.json'),'vm_launched':False},sort_keys=True))
if __name__=='__main__': main()
