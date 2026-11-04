#!/usr/bin/env python3
"""Prepare two exact, local-only control-v4 archive inventories; never upload."""
from __future__ import annotations
import hashlib,json,os,stat,sys,uuid
from pathlib import Path,PurePosixPath
import importlib.util

ROOT=Path(__file__).resolve().parents[4]
HERE=Path(__file__).resolve().parent
CONTROL=Path("evidence/qualification/filesystem-device-rebind-v1/control-closure-v4")
BASE_CONTROL=Path("evidence/qualification/repaired-instrument-linux-admission-v1/current-local-candidate-v1/control-closure-v1/manifest-v3.json")
BASE_CANDIDATE=Path("evidence/qualification/repaired-instrument-linux-admission-v1/current-local-candidate-v1/candidate-input-partial-v2.json")
GLOBAL=Path("evidence/qualification/filesystem-device-rebind-v1/selected-source-build-manifest-v3/manifest.json")
TRANSITION=Path("evidence/qualification/filesystem-device-rebind-v1/device-transition-receipt-v1.json")
ACCOUNT_BUCKET="harsh-lambda-full-v1-356764711652"
PREFIX="campaigns/lambda-granular-v3-capture-r10/qualification/selected-shard-archive-v2/v2/control"
PARTS={
 "a":{"part_id":"candidate-v2-control-metadata-part-a",
      "manifest_path":(CONTROL/"manifest-part-a.json").as_posix(),
      "review_index_path":"evidence/qualification/selected-shard-archive-v2/reviews/control-v4-part-a/index.json"},
 "b":{"part_id":"candidate-v2-control-metadata-part-b",
      "manifest_path":(CONTROL/"manifest-part-b.json").as_posix(),
      "review_index_path":"evidence/qualification/selected-shard-archive-v2/reviews/control-v4-part-b/index.json"}}
ROOT_REVIEWS={
 "a":"evidence/qualification/selected-shard-archive-v2/reviews/control-v4-part-a/root-review.json",
 "b":"evidence/qualification/selected-shard-archive-v2/reviews/control-v4-part-b/root-review.json"}
RAW_PLAN="evidence/qualification/filesystem-device-rebind-v1/raw-archive-execution-plan-v1.json"
SOURCE_INDEX="evidence/qualification/selected-shard-archive-v2/reviews/source-build-shards/index.json"
SOURCE_PLAN="evidence/qualification/selected-shard-archive-v2/source-execution-plan-v1.json"
MAX_ROWS=600
MAX_BYTES=384*1024*1024

class Refusal(RuntimeError): pass

def safe(rel: str) -> Path:
    p=PurePosixPath(rel)
    if not rel or p.is_absolute() or any(x in ("",".","..") for x in p.parts) or any(x.casefold() in {"reserve","sealed-reserve","sealed_reserve"} for x in p.parts):
        raise Refusal("UNSAFE_PATH:"+rel)
    base=ROOT.resolve(strict=True); out=base
    for part in p.parts:
        out=out/part
        st=out.lstat()
        if stat.S_ISLNK(st.st_mode): raise Refusal("SYMLINK_PATH:"+rel)
    st=out.stat()
    if not stat.S_ISREG(st.st_mode) or st.st_nlink!=1 or not out.resolve(strict=True).is_relative_to(base):
        raise Refusal("NOT_PRIVATE_REGULAR_FILE:"+rel)
    return out

def digest_file(path: Path) -> tuple[int,str]:
    before=path.lstat()
    if not stat.S_ISREG(before.st_mode) or before.st_nlink!=1: raise Refusal("UNSAFE_HASH_TARGET")
    h=hashlib.sha256();n=0
    with path.open("rb") as f:
        opened=os.fstat(f.fileno())
        if (before.st_dev,before.st_ino,before.st_size,before.st_mtime_ns)!=(opened.st_dev,opened.st_ino,opened.st_size,opened.st_mtime_ns):
            raise Refusal("CHANGED_BEFORE_HASH")
        for block in iter(lambda:f.read(1024*1024),b""):
            h.update(block);n+=len(block)
        after=os.fstat(f.fileno())
    now=path.lstat()
    if n!=before.st_size or (after.st_dev,after.st_ino,after.st_size,after.st_mtime_ns,after.st_ctime_ns,after.st_nlink)!=(before.st_dev,before.st_ino,before.st_size,before.st_mtime_ns,before.st_ctime_ns,before.st_nlink) or (now.st_dev,now.st_ino,now.st_size,now.st_mtime_ns,now.st_ctime_ns,now.st_nlink)!=(after.st_dev,after.st_ino,after.st_size,after.st_mtime_ns,after.st_ctime_ns,after.st_nlink):
        raise Refusal("CHANGED_DURING_HASH")
    return n,h.hexdigest()

