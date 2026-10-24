#!/usr/bin/env python3
"""Stream diagnostic helper /proc and cgroup samples; never signals processes."""
from __future__ import annotations
import argparse
import datetime as dt
import hashlib
import json
import os
from pathlib import Path
import signal
import time

STOP_REQUESTED = False
MAP_CAPTURE_MAX_PER_PID = 8
MAP_CAPTURE_MAX_BYTES = 64 * 1024
MAX_EXE_HASH_BYTES = 64 * 1024 * 1024
EXE_HASH_CACHE = {}

def request_stop(_signum, _frame):
    global STOP_REQUESTED
    STOP_REQUESTED = True


def read_text(path: Path, cap=64*1024):
    try:
        with path.open("rb") as f:
            raw=f.read(cap+1)
        if len(raw)>cap: return None,"over_cap"
        return raw.decode("utf-8","replace"),None
    except OSError as error:
        return None,f"{type(error).__name__}:{error.errno}"

def process_row(proc: Path, expected_exe_sha256=None):
    pid=int(proc.name)
    comm,err=read_text(proc/"comm",4096)
    if err:return None
    exe=None
    try: exe=os.readlink(proc/"exe")
    except OSError:return None
    marker="/opt/granular-telemetry/telemetry-extension"
    if (exe not in (marker, marker + " (deleted)")
            and Path(exe).name not in ("telemetry-extension", "telemetry-extension (deleted)")
            and (comm or "").strip() not in ("telemetry-exten", "telemetry-extension")):
        return None
    status_text,status_err=read_text(proc/"status",16384)
    values={}
    if status_text:
        for line in status_text.splitlines():
            if line.startswith(("VmSize:","VmPeak:","VmRSS:","Threads:","NSpid:")):
                k,v=line.split(":",1);values[k]=v.strip()
    stat_text,stat_err=read_text(proc/"stat",4096)
    start_ticks=None
    if stat_text:
        # comm can contain spaces, so consume fields after its final closing parenthesis.
        fields=stat_text[stat_text.rfind(")")+2:].split()
        if len(fields)>19:
            try:start_ticks=int(fields[19])
            except ValueError:pass
    exe_hash = hash_proc_exe(proc.parent, pid, start_ticks)
    cgroup_text,cgroup_err=read_text(proc/"cgroup",4096)
    cg_path=None
    if cgroup_text:
        for line in cgroup_text.splitlines():
            parts=line.split(":",2)
            if len(parts)==3 and parts[0]=="0":cg_path=parts[2].lstrip("/")
    cgroup_values={}
    if cg_path:
        base=(Path("/sys/fs/cgroup")/cg_path).resolve()
        try:
            base.relative_to(Path("/sys/fs/cgroup"))
            for name in ("pids.current","pids.max","pids.events","memory.current","memory.max","memory.events"):
                text,error=read_text(base/name,4096)
                cgroup_values[name]=text.strip() if text is not None else f"unavailable:{error}"
        except ValueError:
            cgroup_values["error"]="cgroup_path_escape"
    return {"pid":pid,"start_ticks":start_ticks,"comm":(comm or "").strip(),"exe":exe,
            "exe_sha256":exe_hash.get("sha256"),"exe_hash_bytes":exe_hash.get("bytes"),
            "exe_hash_error":exe_hash.get("error"),
            "exe_sha256_matches_expected":(exe_hash.get("sha256")==expected_exe_sha256
                                             if expected_exe_sha256 else None),
            "status_values":values,"status_error":status_err,
            "stat_error":stat_err,"cgroup_path":cg_path,"cgroup":cgroup_values,
            "nspid":values.get("NSpid")}

def integer(value):
    try:
        return int(str(value).split()[0])
    except (ValueError, IndexError, TypeError):
        return None

def event_values(value):
    result={}
    if isinstance(value,str):
        for line in value.splitlines():
            parts=line.split()
            if len(parts)==2:
                number=integer(parts[1])
                if number is not None:result[parts[0]]=number
    return result

