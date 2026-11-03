#!/usr/bin/env python3
"""Assemble the validated archive-identity category; never issue admission."""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import os
import re
import stat
import sys
import uuid
from pathlib import Path, PurePosixPath

ROOT = Path(__file__).resolve().parents[4]
HERE = Path(__file__).resolve().parent
VALIDATOR_REL = "evidence/qualification/repaired-instrument-linux-admission-v1/current-local-candidate-v1/validate_candidate.py"
BASE_CANDIDATE_REL = "evidence/qualification/repaired-instrument-linux-admission-v1/current-local-candidate-v1/candidate-input-partial-v2.json"
GLOBAL_MANIFEST_REL = "evidence/qualification/repaired-instrument-linux-admission-v1/source-build-archive-closure-v1/selected-source-build-manifest-v2/manifest.json"
CONTROL_MANIFEST_REL = "evidence/qualification/repaired-instrument-linux-admission-v1/current-local-candidate-v1/control-closure-v1/manifest-v3.json"
SOURCE_REVIEW_INDEX_REL = "evidence/qualification/selected-shard-archive-v1/reviews/8bf4d033d0d04757a9e8a9e6ff180378/index.json"
CONTROL_REVIEW_INDEX_REL = "evidence/qualification/selected-shard-archive-v1/reviews/control-7926465863764a50adea0cc81500d211/index.json"
PLAN_REL = "evidence/qualification/archive-resume-after-local-qualification-v1/plan-v1.json"
Q6_MAP_REL = "evidence/qualification/repaired-instrument-linux-admission-v1/evidence-collector-v1/q6-current-build-identity-map-v1.json"
EXPECTED_ACCOUNT_BUCKET = "harsh-lambda-full-v1-356764711652"
REQUIRED_RAW_ARCHIVE_IDS = {
    "q6-actual-bootstrap-run003", "on-warm20-run007", "off-warm20-run001",
    "on-fresh1-run001", "on-fresh2-run001", "off-fresh1-run001",
    "off-fresh2-run001", "failed-tracecap-run001", "tracecap-run002",
    "collector-sink-run001",
}
RAW_PLAN_RUN_IDS = {
    "off-warm20-run001": "off-warm20-run001",
    "on-fresh1-run001": "on-fresh1-run001",
    "on-fresh2-run001": "on-fresh2-run001",
    "off-fresh1-run001": "off-fresh1-run001",
    "off-fresh2-run001": "off-fresh2-run001",
    "failed-tracecap-run001": "failure-trace_cap-run001",
    "tracecap-run002": "failure-trace_cap-run002",
    "collector-sink-run001": "failure-collector_sink_failure-run001",
}
SELECTED_PREFIX = "campaigns/lambda-granular-v3-capture-r10/qualification/selected-shard-archive-v1/v1"
ON_WARM_INTENT = "evidence/qualification/warm-output-preservation-template-v1/intents/on-warm20-run007/e1b185e8c8aa45b58d4bb581ff4b34fe/manifest.json"
ON_WARM_REVIEW = "evidence/qualification/warm-output-preservation-template-v1/intents/on-warm20-run007/e1b185e8c8aa45b58d4bb581ff4b34fe/root-review.json"
ON_WARM_PROOF = "evidence/qualification/warm-output-preservation-template-v1/runs/on-warm20-run007/53038f75ef974044a20d6557db166305/remote-proof.json"
Q6_ARCHIVE = "evidence/qualification/repaired-instrument-linux-qualification-v1/actual-bootstrap-al2023-run003-output/al2023-full-bootstrap-5e2da099-79d2-48f7-9386-a2014a6ca93e.tar.gz"
Q6_PROOF = "evidence/qualification/repaired-instrument-linux-qualification-v1/actual-bootstrap-al2023-run003-output/s3-preservation-proof.json"
Q6_RECEIPT = "evidence/qualification/repaired-instrument-linux-qualification-v1/actual-bootstrap-al2023-run003-output/al2023-full-bootstrap-5e2da099-79d2-48f7-9386-a2014a6ca93e.receipt.json"
MAX_JSON = 64 * 1024 * 1024
MAX_DIRECT_RUNS = 128


class Refusal(RuntimeError):
    pass


def _safe(root: Path, rel: str) -> Path:
    p = PurePosixPath(rel)
    if not rel or p.is_absolute() or any(x in ("", ".", "..") for x in p.parts):
        raise Refusal("UNSAFE_PATH:" + str(rel))
    if any(x.casefold() in {"reserve", "sealed-reserve", "sealed_reserve"} for x in p.parts):
        raise Refusal("RESERVE_PATH_FORBIDDEN")
    base = root.resolve(strict=True); out = base
    for part in p.parts:
        out = out / part
        try: st = out.lstat()
        except OSError as exc: raise Refusal("MISSING_PATH:" + rel) from exc
        if stat.S_ISLNK(st.st_mode): raise Refusal("SYMLINK_PATH:" + rel)
    st = out.stat()
    if not stat.S_ISREG(st.st_mode) or st.st_nlink != 1 or not out.resolve(strict=True).is_relative_to(base):
        raise Refusal("NOT_PRIVATE_REGULAR_FILE:" + rel)
    return out


