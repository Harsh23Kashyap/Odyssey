#!/usr/bin/env python3
"""Reclaim only two unused SDK directories on an ephemeral GitHub Ubuntu runner."""
import argparse,json,os,pathlib,shutil,signal,stat,subprocess,sys,time
FIXED=("/usr/local/lib/android","/usr/share/dotnet")
TARGET=20*1024**3
class Refusal(Exception):pass
def remove_fixed(argv):
 p=subprocess.Popen(argv,stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,start_new_session=True)
 try:return p.wait(timeout=120)
 except subprocess.TimeoutExpired:
  for sig in (signal.SIGTERM,signal.SIGKILL):
   try:os.killpg(p.pid,sig)
   except ProcessLookupError:pass
   try:p.wait(timeout=2)
   except subprocess.TimeoutExpired:continue
  if p.poll() is None:raise Refusal("SDK_REMOVAL_PROCESS_NOT_REAPED") from None
  raise Refusal("SDK_REMOVAL_TIMEOUT") from None
def prepare(free=lambda:shutil.disk_usage("/").free,remove=remove_fixed,paths=FIXED,path_factory=pathlib.Path,persist=lambda row:None,measure=lambda:{}):
 if tuple(paths)!=FIXED:raise Refusal("CLEANUP_PATH_NOT_FIXED")
 before=free();found=[]
 for name in FIXED:
  p=path_factory(name)
  if p.is_symlink() or str(p.resolve())!=name:raise Refusal("CLEANUP_PATH_NONCANONICAL")
  if p.exists():
   if not stat.S_ISDIR(p.lstat().st_mode):raise Refusal("CLEANUP_PATH_NOT_DIRECTORY")
   found.append(name)
 row={"schema":"hosted-unused-sdk-headroom-v1","before_free_bytes":before,"target_free_bytes":TARGET,"found_paths":found,"fixed_paths":list(FIXED),"cleanup_performed":False,"unchanged_driver_start_floor_bytes":10*1024**3,"unchanged_driver_stop_floor_bytes":2*1024**3}
 row["before_df_du"]=measure();row["status"]="PREPARATION_STARTED";persist(row)
 row["cleanup_status"]="NOT_ATTEMPTED";row["cleanup_complete"]=False
 if before<TARGET and found:
  row["cleanup_performed"]=True
  try:rc=remove(["sudo","-n","rm","-rf","--",*FIXED])
  except Refusal as e:
   if str(e)!="SDK_REMOVAL_TIMEOUT":raise
   row["cleanup_status"]="PARTIAL_TIMEOUT";row["cleanup_exit_code"]=None;persist(row)
  else:
   row["cleanup_exit_code"]=rc;row["cleanup_status"]="COMPLETED" if rc==0 else "FAILED";row["cleanup_complete"]=rc==0;persist(row)
   if rc:raise Refusal("SDK_REMOVAL_FAILED")
 row["after_free_bytes"]=free();row["after_df_du"]=measure();persist(row)
 row["target_met"]=row["after_free_bytes"]>=TARGET;persist(row)
 if row["after_free_bytes"]<10*1024**3:raise Refusal("HOSTED_HEADROOM_BELOW_10_GIB")
 row["status"]="HEADROOM_READY";persist(row)
 return row
def main():
 p=argparse.ArgumentParser();p.add_argument("--receipt",type=pathlib.Path,required=True);a=p.parse_args()
 if sys.platform!="linux" or os.environ.get("GITHUB_ACTIONS")!="true" or os.environ.get("RUNNER_OS")!="Linux":raise Refusal("EPHEMERAL_GITHUB_LINUX_ONLY")
 def persist(row):a.receipt.write_text(json.dumps(row,sort_keys=True,indent=2)+"\n")
 def measure():
  rows=[]
  for argv in (["df","-Pk","/",os.environ["RUNNER_TEMP"]],["du","-sk","--",*FIXED]):
   try:
    r=subprocess.run(argv,stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=15)
    if len(r.stdout)>8192 or len(r.stderr)>8192:raise Refusal("HEADROOM_MEASUREMENT_SIZE")
    rows.append({"argv":argv,"exit_code":r.returncode,"stdout":r.stdout.decode(errors="replace"),"stderr":r.stderr.decode(errors="replace")})
   except subprocess.TimeoutExpired:rows.append({"argv":argv,"status":"TIMED_OUT_15_SECONDS"})
  return rows
 persist({"status":"STARTED","utc_ns":time.time_ns(),"fixed_paths":list(FIXED)})
 try:row=prepare(free=lambda:shutil.disk_usage(os.environ["RUNNER_TEMP"]).free,persist=persist,measure=measure)
 except Exception as e:
  row=json.loads(a.receipt.read_text());row["status"]="FAILED";row["error"]=str(e) if isinstance(e,Refusal) else type(e).__name__;persist(row);raise
 print("HOSTED_SDK_HEADROOM_RECORDED",row["after_free_bytes"])
if __name__=="__main__":
 try:main()
 except Exception as e:
  print("hosted_headroom: "+(str(e) if isinstance(e,Refusal) else type(e).__name__),file=sys.stderr);raise SystemExit(2)