def update_maxima(maxima,row):
    values=row.get("status_values",{})
    cgroup=row.get("cgroup",{})
    candidates={
        "VmSize_kib":integer(values.get("VmSize")),
        "VmPeak_kib":integer(values.get("VmPeak")),
        "VmRSS_kib":integer(values.get("VmRSS")),
        "Threads":integer(values.get("Threads")),
        "pids.current":integer(cgroup.get("pids.current")),
        "memory.current_bytes":integer(cgroup.get("memory.current")),
    }
    for prefix,key in (("pids.events", "pids.events"), ("memory.events", "memory.events")):
        for event,value in event_values(cgroup.get(key)).items():
            candidates[prefix+"."+event]=value
    for key,value in candidates.items():
        if value is not None:maxima[key]=max(value,maxima.get(key,value))

def proc_start_ticks(proc_root, pid):
    try:
        with (proc_root/str(pid)/"stat").open("rb") as stream:
            raw=stream.read(4096+1)
        if len(raw)>4096:return None
        text=raw.decode("ascii")
        fields=text[text.rfind(")")+2:].split()
        return int(fields[19]) if len(fields)>19 else None
    except (OSError,ValueError,IndexError):
        return None

def hash_proc_exe(proc_root, pid, expected_start_ticks, *, start_ticks_reader=None):
    """Hash the live executable once per stable process/executable identity."""
    reader=start_ticks_reader or proc_start_ticks
    if type(expected_start_ticks) is not int or expected_start_ticks<=0:
        return {"error":"missing_expected_start_ticks"}
    if reader(proc_root,pid)!=expected_start_ticks:
        return {"error":"process_identity_changed_before_exe_hash"}
    exe_path=proc_root/str(pid)/"exe"
    try:
        with exe_path.open("rb") as source:
            stat=__import__("os").fstat(source.fileno())
            identity=(pid,expected_start_ticks,stat.st_dev,stat.st_ino,stat.st_size,stat.st_mtime_ns)
            cached=EXE_HASH_CACHE.get(identity)
            if cached is None:
                if stat.st_size<0 or stat.st_size>MAX_EXE_HASH_BYTES:
                    return {"error":"live_executable_exceeds_hash_bound"}
                digest=hashlib.sha256(); size=0
                for block in iter(lambda:source.read(1024*1024),b""):
                    size+=len(block)
                    if size>MAX_EXE_HASH_BYTES:
                        return {"error":"live_executable_exceeds_hash_bound"}
                    digest.update(block)
                after_fd=__import__("os").fstat(source.fileno())
                after_fd_identity=(pid,expected_start_ticks,after_fd.st_dev,after_fd.st_ino,
                                   after_fd.st_size,after_fd.st_mtime_ns)
                if after_fd_identity!=identity:
                    return {"error":"live_executable_changed_during_hash"}
                cached={"sha256":digest.hexdigest(),"bytes":size,
                        "device":stat.st_dev,"inode":stat.st_ino}
                EXE_HASH_CACHE[identity]=cached
        if reader(proc_root,pid)!=expected_start_ticks:
            return {"error":"process_identity_changed_after_exe_hash"}
        after=(proc_root/str(pid)/"exe").stat()
        after_identity=(pid,expected_start_ticks,after.st_dev,after.st_ino,after.st_size,after.st_mtime_ns)
        if after_identity!=identity:
            return {"error":"live_executable_identity_changed_during_hash"}
        if reader(proc_root,pid)!=expected_start_ticks:
            return {"error":"process_identity_changed_after_exe_hash"}
        return {"sha256":cached["sha256"],"bytes":cached["bytes"],
                "device":cached["device"],"inode":cached["inode"]}
    except OSError as error:
        return {"error":f"live_executable_hash_error:{type(error).__name__}:{error.errno}"}