def _sha(path: Path) -> str:
    before = path.lstat()
    if not stat.S_ISREG(before.st_mode) or before.st_nlink != 1:
        raise Refusal("UNSAFE_FILE_FOR_HASH:" + str(path))
    digest = hashlib.sha256(); count = 0
    with path.open("rb") as stream:
        opened = os.fstat(stream.fileno())
        if (opened.st_dev, opened.st_ino, opened.st_size, opened.st_mtime_ns) != (before.st_dev, before.st_ino, before.st_size, before.st_mtime_ns):
            raise Refusal("FILE_CHANGED_BEFORE_HASH:" + str(path))
        while True:
            block = stream.read(1024 * 1024)
            if not block: break
            count += len(block); digest.update(block)
        after = os.fstat(stream.fileno())
    current = path.lstat()
    if count != before.st_size or (before.st_dev, before.st_ino, before.st_size, before.st_mtime_ns, before.st_ctime_ns) != (after.st_dev, after.st_ino, after.st_size, after.st_mtime_ns, after.st_ctime_ns) or (after.st_dev, after.st_ino, after.st_size, after.st_mtime_ns, after.st_ctime_ns) != (current.st_dev, current.st_ino, current.st_size, current.st_mtime_ns, current.st_ctime_ns):
        raise Refusal("FILE_CHANGED_DURING_HASH:" + str(path))
    return digest.hexdigest()


def _json(root: Path, rel: str) -> dict:
    path = _safe(root, rel)
    if path.stat().st_size > MAX_JSON: raise Refusal("JSON_SIZE_CAP:" + rel)
    try: value = json.loads(path.read_bytes())
    except (ValueError, OSError, UnicodeError) as exc: raise Refusal("INVALID_JSON:" + rel) from exc
    if not isinstance(value, dict): raise Refusal("JSON_OBJECT_REQUIRED:" + rel)
    return value


def _reserved_name(name: str) -> bool:
    return name.casefold() in {"reserve", "sealed-reserve", "sealed_reserve"}


def _safe_dir(root: Path, rel: str, *, missing_ok: bool = False) -> Path | None:
    parts = PurePosixPath(rel).parts if rel else ()
    if PurePosixPath(rel).is_absolute() or any(x in (".", "..") for x in parts) or any(_reserved_name(x) for x in parts):
        raise Refusal("UNSAFE_DIRECTORY_PATH:" + str(rel))
    base = root.resolve(strict=True)
    current = base
    for part in parts:
        current = current / part
        try:
            st = current.lstat()
        except FileNotFoundError:
            if missing_ok:
                return None
            raise Refusal("DIRECTORY_COMPONENT_MISSING:" + str(rel))
        if stat.S_ISLNK(st.st_mode) or not stat.S_ISDIR(st.st_mode):
            raise Refusal("DIRECTORY_COMPONENT_UNSAFE:" + str(rel))
        if not current.resolve(strict=True).is_relative_to(base):
            raise Refusal("DIRECTORY_ESCAPES_CAPTURE:" + str(rel))
    return current


def _new_output_path(root: Path, namespace_rel: str, output_rel: str) -> Path:
    p = PurePosixPath(output_rel)
    if (p.is_absolute() or any(x in ("", ".", "..") for x in p.parts) or
            any(_reserved_name(x) for x in p.parts) or not output_rel.startswith(namespace_rel + "/")):
        raise Refusal("OUTPUT_DIRECTORY_OUTSIDE_ASSEMBLER_NAMESPACE")
    parent_rel = PurePosixPath(*p.parts[:-1]).as_posix()
    parent = _safe_dir(root, parent_rel)
    out = parent / p.parts[-1]
    if out.exists() or out.is_symlink():
        raise Refusal("OUTPUT_DIRECTORY_MUST_BE_NEW")
    if not out.parent.resolve(strict=True).is_relative_to(root.resolve(strict=True)):
        raise Refusal("OUTPUT_DIRECTORY_ESCAPES_CAPTURE")
    return out


def _row(root: Path, rel: str) -> dict:
    path = _safe(root, rel)
    return {"path": rel, "bytes": path.stat().st_size, "sha256": _sha(path)}


def _load_validator(root: Path):
    path = _safe(root, VALIDATOR_REL)
    spec = importlib.util.spec_from_file_location("candidate_archive_validator", path)
    if spec is None or spec.loader is None: raise Refusal("VALIDATOR_IMPORT_FAILED")
    mod = importlib.util.module_from_spec(spec); spec.loader.exec_module(mod)
    return mod


