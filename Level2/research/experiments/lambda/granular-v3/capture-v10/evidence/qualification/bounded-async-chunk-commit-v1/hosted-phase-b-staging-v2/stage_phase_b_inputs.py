#!/usr/bin/env python3
"""Stage reviewed Phase B inputs, then run only the existing local fixture orchestrator."""
from __future__ import annotations
import argparse, hashlib, importlib.util, io, json, os, shutil, stat, sys, tempfile, tarfile, zipfile
from pathlib import Path, PurePosixPath

HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[3]
BASE=ROOT/"evidence/qualification/bounded-async-chunk-commit-v1"
PHASE=BASE/"helper-qualification-v3-current-inputs-v1"
CANDIDATE=PHASE/"candidate.json"
INPUT_REVIEW=PHASE/"root-input-review-v3.json"
EXECUTION_REVIEW=PHASE/"execution-review-v2.json"
DRIVER=BASE/"helper-qualification-v3-runner-v1/phase_b_driver.py"
ORCHESTRATOR=PHASE/"phase_b_orchestrator.py"
NATIVE_META_DIR=BASE/"hosted-native-build-v1/workflow-v1/run-42042236351/retained-metadata-v1/13423355666-json"
NATIVE_MANIFEST=BASE/"helper-qualification-v3-runner-v1/phase-b-native-inputs-v1/native-build-manifest-v1.json"
NATIVE_MANIFEST_SHA="654a841d3de2062d03e9c51e80e2f05e2d6ee611d36bbdd3dd4fe6808603a8d8"
PROBE_RUN=BASE/"synthetic-probe-build-runner-v6/run-42042236120"
PROBE_IDENTITY=PROBE_RUN/"probe-artifact-identity.json"
PROBE_IDENTITY_SHA="e7c1ac3809021a49ef479604c18e48de71d55fde8968d6b1f83d759fd8d06e89"
PROBE_RETENTION=PROBE_RUN/"artifact-retention-v1.json"
PROBE_ARTIFACT_LIST=PROBE_RUN/"artifacts-terminal.json"
PROBE_ARTIFACT_LIST_SHA="ba35ced08bfc4b6d95cd540d1f3abe2cde6924cda9bd2cce1bbb7c0ebdeaf1a7"
PROBE_RETENTION_SHA="0fe2929941cd6e941a529d9bdfde160abcc1d56a1dd1a058e9ef7172412e6823"
PROBE_SHA="c40750c7df38ba754c546adc193fc9765d06abc211ae72ae2a8c45d6f63bb2cc"
PROBE_BYTES=11416840
PROBE_ARTIFACT_SHA="7a1fef749600841d7f8dc803c586c8c2b0204a0963c5c9b2eb9c9efcc8e55c46"
PROBE_ARTIFACT_BYTES=7831008
PROBE_ARTIFACT_ID=13424251208
PROBE_RUN_ID=42042236120
PROBE_MEMBER="native-output/bin/remote-trace-probe"
PROBE_ARCHIVE_BUCKET="harsh-lambda-full-v1-356764711652"
PROBE_ARCHIVE_KEY="campaigns/lambda-granular-v3-capture-r10/qualification/synthetic-probe-results/run-42042236120/artifact-13424251208.zip"
SOURCE_PHASE=BASE/"helper-qualification-v3-runner-v1"
SOURCE_MANIFEST=SOURCE_PHASE/"phase-b-source-snapshot-v1/source-snapshot-manifest-v3.json"
SOURCE_MANIFEST_SHA="3eda7f4239f7369697ee196b993931f50255f5c80f8a4b9aeb775280af4f5dfe"
SOURCE_ROOT=SOURCE_PHASE/"phase-b-source-snapshot-v1/source-root"
OVERLAY_PROOF=BASE/"phase-b-runtime-overlay-v1/preservation-proof-v1.json"
OVERLAY_PROOF_SHA="007171d3b26c865c7867dad38ea867afa33cc8e99f822cc647f1e5d0b6181702"
OVERLAY_NORMALIZED=BASE/"phase-b-runtime-overlay-v1/normalized-files-v1.json"
OVERLAY_NORMALIZED_SHA="bcdf42657843f5456575e9a363fc4d5fcf3823c0e7cb2f6061787c7776035a19"
OVERLAY_ORIGINAL=BASE/"phase-b-runtime-overlay-v1/overlay-files.original.json"
OVERLAY_ARCHIVE_SHA="8f44bf8e701f4b2a8c8352bae13165da3cb3d4a473e55ae6607c824c698cee12"
OVERLAY_ARCHIVE_BYTES=22739791
OVERLAY_ARCHIVE_KEY="campaigns/lambda-granular-v3-capture-r10/qualification/phase-b-runtime-overlay-v1/44773d5ce97f8f5c015d5ba75a4b1f5d52fdb5796d092081c06f1ed97f02ca04/8f44bf8e701f4b2a8c8352bae13165da3cb3d4a473e55ae6607c824c698cee12.tar.gz"
OVERLAY_BUCKET="harsh-lambda-full-v1-356764711652"
OVERLAY_FULL_GET_BYTES=61195800
OVERLAY_FILE_COUNT=599
OVERLAY_DIR_COUNT=37
OVERLAY_ARCHIVE_DIR_COUNT=40
NATIVE_METADATA_SHA="e441c9802bd4906bf75f5e2a332dce11e075ab74196f06fb4e9a63eb91edfcac"
NATIVE_RETENTION_SHA="3064f975a85d0d7c6a3970f477908860a5a2df6725432acb6fdc2b3eeb56c40a"
NATIVE_TERMINAL_SHA="aa7276d71ad90ea043d6f6265e8839fb11fe3bd994c4977fa392ec6d489434de"
NATIVE_ZIP_SHA="d4ca8ba0c46015091c524c84b89859d85eae32ffc6013d47b5ae98fa8f18f5bd"
NATIVE_ZIP_BYTES=111820620
NATIVE_TAR_SHA="207ad1cf7531dd4e10d760c1f1925b92500ca583f6ebf3a4dd9c261047b99a7c"
NATIVE_TAR_BYTES=35725785
NATIVE_TAR_FILE_COUNT=12
NATIVE_TAR_EXPANDED_BYTES=100666643
NATIVE_TAR_LEDGER_SHA="15bfcb4c955b0fd3de837f58791248b6a52839b40102421100904f776ebb8f8c"
NATIVE_ARCHIVE_LAYOUT=HERE/"actual-archive-layouts-v1.json"
NATIVE_ARCHIVE_LAYOUT_SHA="bac1ae5deefce347017ec79c94b0565b34e625b691ec08d221ca255f9e316e90"
NATIVE_ZIP_KEY="campaigns/lambda-granular-v3-capture-r10/qualification/native-results/run-42029882842/artifact-13417555770.zip"
NATIVE_HELPER_SHA="180feaee2d1a6281c99b9fc7b3c1fb70f69eba0ae54220e0c84d263548703430"
NATIVE_HELPER_BYTES=14408488
LAUNCHER_SHA="171b69ce291245c2585ee45546f4e2e77bdbced1dd27a58ad0c16190d269989b"
LAUNCHER_BYTES=23632
IMAGE_SHA="36074d65f9fc0e374385509d21ec732c3f56fe08aa38de5943e313ba32faf091"
IMAGE_BYTES=120753664
IMAGE_KEY="campaigns/lambda-granular-v3-capture-r10/qualification/hosted-x86-phase-a-v1/36074d65f9fc0e374385509d21ec732c3f56fe08aa38de5943e313ba32faf091/provided-al2023-linux-amd64-v1.tar"
IMAGE_ID="sha256:5f176494d138ca3d12cede890a65ea8f47fd6fcad536cb27ebb5378a588ac506"
IMAGE_PROOF=BASE/"hosted-x86-phase-a-v1/remote-input-proof-v1.json"
IMAGE_PROOF_SHA="0178b43d6d980bdfef7ecf42b998d77c10aa8443d00eff65ba06026b6cb2a1ac"
IMAGE_IDENTITY_PROOF=HERE/"image-archive-identity-v2.json"
IMAGE_IDENTITY_PROOF_SHA="5a497a84743c05db76dad00c0bc41798b45f87f03f6270b3a983d12a3aace43b"
IMAGE_CONFIG_SHA="5f176494d138ca3d12cede890a65ea8f47fd6fcad536cb27ebb5378a588ac506"
OVERLAY_SHA="44773d5ce97f8f5c015d5ba75a4b1f5d52fdb5796d092081c06f1ed97f02ca04"
STAGED_BASE_REL="evidence/qualification/bounded-async-chunk-commit-v1/helper-qualification-v3-current-inputs-v1/staged-inputs"
OVERLAY_MANIFEST_REL=STAGED_BASE_REL+"/python-overlay-root/overlay-files.sha256.json"
OVERLAY_STAGE_ROOT_REL=STAGED_BASE_REL+"/python-overlay-root"
HELPER_MEMBER="native-output/lambda/telemetry-extension/bootstrap"
LAUNCHER_MEMBER="native-output/telemetry-limit-launcher"
HELPER_REL=STAGED_BASE_REL+"/bin/telemetry-extension"
LAUNCHER_REL=STAGED_BASE_REL+"/bin/telemetry-limit-launcher"
PROBE_REL=STAGED_BASE_REL+"/bin/remote-trace-probe"
IMAGE_REL=STAGED_BASE_REL+"/provided-al2023-linux-amd64-v1.tar"
MAX_REVIEW=1024*1024
CHUNK=1024*1024

