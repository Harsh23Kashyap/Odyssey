"""Exact reviewed VM-cache eviction only. Default dry-run; no recursive deletion or AWS."""
import argparse,hashlib,json,os,re,shutil,stat,subprocess,time
from pathlib import Path
class Refused(ValueError):pass
def need(v,msg):
 if not v:raise Refused(msg)
def digest_fd(fd):
 os.lseek(fd,0,os.SEEK_SET);h=hashlib.sha256()
 for data in iter(lambda:os.read(fd,1048576),b""):h.update(data)
 return h.hexdigest()
def safe(root,rel):
 p=Path(rel);need(not p.is_absolute() and ".." not in p.parts and p.parts,"UNSAFE_PATH")
 at=root
 for part in p.parts:
  at=at/part;need(not at.is_symlink(),"SYMLINK_ANCESTOR")
 need(at.resolve().is_relative_to(root),"OUTSIDE_ROOT")
 return at
def read_ref(root,row):
 p=safe(root,row["path"]);need(p.is_file() and p.stat().st_size==row["bytes"],"PROOF_SIZE")
 fd=os.open(p,os.O_RDONLY|os.O_NOFOLLOW)
 try:need(digest_fd(fd)==row["sha256"],"PROOF_HASH")
 finally:os.close(fd)
 return json.loads(p.read_text())
def process_guard():
 lines=subprocess.run(["ps","-axo","pid=,command="],capture_output=True,text=True,check=True,timeout=10).stdout.splitlines()
 for line in lines:
  parts=line.strip().split(None,1)
  if len(parts)!=2 or int(parts[0])==os.getpid():continue
  command=parts[1]
  if re.search(r"(?:^|[/ ])(?:qemu-system-[^ /]+|qemu-img|build_vm_block_archive[^ /]*|preserve_vm[^ /]*|preserve_block[^ /]*)(?: |$)",command):raise Refused("LIVE_QEMU_OR_PRESERVER")
def fingerprint(s):
 return (s.st_dev,s.st_ino,s.st_size,stat.S_IMODE(s.st_mode),s.st_mtime_ns,s.st_ctime_ns,s.st_nlink,s.st_blocks)