def _proof_match(root: Path, proof_rel: str, *, bucket: str, key: str | None = None,
                 manifest_file_sha: str | None = None, review_sha: str | None = None,
                 scenario: str | None = None, run_id: str | None = None,
                 shard_index: int | None = None) -> bool:
    try:
        proof = _json(root, proof_rel)
    except Refusal:
        return False
    if proof.get("status") != "REMOTE_ARCHIVE_ALL_MEMBERS_AND_COMPRESSED_SHA_VERIFIED" or proof.get("range") != "FULL_GET" or proof.get("single_full_get") is not True:
        return False
    if proof.get("bucket") != bucket or (key is not None and proof.get("key") != key) or proof.get("source_retained") is not True:
        return False
    if manifest_file_sha is not None and proof.get("manifest_file_sha256") != manifest_file_sha:
        return False
    if review_sha is not None and proof.get("root_review_sha256") != review_sha:
        return False
    if scenario is not None and proof.get("scenario_id") != scenario:
        return False
    if run_id is not None and proof.get("run_id") != run_id:
        return False
    metadata = proof.get("proof_metadata", {})
    if shard_index is not None and metadata.get("shard_index") != shard_index:
        return False
    return True


def _find_one_proof(root: Path, runs_rel: str, *, bucket: str, key: str,
                    manifest_file_sha: str | None = None, review_sha: str | None = None,
                    scenario: str | None = None, run_id: str | None = None,
                    shard_index: int | None = None) -> str:
    parent = _safe_dir(root, runs_rel)
    try: children = sorted(parent.iterdir(), key=lambda p: p.name)
    except OSError as exc: raise Refusal("RUN_ROOT_READ_FAILED:" + runs_rel) from exc
    if len(children) > MAX_DIRECT_RUNS: raise Refusal("RUN_ROOT_ENTRY_CAP:" + runs_rel)
    matches=[]
    for child in children:
        if _reserved_name(child.name): continue
        if child.is_symlink() or not child.is_dir(): continue
        proof_rel=(PurePosixPath(runs_rel)/child.name/"remote-proof.json").as_posix()
        if _proof_match(root, proof_rel, bucket=bucket, key=key, manifest_file_sha=manifest_file_sha,
                        review_sha=review_sha, scenario=scenario, run_id=run_id, shard_index=shard_index):
            matches.append(proof_rel)
    if len(matches)!=1:
        raise Refusal(f"PROOF_CANDIDATE_COUNT:{runs_rel}:{len(matches)}")
    return matches[0]


def _matching_proofs(root: Path, runs_rel: str, *, bucket: str, key: str,
                     manifest_file_sha: str | None = None, review_sha: str | None = None,
                     shard_index: int | None = None) -> list[str]:
    parent=_safe_dir(root,runs_rel,missing_ok=True)
    if parent is None: return []
    children=sorted(parent.iterdir(),key=lambda p:p.name)
    if len(children)>MAX_DIRECT_RUNS: raise Refusal("RUN_ROOT_ENTRY_CAP:"+runs_rel)
    matches=[]
    for child in children:
        if _reserved_name(child.name) or child.is_symlink() or not child.is_dir(): continue
        proof_rel=(PurePosixPath(runs_rel)/child.name/"remote-proof.json").as_posix()
        if _proof_match(root,proof_rel,bucket=bucket,key=key,manifest_file_sha=manifest_file_sha,
            review_sha=review_sha,shard_index=shard_index): matches.append(proof_rel)
    return matches