def file_row(rel: str) -> dict:
    path=safe(rel);size,sha=digest_file(path);st=path.stat()
    return {"path":rel,"bytes":size,"sha256":sha,"dev":st.st_dev,"inode":st.st_ino,
      "mode":stat.S_IMODE(st.st_mode),"mtime_ns":st.st_mtime_ns,"ctime_ns":st.st_ctime_ns,
      "nlink":st.st_nlink,"kind":"regular"}

def canonical_sha(value) -> str:
    raw=json.dumps(value,sort_keys=True,separators=(",",":"),ensure_ascii=False).encode()
    return hashlib.sha256(raw).hexdigest()

def rows_hash(rows: list[dict]) -> str:
    return canonical_sha(rows)

def _load_module():
    rel="evidence/qualification/filesystem-device-rebind-v1/current-local-candidate-v2/assemble.py"
    spec=importlib.util.spec_from_file_location("candidate_v2_assembler",safe(rel))
    if spec is None or spec.loader is None: raise Refusal("ASSEMBLER_IMPORT_FAILED")
    mod=importlib.util.module_from_spec(spec);spec.loader.exec_module(mod);return mod

def _preserve_predecessor_kind(row: dict, previous: dict | None) -> dict:
    # Older control-v3 rows call an lstat-verified regular file "file".
    # Keep that serialized value only when carrying an existing predecessor row.
    if previous is not None and previous.get("kind")=="file" and row.get("kind")=="regular":
        row["kind"]="file"
    return row

def _merge_control_parts(part_a: dict, part_b: dict) -> None:
    for rel in list(part_b):
        predecessor=part_a.get(rel)
        if predecessor is None:
            continue
        candidate=_preserve_predecessor_kind(part_b[rel],predecessor)
        if predecessor!=candidate:
            raise Refusal("CONTROL_PART_DUPLICATE_IDENTITY_CONFLICT:"+rel)
        del part_b[rel]

def _add(rows: dict, rel: str) -> None:
    row=_preserve_predecessor_kind(file_row(rel),rows.get(rel))
    existing=rows.get(rel)
    if existing is not None and existing!=row:
        raise Refusal("DUPLICATE_PATH_IDENTITY_CONFLICT:"+rel)
    rows[rel]=row

def _verify_predecessor_rows(base: dict) -> list[dict]:
    rows=[]
    for old in base.get("rows",[]):
        if not isinstance(old,dict): raise Refusal("BASE_ROW_MALFORMED")
        rel=old.get("path")
        current=_preserve_predecessor_kind(file_row(rel),old)
        if current["dev"]!=16777234:
            raise Refusal("BASE_ROW_STALE_DEVICE:"+str(rel))
        if any(current.get(k)!=v for k,v in old.items() if k!="dev"):
            raise Refusal("BASE_ROW_CHANGED_BEYOND_DEVICE:"+str(rel))
        rows.append(current)
    if len(rows)!=433 or len({x["path"] for x in rows})!=433:
        raise Refusal("BASE_ROW_SET_MISMATCH")
    return sorted(rows,key=lambda x:x["path"])

def _add_ref(rows: dict, ref: dict) -> None:
    if not isinstance(ref,dict) or not isinstance(ref.get("path"),str): raise Refusal("REFERENCE_ROW_INVALID")
    current=file_row(ref["path"])
    if current["bytes"]!=ref.get("bytes") or current["sha256"]!=ref.get("sha256"):
        raise Refusal("REFERENCE_ROW_DIGEST_MISMATCH:"+ref["path"])
    _add(rows,ref["path"])

def _add_archive_descriptor_refs(rows: dict, descriptor: dict) -> None:
    # Native Q6 evidence has archive_file/remote_proof/receipt, while streamed
    # archive descriptors carry source_inventory/root_review and may add restore refs.
    for name in ("source_inventory","root_review","remote_proof","archive_file","receipt",
                 "offload_receipt","offload_intent","offload_review","restore_map"):
        if name in descriptor:
            _add_ref(rows,descriptor[name])

