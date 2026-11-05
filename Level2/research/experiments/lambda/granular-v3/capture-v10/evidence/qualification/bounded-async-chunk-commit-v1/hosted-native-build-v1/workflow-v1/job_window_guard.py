#!/usr/bin/env python3
"""Require enough of the fixed 120-minute job for driver cap plus artifact finalization."""
import argparse, json, os, time
from pathlib import Path

CAPS={"build":5100,"native-tests":5400}
def evaluate(start_epoch,now_epoch,mode,job_limit_seconds,finalization_reserve_seconds):
    if mode not in CAPS: raise ValueError("MODE")
    elapsed=max(0,now_epoch-start_epoch)
    needed=CAPS[mode]+finalization_reserve_seconds
    available=job_limit_seconds-elapsed
    return {"schema":"hosted-native-driver-window-v1",
            "status":"DRIVER_WINDOW_AVAILABLE" if available>=needed else "DRIVER_SKIPPED_INSUFFICIENT_WINDOW",
            "mode":mode,"elapsed_seconds":elapsed,"driver_timeout_cap_seconds":CAPS[mode],
            "finalization_reserve_seconds":finalization_reserve_seconds,
            "job_limit_seconds":job_limit_seconds,"available_seconds":available,
            "campaign_admission":False,"lambda_invoked":False}
def main():
    p=argparse.ArgumentParser()
    p.add_argument("--start-file",type=Path,required=True); p.add_argument("--mode",choices=CAPS,required=True)
    p.add_argument("--job-limit-seconds",type=int,required=True); p.add_argument("--finalization-reserve-seconds",type=int,required=True)
    p.add_argument("--receipt",type=Path,required=True); a=p.parse_args()
    start=int(a.start_file.read_text().strip())
    if a.job_limit_seconds>7200 or a.finalization_reserve_seconds<300: raise SystemExit("WINDOW_LIMIT_POLICY")
    result=evaluate(start,int(time.time()),a.mode,a.job_limit_seconds,a.finalization_reserve_seconds)
    out=a.receipt; out.parent.mkdir(parents=True,exist_ok=True)
    fd=os.open(out,os.O_WRONLY|os.O_CREAT|os.O_EXCL|getattr(os,"O_NOFOLLOW",0),0o600)
    with os.fdopen(fd,"w") as f: json.dump(result,f,sort_keys=True,indent=2); f.write("\n"); f.flush(); os.fsync(f.fileno())
    print(result["status"])
    if result["status"]!="DRIVER_WINDOW_AVAILABLE": raise SystemExit(3)
if __name__=="__main__": main()