def _selected_shards(root: Path, global_doc: dict, *, require_proofs: bool = True) -> list[dict]:
    index = _json(root, SOURCE_REVIEW_INDEX_REL)
    if index.get("status") != "ROOT_REVIEWED_36_SELECTED_SOURCE_SHARDS_NOT_UPLOADED" or index.get("cloud_called") is not False or index.get("source_removed") is not False:
        raise Refusal("SOURCE_SHARD_REVIEW_INDEX_STATE_MISMATCH")
    if index.get("manifest") != GLOBAL_MANIFEST_REL or index.get("manifest_sha256") != _sha(_safe(root, GLOBAL_MANIFEST_REL)):
        raise Refusal("SOURCE_SHARD_REVIEW_INDEX_MANIFEST_MISMATCH")
    jobs = index.get("jobs")
    shards = global_doc.get("shards")
    if not isinstance(jobs, list) or len(jobs) != 36 or not isinstance(shards, list) or len(shards) != 36:
        raise Refusal("SOURCE_SHARD_REVIEW_INDEX_COUNT")
    by_index = {x.get("shard_index"): x for x in jobs if isinstance(x, dict)}
    if set(by_index) != set(range(36)):
        raise Refusal("SOURCE_SHARD_REVIEW_INDEX_SET")
    descriptors=[]
    for shard in shards:
        i=shard["shard_index"]; job=by_index[i]
        review_rel=job["review"]
        review_row=_row(root,review_rel); review=_json(root,review_rel)
        expected_source_rel=(PurePosixPath(GLOBAL_MANIFEST_REL).parent/shard["source_rel"]).as_posix()
        global_manifest_sha=_sha(_safe(root,GLOBAL_MANIFEST_REL))
        if (review_row["sha256"]!=job.get("review_sha256") or review.get("status")!="ROOT_APPROVED_SELECTED_SHARD_ARCHIVE" or
            review.get("shard_index")!=i or review.get("shard_id")!=f"source-build-shard-{i:03d}" or
            review.get("global_manifest_file_sha256")!=global_manifest_sha or
            review.get("shard_manifest_sha256")!=_sha(_safe(root,expected_source_rel)) or
            review.get("destination_bucket")!=EXPECTED_ACCOUNT_BUCKET or review.get("destination_key")!=job.get("key")):
            raise Refusal(f"SOURCE_SHARD_REVIEW_BINDING:{i}")
        manifest_row=_row(root,expected_source_rel)
        if manifest_row["sha256"]!=shard["shard_manifest_sha256"] or manifest_row["bytes"]!=shard["shard_manifest_bytes"]:
            raise Refusal(f"SOURCE_SHARD_MANIFEST_IDENTITY:{i}")
        if job.get("file_count")!=shard.get("file_count") or job.get("source_bytes")!=shard.get("source_bytes"):
            raise Refusal(f"SOURCE_SHARD_COUNTS:{i}")
        runs_rel=f"evidence/qualification/selected-shard-archive-v1/runs/{review['shard_id']}"
        proof_paths=_matching_proofs(root,runs_rel,bucket=EXPECTED_ACCOUNT_BUCKET,key=job["key"],review_sha=review_row["sha256"],shard_index=i)
        if not require_proofs:
            descriptors.append({"shard_index":i,"proof_candidates":len(proof_paths),"proof_state":"ONE_MATCH" if len(proof_paths)==1 else "MISSING" if not proof_paths else "AMBIGUOUS"})
            continue
        if len(proof_paths)!=1: raise Refusal(f"PROOF_CANDIDATE_COUNT:{runs_rel}:{len(proof_paths)}")
        proof_rel=proof_paths[0]
        proof_doc=_json(root,proof_rel); meta=proof_doc.get("proof_metadata",{})
        if (meta.get("global_manifest_file_sha256")!=global_manifest_sha or
            meta.get("shard_manifest_sha256")!=manifest_row["sha256"] or
            meta.get("file_count")!=shard.get("file_count") or meta.get("source_bytes")!=shard.get("source_bytes")):
            raise Refusal(f"SOURCE_SHARD_REMOTE_MANIFEST_BINDING:{i}")
        descriptors.append({"shard_index":i,"source_rel":".","source_inventory":manifest_row,
            "remote_proof":_row(root,proof_rel),"root_review":review_row,
            "expected_bucket":EXPECTED_ACCOUNT_BUCKET,"expected_key":job["key"]})
    return descriptors


def _control_descriptor(root: Path, *, require_proof: bool = True) -> dict:
    index=_json(root,CONTROL_REVIEW_INDEX_REL)
    if index.get("status")!="ROOT_REVIEWED_CONTROL_METADATA_NOT_UPLOADED" or index.get("cloud_called") is not False or index.get("main_admission") is not False:
        raise Refusal("CONTROL_REVIEW_INDEX_STATE_MISMATCH")
    manifest_row=_row(root,CONTROL_MANIFEST_REL)
    if index.get("manifest")!=CONTROL_MANIFEST_REL or index.get("manifest_sha256")!=manifest_row["sha256"]:
        raise Refusal("CONTROL_REVIEW_INDEX_MANIFEST_MISMATCH")
    review_rel=index.get("review")
    if not isinstance(review_rel,str): raise Refusal("CONTROL_REVIEW_PATH_MISSING")
    review_row=_row(root,review_rel); review=_json(root,review_rel)
    key=index.get("destination_key")
    if (review_row["sha256"]!=index.get("review_sha256") or review.get("status")!="ROOT_APPROVED_SELECTED_SHARD_ARCHIVE" or
        review.get("shard_id")!="candidate-v2-control-metadata" or review.get("destination_bucket")!=EXPECTED_ACCOUNT_BUCKET or
        review.get("destination_key")!=key or review.get("manifest_file_sha256")!=manifest_row["sha256"]):
        raise Refusal("CONTROL_ROOT_REVIEW_BINDING_MISMATCH")
    runs_rel="evidence/qualification/selected-shard-archive-v1/runs/candidate-v2-control-metadata"
    proof_paths=_matching_proofs(root,runs_rel,bucket=EXPECTED_ACCOUNT_BUCKET,key=key,manifest_file_sha=manifest_row["sha256"],review_sha=review_row["sha256"])
    if not require_proof:
        return {"proof_candidates":len(proof_paths),"proof_state":"ONE_MATCH" if len(proof_paths)==1 else "MISSING" if not proof_paths else "AMBIGUOUS"}
    if len(proof_paths)!=1: raise Refusal(f"PROOF_CANDIDATE_COUNT:{runs_rel}:{len(proof_paths)}")
    proof_rel=proof_paths[0]
    return {"source_inventory":manifest_row,"remote_proof":_row(root,proof_rel),"root_review":review_row,
            "expected_bucket":EXPECTED_ACCOUNT_BUCKET,"expected_key":key}


