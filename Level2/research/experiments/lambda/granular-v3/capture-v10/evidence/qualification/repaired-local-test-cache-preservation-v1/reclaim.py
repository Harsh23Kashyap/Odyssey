import base64,hashlib,json,os,shutil,stat,subprocess,sys
from pathlib import Path
R=Path.cwd().resolve()
import boto3
sys.path.insert(0,str(R/"python"))
from actions import campaign_lock
if not __debug__: raise SystemExit("optimized Python is forbidden for reclamation")
from botocore.config import Config
O=R/"evidence/qualification/repaired-local-test-cache-preservation-v1";T=R/"target/debug";FLOOR=51539607552
if "--execute-reclaim" not in sys.argv: raise SystemExit("PREPARED_ONLY; explicit independent authorization required")
a=json.loads((O/"reclaim-authorization.json").read_text());p=json.loads((O/"combined-proof.json").read_text());i=json.loads((O/"intent.json").read_text());n=p["archive"]
assert a["status"]=="GO_EXACT_DEBUG_CACHE_RECLAIM" and a["combined_proof_sha256"]==hashlib.sha256((O/"combined-proof.json").read_bytes()).hexdigest() and a["source_freeze"]==i["source_freeze"] and a["reclaimer_sha256"]==hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
assert p["status"]=="NATIVE_S3_FULL_SHA_AND_LOCAL_IDENTICAL_ARCHIVE_MEMBERS_VERIFIED" and not p["deleted"] and p["single_full_get"] is False
assert n["checksum_type"]=="FULL_OBJECT" and n["service_computed"] and (p["local_replay"]["bytes"],p["local_replay"]["sha256"])==(n["bytes"],n["sha256"])
def sha(x):
 h=hashlib.sha256()
 with Path(x).open("rb") as f:
  for b in iter(lambda:f.read(1048576),b""):h.update(b)
 return h.hexdigest()
for path,digest in a["protected_hashes"].items(): assert sha(R/path)==digest
def local():
 assert T.is_dir() and not T.is_symlink();s=T.stat();assert (s.st_dev,s.st_ino)==(i["dev"],i["inode"])
 paths=list(T.rglob("*"));assert all(not x.is_symlink() for x in paths);expected={x["path"]:x for x in i["files"]};assert {x.relative_to(T).as_posix() for x in paths if x.is_file()}==set(expected)
 for k,r in expected.items():
  x=T/k;st=x.stat();assert stat.S_IMODE(st.st_mode)==r["mode"] and st.st_mtime_ns==r["mtime_ns"] and st.st_size==r["bytes"] and sha(x)==r["sha256"] and (st.st_dev,st.st_ino,st.st_nlink,st.st_uid,st.st_gid)==(r["dev"],r["inode"],r["nlink"],r["uid"],r["gid"])
def idle():
 ps={Path(x.strip()).name for x in subprocess.check_output(["ps","-axo","comm="],text=True).splitlines()};assert not ps&{"cargo","rustc","cargo-lambda","zig"}
 l=subprocess.run(["/usr/sbin/lsof","-t","+D",str(T)],capture_output=True,text=True);assert l.returncode==1 and not l.stdout.strip()
with campaign_lock(R):
 assert shutil.disk_usage(R).free>=FLOOR;idle();local()
 s=boto3.Session(profile_name="edinburgh-shyam",region_name="us-west-1");cfg=Config(connect_timeout=10,read_timeout=20,retries={"total_max_attempts":1});h=s.client("s3",config=cfg).head_object(Bucket=n["bucket"],Key=n["key"],IfMatch=n["etag"],ChecksumMode="ENABLED",ExpectedBucketOwner="356764711652");assert h["ChecksumType"]=="FULL_OBJECT" and h["ContentLength"]==n["bytes"] and base64.b64decode(h["ChecksumSHA256"],validate=True).hex()==n["sha256"]
 idle();local();protected=[R/"Cargo.toml",R/"Cargo.lock",R/"src/bin/remote_trace_session.rs",R/"src/bin/telemetry_limit_launcher.c",R/"src/worker_chunk_ipc.rs"]; hashes={str(x):sha(x) for x in protected}
 with (O/"reclaim-started.json").open("x") as f:json.dump(dict(status="STARTED",path=str(T),files=len(i["files"]),source_bytes=i["source_bytes"],free_before=shutil.disk_usage(R).free,protected_hashes=a["protected_hashes"]),f);f.write("\n");f.flush();os.fsync(f.fileno())
 d=os.open(O,os.O_RDONLY);os.fsync(d);os.close(d)
 shutil.rmtree(T);assert not T.exists() and all(sha(x)==v for x,v in hashes.items()) and all(sha(R/path)==digest for path,digest in a["protected_hashes"].items())
with (O/"reclaim-done.json").open("x") as f:json.dump(dict(status="EXACT_DEBUG_CACHE_RECLAIMED",free_after=shutil.disk_usage(R).free,protected_sources_unchanged=True,build_admission=False),f);f.write("\n");f.flush();os.fsync(f.fileno())
d=os.open(O,os.O_RDONLY);os.fsync(d);os.close(d)