def build_inventory(root: Path=ROOT) -> dict:
    global_doc=json.loads(safe(GLOBAL.as_posix()).read_text())
    base=json.loads(safe(BASE_CONTROL.as_posix()).read_text())
    candidate=json.loads(safe(BASE_CANDIDATE.as_posix()).read_text())
    transition=json.loads(safe(TRANSITION.as_posix()).read_text())
    if transition.get("status")!="DRAFT_DEVICE_REBIND_REQUIRES_ROOT_REVIEW":
        raise Refusal("TRANSITION_STATE")
    if base.get("schema")!="selected-control-metadata-archive-manifest-v1" or base.get("row_count")!=433:
        raise Refusal("PREDECESSOR_CONTROL_SCHEMA")
    assembler=_load_module()
    plan_tuple=assembler._raw_plan_metadata(root)
    source_rows=assembler._selected_shards(root,global_doc,require_proofs=True)
    raw_archives=assembler._raw_archives(root,plan_tuple)
    if len(source_rows)!=36 or len(raw_archives)!=10:
        raise Refusal("REQUIRED_ARCHIVE_PROOF_SET")
    base_rows=_verify_predecessor_rows(base)
    base_by={x["path"]:x for x in base_rows}

    # Preserve all 433 predecessor control members in Part A, changing st_dev only.
    a_rows={x["path"]:x for x in base_rows}
    a_refs=[dict(x) for x in base.get("candidate_reference_coverage",[])]
    if len(a_refs)!=43 or base.get("candidate_reference_count")!=43:
        raise Refusal("FROZEN_CANDIDATE_REFERENCE_SET")
    for ref in a_refs:
        _add_ref(a_rows,ref)
    if candidate.get("categories",{}).get("archive_identity",{}).get("reports")!=[]:
        raise Refusal("BASE_CANDIDATE_ALREADY_HAS_ARCHIVE_IDENTITY")

    # Part B holds finite rebind, source-shard, raw-output, code, and proof metadata.
    b_rows={}
    mandatory=[
      TRANSITION.as_posix(),
      "evidence/qualification/filesystem-device-rebind-v1/root-rederivation-review-v1.json",
      "evidence/qualification/filesystem-device-rebind-v1/root-generated-transition-review-v1.json",
      "evidence/qualification/filesystem-device-rebind-v1/source-build-rebind-derivation-v1.json",
      "evidence/qualification/filesystem-device-rebind-v1/generate_rebind_v1.py",
      "evidence/qualification/filesystem-device-rebind-v1/test_generate_rebind_v1.py",
      "evidence/qualification/filesystem-device-rebind-v1/parent-restore-map-v2.json",
      "evidence/qualification/filesystem-device-rebind-v1/raw-archive-execution-plan-v1.json",
      "evidence/qualification/filesystem-device-rebind-v1/raw-eight-proof-review-v1.json",
      GLOBAL.as_posix(),SOURCE_INDEX,SOURCE_PLAN,RAW_PLAN,
      "evidence/qualification/selected-shard-archive-v2/shard_manifest.py",
      "evidence/qualification/selected-shard-archive-v2/preserve_shard.py",
      "evidence/qualification/selected-shard-archive-v2/archive_core_shard.py",
      "python/actions.py"]
    for rel in mandatory:_add(b_rows,rel)
    audit=transition.get("audit",{})
    for rel in (audit.get("terminal_path"),audit.get("output_path")):
        if isinstance(rel,str):_add(b_rows,rel)
    parent_map=json.loads(safe("evidence/qualification/filesystem-device-rebind-v1/parent-restore-map-v2.json").read_text())
    for rel in (parent_map.get("verification",{}).get("terminal_path"),parent_map.get("verification",{}).get("stdout_path")):
        if isinstance(rel,str):_add(b_rows,rel)
    # Include all reviewed source manifests, root reviews, and completed remote proofs.
    for desc in source_rows:
        for name in ("source_inventory","root_review","remote_proof"):_add_ref(b_rows,desc[name])
    # Include output manifests/reviews/full-GET receipts and the native Q6 archive evidence refs.
    for desc in raw_archives:_add_archive_descriptor_refs(b_rows,desc)
    # Include exact 8 raw rebind inputs and their root approvals, plus their review-input snapshots.
    generated=json.loads(safe("evidence/qualification/filesystem-device-rebind-v1/root-generated-transition-review-v1.json").read_text())
    for item in generated.get("raw_archives",[]):
        for name in ("manifest","review_input","root_review"):_add_ref(b_rows,item[name])
    # Include all v2 consumer/assembler/issuer source, tests, and concise operating notes.
    owned=[
      "evidence/qualification/filesystem-device-rebind-v1/current-local-candidate-v2/validate_candidate.py",
      "evidence/qualification/filesystem-device-rebind-v1/current-local-candidate-v2/assemble.py",
      "evidence/qualification/filesystem-device-rebind-v1/current-local-candidate-v2/test_validate_candidate.py",
      "evidence/qualification/filesystem-device-rebind-v1/current-local-candidate-v2/test_assemble.py",
      "evidence/qualification/filesystem-device-rebind-v1/current-local-candidate-v2/test_device_rebind.py",
      "evidence/qualification/filesystem-device-rebind-v1/current-local-candidate-v2/prepare_control_v4.py",
      "evidence/qualification/filesystem-device-rebind-v1/current-local-candidate-v2/test_prepare_control_v4.py",
      "evidence/qualification/filesystem-device-rebind-v1/current-local-candidate-v2/source-history-v1/prepare_control_v4.py",
      "evidence/qualification/filesystem-device-rebind-v1/current-local-candidate-v2/source-history-v1/test_prepare_control_v4.py",
      "evidence/qualification/filesystem-device-rebind-v1/current-local-candidate-v2/README.md",
      "evidence/qualification/filesystem-device-rebind-v1/local-qualification-issuer-v2/root-source-review-v1.json",
      "evidence/qualification/filesystem-device-rebind-v1/local-qualification-issuer-v2/issuer.py",
      "evidence/qualification/filesystem-device-rebind-v1/local-qualification-issuer-v2/test_issuer.py",
      "evidence/qualification/filesystem-device-rebind-v1/local-qualification-issuer-v2/README.md"]
    for rel in owned:_add(b_rows,rel)
    # Carry a current-device parent restore alias while preserving the prior map unchanged.
    aliases=[]
    for old in base.get("transitive_reference_coverage",{}).get("asset_restoration_aliases",[]):
        item=dict(old)
        if item.get("logical_path")=="evidence/qualification/memory-probe/full-system-x86-v1/run-003/offline-run.qcow2":
            item["restore_map_path"]="evidence/qualification/filesystem-device-rebind-v1/parent-restore-map-v2.json"
        aliases.append(item)
    _merge_control_parts(a_rows,b_rows)
    # Combined rows must be unique and remain within independent shard limits.
    part_rows={"a":sorted(a_rows.values(),key=lambda x:x["path"]),
               "b":sorted(b_rows.values(),key=lambda x:x["path"])}
    for part,rows in part_rows.items():
        if not rows or len(rows)>600 or sum(x["bytes"] for x in rows)>384*1024*1024:
            raise Refusal(f"CONTROL_PART_LIMIT:{part}:{len(rows)}:{sum(x['bytes'] for x in rows)}")
    union=sorted([x for rows in part_rows.values() for x in rows],key=lambda x:x["path"])
    if len({x["path"] for x in union})!=len(union):
        raise Refusal("CONTROL_PARTS_NOT_DISJOINT")
    base_refs={x["path"]:(x["bytes"],x["sha256"]) for x in base.get("candidate_reference_coverage",[])}
    if any({x["path"]:(x["bytes"],x["sha256"]) for x in part_rows["a"]}.get(path)!=identity for path,identity in base_refs.items()):
        raise Refusal("CANDIDATE_REFERENCE_MISSING_FROM_PART_A")

    global_row=file_row(GLOBAL.as_posix())
    source_identity=global_doc.get("source_root")
    common={"schema":"selected-control-metadata-archive-manifest-v1",
      "status":"LOCAL_SELECTED_CONTROL_INVENTORY_ONLY_NOT_ARCHIVED","source_rel":".",
      "archive_proof_required":True,"canonical_receipt_written":False,"main_campaign_admitted":False,
      "unresolved_candidate_references":[],"global_manifest_path":GLOBAL.as_posix(),
      "global_manifest_file_sha256":global_row["sha256"],"global_manifest_sha256":global_doc["content_sha256"],
      "source_identity":source_identity,"source_root":source_identity,
      "source_identity_sha256":canonical_sha(source_identity),
      "source_freeze_sha256":global_doc["source_freeze"]["sha256"],
      "build_manifest_sha256":global_doc["build_manifest"]["sha256"],
      "artifacts_count":global_doc["artifacts_count"],"artifacts_sha256":global_doc["artifacts_sha256"],
      "source_mapping_count":global_doc["source_mapping_count"],"source_mappings_sha256":global_doc["source_mappings_sha256"]}
    docs={}
    for letter in ("a","b"):
        spec=PARTS[letter];rows=part_rows[letter];raw_bytes=sum(x["bytes"] for x in rows)
        doc={**common,"shard_id":spec["part_id"],"shard_index":None,"rows":rows,
          "row_count":len(rows),"raw_bytes":raw_bytes,"rows_sha256":rows_hash(rows),
          "candidate_reference_coverage":a_refs if letter=="a" else [],
          "candidate_reference_count":len(a_refs) if letter=="a" else 0,
          "transitive_reference_coverage":{"asset_restoration_aliases":aliases if letter=="b" else [],
            "protected_unarchived_dependencies":[],"coverage_state":"COMPLETE_FINITE_SELECTED_METADATA",
            "source":"device-rebind-v2-control-preparation"}}
        if letter=="a":
            doc.update({"candidate_input_path":base["candidate_input_path"],
              "candidate_input_sha256":base["candidate_input_sha256"],"classification":base.get("classification"),
              "transitive_reference_coverage":base.get("transitive_reference_coverage",{})})
        docs[letter]=doc
    return {"docs":docs,"rows":part_rows,"global":global_doc,"base":base,"transition":transition,
      "source_descriptors":source_rows,"raw_descriptors":raw_archives}