def _archive_key_ok(key: str, prefix: str, scenario: str, run_id: str, manifest_sha: str) -> bool:
    pattern = re.escape(f"{prefix}/v1/{scenario}/{run_id}/") + r"[0-9a-f]{32}/" + re.escape(manifest_sha) + r"/output\.tar\.gz"
    return re.fullmatch(pattern, key) is not None


def _raw_archive_metadata(root: Path, job: dict) -> dict:
    manifest_rel=job.get("manifest"); review_rel=job.get("review")
    if not isinstance(manifest_rel,str) or not isinstance(review_rel,str): raise Refusal("RAW_ARCHIVE_PLAN_PATHS_MISSING")
    manifest_row=_row(root,manifest_rel); review_row=_row(root,review_rel)
    if manifest_row["sha256"]!=job.get("manifest_sha256") or review_row["sha256"]!=job.get("review_sha256"):
        raise Refusal("RAW_ARCHIVE_PLAN_HASH_MISMATCH:"+str(job.get("job")))
    manifest=_json(root,manifest_rel); review=_json(root,review_rel)
    scenario=manifest.get("scenario_id"); run_id=manifest.get("run_id")
    expected_run_id=RAW_PLAN_RUN_IDS.get(job.get("job"))
    if (not isinstance(scenario,str) or not isinstance(run_id,str) or run_id!=expected_run_id or
        review.get("run_id")!=run_id or review.get("scenario_id")!=scenario or
        review.get("status") not in ("ROOT_APPROVED_WARM_OUTPUT_PRESERVATION_SCOPE", "ROOT_APPROVED_FAILED_TRACE_CAP_OUTPUT_PRESERVATION", "ROOT_APPROVED_DIAGNOSTIC_FAULT_ARCHIVE") or
        not isinstance(review.get("manifest_sha256"),str) or len(review["manifest_sha256"])!=64):
        raise Refusal("RAW_ARCHIVE_PLAN_SCENARIO_BINDING:"+str(job.get("job")))
    prefix_rel=manifest_rel.split("/intents/",1)[0]
    if prefix_rel not in ("evidence/qualification/warm-output-preservation-template-v1",
                          "evidence/qualification/warm-failed-output-preservation-v1",
                          "evidence/qualification/fault-diagnostic-output-preservation-v1"):
        raise Refusal("RAW_ARCHIVE_NAMESPACE_NOT_ALLOWLISTED:"+prefix_rel)
    prefix=("campaigns/lambda-granular-v3-capture-r10/qualification/"+PurePosixPath(prefix_rel).name)
    # The regular warm writer keys by reviewed canonical manifest digest;
    # both diagnostic writers key by the manifest file digest. The proof still
    # carries and must match the root-reviewed digest in every namespace.
    key_manifest_sha=(review["manifest_sha256"] if prefix_rel=="evidence/qualification/warm-output-preservation-template-v1"
                     else manifest_row["sha256"])
    run_root=f"{prefix_rel}/runs/{run_id}"
    return {"job":job,"manifest_rel":manifest_rel,"review_rel":review_rel,"manifest_row":manifest_row,
        "review_row":review_row,"manifest":manifest,"review":review,"scenario":scenario,"run_id":run_id,
        "prefix_rel":prefix_rel,"prefix":prefix,"key_manifest_sha":key_manifest_sha,"run_root":run_root}


def _raw_archive(root: Path, job: dict, context: dict | None = None) -> dict:
    ctx=context or _raw_archive_metadata(root,job)
    manifest_rel=ctx["manifest_rel"];review_rel=ctx["review_rel"];manifest_row=ctx["manifest_row"]
    review_row=ctx["review_row"];manifest=ctx["manifest"];review=ctx["review"]
    scenario=ctx["scenario"];run_id=ctx["run_id"];prefix_rel=ctx["prefix_rel"]
    prefix=ctx["prefix"];key_manifest_sha=ctx["key_manifest_sha"];run_root=ctx["run_root"]
    proof_candidates=[]
    parent=_safe_dir(root,run_root,missing_ok=True)
    if parent is None: raise Refusal("RAW_ARCHIVE_RUN_ROOT_MISSING:"+run_root)
    children=sorted(parent.iterdir(),key=lambda p:p.name)
    if len(children)>MAX_DIRECT_RUNS: raise Refusal("RAW_ARCHIVE_RUN_ENTRY_CAP:"+run_root)
    for child in children:
        if _reserved_name(child.name): continue
        if child.is_symlink() or not child.is_dir(): continue
        proof_rel=(PurePosixPath(run_root)/child.name/"remote-proof.json").as_posix()
        try: proof=_json(root,proof_rel)
        except Refusal: continue
        key=proof.get("key")
        if (proof.get("status")=="REMOTE_ARCHIVE_ALL_MEMBERS_AND_COMPRESSED_SHA_VERIFIED" and
            proof.get("range")=="FULL_GET" and proof.get("single_full_get") is True and
            proof.get("bucket")==EXPECTED_ACCOUNT_BUCKET and proof.get("manifest_file_sha256")==manifest_row["sha256"] and
            proof.get("root_review_sha256")==review_row["sha256"] and proof.get("scenario_id")==scenario and
            proof.get("run_id")==run_id and proof.get("manifest_sha256")==review.get("manifest_sha256") and
            isinstance(key,str) and _archive_key_ok(key,prefix,scenario,run_id,key_manifest_sha)):
            proof_candidates.append((proof_rel,key))
    if len(proof_candidates)!=1: raise Refusal(f"RAW_ARCHIVE_PROOF_CANDIDATE_COUNT:{run_id}:{len(proof_candidates)}")
    proof_rel,key=proof_candidates[0]
    descriptor={"archive_id":job["job"],"method":"stream_full_get","source_inventory":manifest_row,
        "remote_proof":_row(root,proof_rel),"root_review":review_row,
        "expected_bucket":EXPECTED_ACCOUNT_BUCKET,"expected_key":key}
    # Bind an exact cache-restoration receipt when approved body offload occurred.
    reclaim_index=_find_reclaim(root,proof_rel,manifest_rel,review_rel)
    if reclaim_index:
        descriptor.update(reclaim_index)
    return descriptor