class Refusal(RuntimeError): pass

def digest_file(path:Path,limit=None):
    p=Path(path);before=p.lstat()
    if not stat.S_ISREG(before.st_mode) or stat.S_ISLNK(before.st_mode):raise Refusal("INPUT_NOT_REGULAR:"+p.name)
    if limit is not None and before.st_size>limit:raise Refusal("INPUT_TOO_LARGE:"+p.name)
    h=hashlib.sha256();n=0
    with p.open("rb") as f:
        for block in iter(lambda:f.read(CHUNK),b""):h.update(block);n+=len(block)
    after=p.stat()
    if (before.st_dev,before.st_ino,before.st_size,before.st_mtime_ns)!=(after.st_dev,after.st_ino,after.st_size,after.st_mtime_ns):raise Refusal("INPUT_CHANGED:"+p.name)
    return h.hexdigest(),n,stat.S_IMODE(after.st_mode)

def read_json(path:Path,expected_sha:str,limit=MAX_REVIEW):
    p=Path(path);before=p.lstat()
    if not stat.S_ISREG(before.st_mode) or stat.S_ISLNK(before.st_mode) or before.st_size>limit:raise Refusal("JSON_TYPE_OR_SIZE:"+p.name)
    raw=p.read_bytes()
    if len(raw)!=before.st_size or hashlib.sha256(raw).hexdigest()!=expected_sha:raise Refusal("JSON_IDENTITY:"+p.name)
    try:doc=json.loads(raw)
    except Exception as e:raise Refusal("JSON_INVALID:"+p.name) from e
    if not isinstance(doc,dict):raise Refusal("JSON_OBJECT_REQUIRED:"+p.name)
    return doc,raw

def import_file(path,name):
    spec=importlib.util.spec_from_file_location(name,path)
    if spec is None or spec.loader is None:raise Refusal("MODULE_IMPORT")
    mod=importlib.util.module_from_spec(spec);spec.loader.exec_module(mod);return mod

def safe_rel(rel):
    q=PurePosixPath(rel) if isinstance(rel,str) else None
    if q is None or q.is_absolute() or not q.parts or any(x in ("",".","..") or x.lower() in ("reserve","sealed-reserve") for x in q.parts):
        raise Refusal("PATH_COMPONENT")
    return q

def ensure_parent(root:Path,rel:str):
    q=safe_rel(rel);cursor=root
    for part in q.parts[:-1]:
        cursor=cursor/part
        if cursor.exists() or cursor.is_symlink():
            st=cursor.lstat()
            if stat.S_ISLNK(st.st_mode) or not stat.S_ISDIR(st.st_mode):raise Refusal("STAGE_PARENT_UNSAFE")
        else:cursor.mkdir(mode=0o755)
    try:cursor.resolve(strict=True).relative_to(root.resolve(strict=True))
    except ValueError as e:raise Refusal("STAGE_OUTSIDE_ROOT") from e
    return cursor/q.parts[-1]

