from pathlib import Path
import json,hashlib,os,sys,subprocess,base64
ROOT=Path.cwd()
D=ROOT/"evidence/qualification/closed-vm-run003-gzip-archive-v1/runs/538312639d724d09b441de1493daef81"
sys.path.insert(0,str(ROOT/"python"))
from actions import campaign_lock
def sha(p):
 h=hashlib.sha256()
 with p.open("rb") as f:
  for b in iter(lambda:f.read(1048576),b""):h.update(b)
 return h.hexdigest()
def emit(name,obj):
 with (D/name).open("x") as f:
  json.dump(obj,f,indent=2);f.write("\n");f.flush();os.fsync(f.fileno())
 fd=os.open(D,os.O_RDONLY);os.fsync(fd);os.close(fd)
def main():
 import boto3
 from botocore.config import Config
 proof=json.loads((D/"complete.json").read_text())
 intent=json.loads((D/"intent.json").read_text())
 assert proof["status"]=="VM_LEAF_GZIP_ARCHIVE_FULL_OBJECT_SHA_VERIFIED"
 assert proof["source_sha256"]==intent["source_sha256"]=="f1d126a3718aae65a34ed90f20ede68be0dcc38256980e94334dad6023266b98"
 assert proof["source_bytes"]==1270087680
 assert proof["archive"]["decoded_sha256"]==proof["source_sha256"]
 assert proof["archive"]["decoded_bytes"]==proof["source_bytes"] and proof["archive"]["gzip_eof"]
 p=ROOT/intent["source_path"];parent=ROOT/"evidence/qualification/memory-probe/full-system-x86-v1/run-003/offline-run.qcow2"
 assert p==ROOT/"evidence/qualification/repaired-instrument-linux-qualification-v1/actual-bootstrap-al2023-run003-work/fresh-overlay.qcow2"
 with campaign_lock(ROOT):
  assert not any(Path(x.strip()).name.startswith("qemu-system") for x in subprocess.check_output(["/bin/ps","-axo","comm="],text=True).splitlines())
  st=p.stat()
  assert not p.is_symlink() and st.st_nlink==1
  assert (st.st_dev,st.st_ino,st.st_mtime_ns,st.st_size)==(intent["source_dev"],intent["source_inode"],intent["source_mtime_ns"],intent["source_bytes"])
  assert sha(p)==proof["source_sha256"] and sha(parent)==intent["parent_sha256"]
  l=subprocess.run(["/usr/sbin/lsof","-nP","-t","--",str(p)],capture_output=True,text=True)
  assert l.returncode==1 and not l.stdout.strip() and not l.stderr.strip()
  s=boto3.Session(profile_name="edinburgh-shyam",region_name="us-west-1")
  cfg=Config(connect_timeout=10,read_timeout=20,retries={"total_max_attempts":1})
  who=s.client("sts",config=cfg).get_caller_identity()
  assert who["Account"]=="356764711652" and who["Arn"].endswith(":user/harsh")
  a=proof["archive"];remote=proof["copy_proof"]["final_head"]
  args=dict(Bucket=proof["bucket"],Key=proof["final_key"],IfMatch=remote["etag"],ChecksumMode="ENABLED",ExpectedBucketOwner="356764711652")
  if remote.get("version_id"):args["VersionId"]=remote["version_id"]
  h=s.client("s3",config=cfg).head_object(**args)
  assert h["ContentLength"]==a["encoded_bytes"] and h["ETag"]==remote["etag"] and h.get("VersionId")==remote.get("version_id")
  assert h.get("ChecksumType")=="FULL_OBJECT" and base64.b64decode(h["ChecksumSHA256"],validate=True).hex()==a["encoded_sha256"]
  emit("RESTORE-REQUIRED.json",dict(status="RESTORE_GZIP_EXACT_LEAF_BEFORE_LOCAL_INSPECTION",source_path=intent["source_path"],source_sha256=proof["source_sha256"],source_bytes=proof["source_bytes"],bucket=proof["bucket"],key=proof["final_key"],encoded_sha256=a["encoded_sha256"],encoded_bytes=a["encoded_bytes"],version_id=remote.get("version_id"),restore_steps=["Download exact object with encoded SHA verification","Gunzip to fresh temporary destination; verify decoded bytes and SHA","Restore mode/mtime and atomically publish original path; retain original backing parent"],parent_path=str(parent.relative_to(ROOT)),parent_sha256=intent["parent_sha256"],mode=st.st_mode&0o777,mtime_ns=st.st_mtime_ns,uid=st.st_uid,gid=st.st_gid))
  emit("offload-started.json",dict(status="STARTED_EXACT_CLOSED_LEAF_OFFLOAD",proof_sha256=sha(D/"complete.json")))
  assert p.stat().st_ino==st.st_ino and sha(p)==proof["source_sha256"]
  p.unlink();fd=os.open(p.parent,os.O_RDONLY);os.fsync(fd);os.close(fd)
  assert sha(parent)==intent["parent_sha256"]
  emit("offload-done.json",dict(status="EXACT_CLOSED_LEAF_OFFLOADED",bytes=st.st_size,raw_bytes_preserved_in_verified_gzip=True,parent_unchanged=True))
 print("EXACT_CLOSED_LEAF_OFFLOADED")
if __name__=="__main__":main()
