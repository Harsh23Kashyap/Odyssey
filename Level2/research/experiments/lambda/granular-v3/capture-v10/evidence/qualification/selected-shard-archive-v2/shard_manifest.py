"""Normalize and root-review-bind one selected archive shard without walking the tree."""
from __future__ import annotations
import hashlib,json,os,stat
from pathlib import Path,PurePosixPath

ROOT=Path(__file__).resolve().parents[3]
HERE=Path(__file__).resolve().parent
NAMESPACE="selected-shard-archive-v2"
REVIEW_STATUS="ROOT_APPROVED_SELECTED_SHARD_ARCHIVE_V2"
GLOBAL_MANIFEST_REL=Path("evidence/qualification/filesystem-device-rebind-v1/selected-source-build-manifest-v3/manifest.json")
OLD_GLOBAL_MANIFEST_REL=Path("evidence/qualification/repaired-instrument-linux-admission-v1/source-build-archive-closure-v1/selected-source-build-manifest-v2/manifest.json")
DEVICE_TRANSITION_REL=Path("evidence/qualification/filesystem-device-rebind-v1/device-transition-receipt-v1.json")
ROOT_REDERIVATION_REVIEW_REL=Path("evidence/qualification/filesystem-device-rebind-v1/root-rederivation-review-v1.json")
ROOT_REDERIVATION_REVIEW_SHA256="6e1476cedf2ccc442a3d673fea9813846ab5b10faa80db5af8d469498391ac81"
DEVICE_TRANSITION_REVIEW_REL=Path("evidence/qualification/filesystem-device-rebind-v1/root-generated-transition-review-v1.json")
DEVICE_TRANSITION_REVIEW_SHA256="5ba43a8f7523e1d2b762aba0bd4b565850abd3b39e3e9e3ed725fc906b8afef0"
CONTROL_INDEX_REL=Path("evidence/qualification/filesystem-device-rebind-v1/control-closure-v4/index.json")
CONTROL_MANIFEST_DIR=Path("evidence/qualification/filesystem-device-rebind-v1/control-closure-v4")
MAX_MANIFEST_BYTES=64*1024*1024
MAX_SHARD_FILE_BYTES=8*1024*1024
MAX_FILES=600
MAX_RAW_BYTES=384*1024*1024
HEX64=set("0123456789abcdef")
RESERVED={"reserve","sealed-reserve"}

class ShardError(RuntimeError):pass
def need(ok,code):
 if not ok:raise ShardError(code)
def sha_bytes(raw):
 return hashlib.sha256(raw).hexdigest()
def canonical_bytes(obj):
 return json.dumps(obj,sort_keys=True,separators=(",",":"),ensure_ascii=False).encode("utf-8")
def canonical_sha(obj):
 return sha_bytes(canonical_bytes(obj))
def file_sha(path):
 h=hashlib.sha256()
 with Path(path).open("rb") as f:
  for b in iter(lambda:f.read(1024*1024),b""):h.update(b)
 return h.hexdigest()
def _safe_rel(value,*,allow_dot=False):
 need(isinstance(value,str) and value and "\\\\" not in value and not value.startswith("/"),
  "PATH_NOT_CANONICAL_RELATIVE")
 if allow_dot and value==".":return ()
 parts=PurePosixPath(value).parts
 need(parts and PurePosixPath(value).as_posix()==value
  and all(p not in ("",".","..") for p in parts),"PATH_TRAVERSAL_OR_NONCANONICAL")
 need(not any(p.casefold() in RESERVED for p in parts),"RESERVED_SOURCE_COMPONENT")
 return parts
def _lstat_path(root,relative,*,expect_file=False,allow_dot=False):
 root=Path(root)
 parts=_safe_rel(relative,allow_dot=allow_dot)
 path=root
 if not parts:
  st=path.lstat()
  need(stat.S_ISDIR(st.st_mode) and not stat.S_ISLNK(st.st_mode),"SOURCE_ROOT_TYPE")
  return path,st
 for index,part in enumerate(parts):
  path=path/part
  st=path.lstat()
  need(not stat.S_ISLNK(st.st_mode),"PATH_SYMLINK")
  if index<len(parts)-1:need(stat.S_ISDIR(st.st_mode),"PATH_PARENT_TYPE")
  elif expect_file:need(stat.S_ISREG(st.st_mode) and st.st_nlink==1,"PATH_NOT_REGULAR_SINGLE_LINK")
 return path,st
def read_json(path,cap=MAX_MANIFEST_BYTES):
 p=Path(path)
 need(not p.is_symlink() and p.is_file(),"JSON_PATH_UNSAFE")
 need(p.stat().st_size<=cap,"JSON_CAP")
 try:return json.loads(p.read_text())
 except Exception as e:raise ShardError("JSON_INVALID") from e
def _rows_digest(rows):
 return canonical_sha(rows)
def _check_rows(rows,declared_digest,count,source_bytes):
 need(isinstance(rows,list) and 0<len(rows)<=MAX_FILES,"SHARD_ROW_COUNT")
 need(type(count) is int and count==len(rows),"SHARD_COUNT_BINDING")
 need(isinstance(declared_digest,str) and len(declared_digest)==64
  and set(declared_digest)<=HEX64,"SHARD_ROWS_DIGEST_FORMAT")
 paths=[];total=0;previous=None
 for row in rows:
  need(isinstance(row,dict),"SHARD_ROW_TYPE")
  rel=row.get("path");_safe_rel(rel)
  if previous is not None:need(previous<rel,"SHARD_ROW_ORDER_OR_DUPLICATE")
  previous=rel;paths.append(rel)
  n=row.get("bytes");h=row.get("sha256")
  need(type(n) is int and 0<=n<=MAX_RAW_BYTES
   and isinstance(h,str) and len(h)==64 and set(h)<=HEX64,"SHARD_ROW_BYTES_OR_SHA")
  need(all(type(row.get(k)) is int for k in ("dev","inode","mode","mtime_ns","ctime_ns","nlink"))
   and row["dev"]>=0 and row["inode"]>0 and 0<=row["mode"]<=0o777
   and row["mtime_ns"]>=0 and row["ctime_ns"]>=0 and row["nlink"]==1,
   "SHARD_ROW_STAT")
  need(row.get("kind") in ("regular","file"),"SHARD_ROW_KIND")
  total+=n;need(total<=MAX_RAW_BYTES,"SHARD_RAW_BYTE_CAP")
 need(type(source_bytes) is int and source_bytes==total,"SHARD_BYTE_BINDING")
 actual=_rows_digest(rows)
 need(actual==declared_digest,"SHARD_ROWS_SHA")
 return total,actual

