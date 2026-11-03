"""Normalize and root-review-bind one selected archive shard without walking the tree."""
from __future__ import annotations
import hashlib,json,os,stat
from pathlib import Path,PurePosixPath

ROOT=Path(__file__).resolve().parents[3]
HERE=Path(__file__).resolve().parent
NAMESPACE="selected-shard-archive-v1"
REVIEW_STATUS="ROOT_APPROVED_SELECTED_SHARD_ARCHIVE"
GLOBAL_MANIFEST_REL=Path("evidence/qualification/repaired-instrument-linux-admission-v1/source-build-archive-closure-v1/selected-source-build-manifest-v2/manifest.json")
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
 need(m.get("schema")=="selected-source-build-archive-manifest-v1"
  and m.get("status")=="LOCAL_SOURCE_BUILD_SHARD_INVENTORY_ONLY_NOT_ARCHIVED","GLOBAL_MANIFEST_SCHEMA")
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
  "source_freeze_sha256":freeze["sha256"],"build_manifest_sha256":build["sha256"],
  "artifacts_sha256":artifacts_sha,"artifacts_count":len(artifacts),
  "source_mappings_sha256":mappings_sha,"source_mapping_count":len(mappings)}
 return {"manifest":m,"manifest_path":mp,"authority":authority,"source":root_path,
  "source_identity":{"dev":source_root["dev"],"inode":source_root["inode"],
   "mode":source_root["mode"],"mtime_ns":source_root["mtime_ns"]},
  "shards":checked_shards,"raw_manifest_sha256":raw_sha}

def selected_global_shard(root,manifest_path,shard_index):
 need(type(shard_index) is int and shard_index>=0,"SHARD_INDEX_TYPE")
 ctx=_global_context(root,manifest_path)
 need(shard_index<len(ctx["shards"]),"SHARD_INDEX_RANGE")
 shard=ctx["shards"][shard_index]
 external,est=_lstat_path(ctx["manifest_path"].parent,shard["source_rel"],expect_file=True)
 need(est.st_size==shard["shard_manifest_bytes"]
  and file_sha(external)==shard["shard_manifest_sha256"],"SELECTED_SHARD_FILE_SHA")
 shard_doc=read_json(external,MAX_SHARD_FILE_BYTES)
 need(shard_doc.get("shard_index")==shard_index and shard_doc.get("files")==shard["files"]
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

CONTROL_MANIFEST_DIR=Path("evidence/qualification/repaired-instrument-linux-admission-v1/current-local-candidate-v1/control-closure-v1")

def selected_control_shard(root,manifest_path):
 root=Path(root).resolve(strict=True);mp=Path(manifest_path)
 if not mp.is_absolute():mp=root/mp
 try:rel=mp.relative_to(root).as_posix()
 except Exception as e:raise ShardError("CONTROL_MANIFEST_OUTSIDE_ROOT") from e
 name=PurePosixPath(rel).name
 allowed_name=(name=="manifest.json" or
  (name.startswith("manifest-v") and name.endswith(".json") and name[10:-5].isascii() and name[10:-5].isdigit()))
 need(PurePosixPath(rel).parent.as_posix()==CONTROL_MANIFEST_DIR.as_posix()
  and allowed_name,"CONTROL_MANIFEST_PATH_PIN")
 _safe_rel(rel);mp,st=_lstat_path(root,rel,expect_file=True)
 need(st.st_size<=MAX_MANIFEST_BYTES,"CONTROL_MANIFEST_CAP")
 m=read_json(mp);raw_sha=file_sha(mp)
 need(m.get("schema")=="selected-control-metadata-archive-manifest-v1"
  and m.get("status")=="LOCAL_SELECTED_CONTROL_INVENTORY_ONLY_NOT_ARCHIVED","CONTROL_MANIFEST_SCHEMA_OR_STATUS")
 need(m.get("source_rel")=="." and m.get("shard_id")=="candidate-v2-control-metadata"
  and m.get("shard_index") is None,"CONTROL_SHARD_IDENTITY")
 need(m.get("archive_proof_required") is True and m.get("canonical_receipt_written") is False
  and m.get("main_campaign_admitted") is False and m.get("unresolved_candidate_references")==[],"CONTROL_MANIFEST_GATES")
 _safe_rel(m.get("source_rel"),allow_dot=True)
 source_root_early=m.get("source_root")
 need(isinstance(source_root_early,dict) and source_root_early.get("path")==".","CONTROL_SOURCE_ROOT_SCHEMA")
 _safe_rel(source_root_early["path"],allow_dot=True)
 rows=m.get("rows");count=m.get("row_count");size=m.get("raw_bytes");rows_sha=m.get("rows_sha256")
 total,rows_sha=_check_rows(rows,rows_sha,count,size)
 coverage_rows=m.get("candidate_reference_coverage")
 need(isinstance(coverage_rows,list)
  and m.get("candidate_reference_count")==len(coverage_rows),"CONTROL_REFERENCE_COVERAGE")
 for ref in coverage_rows:
  need(isinstance(ref,dict),"CONTROL_REFERENCE_ROW")
  _safe_rel(ref.get("path"))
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
  and m.get("source_mappings_sha256")==authority["source_mappings_sha256"],"CONTROL_GLOBAL_BINDING")
 root_id=m.get("source_identity")
 need(isinstance(root_id,dict) and all(type(root_id.get(k)) is int for k in ("dev","inode","mode","mtime_ns"))
  and root_id==authority["source_root"]
  and m.get("source_root")==root_id
  and m.get("source_identity_sha256")==authority["source_identity_sha256"],"CONTROL_SOURCE_ROOT_IDENTITY")
 coverage={r.get("path"):(r.get("bytes"),r.get("sha256")) for r in coverage_rows}
 need(len(coverage)==len(coverage_rows),"CONTROL_REFERENCE_DUPLICATE")
 row_map={r["path"]:(r["bytes"],r["sha256"]) for r in rows}
 need(all(path in row_map and row_map[path]==value for path,value in coverage.items()),"CONTROL_REFERENCE_NOT_IN_ROWS")
 shard={"shard_index":None,"source_rel":".","shard_manifest_sha256":raw_sha,"shard_manifest_bytes":st.st_size,"rows_sha256":rows_sha,"file_count":count,"source_bytes":total,"files":rows}
 selected_authority=dict(authority)
 selected_authority.update({"global_manifest_file_sha256":authority["manifest_file_sha256"],
  "global_manifest_canonical_sha256":authority["manifest_sha256"],
  "manifest_path":rel,"manifest_file_sha256":raw_sha,
  "manifest_sha256":canonical_sha(m),
  "global_manifest_path":authority["global_manifest_path"],
  "global_manifest_sha256":authority["manifest_file_sha256"]})
 return {"manifest":m,"manifest_path":mp,"authority":selected_authority,"source":g["source"],
  "source_identity":g["source_identity"],"shard":shard,"shard_id":m["shard_id"],
  "shard_index":None,"rows":rows,"rows_sha256":rows_sha,"file_count":count,
  "source_bytes":total,"control_manifest_file_sha256":raw_sha}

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