def _find_reclaim(root: Path, proof_rel: str, manifest_rel: str, review_rel: str) -> dict | None:
    proof_sha=_sha(_safe(root,proof_rel)); proof=_json(root,proof_rel)
    runroot="evidence/qualification/warm-output-preservation-template-v1/reclaim-runs"
    parent=_safe_dir(root,runroot,missing_ok=True)
    if parent is None: return None
    children=sorted(parent.iterdir(),key=lambda p:p.name)
    if len(children)>MAX_DIRECT_RUNS: raise Refusal("RECLAIM_RUN_ENTRY_CAP")
    matches=[]
    for child in children:
        if _reserved_name(child.name): continue
        if child.is_symlink() or not child.is_dir(): continue
        done_rel=(PurePosixPath(runroot)/child.name/"reclaim-done.json").as_posix()
        try: done=_json(root,done_rel)
        except Refusal: continue
        intent_rel=(PurePosixPath(runroot)/child.name/"reclaim-intent.json").as_posix()
        restore_rel=(PurePosixPath(runroot)/child.name/"restore-map.json").as_posix()
        review_rel_candidate=(PurePosixPath(manifest_rel).parent/"reclaim-review.json").as_posix()
        if not (root/review_rel_candidate).is_file(): continue
        intent=_json(root,intent_rel); restore=_json(root,restore_rel); reclaim_review=_json(root,review_rel_candidate)
        if (done.get("remote_proof_sha256")==proof_sha and done.get("archive_key")==proof.get("key") and
            intent.get("remote_proof_sha256")==proof_sha and intent.get("archive_key")==proof.get("key") and
            intent.get("reclaim_review_sha256")==_sha(_safe(root,review_rel_candidate)) and
            reclaim_review.get("status") in ("ROOT_APPROVED_EXACT_WARM_BODY_RECLAIM","ROOT_APPROVED_EXACT_CACHE_RECLAIM") and
            restore.get("archive_key")==proof.get("key") and restore.get("archive_sha256")==proof.get("sha256")):
            matches.append({"restore_map":_row(root,restore_rel),"offload_receipt":_row(root,done_rel),
                "offload_intent":_row(root,intent_rel),"offload_review":_row(root,review_rel_candidate)})
    if len(matches)>1: raise Refusal("AMBIGUOUS_RECLAIM_RECEIPTS:"+manifest_rel)
    return matches[0] if matches else None


def _raw_plan_metadata(root: Path) -> tuple[dict, list[dict], list[dict]]:
    plan=_json(root,PLAN_REL)
    expected=REQUIRED_RAW_ARCHIVE_IDS-{"q6-actual-bootstrap-run003","on-warm20-run007"}
    jobs=plan.get("jobs")
    if not isinstance(jobs,list) or {x.get("job") for x in jobs if isinstance(x,dict)}!=expected:
        raise Refusal("RAW_ARCHIVE_PLAN_JOB_SET_MISMATCH")
    if plan.get("lambda_deploy_or_dispatch_authorized") is not False or plan.get("reserve_access_authorized") is not False:
        raise Refusal("RAW_ARCHIVE_PLAN_SCOPE_INVALID")
    if {"q6-actual-bootstrap-run003", "on-warm20-run007", *[x.get("job") for x in jobs]} != REQUIRED_RAW_ARCHIVE_IDS:
        raise Refusal("RAW_ARCHIVE_SET_NOT_EXACT")
    metadata=[_raw_archive_metadata(root,x) for x in jobs]
    return plan,jobs,metadata