def _validate_frozen_mappings(freeze_doc,mappings):
 need(isinstance(freeze_doc,dict) and freeze_doc.get("schema_version")==3
  and freeze_doc.get("status")=="FROZEN","FREEZE_DOCUMENT_SCHEMA")
 frozen=freeze_doc.get("artifacts")
 need(isinstance(frozen,list) and isinstance(mappings,list)
  and len(frozen)==len(mappings),"FREEZE_MAPPING_COVERAGE")
 frozen_by_path={}
 for row in frozen:
  need(isinstance(row,dict),"FREEZE_ARTIFACT_ROW")
  path=row.get("path");_safe_rel(path)
  archived=row.get("archived_path");_safe_rel(archived)
  n=row.get("bytes");h=row.get("sha256")
  need(type(n) is int and n>=0 and isinstance(h,str) and len(h)==64
   and set(h)<=HEX64 and archived==f"evidence/source/objects/{h}",
   "FREEZE_ARTIFACT_IDENTITY")
  need(path not in frozen_by_path,"FREEZE_DUPLICATE_SOURCE_PATH")
  frozen_by_path[path]=(archived,n,h)
 mapping_by_path={}
 for row in mappings:
  need(isinstance(row,dict),"GLOBAL_SOURCE_MAPPING_ROW")
  src=row.get("source_path");_safe_rel(src)
  archived=row.get("archived_path");_safe_rel(archived)
  n=row.get("bytes");h=row.get("sha256")
  need(type(n) is int and n>=0 and isinstance(h,str) and len(h)==64
   and set(h)<=HEX64 and archived==f"evidence/source/objects/{h}",
   "GLOBAL_SOURCE_MAPPING_HASH")
  need(src not in mapping_by_path,"GLOBAL_DUPLICATE_SOURCE_MAPPING")
  mapping_by_path[src]=(archived,n,h)
 need(mapping_by_path==frozen_by_path,"FREEZE_MAPPING_COVERAGE")
 return frozen_by_path

def _validate_build_artifact_roles(root,freeze_meta,build_meta,freeze_doc,build_doc,artifacts):
 need(freeze_meta.get("path")=="evidence/source/freeze.json"
  and build_meta.get("path")=="evidence/build/manifest.json","GLOBAL_CONTROL_PATHS")
 need(build_doc.get("source_freeze_sha256")==freeze_meta.get("sha256"),
  "BUILD_SOURCE_FREEZE_BINDING")
 lambda_dir=build_doc.get("lambda_dir")
 _safe_rel(lambda_dir)
 roles={
  "source-freeze":(freeze_meta["path"],freeze_meta["sha256"],freeze_meta["bytes"]),
  "build-manifest":(build_meta["path"],build_meta["sha256"],build_meta["bytes"]),
  "worker-package-zip":(build_doc.get("worker_package_path"),build_doc.get("package_sha256"),None),
  "telemetry-layer-zip":(build_doc.get("telemetry_layer_path"),build_doc.get("telemetry_layer_sha256"),None),
  "launcher":((PurePosixPath(lambda_dir).parent/"telemetry-limit-launcher").as_posix(),build_doc.get("launcher_sha256"),None),
  "worker-elf":((PurePosixPath(lambda_dir)/"bootstrap/bootstrap").as_posix(),build_doc.get("bootstrap_sha256"),None),
  "helper-elf":((PurePosixPath(lambda_dir)/"telemetry-extension/bootstrap").as_posix(),build_doc.get("extension_sha256"),None)}
 need(len(roles)==7,"BUILD_ROLE_SET")
 expected=[]
 for role,(path,digest,declared_bytes) in roles.items():
  _safe_rel(path)
  need(isinstance(digest,str) and len(digest)==64 and set(digest)<=HEX64,"BUILD_ROLE_SHA")
 for role,(path,digest,declared_bytes) in roles.items():
  if declared_bytes is None:
   _,st=_lstat_path(root,path,expect_file=True)
   declared_bytes=st.st_size
  expected.append({"role":role,"path":path,"bytes":declared_bytes,"sha256":digest})
 need(isinstance(artifacts,list) and len(artifacts)==7,"GLOBAL_ARTIFACT_ROLE_COUNT")
 got={}
 for row in artifacts:
  need(isinstance(row,dict),"GLOBAL_ARTIFACT_ROW")
  role=row.get("role")
  need(role not in got,"GLOBAL_ARTIFACT_DUPLICATE_ROLE")
  got[role]={"role":role,"path":row.get("path"),"bytes":row.get("bytes"),"sha256":row.get("sha256")}
 need(got=={row["role"]:row for row in expected},"GLOBAL_BUILD_ARTIFACT_ROLE_BINDING")
 return expected