def validate_fixed_refs(root:Path,input_review_sha:str,*,require_probe:bool=True):
    review,review_raw=read_json(INPUT_REVIEW,input_review_sha)
    candidate,candidate_raw=read_json(CANDIDATE,hashlib.sha256(CANDIDATE.read_bytes()).hexdigest())
    if candidate.get("schema")!="phase-b-whole-helper-qualification-candidate-v3" or candidate.get("execution_allowed") is not False:
        raise Refusal("CANDIDATE_NOT_DRAFT")
    if review.get("schema")!="phase-b-root-reviewed-input-set-v3" or review.get("status")!="ROOT_REVIEWED_PHASE_B_INPUT_SET_V3" or review.get("execution_allowed") is not True:
        raise Refusal("INPUT_REVIEW_NOT_ROOT_APPROVED")
    if review.get("scope")!="LOCAL_PROTOCOL_ONLY_NO_QUERY_NO_CLOUD" or review.get("candidate_sha256")!=hashlib.sha256(candidate_raw).hexdigest():
        raise Refusal("INPUT_REVIEW_BINDING")
    helper=review.get("new_helper");launcher=review.get("launcher");probe=review.get("synthetic_probe_elf")
    image=review.get("al2023_image_archive");overlay=review.get("python_overlay_manifest")
    image_identity=review.get("al2023_image_identity_proof")
    if image_identity!={"path":"evidence/qualification/bounded-async-chunk-commit-v1/hosted-phase-b-staging-v2/image-archive-identity-v2.json","sha256":IMAGE_IDENTITY_PROOF_SHA,"image_id":IMAGE_ID,"os":"linux","architecture":"amd64","config_sha256":IMAGE_CONFIG_SHA}:
        raise Refusal("IMAGE_CONFIG_PROOF_REVIEW_BINDING")
    exact=[
        (helper,HELPER_REL,NATIVE_HELPER_SHA,NATIVE_HELPER_BYTES,0o755,"HELPER"),
        (launcher,LAUNCHER_REL,LAUNCHER_SHA,LAUNCHER_BYTES,0o755,"LAUNCHER"),
        (image,IMAGE_REL,IMAGE_SHA,IMAGE_BYTES,0o644,"IMAGE"),
        (overlay,OVERLAY_MANIFEST_REL,OVERLAY_SHA,156215,0o644,"OVERLAY"),
    ]
    for ref,rel,digest,size,mode,name in exact:
        if not isinstance(ref,dict) or (ref.get("path"),ref.get("sha256"),ref.get("bytes"),ref.get("mode"))!=(rel,digest,size,mode):
            raise Refusal("REVIEW_FIXED_REF:"+name)
    if not isinstance(probe,dict) or probe.get("path")!=PROBE_REL:
        raise Refusal("PROBE_IDENTITY_PENDING")
    if require_probe and (not isinstance(probe.get("sha256"),str) or len(probe["sha256"])!=64
                          or type(probe.get("bytes")) is not int or probe["bytes"]!=PROBE_BYTES
                          or probe.get("mode")!=0o755 or probe.get("sha256")!=PROBE_SHA):
        raise Refusal("PROBE_IDENTITY_PENDING")
    if candidate.get("new_helper_sha256")!=NATIVE_HELPER_SHA or candidate.get("launcher_sha256")!=LAUNCHER_SHA:
        raise Refusal("CANDIDATE_NATIVE_IDENTITY")
    if candidate.get("al2023_image_archive_sha256")!=IMAGE_SHA or candidate.get("python_overlay_manifest_sha256")!=OVERLAY_SHA:
        raise Refusal("CANDIDATE_IMAGE_OR_OVERLAY")
    if require_probe and candidate.get("synthetic_probe_elf_sha256")!=probe.get("sha256"):
        raise Refusal("CANDIDATE_PROBE_BINDING")
    if candidate.get("source_generation_sha256") is None or candidate.get("build_manifest_sha256") is None:
        raise Refusal("SOURCE_OR_BUILD_IDENTITY_PENDING")
    return review,candidate