def build_index(docs:dict,rows:dict,index_key_nonce: str|None=None) -> dict:
    nonce=index_key_nonce or uuid.uuid4().hex
    parts=[]
    for letter in ("a","b"):
        spec=PARTS[letter];doc=docs[letter]
        manifest_raw=(json.dumps(doc,sort_keys=True,indent=2,allow_nan=False)+"\n").encode()
        manifest_sha=hashlib.sha256(manifest_raw).hexdigest()
        # Destination is unique and fixed to this archive namespace before index hashing.
        key=f"{PREFIX}/{spec['part_id']}/{manifest_sha}/{nonce}/{spec['part_id']}.tar.gz"
        parts.append({"part_id":spec["part_id"],"manifest_path":spec["manifest_path"],
          "review_index_path":spec["review_index_path"],"file_count":doc["row_count"],
          "source_bytes":doc["raw_bytes"],"manifest_sha256":manifest_sha,"rows_sha256":doc["rows_sha256"],
          "destination_bucket":ACCOUNT_BUCKET,"destination_key":key})
    union=sorted([row for letter in ("a","b") for row in rows[letter]],key=lambda x:x["path"])
    projected=[{"path":r["path"],"bytes":r["bytes"],"sha256":r["sha256"]} for r in union]
    return {"schema":"filesystem-device-rebind-control-v4-index-v1",
      "status":"LOCAL_TWO_PART_CONTROL_CLOSURE_NOT_ARCHIVED",
      "transition_receipt":{"path":TRANSITION.as_posix(),"sha256":hashlib.sha256(safe(TRANSITION.as_posix()).read_bytes()).hexdigest()},
      "parts":parts,"total_file_count":len(union),"total_source_bytes":sum(x["bytes"] for x in union),
      "total_rows_sha256":rows_hash(projected),"cloud_called":False,"main_campaign_admitted":False}