def _verify_old_new_global_lineage(root,new_manifest_rel,new_manifest_raw_sha,new_manifest_raw_bytes,
                                  transition_receipt,source_root):
 root=Path(root)
 old_path,old_st=_lstat_path(root,OLD_GLOBAL_MANIFEST_REL.as_posix(),expect_file=True)
 need(old_st.st_size==25236689 and file_sha(old_path)==
  "81312af0e1125bbed24a68fa46eb2a84f6d36ca57dd47e6a763e43dee82fe056",
  "OLD_GLOBAL_MANIFEST_IDENTITY")
 new_path,new_st=_lstat_path(root,new_manifest_rel,expect_file=True)
 need(new_st.st_size==new_manifest_raw_bytes and file_sha(new_path)==new_manifest_raw_sha,
  "NEW_GLOBAL_MANIFEST_IDENTITY")
 oldg=read_json(old_path);newg=read_json(new_path)
 need(oldg.get("schema")=="selected-source-build-archive-manifest-v1"
  and oldg.get("status")=="LOCAL_SOURCE_BUILD_SHARD_INVENTORY_ONLY_NOT_ARCHIVED"
  and oldg.get("content_sha256")==canonical_sha({k:v for k,v in oldg.items() if k!="content_sha256"}),
  "OLD_GLOBAL_SCHEMA_OR_CANONICAL_SHA")
 need(newg.get("schema")=="selected-source-build-archive-manifest-v3"
  and newg.get("status")=="DRAFT_DEVICE_REBIND_REQUIRES_ROOT_REVIEW"
  and newg.get("content_sha256")==canonical_sha({k:v for k,v in newg.items() if k!="content_sha256"}),
  "NEW_GLOBAL_SCHEMA_OR_CANONICAL_SHA")
 old_root=transition_receipt["old_root_identity"]
 new_root=transition_receipt["new_root_identity"]
 need(oldg.get("source_root")==old_root and newg.get("source_root")==new_root
  and new_root==source_root,"OLD_NEW_GLOBAL_ROOT_BINDING")
 for key in ("source_freeze","build_manifest","artifacts","source_mappings","source_mapping_count",
  "source_mapping_sha256","source_mappings_sha256","artifacts_count","artifacts_sha256",
  "unique_object_count","selected_file_count","selected_source_bytes"):
  need(oldg.get(key)==newg.get(key),"GLOBAL_NONDEVICE_CONTENT_CHANGED:"+key)
 old_shards=oldg.get("shards");new_shards=newg.get("shards")
 need(isinstance(old_shards,list) and isinstance(new_shards,list) and len(old_shards)==len(new_shards)==36,
  "OLD_NEW_SHARD_COUNT")
 row_total=byte_total=0
 for index,(old_shard,new_shard) in enumerate(zip(old_shards,new_shards)):
  need(old_shard.get("shard_index")==index and new_shard.get("shard_index")==index,
   "OLD_NEW_SHARD_ORDER")
  old_rel=_safe_rel(old_shard.get("source_rel"));new_rel=_safe_rel(new_shard.get("source_rel"))
  old_file,old_file_st=_lstat_path(old_path.parent,"/".join(old_rel),expect_file=True)
  new_file,new_file_st=_lstat_path(new_path.parent,"/".join(new_rel),expect_file=True)
  need(old_file_st.st_size==old_shard.get("shard_manifest_bytes")
   and file_sha(old_file)==old_shard.get("shard_manifest_sha256")
   and new_file_st.st_size==new_shard.get("shard_manifest_bytes")
   and file_sha(new_file)==new_shard.get("shard_manifest_sha256"),"OLD_NEW_SHARD_FILE_SHA")
  od=read_json(old_file,MAX_SHARD_FILE_BYTES);nd=read_json(new_file,MAX_SHARD_FILE_BYTES)
  need(od.get("schema")=="selected-source-build-archive-shard-v2"
   and nd.get("schema")=="selected-source-build-archive-shard-v3"
   and od.get("shard_index")==index and nd.get("shard_index")==index
   and od.get("source_root")==old_root and nd.get("source_root")==new_root
   and od.get("source_freeze_sha256")==nd.get("source_freeze_sha256")==oldg["source_freeze"]["sha256"]
   and od.get("build_manifest_sha256")==nd.get("build_manifest_sha256")==oldg["build_manifest"]["sha256"],
   "OLD_NEW_SHARD_AUTHORITY")
  old_rows=od.get("files");new_rows=nd.get("files")
  need(isinstance(old_rows,list) and isinstance(new_rows,list) and len(old_rows)==len(new_rows)
   and old_rows==old_shard.get("files") and new_rows==new_shard.get("files"),
   "OLD_NEW_SHARD_GLOBAL_ROW_BINDING")
  for old_row,new_row in zip(old_rows,new_rows):
   need(old_row.get("dev")==16777231 and new_row.get("dev")==16777234,
    "OLD_NEW_ROW_DEVICE_VALUE")
   a=dict(old_row);b=dict(new_row);a.pop("dev",None);b.pop("dev",None)
   need(a==b,"OLD_NEW_ROW_CHANGED_OTHER_THAN_DEV:"+str(old_row.get("path")))
  row_total+=len(old_rows);byte_total+=sum(r["bytes"] for r in new_rows)
 need(row_total==21220 and byte_total==943123850,"OLD_NEW_GLOBAL_TOTALS")
 return {"old_global_manifest_sha256":"81312af0e1125bbed24a68fa46eb2a84f6d36ca57dd47e6a763e43dee82fe056",
  "new_global_manifest_sha256":new_manifest_raw_sha,"source_rows":row_total,"source_bytes":byte_total,
  "only_changed_row_field":"dev"}