def verify_native_control():
    read_archive_layout()
    meta_path=NATIVE_META_DIR/"metadata.json";ret_path=NATIVE_META_DIR/"retention.json";term_path=NATIVE_META_DIR/"selected/native-output/terminal.json"
    meta,_=read_json(meta_path,NATIVE_METADATA_SHA);ret,_=read_json(ret_path,NATIVE_RETENTION_SHA);term,_=read_json(term_path,NATIVE_TERMINAL_SHA)
    if (meta.get("status"),meta.get("artifact_sha256"),meta.get("artifact_bytes"),meta.get("run_id"),meta.get("artifact_id"))!=("METADATA_EXTRACTED_NOT_QUALIFICATION_ADMISSION",NATIVE_ZIP_SHA,NATIVE_ZIP_BYTES,42029882842,13417555770):
        raise Refusal("NATIVE_METADATA_BINDING")
    omitted=meta.get("omitted_metadata_entries")
    nested=meta.get("nested_archive",{})
    if (meta.get("regular_members_hashed"),meta.get("expanded_member_bytes"),meta.get("ordered_member_ledger_sha256"))!=(NATIVE_TAR_FILE_COUNT,NATIVE_TAR_EXPANDED_BYTES,NATIVE_TAR_LEDGER_SHA):
        raise Refusal("NATIVE_NESTED_TAR_METADATA")
    if (nested.get("sha256"),nested.get("bytes"))!=(NATIVE_TAR_SHA,NATIVE_TAR_BYTES):
        raise Refusal("NATIVE_NESTED_TAR_IDENTITY")
    if (not isinstance(omitted,list) or len(omitted)!=1
            or omitted[0].get("path")!="input-verification.json"
            or omitted[0].get("uncompressed_bytes")!=5282708
            or omitted[0].get("zip_crc32")!="f9b92f47"):
        raise Refusal("NATIVE_OUTER_OMITTED_METADATA")
    if (ret.get("status"),ret.get("s3_key"),ret.get("artifact_sha256"),ret.get("artifact_bytes"))!=("PRESERVED_FULL_GET_VERIFIED",NATIVE_ZIP_KEY,NATIVE_ZIP_SHA,NATIVE_ZIP_BYTES):
        raise Refusal("NATIVE_RETENTION_BINDING")
    if ret.get("s3_bucket")!="harsh-lambda-full-v1-356764711652" or ret.get("source_manifest_sha256")!="54d22f729c00594b08b956d4d877e61ef49f65678bf9c38cccebf9d9a11f458a":
        raise Refusal("NATIVE_RETENTION_SOURCE")
    if term.get("status")!="BUILT_NOT_DEPLOYED" or term.get("lambda_invoked") is not False:
        raise Refusal("NATIVE_TERMINAL_STATUS")
    roles={x.get("role"):x for x in term.get("artifacts",[])}
    if roles.get("telemetry-extension",{}).get("sha256")!=NATIVE_HELPER_SHA or roles.get("static-telemetry-launcher",{}).get("sha256")!=LAUNCHER_SHA:
        raise Refusal("NATIVE_TERMINAL_BINARY_BINDING")
    native_manifest,_=read_json(NATIVE_MANIFEST,NATIVE_MANIFEST_SHA)
    if (native_manifest.get("schema")!="phase-b-native-build-manifest-v1"
            or native_manifest.get("status")!="NATIVE_BUILD_IDENTITIES_VERIFIED_PROBE_PENDING_ROOT_REVIEW_REQUIRED"
            or native_manifest.get("campaign_admission") is not False
            or native_manifest.get("phase_b_executed") is not False
            or native_manifest.get("lambda_invoked") is not False
            or native_manifest.get("hosted_staging",{}).get("helper_stage_path")!="bin/telemetry-extension"
            or native_manifest.get("hosted_staging",{}).get("launcher_stage_path")!="bin/telemetry-limit-launcher"
            or native_manifest.get("hosted_staging",{}).get("probe_stage_path")!="bin/remote-trace-probe"):
        raise Refusal("NATIVE_BUILD_MANIFEST_STATUS_OR_PATHS")
    identities={r.get("role"):r for r in native_manifest.get("native_elf_identities",[]) if isinstance(r,dict)}
    for role,digest,size,stage in (("telemetry-extension",NATIVE_HELPER_SHA,NATIVE_HELPER_BYTES,"bin/telemetry-extension"),
                                  ("static-telemetry-launcher",LAUNCHER_SHA,LAUNCHER_BYTES,"bin/telemetry-limit-launcher")):
        row=identities.get(role,{})
        if (row.get("sha256"),row.get("bytes"),row.get("mode"),row.get("phase_b_stage_path"),row.get("stage_required"))!=(digest,size,0o755,stage,True):
            raise Refusal("NATIVE_MANIFEST_ELF_BINDING:"+role)
    probe_identity,_=read_json(PROBE_IDENTITY,PROBE_IDENTITY_SHA)
    probe_retention,_=read_json(PROBE_RETENTION,PROBE_RETENTION_SHA)
    artifact_list,_=read_json(PROBE_ARTIFACT_LIST,PROBE_ARTIFACT_LIST_SHA)
    artifact_rows=artifact_list.get("artifacts")
    if (artifact_list.get("total_count")!=1 or not isinstance(artifact_rows,list) or len(artifact_rows)!=1
            or artifact_rows[0].get("id")!=PROBE_ARTIFACT_ID
            or artifact_rows[0].get("name")!="hosted-synthetic-probe-42042236120"
            or artifact_rows[0].get("digest")!="sha256:"+PROBE_ARTIFACT_SHA
            or artifact_rows[0].get("expired") is not False
            or artifact_rows[0].get("workflow_run",{}).get("id")!=PROBE_RUN_ID):
        raise Refusal("PROBE_GITHUB_ARTIFACT_BINDING")
    if (probe_identity.get("status")!="FULL_ARTIFACT_S3_AND_PROBE_ELF_BINDINGS_VERIFIED_NOT_MEMORY_QUALIFIED"
            or probe_identity.get("campaign_admission") is not False
            or probe_identity.get("lambda_invoked") is not False
            or probe_identity.get("artifact_id")!=PROBE_ARTIFACT_ID
            or probe_identity.get("artifact_sha256")!=PROBE_ARTIFACT_SHA
            or probe_identity.get("elf",{}).get("sha256")!=PROBE_SHA
            or probe_identity.get("elf",{}).get("bytes")!=PROBE_BYTES
            or probe_identity.get("elf",{}).get("mode")!=0o755):
        raise Refusal("PROBE_IDENTITY_BINDING")
    if (probe_retention.get("schema")!="successful-probe-artifact-retention-v1"
            or probe_retention.get("status")!="FULL_GITHUB_ZIP_AND_S3_READBACK_VERIFIED"
            or probe_retention.get("run_id")!=PROBE_RUN_ID
            or probe_retention.get("artifact_id")!=PROBE_ARTIFACT_ID
            or probe_retention.get("artifact_sha256")!=PROBE_ARTIFACT_SHA
            or probe_retention.get("artifact_bytes")!=PROBE_ARTIFACT_BYTES
            or probe_retention.get("bucket")!=PROBE_ARCHIVE_BUCKET
            or probe_retention.get("key")!=PROBE_ARCHIVE_KEY
            or probe_retention.get("campaign_admission") is not False
            or probe_retention.get("lambda_invoked") is not False):
        raise Refusal("PROBE_RETENTION_BINDING")
    overlay_proof,_=read_json(OVERLAY_PROOF,OVERLAY_PROOF_SHA)
    normalized,_=read_json(OVERLAY_NORMALIZED,OVERLAY_NORMALIZED_SHA,4*1024*1024)
    original,_=read_json(OVERLAY_ORIGINAL,OVERLAY_SHA,4*1024*1024)
    norm_files=normalized.get("files");norm_dirs=normalized.get("directories")
    if (overlay_proof.get("schema")!="phase-b-runtime-overlay-preservation-v1"
            or overlay_proof.get("status")!="FULL_REMOTE_ARCHIVE_ALL_599_FILES_VERIFIED"
            or overlay_proof.get("bucket")!=OVERLAY_BUCKET
            or overlay_proof.get("key")!=OVERLAY_ARCHIVE_KEY
            or overlay_proof.get("archive_sha256")!=OVERLAY_ARCHIVE_SHA
            or overlay_proof.get("archive_bytes")!=OVERLAY_ARCHIVE_BYTES
            or overlay_proof.get("source_root_mutated") is not False
            or overlay_proof.get("lambda_invoked") is not False
            or not isinstance(norm_files,list) or len(norm_files)!=OVERLAY_FILE_COUNT
            or not isinstance(norm_dirs,list) or len(norm_dirs)!=40
            or normalized.get("schema")!="normalized-python-overlay-files-v1"
            or normalized.get("original_manifest_sha256")!=OVERLAY_SHA
            or normalized.get("original_manifest_bytes")!=156215
            or normalized.get("regular_file_count")!=OVERLAY_FILE_COUNT
            or normalized.get("regular_file_bytes")!=OVERLAY_FULL_GET_BYTES
            or original.get("entries") is None):
        raise Refusal("OVERLAY_ARCHIVE_PROOF_BINDING")
    overlay_get=overlay_proof.get("full_get_verification",{})
    if (overlay_get.get("archive_sha256")!=OVERLAY_ARCHIVE_SHA
            or overlay_get.get("archive_bytes")!=OVERLAY_ARCHIVE_BYTES
            or overlay_get.get("regular_files_verified")!=OVERLAY_FILE_COUNT
            or overlay_get.get("regular_file_bytes_verified")!=OVERLAY_FULL_GET_BYTES
            or overlay_get.get("original_manifest_sha256")!=OVERLAY_SHA):
        raise Refusal("OVERLAY_FULL_GET_PROOF_BINDING")
    image_identity,_=read_json(IMAGE_IDENTITY_PROOF,IMAGE_IDENTITY_PROOF_SHA,64*1024)
    if (image_identity.get("status")!="ARCHIVE_CONFIG_HASH_MATCHES_DOCKER_LOAD_LINUX_AMD64_AL2023"
            or image_identity.get("archive")!={"path":"evidence/qualification/platform-group-allocation-v1/al2023-analysis/images/provided-al2023-linux-amd64-v1.tar","bytes":IMAGE_BYTES,"sha256":IMAGE_SHA}
            or image_identity.get("image_config")!={"bytes":4197,"sha256":IMAGE_CONFIG_SHA,"image_id":IMAGE_ID,"os":"linux","architecture":"amd64","rootfs_layer_count":4}
            or image_identity.get("os_release",{}).get("version_id")!="2023"
            or image_identity.get("os_release",{}).get("platform_id")!="platform:al2023"):
        raise Refusal("IMAGE_CONFIG_PROOF_BINDING")
    proof,raw=read_json(IMAGE_PROOF,IMAGE_PROOF_SHA)
    image=[x for x in proof.get("objects",[]) if x.get("sha256")==IMAGE_SHA]
    if (proof.get("status")!="BOTH_INPUT_OBJECTS_CONDITIONAL_WRITE_FULL_GET_VERIFIED" or len(image)!=1
        or image[0].get("key")!=IMAGE_KEY or image[0].get("bytes")!=IMAGE_BYTES):
        raise Refusal("IMAGE_REMOTE_PROOF_BINDING")