def create_fixed_output_dir(root:Path,rel:str) -> Path:
    lexical=PurePosixPath(rel)
    if (not rel or lexical.is_absolute() or any(x in ("",".","..") for x in lexical.parts) or
        any(x.casefold() in {"reserve","sealed-reserve","sealed_reserve"} for x in lexical.parts)):
        raise Refusal("UNSAFE_OUTPUT_DIRECTORY")
    base=root.resolve(strict=True);current=base
    for part in lexical.parts[:-1]:
        current=current/part
        try:st=current.lstat()
        except OSError as exc:raise Refusal("OUTPUT_PARENT_MISSING_OR_UNSAFE") from exc
        if stat.S_ISLNK(st.st_mode) or not stat.S_ISDIR(st.st_mode) or not current.resolve(strict=True).is_relative_to(base):
            raise Refusal("OUTPUT_PARENT_SYMLINK_OR_ESCAPE")
    out=current/lexical.parts[-1]
    try:st=out.lstat()
    except FileNotFoundError:st=None
    if st is not None:
        if (stat.S_ISLNK(st.st_mode) or not stat.S_ISDIR(st.st_mode) or
            stat.S_IMODE(st.st_mode)!=0o700 or not out.resolve(strict=True).is_relative_to(base)):
            raise Refusal("CONTROL_DIRECTORY_ALREADY_EXISTS_OR_UNSAFE")
        children=list(out.iterdir())
        if (len(children)!=1 or children[0].name!="draft-history" or
            children[0].is_symlink() or not children[0].is_dir()):
            raise Refusal("CONTROL_DIRECTORY_ALREADY_EXISTS_OR_UNSAFE")
        return out
    out.mkdir(mode=0o700,exist_ok=False)
    if not out.resolve(strict=True).is_relative_to(base) or stat.S_ISLNK(out.lstat().st_mode):
        raise Refusal("OUTPUT_DIRECTORY_ESCAPE")
    return out