def _device_transition(root,manifest_rel,manifest_raw_sha,manifest_raw_bytes,manifest_canonical_sha,source_root):
 root=Path(root)
 receipt_path,receipt_st=_lstat_path(root,DEVICE_TRANSITION_REL.as_posix(),expect_file=True)
 review_path,review_st=_lstat_path(root,ROOT_REDERIVATION_REVIEW_REL.as_posix(),expect_file=True)
 need(file_sha(review_path)==ROOT_REDERIVATION_REVIEW_SHA256,"ROOT_REDERIVATION_REVIEW_SHA")
 review=read_json(review_path)
 need(review.get("schema")=="filesystem-device-transition-review-v1"
  and review.get("status")=="ROOT_APPROVED_CONTENT_VERIFIED_DEVICE_REDERIVATION"
  and review.get("upload_authorized") is False and review.get("query_dispatch_authorized") is False
  and review.get("gate_update_authorized") is False and review.get("reserve_access_authorized") is False,
  "ROOT_REDERIVATION_REVIEW_STATUS")
 need(review.get("old_global_manifest")=={"path":OLD_GLOBAL_MANIFEST_REL.as_posix(),
  "bytes":25236689,"sha256":"81312af0e1125bbed24a68fa46eb2a84f6d36ca57dd47e6a763e43dee82fe056"}
  and review.get("old_plan")=={"path":"evidence/qualification/archive-resume-after-local-qualification-v1/plan-v2.json",
  "bytes":84044,"sha256":"db82a1aa332b173c58dbf3608fe56477c915ce0f3c8f5d7141d4467baf662796"}
  and review.get("old_control_manifest")=={"path":"evidence/qualification/repaired-instrument-linux-admission-v1/current-local-candidate-v1/control-closure-v1/manifest-v3.json",
  "bytes":222204,"sha256":"5403f93d439b8fdb7cd08b300c2b9b2accd9e55003e90396ca83911e77d3daab"},
  "ROOT_REDERIVATION_ANCESTRY")
 receipt=read_json(receipt_path)
 need(receipt.get("schema")=="filesystem-device-transition-receipt-v1"
  and receipt.get("status")=="DRAFT_DEVICE_REBIND_REQUIRES_ROOT_REVIEW"
  and receipt.get("root_rederivation_review")=={"path":ROOT_REDERIVATION_REVIEW_REL.as_posix(),
   "sha256":ROOT_REDERIVATION_REVIEW_SHA256}
  and receipt.get("old_plan")==review["old_plan"]
  and receipt.get("old_global_manifest")==review["old_global_manifest"]
  and receipt.get("old_control_manifest")==review["old_control_manifest"],"DEVICE_TRANSITION_RECEIPT_SCHEMA")
 need(receipt.get("transition_scope")=={"only_changed_identity_field":"st_dev",
  "old_st_dev":16777231,"new_st_dev":16777234},"DEVICE_TRANSITION_DEVICE_VALUES")
 old=receipt.get("old_root_identity");new=receipt.get("new_root_identity")
 need(isinstance(old,dict) and isinstance(new,dict) and old.get("path")=="." and new.get("path")=="."
  and old.get("dev")==16777231 and new.get("dev")==16777234
  and all(old.get(k)==new.get(k)==source_root.get(k) for k in ("inode","mode","mtime_ns"))
  and new==source_root,"DEVICE_TRANSITION_ROOT_IDENTITY")
 totals=receipt.get("audit_totals")
 need(isinstance(totals,dict) and totals.get("jobs")==45 and totals.get("raw_jobs")==8
  and totals.get("source_build_shards")==36 and totals.get("control_jobs")==1
  and totals.get("rows")==22816 and totals.get("bytes_sha256_checked")==1508639681
  and totals.get("sha_mismatches")==0 and totals.get("nondevice_stat_mismatches")==0
  and totals.get("symlink_count")==0 and totals.get("hardlink_count")==0
  and totals.get("raw_tree_extra_or_missing")==0,"DEVICE_TRANSITION_AUDIT_TOTALS")
 volume=receipt.get("current_volume")
 need(isinstance(volume,dict) and volume.get("volume_uuid")=="3F5FE3D4-1216-4130-83F0-A591EC2279AA"
  and volume.get("mount_point")=="/System/Volumes/Data","DEVICE_TRANSITION_CURRENT_VOLUME")
 need(receipt.get("historical_volume_uuid_known") is False
  and receipt.get("upload_authorized") is False and receipt.get("query_dispatch_authorized") is False
  and receipt.get("gate_update_authorized") is False,"DEVICE_TRANSITION_AUTHORITY")
 new_global=receipt.get("new_global_manifest")
 need(isinstance(new_global,dict) and new_global.get("path")==manifest_rel
  and new_global.get("file_sha256")==manifest_raw_sha
  and new_global.get("content_sha256")==manifest_canonical_sha
  and new_global.get("shard_count")==36 and new_global.get("row_count")==21220
  and new_global.get("source_bytes")==943123850,"DEVICE_TRANSITION_NEW_GLOBAL_BINDING")
 lineage=_verify_old_new_global_lineage(root,manifest_rel,manifest_raw_sha,manifest_raw_bytes,
  receipt,source_root)
 audit=receipt.get("audit")
 need(isinstance(audit,dict) and audit.get("action_id")=="53be9bf6b8104dd9bcb0d501d3c1f444"
  and audit.get("terminal_path")=="evidence/actions/53be9bf6b8104dd9bcb0d501d3c1f444/terminal.json"
  and audit.get("terminal_sha256")=="cd3104eb14376a4245dc8d91edf536577baa88bbe93315fee28c04a25e66165c"
  and audit.get("output_sha256")=="372b20ad4423f095e72865da3364ae49d7d54d09f616749fbf7dd01237fbdd4a",
  "DEVICE_TRANSITION_AUDIT_BINDING")
 transition_review_path,transition_review_st=_lstat_path(root,DEVICE_TRANSITION_REVIEW_REL.as_posix(),expect_file=True)
 need(file_sha(transition_review_path)==DEVICE_TRANSITION_REVIEW_SHA256,"DEVICE_TRANSITION_REVIEW_SHA")
 transition_review=read_json(transition_review_path)
 transition_sha=file_sha(receipt_path)
 need(transition_review.get("schema")=="root-generated-device-transition-review-v1"
  and transition_review.get("status")=="ROOT_APPROVED_DEVICE_TRANSITION_IDENTITY_EVIDENCE_ONLY"
  and transition_review.get("upload_authorized") is False
  and transition_review.get("query_dispatch_authorized") is False
  and transition_review.get("gate_update_authorized") is False
  and transition_review.get("historical_volume_uuid_continuity_claimed") is False
  and transition_review.get("changed_row_field")=="dev_only"
  and transition_review.get("old_device")==16777231 and transition_review.get("new_device")==16777234
  and transition_review.get("source_rows_compared")==21220,"DEVICE_TRANSITION_REVIEW_STATUS_OR_TOTALS")
 new_ref=transition_review.get("new_global_manifest")
 need(isinstance(new_ref,dict) and new_ref.get("path")==manifest_rel
  and new_ref.get("bytes")==manifest_raw_bytes and new_ref.get("sha256")==manifest_raw_sha,
  "DEVICE_TRANSITION_REVIEW_NEW_GLOBAL_BINDING")
 old_ref=transition_review.get("old_global_manifest")
 need(old_ref==review["old_global_manifest"],"DEVICE_TRANSITION_REVIEW_OLD_GLOBAL_BINDING")
 receipt_ref=transition_review.get("transition_receipt")
 need(receipt_ref=={"path":DEVICE_TRANSITION_REL.as_posix(),"bytes":receipt_st.st_size,
  "sha256":transition_sha},"DEVICE_TRANSITION_REVIEW_RECEIPT_BINDING")
 raw_receipts=transition_review.get("raw_archives")
 raw_drafts=receipt.get("raw_drafts")
 need(isinstance(raw_receipts,list) and len(raw_receipts)==8
  and isinstance(raw_drafts,list) and len(raw_drafts)==8,"DEVICE_TRANSITION_REVIEW_RAW_COUNT")
 draft_by={x.get("job"):x for x in raw_drafts if isinstance(x,dict)}
 need(len(draft_by)==8,"DEVICE_TRANSITION_DRAFT_RAW_IDS")
 for item in raw_receipts:
  need(isinstance(item,dict) and isinstance(item.get("manifest"),dict)
   and isinstance(item.get("review_input"),dict) and isinstance(item.get("root_review"),dict),
   "DEVICE_TRANSITION_REVIEW_RAW_SHAPE")
  job=item.get("job");draft=draft_by.get(job)
  need(draft is not None and
   item["manifest"].get("path")==draft.get("new_manifest_path")
   and item["manifest"].get("sha256")==draft.get("new_manifest_sha256")
   and item["review_input"].get("path")==draft.get("new_review_input_path")
   and item["review_input"].get("sha256")==draft.get("new_review_input_sha256")
   and item["root_review"].get("path")==draft.get("root_review_output_path"),
   "DEVICE_TRANSITION_REVIEW_RAW_BINDING")
 need(set(draft_by)=={x.get("job") for x in raw_receipts},"DEVICE_TRANSITION_RAW_SET")
 return {"path":DEVICE_TRANSITION_REL.as_posix(),"sha256":transition_sha,
  "root_rederivation_review_path":ROOT_REDERIVATION_REVIEW_REL.as_posix(),
  "root_rederivation_review_sha256":ROOT_REDERIVATION_REVIEW_SHA256,
  "device_transition_review_path":DEVICE_TRANSITION_REVIEW_REL.as_posix(),
  "device_transition_review_sha256":DEVICE_TRANSITION_REVIEW_SHA256,
  "audit_terminal_path":audit["terminal_path"],"audit_terminal_sha256":audit["terminal_sha256"],
  "audit_output_path":audit.get("output_path"),"audit_output_sha256":audit["output_sha256"],
  "old_device":16777231,"new_device":16777234,"lineage":lineage}