def safe_zip_names(zf:zipfile.ZipFile):
    seen=set();files=[]
    for info in zf.infolist():
        raw=info.filename
        if "\\" in raw:raise Refusal("ZIP_BACKSLASH_PATH")
        rel=raw[:-1] if info.is_dir() and raw.endswith("/") else raw
        q=safe_rel(rel)
        name=q.as_posix()
        if name in seen:raise Refusal("ZIP_DUPLICATE_NAME")
        seen.add(name)
        mode=(info.external_attr>>16)&0xffff
        kind=stat.S_IFMT(mode)
        if info.is_dir():
            if kind not in (0,stat.S_IFDIR):raise Refusal("ZIP_DIRECTORY_TYPE")
        else:
            if kind not in (0,stat.S_IFREG):raise Refusal("ZIP_NONREGULAR")
            files.append((info,name,stat.S_IMODE(mode)))
    return files

def _write_stream(src,dest,expected_sha,expected_bytes,expected_mode):
    dest=Path(dest)
    if dest.exists() or dest.is_symlink():raise Refusal("STAGE_DEST_EXISTS:"+dest.name)
    tmp=dest.with_name("."+dest.name+".phaseb-partial")
    if tmp.exists() or tmp.is_symlink():raise Refusal("STAGE_PARTIAL_EXISTS")
    h=hashlib.sha256();n=0
    fd=os.open(tmp,os.O_WRONLY|os.O_CREAT|os.O_EXCL|getattr(os,"O_NOFOLLOW",0),0o600)
    try:
        with os.fdopen(fd,"wb",closefd=False) as out:
            for block in iter(lambda:src.read(CHUNK),b""):
                n+=len(block)
                if n>expected_bytes:raise Refusal("STAGE_BYTE_OVERFLOW")
                h.update(block);out.write(block)
            out.flush();os.fsync(out.fileno())
        if n!=expected_bytes or h.hexdigest()!=expected_sha:raise Refusal("STAGE_CONTENT_IDENTITY")
        os.fchmod(fd,expected_mode)
    except Exception:
        os.close(fd);tmp.unlink(missing_ok=True);raise
    os.close(fd)
    try:
        os.link(tmp,dest,follow_symlinks=False)
        tmp.unlink()
        dfd=os.open(dest.parent,os.O_RDONLY)
        try:os.fsync(dfd)
        finally:os.close(dfd)
    except Exception:
        tmp.unlink(missing_ok=True);raise
    if digest_file(dest)!=(expected_sha,expected_bytes,expected_mode):raise Refusal("STAGE_READBACK")

def read_archive_layout():
    doc,_=read_json(NATIVE_ARCHIVE_LAYOUT,NATIVE_ARCHIVE_LAYOUT_SHA,64*1024)
    if doc.get("scope")!="ZIP_CENTRAL_DIRECTORY_ONLY_FULL_ARCHIVES_PREVIOUSLY_HASH_VERIFIED":
        raise Refusal("ARCHIVE_LAYOUT_SCOPE")
    roles={row.get("role"):row for row in doc.get("archives",[]) if isinstance(row,dict)}
    native=roles.get("native");probe=roles.get("probe")
    expected_native={"hosted-native-result-package.json","input-verification.json","hosted-native-result.tar.gz",
                     "driver-window.json","native-disk-preflight.json","hosted-sdk-headroom.json",
                     "source.tar.gz","source-response.json"}
    expected_probe={"hosted-native-result.tar.gz","hosted-native-result-package.json","input-verification.json",
                    "driver-window.json","native-disk-preflight.json","hosted-sdk-headroom.json","source-response.json"}
    for role,row,key,names in (("native",native,NATIVE_ZIP_KEY,expected_native),
                               ("probe",probe,PROBE_ARCHIVE_KEY,expected_probe)):
        entries=row.get("entries") if isinstance(row,dict) else None
        if (row is None or row.get("key")!=key or not isinstance(entries,list)
                or {x.get("path") for x in entries if isinstance(x,dict)}!=names or len(entries)!=len(names)):
            raise Refusal("ARCHIVE_LAYOUT_BINDING:"+role)
    return roles

def validate_zip_layout(zf:zipfile.ZipFile,entries,role):
    infos=zf.infolist()
    if len(infos)!=len(entries):raise Refusal("ZIP_LAYOUT_ENTRY_COUNT:"+role)
    safe_zip_names(zf)
    for info,row in zip(infos,entries):
        if not isinstance(row,dict):raise Refusal("ZIP_LAYOUT_ROW:"+role)
        actual_mode=(info.external_attr>>16)&0xffff
        if info.filename!=row.get("path"):
            raise Refusal("ZIP_LAYOUT_NAME:"+role)
        if (info.file_size,info.compress_size,actual_mode,format(info.CRC,"08x"))!=(
                row.get("bytes"),row.get("compressed_bytes"),row.get("mode"),row.get("crc32")):
            raise Refusal("ZIP_LAYOUT_METADATA:"+role)
        if info.flag_bits&1:raise Refusal("ZIP_LAYOUT_ENCRYPTED:"+role)
    return {info.filename:info for info in infos}

def _read_native_tar(tar_path:Path,root:Path,helper_ref:dict,launcher_ref:dict):
    targets={HELPER_MEMBER:(helper_ref,HELPER_REL),LAUNCHER_MEMBER:(launcher_ref,LAUNCHER_REL)}
    selected={};seen=set();ledger=hashlib.sha256();regular=0;expanded=0;members=0
    with tarfile.open(tar_path,"r:gz") as tf:
        for member in tf:
            members+=1
            if members>4096:raise Refusal("NATIVE_TAR_MEMBER_CAP")
            name=member.name[:-1] if member.isdir() and member.name.endswith("/") else member.name
            if not isinstance(name,str) or not name or "\\" in name or name.startswith("/"):
                raise Refusal("NATIVE_TAR_PATH")
            parts=name.split("/")
            if any(part in ("",".","..") for part in parts) or parts[0]!="native-output":
                raise Refusal("NATIVE_TAR_PATH")
            if name in seen:raise Refusal("NATIVE_TAR_DUPLICATE")
            seen.add(name)
            if member.isdir():
                continue
            if not member.isfile():raise Refusal("NATIVE_TAR_NONREGULAR")
            regular+=1;expanded+=member.size
            if regular>NATIVE_TAR_FILE_COUNT or expanded>NATIVE_TAR_EXPANDED_BYTES:
                raise Refusal("NATIVE_TAR_EXPANSION")
            stream=tf.extractfile(member)
            if stream is None:raise Refusal("NATIVE_TAR_UNREADABLE")
            h=hashlib.sha256();n=0;capture=bytearray() if name in targets else None
            with stream:
                for block in iter(lambda:stream.read(CHUNK),b""):
                    n+=len(block)
                    if n>member.size:raise Refusal("NATIVE_TAR_MEMBER_OVERFLOW")
                    h.update(block)
                    if capture is not None:capture.extend(block)
            if n!=member.size:raise Refusal("NATIVE_TAR_MEMBER_LENGTH")
            digest=h.hexdigest()
            row={"path":name,"bytes":n,"sha256":digest,"mode":member.mode}
            ledger.update((json.dumps(row,sort_keys=True,separators=(",",":"))+"\n").encode())
            if name in targets:
                ref,_=targets[name]
                if (n,digest,member.mode)!=(ref["bytes"],ref["sha256"],ref["mode"]):
                    raise Refusal("NATIVE_TAR_TARGET_IDENTITY")
                selected[name]=bytes(capture)
    if (regular,expanded,ledger.hexdigest())!=(NATIVE_TAR_FILE_COUNT,NATIVE_TAR_EXPANDED_BYTES,NATIVE_TAR_LEDGER_SHA):
        raise Refusal("NATIVE_TAR_INTEGRITY")
    if set(selected)!=set(targets):raise Refusal("NATIVE_TAR_TARGET_MISSING")
    staged={}
    for name,(ref,relative) in targets.items():
        dest=ensure_parent(root,relative)
        with io.BytesIO(selected[name]) as stream:
            _write_stream(stream,dest,ref["sha256"],ref["bytes"],ref["mode"])
        check_elf_x86_64(dest)
        staged[name]=digest_file(dest)
    return {"status":"NATIVE_ELFS_STAGED_FROM_VERIFIED_NESTED_TAR","tar_sha256":NATIVE_TAR_SHA,
            "tar_bytes":NATIVE_TAR_BYTES,"regular_members":regular,"expanded_member_bytes":expanded,
            "ordered_member_ledger_sha256":ledger.hexdigest(),"staged":staged}