def _raw_archives(root: Path, raw_plan: tuple[dict,list[dict],list[dict]] | None = None) -> list[dict]:
    q6_map=_json(root,Q6_MAP_REL).get("trace_archive_evidence",{})
    q6={"archive_id":"q6-actual-bootstrap-run003","method":"native_full_object",
        "archive_file":_row(root,Q6_ARCHIVE),"remote_proof":_row(root,Q6_PROOF),"receipt":_row(root,Q6_RECEIPT),
        "expected_bucket":q6_map.get("s3_proof_bucket"),"expected_key":q6_map.get("s3_proof_key")}
    on_manifest=_row(root,ON_WARM_INTENT); on_review=_row(root,ON_WARM_REVIEW); on_proof=_row(root,ON_WARM_PROOF)
    op=_json(root,ON_WARM_PROOF); om=_json(root,ON_WARM_INTENT)
    onkey=op.get("key")
    warm_prefix="campaigns/lambda-granular-v3-capture-r10/qualification/warm-output-preservation-template-v1"
    on_review_doc=_json(root,ON_WARM_REVIEW)
    if (op.get("bucket")!=EXPECTED_ACCOUNT_BUCKET or on_review_doc.get("status")!="ROOT_APPROVED_WARM_OUTPUT_PRESERVATION_SCOPE" or
        op.get("manifest_sha256")!=on_review_doc.get("manifest_sha256") or not isinstance(onkey,str) or
        not _archive_key_ok(onkey,warm_prefix,om.get("scenario_id"),om.get("run_id"),on_review_doc.get("manifest_sha256"))):
        raise Refusal("ON_WARM_ARCHIVE_EXPECTED_KEY_MISMATCH")
    on={"archive_id":"on-warm20-run007","method":"stream_full_get","source_inventory":on_manifest,
        "remote_proof":on_proof,"root_review":on_review,"expected_bucket":EXPECTED_ACCOUNT_BUCKET,"expected_key":onkey}
    reclaim=_find_reclaim(root,ON_WARM_PROOF,ON_WARM_INTENT,ON_WARM_REVIEW)
    if reclaim: on.update(reclaim)
    _plan,jobs,metadata=raw_plan or _raw_plan_metadata(root)
    return [q6,on]+[_raw_archive(root,x,ctx) for x,ctx in zip(jobs,metadata)]


def preflight(root: Path) -> dict:
    """Validate archive inventories and count proofs without output writes."""
    global_row=_row(root,GLOBAL_MANIFEST_REL)
    if global_row["sha256"]!="81312af0e1125bbed24a68fa46eb2a84f6d36ca57dd47e6a763e43dee82fe056":
        raise Refusal("CURRENT_SOURCE_BUILD_GLOBAL_MANIFEST_CHANGED")
    global_doc=_json(root,GLOBAL_MANIFEST_REL)
    source_rows=_selected_shards(root,global_doc,require_proofs=False)
    control_row=_control_descriptor(root,require_proof=False)
    plan,jobs,contexts=_raw_plan_metadata(root)
    raw_rows=[]
    for ctx in contexts:
        run_root=ctx["run_root"]
        directory=_safe_dir(root,run_root,missing_ok=True)
        present=[]
        if directory is not None:
            for child in sorted(directory.iterdir(),key=lambda p:p.name):
                if _reserved_name(child.name) or child.is_symlink() or not child.is_dir(): continue
                proof_rel=(PurePosixPath(run_root)/child.name/"remote-proof.json").as_posix()
                if _proof_match(root,proof_rel,bucket=EXPECTED_ACCOUNT_BUCKET,review_sha=ctx["review_row"]["sha256"],
                    manifest_file_sha=ctx["manifest_row"]["sha256"],scenario=ctx["scenario"],run_id=ctx["run_id"]):
                    proof=_json(root,proof_rel)
                    if _archive_key_ok(proof.get("key",""),ctx["prefix"],ctx["scenario"],ctx["run_id"],ctx["key_manifest_sha"]):
                        present.append(proof_rel)
        raw_rows.append({"archive_id":ctx["job"]["job"],"scenario_id":ctx["scenario"],"run_id":ctx["run_id"],
            "manifest_sha256":ctx["manifest_row"]["sha256"],"root_review_sha256":ctx["review_row"]["sha256"],
            "proof_candidates":len(present),"proof_state":"ONE_MATCH" if len(present)==1 else "MISSING" if not present else "AMBIGUOUS"})
    source_missing=sum(x["proof_state"]=="MISSING" for x in source_rows)
    source_ambiguous=sum(x["proof_state"]=="AMBIGUOUS" for x in source_rows)
    return {"status":"ARCHIVE_METADATA_PREFLIGHT_COMPLETE_PROOFS_PENDING_OR_PRESENT",
        "source_shards_checked":len(source_rows),"source_shard_missing_proofs":source_missing,
        "source_shard_ambiguous_proofs":source_ambiguous,
        "control_proof_state":control_row["proof_state"],
        "plan_status":plan.get("status"),"raw_jobs_checked":len(raw_rows),"raw_jobs":raw_rows,
        "cloud_called":False,"candidate_written":False,"canonical_receipt_written":False,
        "main_campaign_admitted":False}