def capture_maps(pid, sample, directory, proc_root=Path("/proc"), expected_start_ticks=None):
    """Save bounded /proc maps snapshots; return a relative file or a reason."""
    proc_path=proc_root/str(pid)/"maps"
    safe_dir=directory.resolve()
    try:
        if expected_start_ticks is None or proc_start_ticks(proc_root,pid)!=expected_start_ticks:
            return None,"process_identity_changed_before_maps"
        with proc_path.open("rb") as source:
            raw=source.read(MAP_CAPTURE_MAX_BYTES+1)
        if proc_start_ticks(proc_root,pid)!=expected_start_ticks:
            return None,"process_identity_changed_after_maps"
        if len(raw)>MAP_CAPTURE_MAX_BYTES:
            raw=raw[:MAP_CAPTURE_MAX_BYTES]
            truncated=True
        else:
            truncated=False
        target=safe_dir/f"pid-{pid}-sample-{sample:06d}.maps"
        with target.open("xb") as output:
            output.write(raw)
        return {"path":target.name,"bytes":len(raw),"truncated":truncated},None
    except OSError as error:
        return None,f"{type(error).__name__}:{error.errno}"

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output",type=Path,required=True)
    parser.add_argument("--maps-directory",type=Path,required=True)
    parser.add_argument("--interval-ms",type=int,default=20)
    parser.add_argument("--duration-seconds",type=int,default=1800)
    parser.add_argument("--expected-exe-sha256",required=True)
    args=parser.parse_args()
    if not 10<=args.interval_ms<=100 or not 1<=args.duration_seconds<=3600:
        parser.error("interval must be 10..100 ms and duration 1..3600 s")
    output=args.output
    if output.exists() or output.is_symlink():parser.error("output JSONL must be a new regular file path")
    output.parent.mkdir(parents=True,exist_ok=True)
    maps_dir=args.maps_directory
    if maps_dir.exists() or maps_dir.is_symlink():parser.error("maps directory must be new")
    maps_dir.mkdir(parents=True,exist_ok=False)
    signal.signal(signal.SIGTERM,request_stop)
    deadline=time.monotonic()+args.duration_seconds
    interval=args.interval_ms/1000
    sample=0
    maxima={}
    maps_count={}
    maps_high_water={}
    with output.open("x",encoding="utf-8") as stream:
        while time.monotonic()<deadline and not STOP_REQUESTED:
            start=time.monotonic()
            now_ns=time.monotonic_ns()
            wall=dt.datetime.now(dt.timezone.utc).isoformat(timespec="milliseconds")
            matches=[];errors=[]
            for proc in Path("/proc").iterdir():
                if not proc.name.isdigit():continue
                try:
                    row=process_row(proc,args.expected_exe_sha256)
                    if row:matches.append(row)
                except (OSError,ValueError) as error:
                    errors.append(f"{proc.name}:{type(error).__name__}:{getattr(error,'errno',None)}")
            if matches:
                for row in matches:
                    update_maxima(maxima,row)
                    pid=row["pid"]
                    identity=(pid,row.get("start_ticks"))
                    vm=integer(row.get("status_values",{}).get("VmSize"))
                    if maps_count.get(identity,0)<MAP_CAPTURE_MAX_PER_PID and (maps_count.get(identity,0)==0 or (vm is not None and vm>maps_high_water.get(identity,-1))):
                        maps, maps_error=capture_maps(pid,sample,maps_dir,expected_start_ticks=row.get("start_ticks"))
                        if maps is not None:
                            row["maps_snapshot"]=maps
                            maps_count[identity]=maps_count.get(identity,0)+1
                            if vm is not None:maps_high_water[identity]=vm
                        else:
                            row["maps_snapshot_error"]=maps_error
                    stream.write(json.dumps({"sample":sample,"utc":wall,"monotonic_ns":now_ns,
                        "status":"HELPER_OBSERVED","helper":row,"scan_errors":errors[:16]},separators=(",",":"))+"\n")
            else:
                stream.write(json.dumps({"sample":sample,"utc":wall,"monotonic_ns":now_ns,
                    "status":"HELPER_NOT_OBSERVED","helper":None,"scan_errors":errors[:16]},separators=(",",":"))+"\n")
            stream.flush();sample+=1
            remaining=interval-(time.monotonic()-start)
            if remaining>0:time.sleep(remaining)
    print(json.dumps({"status":"SAMPLING_FINISHED","samples":sample,
        "interval_ms":args.interval_ms,"duration_seconds_cap":args.duration_seconds,
        "stop_requested":STOP_REQUESTED,"maxima":maxima,"output_bytes":output.stat().st_size,
        "maps_snapshots":sum(maps_count.values()),"maps_per_pid_cap":MAP_CAPTURE_MAX_PER_PID,
        "maps_bytes_per_snapshot_cap":MAP_CAPTURE_MAX_BYTES}))
    return 0

if __name__=="__main__":raise SystemExit(main())