def extract_reviewed_native_members(zf:zipfile.ZipFile,root:Path,helper_ref:dict,launcher_ref:dict):
    roles=read_archive_layout();entries=roles["native"]["entries"]
    found=validate_zip_layout(zf,entries,"native")
    package_info=found.get("hosted-native-result-package.json")
    tar_info=found.get("hosted-native-result.tar.gz")
    if package_info is None or tar_info is None:raise Refusal("NATIVE_ZIP_REQUIRED_MEMBER")
    with zf.open(package_info,"r") as stream:
        raw=stream.read(64*1024+1)
    if len(raw)>64*1024:raise Refusal("NATIVE_PACKAGE_RECEIPT_SIZE")
    try:package=json.loads(raw)
    except Exception as exc:raise Refusal("NATIVE_PACKAGE_RECEIPT_JSON") from exc
    nested=package.get("archive",{}) if isinstance(package,dict) else {}
    if (package.get("status")!="PACKAGED" or package.get("lambda_invoked") is not False
            or nested.get("sha256")!=NATIVE_TAR_SHA or nested.get("bytes")!=NATIVE_TAR_BYTES
            or tar_info.file_size!=NATIVE_TAR_BYTES):
        raise Refusal("NATIVE_PACKAGE_RECEIPT_BINDING")
    with tempfile.TemporaryDirectory(prefix="phaseb-native-tar-") as temp:
        tar_path=Path(temp)/"hosted-native-result.tar.gz"
        h=hashlib.sha256();n=0
        with zf.open(tar_info,"r") as source,tar_path.open("xb") as target:
            for block in iter(lambda:source.read(CHUNK),b""):
                n+=len(block)
                if n>NATIVE_TAR_BYTES:raise Refusal("NATIVE_TAR_COPY_OVERFLOW")
                h.update(block);target.write(block)
            target.flush();os.fsync(target.fileno())
        if (n,h.hexdigest())!=(NATIVE_TAR_BYTES,NATIVE_TAR_SHA):
            raise Refusal("NATIVE_TAR_ARCHIVE_IDENTITY")
        result=_read_native_tar(tar_path,root,helper_ref,launcher_ref)
    return result

def extract_native_zip(zip_path:Path,root:Path,helper_ref:dict,launcher_ref:dict):
    if digest_file(zip_path)[:2]!=(NATIVE_ZIP_SHA,NATIVE_ZIP_BYTES):raise Refusal("NATIVE_ZIP_IDENTITY")
    with zipfile.ZipFile(zip_path,"r") as zf:
        return extract_reviewed_native_members(zf,root,helper_ref,launcher_ref)

def copy_input(src:Path,root:Path,ref:dict):
    actual=digest_file(src)
    if actual[0]!=ref["sha256"] or actual[1]!=ref["bytes"]:raise Refusal("INPUT_ARTIFACT_IDENTITY")
    dest=ensure_parent(root,ref["path"])
    with src.open("rb") as stream:_write_stream(stream,dest,ref["sha256"],ref["bytes"],ref["mode"])

def check_elf_x86_64(path:Path):
    with Path(path).open("rb") as f:h=f.read(64)
    if len(h)!=64 or h[:4]!=b"\x7fELF" or h[4]!=2 or h[5]!=1 or int.from_bytes(h[18:20],"little")!=62:
        raise Refusal("PROBE_ELF_X86_64")



def safe_repo_target(root:Path,rel:str):
    q=safe_rel(rel);cursor=root
    for part in q.parts[:-1]:
        cursor=cursor/part
        if cursor.exists() or cursor.is_symlink():
            st=cursor.lstat()
            if stat.S_ISLNK(st.st_mode) or not stat.S_ISDIR(st.st_mode):raise Refusal("SOURCE_PARENT_UNSAFE")
        else:cursor.mkdir(mode=0o755)
    try:cursor.resolve(strict=True).relative_to(root.resolve(strict=True))
    except ValueError as e:raise Refusal("SOURCE_OUTSIDE_ROOT") from e
    dest=cursor/q.parts[-1]
    if dest.is_symlink():raise Refusal("SOURCE_DEST_SYMLINK")
    if dest.exists() and not stat.S_ISREG(dest.lstat().st_mode):raise Refusal("SOURCE_DEST_NOT_REGULAR")
    return dest


def copy_reviewed_tree_file(src:Path,dest:Path,digest:str,size:int,mode:int):
    actual=digest_file(src)
    if actual!=(digest,size,mode):raise Refusal("TREE_SOURCE_IDENTITY:"+src.name)
    if dest.exists() and digest_file(dest)==(digest,size,mode):return
    tmp=dest.with_name("."+dest.name+".phaseb-copy")
    if tmp.exists() or tmp.is_symlink():raise Refusal("TREE_TEMP_EXISTS")
    h=hashlib.sha256();n=0
    fd=os.open(tmp,os.O_WRONLY|os.O_CREAT|os.O_EXCL|getattr(os,"O_NOFOLLOW",0),0o600)
    try:
        with src.open("rb") as inp,os.fdopen(fd,"wb",closefd=False) as out:
            for block in iter(lambda:inp.read(CHUNK),b""):
                n+=len(block)
                if n>size:raise Refusal("TREE_COPY_OVERFLOW")
                h.update(block);out.write(block)
            out.flush();os.fsync(out.fileno())
        if (n,h.hexdigest())!=(size,digest):raise Refusal("TREE_COPY_HASH")
        os.fchmod(fd,mode)
    except Exception:
        os.close(fd);tmp.unlink(missing_ok=True);raise
    os.close(fd);os.replace(tmp,dest)
    dfd=os.open(dest.parent,os.O_RDONLY)
    try:os.fsync(dfd)
    finally:os.close(dfd)
    if digest_file(dest)!=(digest,size,mode):raise Refusal("TREE_COPY_READBACK")


