"""Build unapproved exact eviction manifest from fresh hashes; no deletion, AWS or approval."""
import argparse,hashlib,importlib.util,json,os,stat,shutil
from pathlib import Path
HERE=Path(__file__).resolve().parent
spec=importlib.util.spec_from_file_location("evict",HERE/"evict_exact_vm_cache.py");e=importlib.util.module_from_spec(spec);spec.loader.exec_module(e)
BASE="evidence/qualification/vm-cache-block-archive-v1/"
def identity(root,rel):
 p=e.safe(root,rel);s=p.stat()
 fd=os.open(p,os.O_RDONLY|os.O_NOFOLLOW)
 try:
  e.need(stat.S_ISREG(s.st_mode) and s.st_nlink==1,"NOT_SINGLE_REGULAR")
  h=e.digest_fd(fd);e.need(e.fingerprint(os.fstat(fd))==e.fingerprint(s) and e.fingerprint(p.stat())==e.fingerprint(s),"CHANGED_DURING_HASH")
 finally:os.close(fd)
 return {"path":rel,"bytes":s.st_size,"allocated_bytes":s.st_blocks*512,"device":s.st_dev,"inode":s.st_ino,"mode":format(stat.S_IMODE(s.st_mode),"04o"),"mtime_ns":s.st_mtime_ns,"ctime_ns":s.st_ctime_ns,"nlink":s.st_nlink,"sha256":h}
def reference(root,rel):
 r=identity(root,rel);return {k:r[k] for k in ("path","bytes","sha256")}
def build(root,metadata_proof):
 root=root.resolve();e.process_guard()
 proposal=json.loads((root/BASE/"eviction-proposal-v3.json").read_text())
 m={"schema":"root-reviewed-vm-cache-eviction-v1","status":"DRAFT_NOT_APPROVED","deletion_authorized":False,
 "archive_reconstruction_proof":reference(root,BASE+"s3-full-readback-reconstruction-v1.json"),"metadata_code_full_readback_proof":reference(root,metadata_proof),"source_inventory":reference(root,BASE+"source-inventory-v1.json"),"source_freeze":reference(root,"evidence/source/freeze.json"),"build_manifest":reference(root,"evidence/build/manifest.json"),"metadata_descriptor":reference(root,BASE+"metadata-code-retention-v1/package-v2/descriptor-v1.json"),"decoder":reference(root,BASE+"decoder-v3.py"),"archive_identity":proposal["archive_identity"],"retained_failed_archives":[r["path"] for r in proposal["retained_failed_outputs"]],"files":[],"executor_sha256":hashlib.sha256((HERE/"evict_exact_vm_cache.py").read_bytes()).hexdigest()}
 archive,originals,decoded=e.actual_archive(root,m)
 metadata=e.actual_metadata(root,m)
 for rel in m["retained_failed_archives"]:
  p=e.safe(root,rel);e.need(p.is_file() and not p.is_symlink(),"FAILED_ARCHIVE_MISSING")
 frozen={r["path"] for r in e.read_ref(root,m["source_freeze"])["artifacts"]}
 rels=[r["path"] for r in proposal["source_candidates"]+proposal["generated_scratch_candidates"]]
 rels += [BASE+"remote-readback-v1/received.tar.gz",BASE+"remote-readback-v1/decoded/decoded-unique-blocks.bin"]
 e.need(len(set(rels))==len(rels),"DUPLICATE_CANDIDATE")
 for rel in rels:
  e.need(rel not in frozen and rel not in m["retained_failed_archives"],"FROZEN_OR_FAILURE_CANDIDATE")
  row=identity(root,rel);e.coverage_check(row,originals,archive,decoded);m["files"].append(row)
 e.process_guard()
 m.update(observed_free_bytes=shutil.disk_usage(root).free,proposed_allocated_bytes=sum(x["allocated_bytes"] for x in m["files"]),file_count=len(m["files"]),all_paths_excluded_from_source_freeze=True,remote_covered_cache_paths=[r["path"] for r in m["files"]],note="Unapproved exact candidate; APFS shared extents may prevent predicted recovery. Root must review final proof schemas and issue status/authorization separately.")
 return m
def main():
 p=argparse.ArgumentParser();p.add_argument("--root",type=Path,required=True);p.add_argument("--metadata-proof",required=True);a=p.parse_args();print(json.dumps(build(a.root,a.metadata_proof),indent=2,sort_keys=True))
if __name__=="__main__":main()