def _exclusive_write(path:Path,raw:bytes):
    fd=os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL|getattr(os,"O_NOFOLLOW",0),0o600)
    with os.fdopen(fd,"wb") as f:f.write(raw);f.flush();os.fsync(f.fileno())

def _load_validator():
    rel="evidence/qualification/filesystem-device-rebind-v1/current-local-candidate-v2/validate_candidate.py"
    spec=importlib.util.spec_from_file_location("candidate_v2_validator_preflight",safe(rel))
    if spec is None or spec.loader is None: raise Refusal("VALIDATOR_IMPORT_FAILED")
    mod=importlib.util.module_from_spec(spec);spec.loader.exec_module(mod);return mod

def prepare() -> dict:
    result=build_inventory()
    docs=result["docs"];rows=result["rows"]
    index=build_index(docs,rows)
    validator=_load_validator()
    part_docs={PARTS[letter]["part_id"]:docs[letter] for letter in ("a","b")}
    _union_rows,by_path=validator._control_rows_union(part_docs,index)
    validator._require_control_member_refs(by_path,result["source_descriptors"]+result["raw_descriptors"])
    parent_map=json.loads(safe("evidence/qualification/filesystem-device-rebind-v1/parent-restore-map-v2.json").read_text())
    validator._validate_parent_action_receipts(parent_map.get("verification",{}),by_path)
    root=create_fixed_output_dir(ROOT,CONTROL.as_posix())
    outputs=[]
    for letter in ("a","b"):
        path=ROOT/PARTS[letter]["manifest_path"]
        if path.exists() or path.is_symlink():raise Refusal("CONTROL_MANIFEST_ALREADY_EXISTS:"+str(path))
        raw=(json.dumps(docs[letter],sort_keys=True,indent=2,allow_nan=False)+"\n").encode()
        _exclusive_write(path,raw);outputs.append({"path":PARTS[letter]["manifest_path"],"bytes":len(raw),"sha256":hashlib.sha256(raw).hexdigest()})
    index_path=ROOT/CONTROL/"index.json"
    if index_path.exists() or index_path.is_symlink():raise Refusal("CONTROL_INDEX_ALREADY_EXISTS")
    raw=(json.dumps(index,sort_keys=True,indent=2,allow_nan=False)+"\n").encode()
    _exclusive_write(index_path,raw);outputs.append({"path":index_path.relative_to(ROOT).as_posix(),"bytes":len(raw),"sha256":hashlib.sha256(raw).hexdigest()})
    dfd=os.open(root,os.O_RDONLY)
    try:os.fsync(dfd)
    finally:os.close(dfd)
    return {"status":"DRAFT_TWO_PART_CONTROL_METADATA_NOT_ARCHIVED","outputs":outputs,
      "file_counts":{k:len(v) for k,v in rows.items()},
      "raw_bytes":{k:sum(x["bytes"] for x in v) for k,v in rows.items()},
      "cloud_called":False,"archive_upload_performed":False,"candidate_issued":False}

def main():
    try:print(json.dumps(prepare(),sort_keys=True))
    except (Refusal,OSError,ValueError,KeyError) as exc:
        print(json.dumps({"status":"REFUSED","reason":str(exc),"cloud_called":False,"archive_upload_performed":False},sort_keys=True),file=sys.stderr)
        return 2
    return 0

if __name__=="__main__":raise SystemExit(main())