def stage_frozen_source(root:Path):
    manifest,raw=read_json(SOURCE_MANIFEST,SOURCE_MANIFEST_SHA,4*1024*1024)
    if manifest.get("schema")!="phase-b-source-snapshot-manifest-v3" or manifest.get("status")!="SOURCE_SNAPSHOT_HASHES_VERIFIED_V3":
        raise Refusal("SOURCE_SNAPSHOT_MANIFEST_STATUS")
    rows=manifest.get("files")
    if not isinstance(rows,list) or len(rows)!=26:raise Refusal("SOURCE_SNAPSHOT_ROW_COUNT")
    seen=set();checked=[]
    for row in rows:
        if not isinstance(row,dict):raise Refusal("SOURCE_SNAPSHOT_ROW")
        rel=row.get("path");size=row.get("bytes");digest=row.get("sha256");mode=row.get("mode")
        if not isinstance(rel,str) or rel in seen or type(size)is not int or type(mode)is not int or not isinstance(digest,str):
            raise Refusal("SOURCE_SNAPSHOT_ROW_FIELDS")
        seen.add(rel)
        src=safe_repo_target(SOURCE_ROOT,rel)
        if src.is_symlink() or not src.is_file():raise Refusal("SOURCE_SNAPSHOT_INPUT_MISSING")
        dest=safe_repo_target(root,rel)
        copy_reviewed_tree_file(src,dest,digest,size,mode)
        checked.append({"path":rel,"bytes":size,"sha256":digest,"mode":mode})
    return {"count":len(checked),"files":checked,"manifest_sha256":hashlib.sha256(raw).hexdigest()}


def extract_overlay_archive(archive_path:Path,root:Path):
    archive_path=Path(archive_path)
    if digest_file(archive_path)[:2]!=(OVERLAY_ARCHIVE_SHA,OVERLAY_ARCHIVE_BYTES):
        raise Refusal("OVERLAY_ARCHIVE_IDENTITY")
    normalized,normalized_raw=read_json(OVERLAY_NORMALIZED,OVERLAY_NORMALIZED_SHA,4*1024*1024)
    files=normalized.get("files");directories=normalized.get("directories")
    if not isinstance(files,list) or len(files)!=OVERLAY_FILE_COUNT or not isinstance(directories,list) or len(directories)!=OVERLAY_ARCHIVE_DIR_COUNT:
        raise Refusal("OVERLAY_NORMALIZED_ROWS")
    expected_files={}
    expected_dirs={}
    for row in files:
        if not isinstance(row,dict) or row.get("type")!="file":raise Refusal("OVERLAY_NORMALIZED_FILE_ROW")
        rel=row.get("path");size=row.get("bytes");digest=row.get("sha256");mode=row.get("mode")
        safe_rel(rel)
        if not isinstance(digest,str) or type(size)is not int or type(mode)is not int or rel in expected_files or rel in expected_dirs:
            raise Refusal("OVERLAY_NORMALIZED_FILE_FIELDS")
        expected_files[rel]=(digest,size,mode)
    for row in directories:
        if not isinstance(row,dict) or row.get("type")!="directory":raise Refusal("OVERLAY_NORMALIZED_DIRECTORY_ROW")
        rel=row.get("path");mode=row.get("mode")
        safe_rel(rel)
        if type(mode)is not int or rel in expected_files or rel in expected_dirs:raise Refusal("OVERLAY_NORMALIZED_DIRECTORY_FIELDS")
        expected_dirs[rel]=mode
    if (normalized.get("archive_root_maps_to")!="/var/lang"
            or normalized.get("original_manifest_sha256")!=OVERLAY_SHA
            or normalized.get("regular_file_bytes")!=OVERLAY_FULL_GET_BYTES):
        raise Refusal("OVERLAY_NORMALIZED_BINDING")
    original_manifest=OVERLAY_ORIGINAL
    if digest_file(original_manifest)[:2]!=(OVERLAY_SHA,156215):raise Refusal("OVERLAY_ORIGINAL_MANIFEST")
    stage_root=root/OVERLAY_STAGE_ROOT_REL
    if stage_root.exists() or stage_root.is_symlink():raise Refusal("OVERLAY_STAGE_EXISTS")
    ensure_parent(root,OVERLAY_STAGE_ROOT_REL+"/.anchor")
    seen_files=set();seen_dirs=set();seen_manifest=False;total=0;count=0
    with tarfile.open(archive_path,"r:gz") as tf:
        for member in tf:
            count+=1
            if count>1024:raise Refusal("OVERLAY_TAR_MEMBER_CAP")
            raw=member.name.rstrip("/") if member.isdir() else member.name
            rel=safe_rel(raw).as_posix()
            if member.isdir():
                if rel not in expected_dirs or rel in seen_dirs:raise Refusal("OVERLAY_TAR_UNEXPECTED_DIRECTORY")
                if stat.S_IMODE(member.mode)!=expected_dirs[rel]:raise Refusal("OVERLAY_TAR_DIRECTORY_MODE")
                target=ensure_parent(root,OVERLAY_STAGE_ROOT_REL+"/"+rel+"/.anchor").parent
                os.chmod(target,expected_dirs[rel]);seen_dirs.add(rel)
                continue
            if not member.isfile():raise Refusal("OVERLAY_TAR_NONREGULAR")
            total+=member.size
            if total>OVERLAY_FULL_GET_BYTES+156215:raise Refusal("OVERLAY_TAR_EXPANSION_CAP")
            if rel=="overlay-files.sha256.json":
                if seen_manifest or member.size!=156215 or stat.S_IMODE(member.mode)!=0o644:
                    raise Refusal("OVERLAY_TAR_ORIGINAL_MANIFEST_METADATA")
                dest=ensure_parent(root,OVERLAY_MANIFEST_REL)
                stream=tf.extractfile(member)
                if stream is None:raise Refusal("OVERLAY_TAR_ORIGINAL_MANIFEST_UNREADABLE")
                with stream:_write_stream(stream,dest,OVERLAY_SHA,156215,0o644)
                seen_manifest=True
                continue
            row=expected_files.get(rel)
            if row is None or rel in seen_files:raise Refusal("OVERLAY_TAR_UNEXPECTED_FILE")
            digest,size,mode=row
            if (member.size,stat.S_IMODE(member.mode))!=(size,mode):raise Refusal("OVERLAY_TAR_FILE_METADATA")
            dest=ensure_parent(root,OVERLAY_STAGE_ROOT_REL+"/"+rel)
            stream=tf.extractfile(member)
            if stream is None:raise Refusal("OVERLAY_TAR_FILE_UNREADABLE")
            with stream:_write_stream(stream,dest,digest,size,mode)
            seen_files.add(rel)
    if seen_files!=set(expected_files) or seen_dirs!=set(expected_dirs) or not seen_manifest:
        raise Refusal("OVERLAY_TAR_INCOMPLETE_TREE")
    if total!=OVERLAY_FULL_GET_BYTES+156215:raise Refusal("OVERLAY_TAR_TOTAL_BYTES")
    for rel,mode in expected_dirs.items():
        if stat.S_IMODE((stage_root/PurePosixPath(rel)).stat().st_mode)!=mode:
            raise Refusal("OVERLAY_STAGE_DIRECTORY_MODE")
    return {"status":"OVERLAY_TAR_STAGED_FULL_TREE_VERIFIED","archive_sha256":OVERLAY_ARCHIVE_SHA,
            "archive_bytes":OVERLAY_ARCHIVE_BYTES,"file_count":len(seen_files),
            "directory_count":len(seen_dirs),"file_bytes":OVERLAY_FULL_GET_BYTES,
            "original_manifest_sha256":OVERLAY_SHA,
            "normalized_manifest_sha256":hashlib.sha256(normalized_raw).hexdigest(),
            "stage_root":OVERLAY_STAGE_ROOT_REL}