def _global_context(root,manifest_path):
 root=Path(root).resolve(strict=True);mp=Path(manifest_path)
 if not mp.is_absolute():mp=root/mp
 try:rel=mp.relative_to(root).as_posix()
 except Exception as e:raise ShardError("GLOBAL_MANIFEST_OUTSIDE_ROOT") from e
 need(rel==GLOBAL_MANIFEST_REL.as_posix(),"GLOBAL_MANIFEST_PATH_PIN")
 _safe_rel(rel)
 mp,mpst=_lstat_path(root,rel,expect_file=True)
 need(mpst.st_size<=MAX_MANIFEST_BYTES,"GLOBAL_MANIFEST_CAP")
 m=read_json(mp);raw_sha=file_sha(mp)
 canonical=canonical_sha({k:v for k,v in m.items() if k!="content_sha256"})
 need(m.get("schema")=="selected-source-build-archive-manifest-v3"
  and m.get("status")=="DRAFT_DEVICE_REBIND_REQUIRES_ROOT_REVIEW","GLOBAL_MANIFEST_SCHEMA")
 need(m.get("content_sha256")==canonical,"GLOBAL_CANONICAL_SHA")
 source_root=m.get("source_root");freeze=m.get("source_freeze");build=m.get("build_manifest")
 artifacts=m.get("artifacts");mappings=m.get("source_mappings");shards=m.get("shards")
 # Reject every reserved or unsafe manifest path before any source-member stat or read.
 need(isinstance(source_root,dict) and source_root.get("path")=="."
  and all(type(source_root.get(k)) is int for k in ("dev","inode","mode","mtime_ns")),
  "GLOBAL_SOURCE_ROOT_SCHEMA")
 _safe_rel(source_root["path"],allow_dot=True)
 need(isinstance(freeze,dict) and isinstance(build,dict)
  and isinstance(artifacts,list) and isinstance(mappings,list)
  and isinstance(shards,list) and 0<len(shards)<=1000,"GLOBAL_INVENTORY_SHAPE")
 for item in (freeze,build):
  _safe_rel(item.get("path"))
 for a in artifacts:
  need(isinstance(a,dict),"GLOBAL_ARTIFACT_ROW");_safe_rel(a.get("path"))
 for row in mappings:
  need(isinstance(row,dict),"GLOBAL_SOURCE_MAPPING_ROW")
  _safe_rel(row.get("source_path"));_safe_rel(row.get("archived_path"))
 checked_shards=[]
 for index,shard in enumerate(shards):
  need(isinstance(shard,dict) and shard.get("shard_index")==index,"GLOBAL_SHARD_INDEX")
  srel=shard.get("source_rel");_safe_rel(srel)
  files=shard.get("files");count=shard.get("file_count");size=shard.get("source_bytes")
  total,rows_sha=_check_rows(files,shard.get("rows_sha256"),count,size)
  need(type(shard.get("shard_manifest_bytes")) is int and 0<shard["shard_manifest_bytes"]<=MAX_SHARD_FILE_BYTES
   and isinstance(shard.get("shard_manifest_sha256"),str) and len(shard["shard_manifest_sha256"])==64
   and set(shard["shard_manifest_sha256"])<=HEX64,"SHARD_MANIFEST_PIN")
  checked_shards.append({"shard_index":index,"source_rel":srel,
   "shard_manifest_sha256":shard["shard_manifest_sha256"],
   "shard_manifest_bytes":shard["shard_manifest_bytes"],
   "rows_sha256":rows_sha,"file_count":count,"source_bytes":total,"files":files})
 # Global source identity and the small pinned source/build control artifacts are verified after path screening.
 root_path,root_st=_lstat_path(root,".",allow_dot=True)
 need((root_st.st_dev,root_st.st_ino,root_st.st_mode&0o777,root_st.st_mtime_ns)==
  (source_root["dev"],source_root["inode"],source_root["mode"],source_root["mtime_ns"]),
  "GLOBAL_SOURCE_ROOT_CHANGED")
 source_identity_sha=canonical_sha(source_root)
 transition=_device_transition(root,rel,raw_sha,mpst.st_size,canonical,source_root)
 control_docs={}
 for label,item in (("freeze",freeze),("build",build)):
  path,st=_lstat_path(root,item["path"],expect_file=True)
  need(type(item.get("bytes")) is int and st.st_size==item["bytes"]
   and isinstance(item.get("sha256"),str) and len(item["sha256"])==64
   and file_sha(path)==item["sha256"],"GLOBAL_"+label.upper()+"_FILE_CHANGED")
  control_docs[label]=read_json(path)
 _validate_frozen_mappings(control_docs["freeze"],mappings)
 _validate_build_artifact_roles(root,freeze,build,control_docs["freeze"],control_docs["build"],artifacts)
 artifacts_sha=canonical_sha(artifacts);mappings_sha=canonical_sha(mappings)
 need(m.get("artifacts_count")==len(artifacts) and m.get("artifacts_sha256")==artifacts_sha,
  "GLOBAL_ARTIFACTS_DIGEST")
 need(m.get("source_mapping_count")==len(mappings)
  and m.get("source_mapping_sha256")==mappings_sha
  and m.get("source_mappings_sha256")==mappings_sha,"GLOBAL_SOURCE_MAPPINGS_DIGEST")
 expected={}
 for a in artifacts:
  n=a.get("bytes");h=a.get("sha256");path=a["path"]
  need(type(n) is int and n>=0 and isinstance(h,str) and len(h)==64 and set(h)<=HEX64,
   "GLOBAL_ARTIFACT_ROW_HASH")
  need(path not in expected,"GLOBAL_ARCHIVE_PATH_DUPLICATE")
  expected[path]=(n,h)
 mapping_hashes={}
 for row in mappings:
  src=row["source_path"];arch=row["archived_path"];h=row.get("sha256");n=row.get("bytes")
  need(type(n) is int and n>=0 and isinstance(h,str) and len(h)==64 and set(h)<=HEX64,
   "GLOBAL_SOURCE_MAPPING_HASH")
  need(arch==f"evidence/source/objects/{h}","GLOBAL_OBJECT_ARCHIVE_PATH")
  previous=mapping_hashes.get(arch)
  need(previous is None or previous==(n,h),"GLOBAL_OBJECT_COLLISION")
  mapping_hashes[arch]=(n,h)
 for path,value in mapping_hashes.items():
  if path in expected:need(expected[path]==value,"GLOBAL_OBJECT_ARTIFACT_COLLISION")
  expected[path]=value
 seen={};total_rows=0;total_bytes=0
 for shard in checked_shards:
  for row in shard["files"]:
   path=row["path"];need(path not in seen,"GLOBAL_DUPLICATE_ARCHIVE_MEMBER")
   seen[path]=(row["bytes"],row["sha256"])
  total_rows+=shard["file_count"];total_bytes+=shard["source_bytes"]
 need(seen==expected,"GLOBAL_ARCHIVE_COVERAGE")
 need(total_rows==m.get("selected_file_count") and total_bytes==m.get("selected_source_bytes")
  and len(seen)==len(expected),"GLOBAL_TOTALS")
 authority={"manifest_path":rel,"manifest_file_sha256":raw_sha,
  "manifest_sha256":canonical,"global_manifest_path":rel,"global_manifest_sha256":raw_sha,
  "global_manifest_file_sha256":raw_sha,"global_manifest_canonical_sha256":canonical,
  "source_root":source_root,"source_identity_sha256":source_identity_sha,
  "device_transition":transition,
  "source_freeze_sha256":freeze["sha256"],"build_manifest_sha256":build["sha256"],
  "artifacts_sha256":artifacts_sha,"artifacts_count":len(artifacts),
  "source_mappings_sha256":mappings_sha,"source_mapping_count":len(mappings)}
 return {"manifest":m,"manifest_path":mp,"authority":authority,"source":root_path,
  "source_identity":{"dev":source_root["dev"],"inode":source_root["inode"],
   "mode":source_root["mode"],"mtime_ns":source_root["mtime_ns"]},
  "shards":checked_shards,"raw_manifest_sha256":raw_sha,"device_transition":transition}

