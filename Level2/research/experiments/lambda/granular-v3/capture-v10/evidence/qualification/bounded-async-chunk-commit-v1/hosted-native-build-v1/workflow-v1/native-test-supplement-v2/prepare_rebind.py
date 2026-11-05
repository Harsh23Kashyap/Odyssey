#!/usr/bin/env python3
"""Local-only exact-byte rebind of the three historical integration-test sources."""
import argparse,gzip,hashlib,io,json,tarfile
from pathlib import Path
HERE=Path(__file__).resolve().parent;W=HERE.parent;BASE=W.parent
OLD_ARCHIVE=BASE/"native-test-supplement-v1/native-test-supplement.tar.gz"
OLD_MANIFEST=W/"native-test-supplement/test-supplement-manifest.json"
OLD_REVIEW=W/"native-test-supplement/root-test-supplement-review-v1.json"
OLD_ARCHIVE_SHA="562287bc556941cbc624a12276b951076dc725accf11b635c04d48c7c6b495e3"
OLD_MANIFEST_SHA="f7cd683edf597b09aa203de150f9d4c1ffd13d2d82c96e060674fa49b7120ae1"
NEW_SOURCE_SHA="54d22f729c00594b08b956d4d877e61ef49f65678bf9c38cccebf9d9a11f458a"
def canon(obj):return (json.dumps(obj,sort_keys=True,separators=(",",":"))+"\n").encode()
def original():
 raw=OLD_ARCHIVE.read_bytes()
 if (len(raw),hashlib.sha256(raw).hexdigest())!=(14758,OLD_ARCHIVE_SHA):raise ValueError("ORIGINAL_ARCHIVE_IDENTITY")
 mr=OLD_MANIFEST.read_bytes()
 if hashlib.sha256(mr).hexdigest()!=OLD_MANIFEST_SHA:raise ValueError("ORIGINAL_MANIFEST_IDENTITY")
 manifest=json.loads(mr);bodies={}
 with tarfile.open(fileobj=io.BytesIO(raw),mode="r:gz") as tar:
  first=tar.next()
  if first is None or first.name!="test-supplement-manifest.json" or not first.isreg():raise ValueError("ORIGINAL_MANIFEST_HEADER")
  if tar.extractfile(first).read()!=mr:raise ValueError("ORIGINAL_EMBEDDED_MANIFEST")
  for row in manifest["members"]:
   m=tar.next()
   if m is None or m.name!="tree/"+row["path"] or not m.isreg() or (m.size,m.mode)!=(row["bytes"],row["mode"]):raise ValueError("ORIGINAL_MEMBER_METADATA")
   data=tar.extractfile(m).read()
   if (len(data),hashlib.sha256(data).hexdigest())!=(row["bytes"],row["sha256"]):raise ValueError("ORIGINAL_MEMBER_HASH")
   bodies[row["path"]]=data
  if tar.next() is not None:raise ValueError("ORIGINAL_EXTRA_MEMBER")
 return manifest,bodies
def pack(manifest,bodies):
 out=io.BytesIO()
 with gzip.GzipFile(fileobj=out,mode="wb",filename="",mtime=0,compresslevel=6) as gz:
  with tarfile.open(fileobj=gz,mode="w|",format=tarfile.PAX_FORMAT) as tar:
   raw=canon(manifest);m=tarfile.TarInfo("test-supplement-manifest.json");m.size=len(raw);m.mode=0o444;m.mtime=0;tar.addfile(m,io.BytesIO(raw))
   for row in manifest["members"]:
    data=bodies[row["path"]]
    if (len(data),hashlib.sha256(data).hexdigest())!=(row["bytes"],row["sha256"]):raise ValueError("PACK_MEMBER_CHANGED")
    m=tarfile.TarInfo("tree/"+row["path"]);m.size=len(data);m.mode=row["mode"];m.mtime=0;tar.addfile(m,io.BytesIO(data))
 return out.getvalue()
def verify(raw,manifest,bodies):
 with tarfile.open(fileobj=io.BytesIO(raw),mode="r:gz") as tar:
  first=tar.next()
  if first is None or first.name!="test-supplement-manifest.json" or not first.isreg() or tar.extractfile(first).read()!=canon(manifest):raise ValueError("NEW_MANIFEST_IDENTITY")
  for row in manifest["members"]:
   member=tar.next()
   if member is None or member.name!="tree/"+row["path"] or not member.isreg() or (member.size,member.mode)!=(row["bytes"],row["mode"]):raise ValueError("NEW_MEMBER_IDENTITY")
   if tar.extractfile(member).read()!=bodies[row["path"]]:raise ValueError("NEW_SOURCE_BYTES_CHANGED")
  if tar.next() is not None:raise ValueError("NEW_EXTRA_MEMBER")
def prepare(repack=False):
 old,bodies=original()
 target=HERE/"test-supplement-manifest.json"
 if repack:
  manifest=json.loads(target.read_bytes())
  if manifest["candidate_manifest_sha256"]!=NEW_SOURCE_SHA or manifest["members"]!=old["members"]:raise ValueError("REPACK_SOURCE_BINDING")
 else:
  if target.exists():raise ValueError("DRAFT_ALREADY_EXISTS")
  manifest={**old,"candidate_manifest_sha256":NEW_SOURCE_SHA,"status":"ROOT_REVIEW_PENDING"}
 raw=pack(manifest,bodies);verify(raw,manifest,bodies)
 target.write_bytes(canon(manifest));(HERE/"native-test-supplement.tar.gz").write_bytes(raw)
 review=json.loads(OLD_REVIEW.read_bytes())
 review.update({"status":"ROOT_REVIEW_PENDING","candidate_manifest_sha256":NEW_SOURCE_SHA,"supplement_sha256":hashlib.sha256(canon(manifest)).hexdigest(),"review":"Draft rebind to corrected complete source closure; all three original source bytes and modes verified unchanged; root review required","prior_archive_sha256":OLD_ARCHIVE_SHA,"prior_manifest_sha256":OLD_MANIFEST_SHA,"original_source_members_unchanged":True})
 if not repack:(HERE/"root-test-supplement-review-draft-v2.json").write_bytes(canon(review))
 proof={"schema":"native-test-supplement-v2-local-rebind-proof-v1","status":"FULL_LOCAL_ARCHIVE_AND_ORIGINAL_THREE_FILES_VERIFIED","candidate_manifest_sha256":NEW_SOURCE_SHA,"manifest_sha256":hashlib.sha256(canon(manifest)).hexdigest(),"manifest_bytes":len(canon(manifest)),"archive_sha256":hashlib.sha256(raw).hexdigest(),"archive_bytes":len(raw),"original_archive_sha256":OLD_ARCHIVE_SHA,"original_manifest_sha256":OLD_MANIFEST_SHA,"members":manifest["members"],"source_bytes":sum(r["bytes"] for r in manifest["members"]),"root_review_pending":manifest["status"]!="ROOT_APPROVED_HOSTED_NATIVE_TEST_SOURCE","lambda_invoked":False,"cloud_calls":False}
 (HERE/"local-rebind-proof-v2.json").write_bytes(canon(proof));print(json.dumps(proof,indent=2))
def main():
 p=argparse.ArgumentParser();p.add_argument("--repack-existing",action="store_true");a=p.parse_args();prepare(a.repack_existing)
if __name__=="__main__":main()