def extract_probe_from_tar(tar_path:Path,root:Path,probe_ref:dict):
    tar_path=Path(tar_path);dest=ensure_parent(root,probe_ref["path"])
    seen=set();selected=None;total=0;count=0
    with tarfile.open(tar_path,"r:gz") as tf:
        for member in tf:
            count+=1
            if count>4096:raise Refusal("PROBE_TAR_MEMBER_CAP")
            rel=member.name.rstrip("/") if member.isdir() else member.name
            name=safe_rel(rel).as_posix()
            if name in seen:raise Refusal("PROBE_TAR_DUPLICATE")
            seen.add(name);total+=max(0,member.size)
            if total>512*1024*1024:raise Refusal("PROBE_TAR_EXPANSION_CAP")
            if member.isdir():continue
            if not member.isfile():raise Refusal("PROBE_TAR_NONREGULAR")
            if name==PROBE_MEMBER:
                if selected is not None:raise Refusal("PROBE_TAR_DUPLICATE_BINARY")
                if member.size!=probe_ref["bytes"]:raise Refusal("PROBE_TAR_BINARY_SIZE")
                selected=member
    if selected is None:raise Refusal("PROBE_TAR_BINARY_MISSING")
    with tarfile.open(tar_path,"r:gz") as tf:
        stream=tf.extractfile(selected)
        if stream is None:raise Refusal("PROBE_TAR_BINARY_UNREADABLE")
        with stream:_write_stream(stream,dest,probe_ref["sha256"],probe_ref["bytes"],probe_ref["mode"])
    check_elf_x86_64(dest)
    return digest_file(dest)


def extract_probe_archive(archive_path:Path,root:Path,probe_ref:dict):
    archive_path=Path(archive_path)
    if digest_file(archive_path)[:2]!=(PROBE_ARTIFACT_SHA,PROBE_ARTIFACT_BYTES):
        raise Refusal("PROBE_ARCHIVE_IDENTITY")
    with zipfile.ZipFile(archive_path,"r") as zf:
        roles=read_archive_layout()
        found=validate_zip_layout(zf,roles["probe"]["entries"],"probe")
        files=safe_zip_names(zf)
        if len(files)>128 or sum(info.file_size for info,_,_ in files)>64*1024*1024:
            raise Refusal("PROBE_ZIP_EXPANSION_CAP")
        matches=[info for info,name,_ in files if name=="hosted-native-result.tar.gz"]
        if len(matches)!=1:raise Refusal("PROBE_ZIP_RESULT_TARBALL")
        info=matches[0]
        if info.file_size>64*1024*1024:raise Refusal("PROBE_ZIP_RESULT_TARBALL_SIZE")
        with tempfile.TemporaryDirectory(prefix="phaseb-probe-") as temp:
            tar_path=Path(temp)/"hosted-native-result.tar.gz"
            h=hashlib.sha256();n=0
            with zf.open(info,"r") as source,tar_path.open("xb") as target:
                for block in iter(lambda:source.read(CHUNK),b""):
                    n+=len(block)
                    if n>64*1024*1024:raise Refusal("PROBE_TAR_COPY_CAP")
                    h.update(block);target.write(block)
                target.flush();os.fsync(target.fileno())
            if n!=info.file_size:raise Refusal("PROBE_TAR_COPY_SIZE")
            result=extract_probe_from_tar(tar_path,root,probe_ref)
    return result

def stage(args):
    root=Path(args.repo_root).resolve(strict=True)
    verify_native_control()
    review,candidate=validate_fixed_refs(root,args.input_review_sha256)
    helper=review["new_helper"];launcher=review["launcher"];probe=review["synthetic_probe_elf"];image=review["al2023_image_archive"]
    native=Path(args.native_zip);image_file=Path(args.image_archive)
    source_stage=stage_frozen_source(root)
    extract_native_zip(native,root,helper,launcher)
    copy_input(image_file,root,image)
    overlay_stage=extract_overlay_archive(Path(args.overlay_archive),root)
    probe_stage=extract_probe_archive(Path(args.probe_archive),root,probe)
    driver=import_file(DRIVER,"phase_b_driver_for_staging")
    result=driver.validate_reviewed_inputs(root,CANDIDATE,INPUT_REVIEW)
    return {"status":"PHASE_B_INPUTS_STAGED_AND_REVIEWED_PREFLIGHT_ONLY","input_review_sha256":args.input_review_sha256,
            "new_helper":result["new_helper"],"launcher":result["launcher"],"probe":result["synthetic_probe_elf"],
            "image":result["al2023_image_archive"],"overlay":result["python_overlay_manifest"],
            "source_snapshot":source_stage,"overlay_stage":overlay_stage,"probe_stage":probe_stage,
            "execution_performed":False,"query_performed":False,"cloud_calls_performed":False}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--repo-root",type=Path,required=True);p.add_argument("--input-review-sha256",required=True)
    p.add_argument("--check-review-only",action="store_true")
    p.add_argument("--native-zip",type=Path);p.add_argument("--image-archive",type=Path);p.add_argument("--probe-archive",type=Path);p.add_argument("--overlay-archive",type=Path)
    a=p.parse_args()
    try:
        root=Path(a.repo_root).resolve(strict=True);verify_native_control()
        if a.check_review_only:
            review,candidate=validate_fixed_refs(root,a.input_review_sha256)
            print(json.dumps({"status":"ROOT_INPUT_REVIEW_BINDINGS_VALID_PROBE_ONLY_PENDING_STAGE","probe_sha256":review["synthetic_probe_elf"]["sha256"],"execution_performed":False},sort_keys=True));return 0
        if not all((a.native_zip,a.image_archive,a.probe_archive,a.overlay_archive)):raise Refusal("STAGE_ARGUMENTS")
        result=stage(a);print(json.dumps(result,sort_keys=True));return 0
    except Exception as e:
        print(json.dumps({"status":"REFUSED","reason":type(e).__name__+":"+str(e)[:300],"execution_performed":False,"query_performed":False,"cloud_calls_performed":False},sort_keys=True));return 2

if __name__=="__main__":raise SystemExit(main())