def check_row(root,row):
 p=safe(root,row["path"]);need(p.is_file(),"NOT_REGULAR")
 fd=os.open(p,os.O_RDONLY|os.O_NOFOLLOW)
 try:
  s=os.fstat(fd);need(stat.S_ISREG(s.st_mode) and s.st_nlink==1,"NONREGULAR_OR_HARDLINK")
  expected=(row["device"],row["inode"],row["bytes"],int(row["mode"],8),row["mtime_ns"],row.get("ctime_ns",s.st_ctime_ns),1,row["allocated_bytes"]//512)
  need(fingerprint(s)==expected,"STAT_DRIFT:"+row["path"]);need(digest_fd(fd)==row["sha256"],"CONTENT_DRIFT:"+row["path"])
  need(fingerprint(os.fstat(fd))==fingerprint(s),"CHANGED_DURING_HASH")
  need(fingerprint(p.stat())==fingerprint(s),"PATH_REPLACED_DURING_HASH")
  return fd,p,s
 except BaseException:os.close(fd);raise
def actual_archive(root,m):
 archive=read_ref(root,m["archive_reconstruction_proof"]);inventory=read_ref(root,m["source_inventory"])
 need(archive["schema"]=="vm-cache-block-archive-full-s3-reconstruction-v1" and archive["status"]=="FULL_REMOTE_ARCHIVE_AND_ALL_35_ORIGINAL_STREAMS_VERIFIED","REMOTE_RECONSTRUCTION_REQUIRED")
 need(archive["full_get"]=={"bytes":archive["bytes"],"sha256":archive["sha256"]} and archive["source_inventory_sha256"]==m["source_inventory"]["sha256"],"ARCHIVE_FULL_GET_IDENTITY")
 remote=archive["remote_reconstruction"];need(remote["status"]=="ALL_SOURCE_STREAMS_RECONSTRUCTED_AND_HASHED" and remote["source_count"]==35 and len(remote["reconstructed"])==35,"ALL35_REQUIRED")
 need(inventory["schema"]=="vm-cache-block-source-manifest-v1" and inventory["source_files"]==35 and len(inventory["sources"])==35,"INVENTORY35_REQUIRED")
 originals={r["path"]:(r["bytes"],r["sha256"]) for r in inventory["sources"]}
 reconstructed={r["path"]:(r["bytes"],r["sha256"]) for r in remote["reconstructed"]}
 need(len(originals)==35 and reconstructed==originals,"EXACT35_INVENTORY_MISMATCH")
 # First-seen block order is the actual v3 builder algorithm; verify each decoded block, not just a selfasserted blob digest.
 unique=[];seen=set()
 for row in sorted(inventory["sources"],key=lambda r:r["path"]):
  for h,n in row["blocks"]:
   if (h,n) not in seen:seen.add((h,n));unique.append((h,n))
 scratch=Path(remote["scratch_blob"])
 need(scratch.is_absolute() and scratch.resolve().is_relative_to(root),"DECODED_PROOF_PATH")
 blob=safe(root,scratch.relative_to(root).as_posix());total=0;whole=hashlib.sha256()
 with blob.open("rb") as f:
  for h,n in unique:
   data=f.read(n);need(len(data)==n and hashlib.sha256(data).hexdigest()==h,"DECODED_BLOCK_MISMATCH");whole.update(data);total+=n
  need(not f.read(1),"DECODED_TRAILING_BYTES")
 need(total==remote["unique_block_bytes"]==inventory["unique_block_bytes"] and len(unique)==remote["unique_block_count"],"DECODED_TOTALS")
 return archive,originals,(total,whole.hexdigest())
def coverage_check(row,originals,archive,decoded):
 identity=(row["bytes"],row["sha256"])
 if row["path"] in originals:need(identity==originals[row["path"]],"SOURCE_NOT_ARCHIVE_COVERED");return
 base=Path(row["path"]).name
 if base in ("vm-cache-blocks-v3.tar.gz","received.tar.gz"):need(identity==(archive["bytes"],archive["sha256"]),"SCRATCH_ARCHIVE_IDENTITY");return
 if base in ("decoded-unique-blocks.bin",".unique-blocks-v2.building"):need(identity==decoded,"SCRATCH_DECODED_IDENTITY");return
 raise Refused("NO_INDEPENDENT_REMOTE_COVERAGE")
def actual_metadata(root,m):
 proof=read_ref(root,m["metadata_code_full_readback_proof"]);descriptor=read_ref(root,m["metadata_descriptor"])
 need(proof["schema"]=="vm-cache-block-metadata-code-full-s3-readback-v1" and proof["status"]=="METADATA_CODE_FULL_S3_READBACK_VERIFIED" and proof["full_get_verified"] is True,"METADATA_CODE_CLOSURE_REQUIRED")
 need(proof["descriptor_sha256"]==m["metadata_descriptor"]["sha256"] and proof["remote_archive_reconstruction_proof_sha256"]==m["archive_reconstruction_proof"]["sha256"],"METADATA_PROOF_BINDING")
 need(descriptor["schema"]=="vm-cache-block-metadata-code-retention-descriptor-v1" and descriptor["status"]=="LOCAL_METADATA_CODE_RETENTION_PACKAGE_READY","METADATA_DESCRIPTOR_STATE")
 need(descriptor["remote_proof_sha256"]==m["archive_reconstruction_proof"]["sha256"] and descriptor["archive"]["sha256"]==proof["archive_sha256"] and descriptor["archive"]["bytes"]==proof["archive_bytes"],"METADATA_ARCHIVE_BINDING")
 manifest=read_ref(root,descriptor["manifest"]);audit=read_ref(root,descriptor["local_member_audit"])
 need(proof["members"]==audit["members"] and proof["member_count"]==len(proof["members"])==descriptor["member_count"],"METADATA_MEMBER_TABLE")
 rows={r["archive_member"]:r for r in proof["members"]};need(len(rows)==len(proof["members"]),"DUPLICATE_METADATA_MEMBER")
 need(rows["manifest.json"]["sha256"]==descriptor["manifest"]["sha256"],"METADATA_MANIFEST_MEMBER")
 for name,reference in (("source-inventory-v1.json",m["source_inventory"]),("decoder-v3.py",m["decoder"]),("s3-full-readback-reconstruction-v1.json",m["archive_reconstruction_proof"])):
  row=rows.get("payload/"+name,{});need(row.get("sha256")==reference["sha256"] and row.get("bytes")==reference["bytes"],"METADATA_REQUIRED_MEMBER:"+name)
 need(manifest["remote_proof"]["sha256"]==m["archive_reconstruction_proof"]["sha256"] and manifest["source_archive"]["sha256"]==m["archive_identity"]["sha256"] and manifest["source_archive"]["bytes"]==m["archive_identity"]["bytes"],"METADATA_ORIGINAL_ARCHIVE")
 return proof
def preflight(root,manifest,manifest_sha,guard=process_guard):
 root=root.resolve();need(manifest.is_file() and not manifest.is_symlink(),"MANIFEST_REGULAR")
 need(hashlib.sha256(manifest.read_bytes()).hexdigest()==manifest_sha,"MANIFEST_PIN")
 m=json.loads(manifest.read_text());need(m["schema"]=="root-reviewed-vm-cache-eviction-v1" and m["status"]=="ROOT_APPROVED_EXACT_VM_CACHE_EVICTION" and m["deletion_authorized"] is True,"ROOT_REVIEW_REQUIRED")
 archive,originals,decoded=actual_archive(root,m);metadata=actual_metadata(root,m)
 freeze=read_ref(root,m["source_freeze"]);build=read_ref(root,m["build_manifest"])
 need(m["source_freeze"]["path"]=="evidence/source/freeze.json" and m["build_manifest"]["path"]=="evidence/build/manifest.json","CANONICAL_IDENTITY_REQUIRED")
 frozen={r["path"] for r in freeze["artifacts"]};retained=set(m["retained_failed_archives"])
 need({"evidence/qualification/vm-cache-block-archive-v1/vm-cache-blocks-v1.tar.gz","evidence/qualification/vm-cache-block-archive-v1/vm-cache-blocks-v2.tar.gz"}<=retained,"FAILURE_RETENTION_REQUIRED")
 for rel in retained:
  failure=safe(root,rel);need(failure.is_file() and not failure.is_symlink(),"FAILED_ARCHIVE_MISSING")
 files=m["files"];need(files and len({r["path"] for r in files})==len(files),"DUPLICATE_OR_EMPTY")
 proof_paths={r["path"] for r in (m["archive_reconstruction_proof"],m["metadata_code_full_readback_proof"],m["source_inventory"],m["metadata_descriptor"],m["decoder"],m["source_freeze"],m["build_manifest"])}
 for row in files:
  rel=Path(row["path"]);parts=rel.parts
  need(len(parts)>2 and parts[:2]==("evidence","qualification"),"NOT_QUALIFICATION_CACHE")
  need(not any("reserve" in x.casefold() or x.casefold() in ("inputs","source","src","config","python","vendor","crates","tests") for x in parts),"PROTECTED_PATH")
  need(row["path"] not in frozen|retained|proof_paths,"FROZEN_PROOF_OR_FAILURE_PATH")
  coverage_check(row,originals,archive,decoded)
 guard()
 opened=[]
 try:
  for row in files:opened.append((row,*check_row(root,row)))
  # All files fully checked before first unlink; descriptor/path identities are checked again below.
  guard()
  return m,opened
 except BaseException:
  for _,fd,_,_ in opened:
   if fd>=0:os.close(fd)
  raise
def recorded_guard(root):
 action=os.environ.get("VM_CACHE_EVICTION_ACTION_ID","")
 need(re.fullmatch(r"[0-9a-f]{32}",action) is not None,"RECORD_COMMAND_ACTION_ID_REQUIRED")
 folder=root/"evidence/actions"/action
 need(not folder.is_symlink() and (folder/"started.json").is_file() and not (folder/"terminal.json").exists(),"LIVE_RECORDED_STARTED_REQUIRED")
 started=json.loads((folder/"started.json").read_text())
 need(started.get("status")=="STARTED" and started.get("action_id")==action,"INVALID_STARTED_RECEIPT")
def execute(root,manifest,manifest_sha,receipt,delete=False,guard=process_guard):
 root=root.resolve();need(not receipt.exists(),"RECEIPT_EXISTS")
 need(receipt.resolve().is_relative_to(root/"evidence/qualification/vm-cache-block-archive-v1/eviction-executor-v1"),"RECEIPT_OUTSIDE_EXECUTOR")
 if delete:recorded_guard(root)
 m,opened=preflight(root,manifest,manifest_sha,guard);before=shutil.disk_usage(root).free
 try:
  # Durable receipt directory and STARTED precede any unlink. Outer record_command is also mandatory.
  receipt.mkdir(parents=True)
  def record(name,value):
   raw=(json.dumps(value,sort_keys=True)+"\n").encode();fd=os.open(receipt/name,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
   try:os.write(fd,raw);os.fsync(fd)
   finally:os.close(fd)
   d=os.open(receipt,os.O_RDONLY);os.fsync(d);os.close(d)

  record("STARTED.json",{"status":"STARTED","delete":delete,"manifest_sha256":manifest_sha,"free_before":before,"files":len(opened),"time_ns":time.time_ns()})
  for i,(row,fd,path,stamp) in enumerate(opened):
   need(fingerprint(os.fstat(fd))==fingerprint(stamp) and fingerprint(path.stat())==fingerprint(stamp),"LATE_FILE_DRIFT")
  if delete:
   guard()
   for i,(row,fd,path,stamp) in enumerate(opened):
    need(fingerprint(os.fstat(fd))==fingerprint(stamp) and fingerprint(path.stat())==fingerprint(stamp),"UNLINK_IDENTITY_DRIFT")
    record(f"{i:04d}-INTENT.json",{"path":row["path"],"sha256":row["sha256"],"status":"UNLINK_INTENT"})
    # Open parent directory once and unlink by descriptor; never follow a late parent symlink.
    d=os.open(path.parent,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
    try:
     need(fingerprint(os.stat(path.name,dir_fd=d,follow_symlinks=False))==fingerprint(stamp),"PARENT_OR_FILE_REPLACED")
     os.unlink(path.name,dir_fd=d);os.fsync(d)
    finally:os.close(d)
    os.close(fd);opened[i]=(row,-1,path,stamp)
    record(f"{i:04d}-DONE.json",{"path":row["path"],"sha256":row["sha256"],"status":"UNLINKED","free_now":shutil.disk_usage(root).free})
  result={"status":"EXACT_FILES_UNLINKED" if delete else "DRY_RUN_ALL_PRECHECKS_PASSED","free_before":before,"free_after":shutil.disk_usage(root).free,"files":len(opened),"floor_bytes":51539607552,"floor_met":shutil.disk_usage(root).free>=51539607552}
  record("terminal.json",result);return result
 finally:
  for _,fd,_,_ in opened:
   if fd>=0:os.close(fd)
def main():
 p=argparse.ArgumentParser();p.add_argument("--root",type=Path,required=True);p.add_argument("--manifest",type=Path,required=True);p.add_argument("--manifest-sha256",required=True);p.add_argument("--receipt",type=Path,required=True);p.add_argument("--delete",action="store_true");a=p.parse_args()
 if not a.delete:
  print(json.dumps(execute(a.root,a.manifest,a.manifest_sha256,a.receipt,False)));return
 # Own real action wrapper propagates its actual STARTED id; never infer a recent unrelated action.
 import sys
 root=a.root.resolve();sys.path.insert(0,str(root/"python"))
 from actions import run_action
 def owned(directory):
  previous=os.environ.get("VM_CACHE_EVICTION_ACTION_ID");os.environ["VM_CACHE_EVICTION_ACTION_ID"]=directory.name
  try:
   result=execute(root,a.manifest,a.manifest_sha256,a.receipt,True)
   return {"eviction":result,"artifact_paths":list(a.receipt.glob("*.json"))}
  finally:
   if previous is None:os.environ.pop("VM_CACHE_EVICTION_ACTION_ID",None)
   else:os.environ["VM_CACHE_EVICTION_ACTION_ID"]=previous
 receipt=run_action(root,"vm-cache-exact-eviction",[sys.executable,__file__,*sys.argv[1:]],owned,inputs=[a.manifest,Path(__file__)],why="Execute root-reviewed exact VM cache eviction only after full remote reconstruction and metadata proof preflight.")
 print(json.dumps({"action_id":receipt["action_id"],"status":receipt["status"],"result":receipt["result"]}))
if __name__=="__main__":main()