def selected_global_shard(root,manifest_path,shard_index):
 need(type(shard_index) is int and shard_index>=0,"SHARD_INDEX_TYPE")
 ctx=_global_context(root,manifest_path)
 need(shard_index<len(ctx["shards"]),"SHARD_INDEX_RANGE")
 shard=ctx["shards"][shard_index]
 external,est=_lstat_path(ctx["manifest_path"].parent,shard["source_rel"],expect_file=True)
 need(est.st_size==shard["shard_manifest_bytes"]
  and file_sha(external)==shard["shard_manifest_sha256"],"SELECTED_SHARD_FILE_SHA")
 shard_doc=read_json(external,MAX_SHARD_FILE_BYTES)
 need(shard_doc.get("schema")=="selected-source-build-archive-shard-v3"
  and shard_doc.get("shard_index")==shard_index and shard_doc.get("files")==shard["files"]
  and shard_doc.get("rows_sha256")==shard["rows_sha256"]
  and shard_doc.get("file_count")==shard["file_count"]
  and shard_doc.get("source_bytes")==shard["source_bytes"]
  and shard_doc.get("source_root")==ctx["authority"]["source_root"]
  and shard_doc.get("source_freeze_sha256")==ctx["authority"]["source_freeze_sha256"]
  and shard_doc.get("build_manifest_sha256")==ctx["authority"]["build_manifest_sha256"],
  "SELECTED_SHARD_FILE_CONTENT")
 return {**ctx,"shard_id":f"source-build-shard-{shard_index:03d}",
  "shard_index":shard_index,"shard":shard,"rows":shard["files"],
  "rows_sha256":shard["rows_sha256"],"file_count":shard["file_count"],
  "source_bytes":shard["source_bytes"]}