def _write_new(path: Path, raw: bytes) -> None:
    fd=os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL|getattr(os,"O_NOFOLLOW",0),0o600)
    with os.fdopen(fd,"wb") as stream:
        stream.write(raw);stream.flush();os.fsync(stream.fileno())


def _json_bytes(value) -> bytes:
    return (json.dumps(value,sort_keys=True,indent=2,allow_nan=False)+"\n").encode()


def assemble(root: Path, candidate_rel: str, output_dir_rel: str) -> dict:
    root=root.resolve(strict=True)
    raw_plan=_raw_plan_metadata(root)
    validator=_load_validator(root)
    candidate=_json(root,candidate_rel)
    if candidate.get("schema")!="current-local-candidate-input-v1": raise Refusal("CANDIDATE_SCHEMA_INVALID")
    if candidate.get("categories",{}).get("archive_identity",{}).get("reports") not in ([],None):
        raise Refusal("CANDIDATE_ARCHIVE_IDENTITY_ALREADY_POPULATED")
    global_row=_row(root,GLOBAL_MANIFEST_REL); global_doc=_json(root,GLOBAL_MANIFEST_REL)
    if global_row["sha256"]!="81312af0e1125bbed24a68fa46eb2a84f6d36ca57dd47e6a763e43dee82fe056":
        raise Refusal("CURRENT_SOURCE_BUILD_GLOBAL_MANIFEST_CHANGED")
    shard_descriptors=_selected_shards(root,global_doc)
    control=_control_descriptor(root)
    archives=_raw_archives(root,raw_plan)
    if len(shard_descriptors)!=36 or len(archives)!=10: raise Refusal("ARCHIVE_DESCRIPTOR_TOTAL_MISMATCH")
    closure={"schema":"current-local-archive-identity-closure-v1","status":"ARCHIVE_CLOSURE_EVIDENCE_ONLY_NOT_ADMISSION",
        "source_build":{"global_manifest":global_row,"shard_archives":shard_descriptors},
        "control_metadata_archive":control,"raw_archives":archives}
    namespace_rel=HERE.resolve().relative_to(root).as_posix()
    out=_new_output_path(root,namespace_rel,output_dir_rel)
    out_rel=PurePosixPath(output_dir_rel)
    closure_rel=(out_rel/"archive-identity-closure.json").as_posix()
    closure_path=out/"archive-identity-closure.json"
    candidate_rel_out=(out_rel/"candidate-input.json").as_posix()
    candidate_out={**candidate}
    candidate_out["categories"]={**candidate.get("categories",{})}
    candidate_out["categories"]["archive_identity"]={"reports":[{"path":closure_rel,"bytes":len(_json_bytes(closure)),"sha256":hashlib.sha256(_json_bytes(closure)).hexdigest()}]}
    out.mkdir(parents=True,exist_ok=False)
    _write_new(closure_path,_json_bytes(closure))
    _write_new(out/"candidate-input.json",_json_bytes(candidate_out))
    result=validator.validate(candidate_out,fixture_mode=False)
    _write_new(out/"validation-result.json",_json_bytes(result))
    dfd=os.open(out,os.O_RDONLY)
    try:os.fsync(dfd)
    finally:os.close(dfd)
    status=result.get("candidate_status")
    return {"status":status,"candidate_path":candidate_rel_out,
        "candidate_sha256":_sha(out/"candidate-input.json"),"closure_path":closure_rel,
        "closure_sha256":_sha(closure_path),"validation_result_path":(out_rel/"validation-result.json").as_posix(),
        "validation_result_sha256":_sha(out/"validation-result.json"),
        "source_shards":len(shard_descriptors),"raw_archives":len(archives),
        "canonical_receipt_written":False,"main_campaign_admitted":False,"cloud_called":False}


def main() -> int:
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--candidate",default=BASE_CANDIDATE_REL)
    parser.add_argument("--output-dir")
    parser.add_argument("--preflight",action="store_true",help="Check all fixed raw archive manifest/review bindings and report existing matching proof counts; write nothing.")
    args=parser.parse_args()
    preflight_mode=args.preflight
    try:
        if args.preflight:
            if args.output_dir: raise Refusal("PREFLIGHT_DOES_NOT_ACCEPT_OUTPUT_DIRECTORY")
            result=preflight(ROOT)
        else:
            if not args.output_dir: raise Refusal("OUTPUT_DIRECTORY_REQUIRED_FOR_ASSEMBLY")
            result=assemble(ROOT,args.candidate,args.output_dir)
    except (Refusal,OSError,ValueError,KeyError) as exc:
        print(json.dumps({"status":"REFUSED","reason":str(exc),"canonical_receipt_written":False,
                          "main_campaign_admitted":False,"cloud_called":False},sort_keys=True),file=sys.stderr)
        return 2
    print(json.dumps(result,sort_keys=True))
    return 0 if preflight_mode or result["status"]=="READY_FOR_INDEPENDENT_REVIEW_NOT_ISSUED" else 2


if __name__=="__main__":
    raise SystemExit(main())
