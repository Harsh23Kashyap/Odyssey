#!/usr/bin/env python3
"""Create a bounded, mode-preserving artifact archive of native outputs and partial failures."""
import argparse, hashlib, json, os, signal, stat, subprocess, threading, time
from pathlib import Path

MAX_STDERR_PREFIX=64*1024
MAX_STDERR_TOTAL=8*1024*1024
MAX_PACKAGE_TIMEOUT=240
class PackageError(RuntimeError): pass

def sha_file(path):
    p=Path(path); before=p.lstat()
    if not stat.S_ISREG(before.st_mode) or stat.S_ISLNK(before.st_mode): raise PackageError("ARCHIVE_TYPE")
    h=hashlib.sha256(); size=0
    with p.open("rb") as f:
        for b in iter(lambda:f.read(1024*1024),b""): h.update(b); size+=len(b)
    after=p.lstat()
    if (before.st_dev,before.st_ino,before.st_size,before.st_mtime_ns)!=(after.st_dev,after.st_ino,after.st_size,after.st_mtime_ns) or size!=after.st_size:
        raise PackageError("ARCHIVE_CHANGED_DURING_HASH")
    return h.hexdigest(),size

def _drain_stderr(pipe,state,cap_event):
    h=hashlib.sha256(); prefix=bytearray(); total=0
    try:
        while True:
            block=pipe.read(65536)
            if not block: break
            total+=len(block); h.update(block)
            if len(prefix)<MAX_STDERR_PREFIX: prefix.extend(block[:MAX_STDERR_PREFIX-len(prefix)])
            if total>MAX_STDERR_TOTAL: cap_event.set()
    except Exception as exc:
        state["read_error"]=type(exc).__name__+":"+str(exc)[:120]
    finally:
        try: pipe.close()
        except Exception: pass
        state.update({"bytes_seen":total,"sha256":h.hexdigest(),"prefix":bytes(prefix),
                      "drain_complete":not bool(state.get("read_error"))})