CONTROL_PARTS={
 "a":{"part_id":"candidate-v2-control-metadata-part-a",
  "manifest_path":(CONTROL_MANIFEST_DIR/"manifest-part-a.json").as_posix(),
  "review_index_path":"evidence/qualification/selected-shard-archive-v2/reviews/control-v4-part-a/index.json",
  "root_review_path":"evidence/qualification/selected-shard-archive-v2/reviews/control-v4-part-a/root-review.json"},
 "b":{"part_id":"candidate-v2-control-metadata-part-b",
  "manifest_path":(CONTROL_MANIFEST_DIR/"manifest-part-b.json").as_posix(),
  "review_index_path":"evidence/qualification/selected-shard-archive-v2/reviews/control-v4-part-b/index.json",
  "root_review_path":"evidence/qualification/selected-shard-archive-v2/reviews/control-v4-part-b/root-review.json"}}
def _control_index(root,transition):
 ip,ist=_lstat_path(root,CONTROL_INDEX_REL.as_posix(),expect_file=True)
 need(ist.st_size<=MAX_MANIFEST_BYTES,"CONTROL_INDEX_CAP")
 doc=read_json(ip);raw_sha=file_sha(ip)
 need(doc.get("schema")=="filesystem-device-rebind-control-v4-index-v1"
  and doc.get("status")=="LOCAL_TWO_PART_CONTROL_CLOSURE_NOT_ARCHIVED","CONTROL_INDEX_SCHEMA")
 tr=doc.get("transition_receipt")
 need(tr=={"path":transition["path"],"sha256":transition["sha256"]},"CONTROL_INDEX_TRANSITION_BINDING")
 parts=doc.get("parts");need(isinstance(parts,list) and len(parts)==2,"CONTROL_INDEX_PART_COUNT")
 by={}
 for row in parts:
  need(isinstance(row,dict) and row.get("part_id") in ("candidate-v2-control-metadata-part-a","candidate-v2-control-metadata-part-b"),"CONTROL_INDEX_PART_ID")
  pid=row["part_id"];letter=pid[-1];fixed=CONTROL_PARTS[letter]
  need(pid not in by and row.get("manifest_path")==fixed["manifest_path"]
   and row.get("review_index_path")==fixed["review_index_path"],"CONTROL_INDEX_PATH_PIN")
  need(type(row.get("file_count")) is int and 0<row["file_count"]<=MAX_FILES
   and type(row.get("source_bytes")) is int and 0<row["source_bytes"]<=MAX_RAW_BYTES
   and isinstance(row.get("manifest_sha256"),str) and len(row["manifest_sha256"])==64
   and isinstance(row.get("rows_sha256"),str) and len(row["rows_sha256"])==64
   and isinstance(row.get("destination_bucket"),str) and row["destination_bucket"]
   and isinstance(row.get("destination_key"),str) and row["destination_key"],"CONTROL_INDEX_PART_FIELDS")
  by[pid]=row
 need(set(by)=={x["part_id"] for x in CONTROL_PARTS.values()},"CONTROL_INDEX_PART_SET")
 need(doc.get("total_file_count")==sum(x["file_count"] for x in by.values())
  and doc.get("total_source_bytes")==sum(x["source_bytes"] for x in by.values())
  and doc.get("total_file_count")<=1200,"CONTROL_INDEX_TOTALS")
 return {"path":CONTROL_INDEX_REL.as_posix(),"sha256":raw_sha,"doc":doc,"parts":by}

def selected_control_shard(root,manifest_path,part):
 need(part in CONTROL_PARTS,"CONTROL_PART_REQUIRED")
 root=Path(root).resolve(strict=True);mp=Path(manifest_path)
 if not mp.is_absolute():mp=root/mp
 try:rel=mp.relative_to(root).as_posix()
 except Exception as e:raise ShardError("CONTROL_MANIFEST_OUTSIDE_ROOT") from e
 fixed=CONTROL_PARTS[part]
 need(rel==fixed["manifest_path"],"CONTROL_MANIFEST_PATH_PIN")
 _safe_rel(rel);mp,st=_lstat_path(root,rel,expect_file=True)
 need(st.st_size<=MAX_MANIFEST_BYTES,"CONTROL_MANIFEST_CAP")
 m=read_json(mp);raw_sha=file_sha(mp)
 need(m.get("schema")=="selected-control-metadata-archive-manifest-v1"
  and m.get("status")=="LOCAL_SELECTED_CONTROL_INVENTORY_ONLY_NOT_ARCHIVED","CONTROL_MANIFEST_SCHEMA_OR_STATUS")
 need(m.get("source_rel")=="." and m.get("shard_id")==fixed["part_id"]
  and m.get("shard_index") is None,"CONTROL_SHARD_IDENTITY")
 need(m.get("archive_proof_required") is True and m.get("canonical_receipt_written") is False
  and m.get("main_campaign_admitted") is False and m.get("unresolved_candidate_references")==[],"CONTROL_MANIFEST_GATES")
 rows=m.get("rows");count=m.get("row_count");size=m.get("raw_bytes");rows_sha=m.get("rows_sha256")
 total,rows_sha=_check_rows(rows,rows_sha,count,size)
 need(type(count) is int and count<=MAX_FILES and total<=MAX_RAW_BYTES,"CONTROL_PART_CAP")
 coverage_rows=m.get("candidate_reference_coverage")
 need(isinstance(coverage_rows,list) and m.get("candidate_reference_count")==len(coverage_rows),
  "CONTROL_REFERENCE_COVERAGE")
 for ref in coverage_rows:
  need(isinstance(ref,dict),"CONTROL_REFERENCE_ROW");_safe_rel(ref.get("path"))
 global_rel=m.get("global_manifest_path")
 need(global_rel==GLOBAL_MANIFEST_REL.as_posix(),"CONTROL_GLOBAL_PATH_PIN")
 g=_global_context(root,root/global_rel);authority=g["authority"]
 need(m.get("global_manifest_file_sha256")==authority["manifest_file_sha256"]
  and m.get("global_manifest_sha256")==authority["manifest_sha256"]
  and m.get("source_identity")==authority["source_root"]
  and m.get("source_freeze_sha256")==authority["source_freeze_sha256"]
  and m.get("build_manifest_sha256")==authority["build_manifest_sha256"]
  and m.get("artifacts_count")==authority["artifacts_count"]
  and m.get("artifacts_sha256")==authority["artifacts_sha256"]
  and m.get("source_mapping_count")==authority["source_mapping_count"]
  and m.get("source_mappings_sha256")==authority["source_mappings_sha256"],
  "CONTROL_GLOBAL_BINDING")
 root_id=m.get("source_identity")
 need(isinstance(root_id,dict) and all(type(root_id.get(k)) is int for k in ("dev","inode","mode","mtime_ns"))
  and root_id==authority["source_root"] and m.get("source_root")==root_id
  and m.get("source_identity_sha256")==authority["source_identity_sha256"],"CONTROL_SOURCE_ROOT_IDENTITY")
 coverage={r.get("path"):(r.get("bytes"),r.get("sha256")) for r in coverage_rows}
 need(len(coverage)==len(coverage_rows),"CONTROL_REFERENCE_DUPLICATE")
 row_map={r["path"]:(r["bytes"],r["sha256"]) for r in rows}
 need(all(path in row_map and row_map[path]==value for path,value in coverage.items()),
  "CONTROL_REFERENCE_NOT_IN_ROWS")
 transition=authority["device_transition"];index=_control_index(root,transition)
 partrow=index["parts"][fixed["part_id"]]
 need(partrow.get("manifest_sha256")==raw_sha and partrow.get("file_count")==count
  and partrow.get("source_bytes")==total and partrow.get("rows_sha256")==rows_sha,
  "CONTROL_INDEX_MANIFEST_BINDING")
 shard={"shard_index":None,"source_rel":".","shard_manifest_sha256":raw_sha,
  "shard_manifest_bytes":st.st_size,"rows_sha256":rows_sha,"file_count":count,
  "source_bytes":total,"files":rows}
 selected_authority=dict(authority)
 selected_authority.update({"global_manifest_file_sha256":authority["manifest_file_sha256"],
  "global_manifest_canonical_sha256":authority["manifest_sha256"],"manifest_path":rel,
  "manifest_file_sha256":raw_sha,"manifest_sha256":canonical_sha(m),
  "global_manifest_path":authority["global_manifest_path"],
  "global_manifest_sha256":authority["manifest_file_sha256"],
  "control_index_path":index["path"],"control_index_sha256":index["sha256"],
  "control_part_id":fixed["part_id"],"control_review_index_path":fixed["review_index_path"]})
 return {"manifest":m,"manifest_path":mp,"authority":selected_authority,"source":g["source"],
  "source_identity":g["source_identity"],"shard":shard,"shard_id":fixed["part_id"],
  "shard_index":None,"rows":rows,"rows_sha256":rows_sha,"file_count":count,
  "source_bytes":total,"control_manifest_file_sha256":raw_sha,"control_index":index["doc"]}

def review_payload(context,*,writer_sha256,validator_sha256,core_sha256,base_core_sha256,campaign_lock_sha256,
 destination_bucket,destination_key):
 authority=context["authority"];shard=context["shard"]
 return {"status":REVIEW_STATUS,"namespace":NAMESPACE,
  "manifest_file_sha256":authority["manifest_file_sha256"],
  "manifest_sha256":authority["manifest_sha256"],
  "selected_manifest_path":authority["manifest_path"],
  "global_manifest_path":authority["global_manifest_path"],
  "global_manifest_sha256":authority["global_manifest_sha256"],
  "global_manifest_file_sha256":authority["global_manifest_file_sha256"],
  "global_manifest_canonical_sha256":authority["global_manifest_canonical_sha256"],
  "source_root":authority["source_root"],
  "source_identity_sha256":authority["source_identity_sha256"],
  "source_freeze_sha256":authority["source_freeze_sha256"],
  "build_manifest_sha256":authority["build_manifest_sha256"],
  "artifacts_sha256":authority["artifacts_sha256"],
  "artifacts_count":authority["artifacts_count"],
  "source_mappings_sha256":authority["source_mappings_sha256"],
  "source_mapping_count":authority["source_mapping_count"],
  "device_transition_receipt_path":authority["device_transition"]["path"],
  "device_transition_receipt_sha256":authority["device_transition"]["sha256"],
  "root_rederivation_review_sha256":authority["device_transition"]["root_rederivation_review_sha256"],
  "device_transition_review_path":authority["device_transition"]["device_transition_review_path"],
  "device_transition_review_sha256":authority["device_transition"]["device_transition_review_sha256"],
  "control_index_path":authority.get("control_index_path"),
  "control_index_sha256":authority.get("control_index_sha256"),
  "control_part_id":authority.get("control_part_id"),
  "control_review_index_path":authority.get("control_review_index_path"),
  "shard_id":context["shard_id"],"shard_index":context["shard_index"],
  "shard_manifest_sha256":shard["shard_manifest_sha256"],
  "shard_manifest_bytes":shard["shard_manifest_bytes"],
  "rows_sha256":context["rows_sha256"],"file_count":context["file_count"],
  "source_bytes":context["source_bytes"],"archive_core_sha256":core_sha256,
  "base_archive_core_sha256":base_core_sha256,
  "campaign_lock_sha256":campaign_lock_sha256,
  "validator_sha256":validator_sha256,"writer_sha256":writer_sha256,
  "destination_bucket":destination_bucket,
  "destination_key":destination_key}
def validate_review(review,expected):
 need(isinstance(review,dict),"ROOT_REVIEW_TYPE")
 need(all(review.get(k)==v for k,v in expected.items()),"ROOT_REVIEW_BINDING")
 need(review.get("status")==REVIEW_STATUS and review.get("namespace")==NAMESPACE,
  "ROOT_REVIEW_STATUS")
 return review