def _group_exists(pgid):
    try:
        os.killpg(pgid,0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True

def _terminate_group(proc,term_grace=0.5,kill_grace=1.0):
    pgid=proc.pid
    try:
        os.killpg(pgid,signal.SIGTERM)
        term_sent=True
    except ProcessLookupError:
        term_sent=False
    if not term_sent:
        try: return proc.wait(timeout=0.1),"GROUP_ALREADY_GONE"
        except subprocess.TimeoutExpired: pass
    deadline=time.monotonic()+term_grace
    while time.monotonic()<deadline:
        try: proc.poll()
        except Exception: pass
        if not _group_exists(pgid):
            try: return proc.wait(timeout=0.1),"SIGTERM_GROUP_EXITED"
            except subprocess.TimeoutExpired: return None,"SIGTERM_GROUP_EXITED_LEADER_WAIT_TIMEOUT"
        time.sleep(0.025)
    try:
        os.killpg(pgid,signal.SIGKILL)
        kill_sent=True
    except ProcessLookupError:
        kill_sent=False
    deadline=time.monotonic()+kill_grace
    while time.monotonic()<deadline:
        try: proc.poll()
        except Exception: pass
        if not _group_exists(pgid):
            try: return proc.wait(timeout=0.1),"SIGKILL_GROUP_EXITED" if kill_sent else "GROUP_EXITED_AFTER_TERM"
            except subprocess.TimeoutExpired: return None,"GROUP_EXITED_LEADER_WAIT_TIMEOUT"
        time.sleep(0.025)
    try: rc=proc.wait(timeout=0.1)
    except subprocess.TimeoutExpired: rc=None
    return rc,"OWNED_GROUP_STILL_PRESENT_AFTER_SIGKILL" if kill_sent else "OWNED_GROUP_STILL_PRESENT"

def package(temp_root,archive_path,receipt_path,timeout_seconds=240,job_start_file=None):
    temp=Path(temp_root); archive=Path(archive_path); receipt=Path(receipt_path); native=temp/"native-output"
    if archive.exists() or archive.is_symlink() or receipt.exists() or receipt.is_symlink(): raise PackageError("OUTPUT_EXISTS")
    if type(timeout_seconds) is not int or timeout_seconds<1 or timeout_seconds>MAX_PACKAGE_TIMEOUT:
        raise PackageError("PACKAGE_TIMEOUT_LIMIT")
    start=time.monotonic(); proc_rc=None; failure=None; term_reason=None; timed_out=False
    diagnostic_state={}; cap_event=threading.Event(); stderr_thread=None
    if native.is_dir() and not native.is_symlink():
        argv=["tar","--exclude=native-output/target","--exclude=native-output/cargo-home",
              "-C",str(temp),"-czf",str(archive),"native-output"]
        proc=subprocess.Popen(argv,stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.PIPE,start_new_session=True)
        stderr_thread=threading.Thread(target=_drain_stderr,args=(proc.stderr,diagnostic_state,cap_event),daemon=True)
        stderr_thread.start()
        deadline=start+timeout_seconds
        while True:
            remaining=deadline-time.monotonic()
            if remaining<=0:
                failure="PACKAGE_TIMEOUT"; timed_out=True
                proc_rc,term_reason=_terminate_group(proc); break
            try:
                proc_rc=proc.wait(timeout=min(0.1,remaining)); break
            except subprocess.TimeoutExpired:
                if cap_event.is_set():
                    failure="PACKAGE_STDERR_LIMIT_EXCEEDED"
                    proc_rc,term_reason=_terminate_group(proc); break
        if proc_rc not in (0,None) and failure is None: failure="PACKAGE_COMMAND_FAILED"
        stderr_thread.join(timeout=0.25)
        if cap_event.is_set():
            failure="PACKAGE_STDERR_LIMIT_EXCEEDED"
            proc_rc,term_reason=_terminate_group(proc)
            stderr_thread.join(timeout=2)
        elif stderr_thread.is_alive():
            if failure is None: failure="PACKAGE_STDERR_DRAIN_INCOMPLETE"
            cleanup_reason=_terminate_group(proc)
            proc_rc=cleanup_reason[0] if cleanup_reason[0] is not None else proc_rc
            term_reason=cleanup_reason[1]
            stderr_thread.join(timeout=2)
        if stderr_thread.is_alive() and failure is None: failure="PACKAGE_STDERR_DRAIN_INCOMPLETE"
    else:
        failure="NATIVE_OUTPUT_DIRECTORY_MISSING"
    archive_info=None; archive_error=None
    if archive.exists() and not archive.is_symlink():
        try:
            digest,size=sha_file(archive); archive_info={"path":str(archive),"bytes":size,"sha256":digest}
        except Exception as exc: archive_error=type(exc).__name__+":"+str(exc)[:160]
    partial=[]; partial_errors=[]
    for name in ("source.tar.gz","source-response.json","test-supplement.tar.gz","test-response.json"):
        item=temp/name
        if item.exists() and not item.is_symlink():
            try:
                digest,n=sha_file(item); partial.append({"path":name,"bytes":n,"sha256":digest})
            except Exception as exc: partial_errors.append({"path":name,"error":type(exc).__name__+":"+str(exc)[:160]})
    job_elapsed=None
    if job_start_file and Path(job_start_file).is_file():
        try: job_elapsed=max(0,int(time.time())-int(Path(job_start_file).read_text().strip()))
        except Exception: job_elapsed=None
    terminal=native/"terminal.json"; terminal_value=None
    if terminal.is_file() and not terminal.is_symlink() and terminal.stat().st_size<=2*1024*1024:
        try: terminal_value=json.loads(terminal.read_bytes())
        except Exception: terminal_value={"status":"TERMINAL_JSON_INVALID"}
    diag={"stderr_bytes_seen":diagnostic_state.get("bytes_seen",0),
          "stderr_sha256":diagnostic_state.get("sha256"),
          "stderr_prefix":diagnostic_state.get("prefix",b"").decode("utf-8","replace"),
          "stderr_prefix_truncated":diagnostic_state.get("bytes_seen",0)>MAX_STDERR_PREFIX,
          "stderr_drain_complete":diagnostic_state.get("drain_complete",True),
          "stderr_read_error":diagnostic_state.get("read_error"),
          "stderr_limit_bytes":MAX_STDERR_TOTAL,"stderr_limit_exceeded":cap_event.is_set(),
          "timed_out":timed_out,"timeout_seconds":timeout_seconds,
          "termination":term_reason}
    result={"schema":"hosted-native-result-package-v1",
        "status":"PACKAGED" if failure is None and archive_info else "PACKAGE_FAILED_OR_PARTIAL",
        "package_failure":failure,"package_exit_code":proc_rc,"package_archive_error":archive_error,
        "package_diagnostic":diag,"partial_input_errors":partial_errors,
        "elapsed_seconds":round(time.monotonic()-start,3),"workflow_job_elapsed_seconds":job_elapsed,
        "archive":archive_info,"partial_input_files":partial,
        "driver_terminal_status":terminal_value.get("status") if isinstance(terminal_value,dict) else None,
        "included_root":"native-output","excluded_paths":["native-output/target","native-output/cargo-home"],
        "source_download_retained":(temp/"source.tar.gz").is_file(),
        "source_header_metadata_retained":(temp/"source-response.json").is_file(),
        "test_download_retained":(temp/"test-supplement.tar.gz").is_file(),
        "test_header_metadata_retained":(temp/"test-response.json").is_file(),
        "raw_http_headers_included":False,"campaign_admission":False,"lambda_invoked":False}
    receipt.parent.mkdir(parents=True,exist_ok=True)
    fd=os.open(receipt,os.O_WRONLY|os.O_CREAT|os.O_EXCL|getattr(os,"O_NOFOLLOW",0),0o600)
    with os.fdopen(fd,"wb") as f:
        f.write((json.dumps(result,sort_keys=True,indent=2)+"\n").encode()); f.flush(); os.fsync(f.fileno())
    return result

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--temp-root",type=Path,required=True); p.add_argument("--archive",type=Path,required=True)
    p.add_argument("--receipt",type=Path,required=True); p.add_argument("--timeout-seconds",type=int,default=240); p.add_argument("--start-file",type=Path)
    a=p.parse_args()
    try: result=package(a.temp_root,a.archive,a.receipt,a.timeout_seconds,a.start_file)
    except Exception as exc: raise SystemExit("package_results: "+type(exc).__name__+":"+str(exc)[:300])
    print(result["status"])
    if result["status"]!="PACKAGED": raise SystemExit(1)
if __name__=="__main__": main()
