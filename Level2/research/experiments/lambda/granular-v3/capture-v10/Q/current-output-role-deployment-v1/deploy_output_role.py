"""Review-gated, two-function output-role deployment candidate.

The module has no AWS calls at import time. Read-only reconciliation is a
separate mode. Creation requires an exact root review and candidate reference;
each CreateFunction call gets a durable STARTED record before the single API
attempt. Ambiguous outcomes are never retried automatically.
"""
from __future__ import annotations

import argparse
import base64
import hashlib
import json
import os
import re
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

CAP = Path(__file__).resolve().parents[2]
OUT = "Q/current-output-role-deployment-v1"
CANDIDATE_REL = "Q/current-auxiliary-role-materializer-v1/prepared-v3/deployment-candidate-v1.json"
CANDIDATE_SHA = "c365719f1d49ac1de1f28a08ae78cdf331c0eb1364b56320fe3eecafc24327ff"
READONLY_PREFLIGHT_REL = "Q/current-output-role-live-preflight-v1/terminal.json"
MEMORIES = (1769, 10240)
MAX_INLINE_ZIP_BYTES = 50 * 1024 * 1024
READY_POLL_MAX_SECONDS = 60
READY_POLL_INTERVAL_SECONDS = 2
EXPECTED_PRINCIPAL_ARN = "arn:aws:iam::356764711652:user/harsh"
SHA_RE = re.compile(r"^[0-9a-f]{64}$")


class DeploymentRefusal(ValueError):
    pass


def _need(condition: bool, code: str) -> None:
    if not condition:
        raise DeploymentRefusal(code)


def _sha(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def _sha_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def _json_bytes(doc: dict) -> bytes:
    return (json.dumps(doc, sort_keys=True, indent=2) + "\n").encode()


def _safe_file(root: Path, rel: str) -> Path:
    p = Path(rel)
    _need(not p.is_absolute() and ".." not in p.parts and bool(p.parts), "REF_PATH_SCOPE")
    current = root
    for component in p.parts:
        current = current / component
        _need(not current.is_symlink(), "REF_PATH_SYMLINK")
    _need(current.is_file() and current.resolve().is_relative_to(root.resolve()), "REF_FILE_REQUIRED")
    return current


def _ref(root: Path, rel: str) -> dict:
    path = _safe_file(root, rel)
    return {"path": rel, "bytes": path.stat().st_size, "sha256": _sha_file(path)}


def _read_ref(root: Path, ref: dict, code: str) -> tuple[dict, dict]:
    _need(isinstance(ref, dict) and set(ref) == {"path", "bytes", "sha256"}, code + "_REF_FIELDS")
    _need(type(ref["bytes"]) is int and isinstance(ref["sha256"], str) and SHA_RE.fullmatch(ref["sha256"]),
          code + "_REF_TYPES")
    path = _safe_file(root, ref["path"])
    raw = path.read_bytes()
    _need(len(raw) == ref["bytes"] and _sha(raw) == ref["sha256"], code + "_REF_CHANGED")
    try:
        value = json.loads(raw)
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise DeploymentRefusal(code + "_JSON_INVALID") from exc
    _need(isinstance(value, dict), code + "_OBJECT_REQUIRED")
    return value, ref


def _write_new(path: Path, doc: dict) -> dict:
    path.parent.mkdir(parents=True, exist_ok=True)
    raw = _json_bytes(doc)
    with path.open("xb") as stream:
        stream.write(raw)
        stream.flush()
        os.fsync(stream.fileno())
    dirfd = os.open(path.parent, os.O_RDONLY)
    try:
        os.fsync(dirfd)
    finally:
        os.close(dirfd)
    return {"path": path.relative_to(CAP).as_posix(), "bytes": len(raw), "sha256": _sha(raw)}


def _inside_output_runs(path: Path) -> Path:
    candidate = path if path.is_absolute() else CAP / path
    try:
        relative = candidate.relative_to(CAP)
    except ValueError as exc:
        raise DeploymentRefusal("JOURNAL_PATH_SCOPE") from exc
    current = CAP
    for component in relative.parts:
        current = current / component
        _need(not current.is_symlink(), "JOURNAL_PATH_SYMLINK")
    _need(candidate.resolve().is_relative_to((CAP / OUT / "runs").resolve()), "JOURNAL_PATH_SCOPE")
    return candidate


def _arg_rel(path: Path) -> str:
    absolute = path if path.is_absolute() else CAP / path
    try:
        return absolute.relative_to(CAP).as_posix()
    except ValueError as exc:
        raise DeploymentRefusal("ARG_PATH_OUTSIDE_CAP") from exc


def load_candidate(root: Path, candidate_ref: dict) -> dict:
    _need(candidate_ref == _ref(root, CANDIDATE_REL), "CANDIDATE_REF_NOT_PINNED")
    _need(candidate_ref["sha256"] == CANDIDATE_SHA, "CANDIDATE_SHA_NOT_PINNED")
    candidate, _ = _read_ref(root, candidate_ref, "CANDIDATE")
    _need(candidate.get("schema") == "current-output-role-deployment-candidate-v1"
          and candidate.get("status") == "PREPARED_NOT_DEPLOYED_PENDING_REAL_READBACKS_AND_ROOT_REVIEW",
          "CANDIDATE_STATUS")
    _need(candidate.get("deployment_index_ref") is None
          and candidate.get("published_function_configuration_readbacks_ref") is None,
          "CANDIDATE_ALREADY_DEPLOYED")
    _need(candidate.get("claims", {}).get("aws_called") is False
          and candidate.get("claims", {}).get("function_created") is False
          and candidate.get("claims", {}).get("function_invoked") is False
          and candidate.get("claims", {}).get("campaign_admission") is False,
          "CANDIDATE_SCOPE_FLAGS")
    rows = candidate.get("function_candidates")
    _need(isinstance(rows, list) and [row.get("memory_mb") for row in rows] == list(MEMORIES),
          "CANDIDATE_FUNCTION_SET")
    return candidate


def _candidate_ref(root: Path) -> dict:
    return _ref(root, CANDIDATE_REL)


def _required_admission_refs(candidate: dict) -> list[dict]:
    """Actual evidence already pinned by the prepared candidate; no synthetic gate docs."""
    identity = candidate["output_worker_identity"]
    qualification = candidate["qualification_inputs"]
    refs = [
        {"purpose": "W12_LOCAL_FUNCTIONAL_EVIDENCE", "ref": qualification["combined_w12_ref"]},
        {"purpose": "T7_LOCAL_T01_RAW_AUDIT", "ref": qualification["t7_local_t01_audit_ref"]},
        {"purpose": "W_SOURCE_MANIFEST", "ref": identity["source_manifest_ref"]},
        {"purpose": "W_BUILD_MANIFEST", "ref": identity["build_manifest_ref"]},
        {"purpose": "W_SOURCE_ARCHIVE_REMOTE_READBACK", "ref": identity["source_closure_archive_ref"]["remote_full_get_proof_ref"]},
        {"purpose": "W_PACKAGE", "ref": identity["package_ref"]},
        {"purpose": "W_TELEMETRY_LAYER", "ref": identity["layer_ref"]},
        {"purpose": "OUTPUT_FIXTURE_CATALOG", "ref": identity["fixture_catalog_ref"]},
    ]
    return refs


def validate_review(root: Path, candidate_ref: dict, candidate: dict,
                    review_ref: dict, *, resume: bool = False,
                    reconciliation_ref: dict | None = None,
                    journal_path: str | None = None) -> dict:
    review, _ = _read_ref(root, review_ref, "CREATE_REVIEW")
    expected_status = ("ROOT_REVIEWED_RESUME_EXACT_OUTPUT_ROLE_CREATE" if resume else
                       "ROOT_REVIEWED_EXACT_TWO_OUTPUT_FUNCTION_CREATES")
    expected_schema = ("current-output-role-resume-review-v1" if resume else
                       "current-output-role-create-review-v1")
    _need(review.get("schema") == expected_schema and review.get("status") == expected_status,
          "ROOT_CREATE_REVIEW_REQUIRED")
    _need(review.get("reviewed_by") == "root" and review.get("candidate_ref") == candidate_ref,
          "ROOT_CREATE_REVIEW_BINDING")
    _need(review.get("account") == candidate["account"] and review.get("region") == candidate["region"]
          and review.get("profile") == candidate["profile"], "ROOT_CREATE_REVIEW_AWS_IDENTITY")
    function_names = [row["function_name"] for row in candidate["function_candidates"]]
    _need(review.get("function_names") == function_names
          and review.get("package_sha256") == candidate["output_worker_identity"]["package_ref"]["sha256"]
          and review.get("layer_arn") == candidate["main_identity"]["telemetry_layer_arn"]
          and review.get("layer_sha256") == candidate["output_worker_identity"]["layer_ref"]["sha256"]
          and review.get("source_manifest_ref") == candidate["output_worker_identity"]["source_manifest_ref"]
          and review.get("source_manifest_sha256") == candidate["output_worker_identity"]["source_manifest_ref"]["sha256"]
          and review.get("role_build_binding_ref") == candidate["output_worker_identity"]["role_build_binding_ref"]
          and review.get("role_build_binding_sha256") == candidate["output_worker_identity"]["role_build_binding_ref"]["sha256"]
          and review.get("main_identity") == candidate["main_identity"]
          and review.get("current_controller_source_identity") == candidate["current_controller_source_identity"]
          and review.get("deployment_tool_sha256") == _sha_file(Path(__file__).resolve())
          and review.get("journal_path") == journal_path,
          "ROOT_CREATE_REVIEW_SCOPE")
    _need(review.get("tags_by_function") == {
        row["function_name"]: _expected_tags(candidate, row["memory_mb"])
        for row in candidate["function_candidates"]}, "ROOT_CREATE_REVIEW_TAGS")
    _need(review.get("deployment_authorized") is True
          and review.get("function_creation_authorized") is True
          and review.get("function_invocation_authorized") is False
          and review.get("layer_publish_authorized") is False
          and review.get("update_or_delete_authorized") is False
          and review.get("event_source_authorized") is False
          and review.get("function_url_authorized") is False
          and review.get("provisioned_concurrency_authorized") is False,
          "ROOT_CREATE_REVIEW_FLAGS")
    _need(review.get("admission_evidence_refs") == _required_admission_refs(candidate),
          "ROOT_ADMISSION_EVIDENCE_REFS")
    for item in review["admission_evidence_refs"]:
        _verify_evidence_bytes(root, item["ref"])
    preflight_ref = review.get("read_only_preflight_ref")
    _need(preflight_ref == _ref(root, READONLY_PREFLIGHT_REL), "ROOT_PREFLIGHT_REF")
    preflight, _ = _read_ref(root, preflight_ref, "READONLY_PREFLIGHT")
    identity_ref = review.get("preflight_identity_ref")
    _need(identity_ref == _ref(root, "Q/current-output-role-live-preflight-v1/identity.json"),
          "ROOT_PREFLIGHT_IDENTITY_REF")
    preflight_identity, _ = _read_ref(root, identity_ref, "READONLY_PREFLIGHT_IDENTITY")
    _need(preflight_identity.get("Account") == candidate["account"]
          and preflight_identity.get("Arn") == EXPECTED_PRINCIPAL_ARN,
          "ROOT_PREFLIGHT_PRINCIPAL")
    expected_names = set(function_names)
    observed = preflight.get("functions")
    _need(preflight.get("schema") == "current-output-role-live-readonly-preflight-v1"
          and preflight.get("status") == "READONLY_PREFLIGHT_COMPLETE_NOT_DEPLOYMENT_AUTHORITY"
          and preflight.get("candidate_sha256") == candidate_ref["sha256"]
          and preflight.get("deployment_authorized") is False
          and preflight.get("aws_mutations") == 0 and preflight.get("lambda_invocations") == 0
          and isinstance(observed, list)
          and {row.get("name") for row in observed} == expected_names
          and all(row.get("state") == "CONFIRMED_ABSENT" for row in observed),
          "ROOT_PREFLIGHT_NOT_CLEAN")
    if resume:
        _need(reconciliation_ref is not None and review.get("reconciliation_ref") == reconciliation_ref,
              "ROOT_RESUME_RECONCILIATION_BINDING")
        reconciliation, _ = _read_ref(root, reconciliation_ref, "RECONCILIATION")
        _need(reconciliation.get("schema") == "current-output-role-readonly-reconciliation-v1"
              and reconciliation.get("candidate_ref") == candidate_ref
              and reconciliation.get("deployment_authorized") is False
              and reconciliation.get("lambda_invocations") == 0,
              "ROOT_RESUME_RECONCILIATION_INVALID")
    return review


def _verify_evidence_bytes(root: Path, ref: dict) -> bytes:
    _need(isinstance(ref, dict) and set(ref) in ({"path", "bytes", "sha256"}, {"path", "sha256"})
          and ("bytes" not in ref or type(ref.get("bytes")) is int)
          and isinstance(ref.get("sha256"), str)
          and SHA_RE.fullmatch(ref["sha256"]), "ADMISSION_EVIDENCE_REF_FIELDS")
    path = _safe_file(root, ref["path"])
    raw = path.read_bytes()
    _need(("bytes" not in ref or len(raw) == ref["bytes"])
          and _sha(raw) == ref["sha256"], "ADMISSION_EVIDENCE_REF_CHANGED")
    return raw


def _error_code(exc: Exception) -> str | None:
    response = getattr(exc, "response", None)
    if isinstance(response, dict):
        error = response.get("Error")
        if isinstance(error, dict) and isinstance(error.get("Code"), str):
            return error["Code"]
    return None


def _assert_live_account_and_layer(sts, client, candidate: dict) -> dict:
    identity = sts.get_caller_identity()
    _need(identity.get("Account") == candidate["account"]
          and identity.get("Arn") == EXPECTED_PRINCIPAL_ARN, "FRESH_ACCOUNT_OR_PRINCIPAL_MISMATCH")
    _need(getattr(getattr(client, "meta", None), "region_name", candidate["region"]) == candidate["region"],
          "FRESH_LAMBDA_REGION_MISMATCH")
    layer_arn = candidate["main_identity"]["telemetry_layer_arn"]
    layer = client.get_layer_version_by_arn(Arn=layer_arn)
    expected_layer = candidate["output_worker_identity"]["layer_ref"]["sha256"]
    expected_layer_code_sha = base64.b64encode(bytes.fromhex(expected_layer)).decode()
    _need(layer.get("LayerVersionArn") == layer_arn
          and layer.get("Content", {}).get("CodeSha256") == expected_layer_code_sha
          and "provided.al2023" in layer.get("CompatibleRuntimes", [])
          and "x86_64" in layer.get("CompatibleArchitectures", []),
          "FRESH_LAYER_IDENTITY_MISMATCH")
    # Only a narrow summary is retained; the layer response contains a signed URL.
    return {"account": identity["Account"], "layer_arn": layer_arn,
            "layer_code_sha256": expected_layer, "runtime": "provided.al2023",
            "architecture": "x86_64", "principal_arn": identity["Arn"],
            "checked_utc": datetime.now(timezone.utc).isoformat()}


def _name_absent(client, name: str) -> bool:
    try:
        client.get_function_configuration(FunctionName=name)
    except Exception as exc:
        if _error_code(exc) == "ResourceNotFoundException":
            return True
        raise DeploymentRefusal("FUNCTION_ABSENCE_CHECK_FAILED:" + str(_error_code(exc) or type(exc).__name__)) from exc
    return False


def _expected_config(candidate: dict, memory: int) -> tuple[dict, dict]:
    row = next(item for item in candidate["function_candidates"] if item["memory_mb"] == memory)
    config = row["configuration_template"]
    return row, config


def _configuration_matches(configuration: dict, candidate: dict, memory: int, version: str | None = None) -> bool:
    row, expected = _expected_config(candidate, memory)
    package_sha = candidate["output_worker_identity"]["package_ref"]["sha256"]
    code_sha = base64.b64encode(bytes.fromhex(package_sha)).decode()
    actual_layers = configuration.get("Layers")
    if not isinstance(actual_layers, list) or not all(isinstance(x, dict) and isinstance(x.get("Arn"), str)
                                                      for x in actual_layers):
        return False
    actual = dict(configuration)
    actual["Layers"] = [x["Arn"] for x in actual_layers]
    required = ("FunctionName", "Runtime", "Role", "Handler", "Timeout", "MemorySize",
                "Architectures", "EphemeralStorage", "Environment", "Layers")
    return (all(actual.get(k) == expected.get(k) for k in required)
            and configuration.get("CodeSha256") == code_sha
            and configuration.get("FunctionName") == row["function_name"]
            and (version is None or configuration.get("Version") == version)
            and configuration.get("State") in (None, "Active")
            and configuration.get("LastUpdateStatus") in (None, "Successful"))


def _expected_tags(candidate: dict, memory: int) -> dict:
    row, _ = _expected_config(candidate, memory)
    return {**row["ownership_tags"], "Name": row["function_name"],
            "Project": "EdinburghLambdaGranularV3", "Owner": "harsh"}


def _function_arn(candidate: dict, name: str) -> str:
    return f"arn:aws:lambda:{candidate['region']}:{candidate['account']}:function:{name}"


def _create_request(candidate: dict, memory: int, package_raw: bytes) -> dict:
    row, config = _expected_config(candidate, memory)
    return {**config, "Code": {"ZipFile": package_raw}, "Publish": True,
            "Tags": _expected_tags(candidate, memory)}


def reconcile_readonly(client, candidate: dict, candidate_ref: dict) -> dict:
    """Inspect only the two exact names, published versions, configs, and tags."""
    states = []
    for memory in MEMORIES:
        row, _ = _expected_config(candidate, memory)
        name = row["function_name"]
        try:
            response = client.list_versions_by_function(FunctionName=name, MaxItems=50)
        except Exception as exc:
            if _error_code(exc) == "ResourceNotFoundException":
                states.append({"memory_mb": memory, "function_name": name, "state": "CONFIRMED_ABSENT"})
                continue
            raise DeploymentRefusal("READONLY_RECONCILIATION_FAILED:" + str(_error_code(exc) or type(exc).__name__)) from exc
        _need(not response.get("NextMarker"), "READONLY_RECONCILIATION_VERSION_LIST_TRUNCATED")
        matches = []
        for version_row in response.get("Versions", []):
            version = version_row.get("Version")
            if not isinstance(version, str) or not version.isdigit() or int(version) < 1:
                continue
            if not _configuration_matches(version_row, candidate, memory, version):
                continue
            tags_response = client.list_tags(Resource=_function_arn(candidate, name))
            tags = tags_response.get("Tags")
            if tags == _expected_tags(candidate, memory):
                matches.append({"version": version, "configuration": version_row, "tags": tags})
        _need(len(matches) <= 1, "READONLY_RECONCILIATION_MULTIPLE_MATCHES")
        if matches:
            matched = matches[0]
            states.append({"memory_mb": memory, "function_name": name, "state": "MATCHED_PUBLISHED_VERSION",
                           "version": matched["version"], "configuration": matched["configuration"],
                           "tags": matched["tags"]})
        else:
            # A name exists, but its code/config/tags do not match. Never take it over.
            states.append({"memory_mb": memory, "function_name": name, "state": "PRESENT_MISMATCH"})
    return {"schema": "current-output-role-readonly-reconciliation-v1",
            "status": "READ_ONLY_NAMES_AND_PUBLISHED_CONFIGURATIONS_INSPECTED",
            "candidate_ref": candidate_ref, "functions": states,
            "deployment_authorized": False, "lambda_invocations": 0,
            "aws_mutations": 0, "observed_utc": datetime.now(timezone.utc).isoformat()}


def _write_started(journal_dir: Path, candidate_ref: dict, review_ref: dict,
                   function: dict, *, action: str, attempt: int) -> Path:
    record = {"schema": "current-output-role-create-mutation-started-v1",
              "status": "STARTED_BEFORE_SINGLE_CREATE_FUNCTION_API_ATTEMPT",
              "candidate_ref": candidate_ref, "root_review_ref": review_ref,
              "function_name": function["function_name"], "memory_mb": function["memory_mb"],
              "attempt": attempt, "api_operation": "CreateFunction", "publish": True,
              "package_sha256": function["package_sha256"],
              "configuration_sha256": _sha(_json_bytes(function["configuration"])),
              "tags_sha256": _sha(_json_bytes(function["tags"])),
              "started_utc": datetime.now(timezone.utc).isoformat(),
              "retry_authorized": False, "lambda_invocation_authorized": False}
    path = journal_dir / f"create-m{function['memory_mb']}-attempt-{attempt}-started.json"
    _write_new(path, record)
    return path


def _record_terminal(path: Path, record: dict) -> None:
    terminal = path.with_name(path.name.replace("-started.json", "-terminal.json"))
    _write_new(terminal, record)


def _validate_resume_journal(journal_dir: Path, candidate_ref: dict) -> None:
    started = list(journal_dir.glob("create-m*-attempt-*-started.json"))
    _need(bool(started), "RESUME_WITHOUT_PRIOR_CREATE_INTENT")
    completed = {p.name.replace("-terminal.json", "-started.json") for p in
                 journal_dir.glob("create-m*-attempt-*-terminal.json")}
    _need(any(path.name in completed for path in started), "RESUME_WITHOUT_PRIOR_CREATE_OUTCOME")
    for path in started:
        try:
            record = json.loads(path.read_bytes())
        except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise DeploymentRefusal("RESUME_PRIOR_INTENT_INVALID") from exc
        _need(record.get("schema") == "current-output-role-create-mutation-started-v1"
              and record.get("candidate_ref") == candidate_ref
              and record.get("publish") is True
              and record.get("lambda_invocation_authorized") is False,
              "RESUME_PRIOR_INTENT_BINDING")


def _read_published_configuration(client, candidate: dict, memory: int, version: str, *,
                                  readiness_poll: bool = False, journal_dir: Path | None = None,
                                  attempt: int = 1) -> dict:
    row, _ = _expected_config(candidate, memory)
    observations = []
    started = time.monotonic()
    poll_number = 0
    while True:
        poll_number += 1
        try:
            config = client.get_function_configuration(FunctionName=row["function_name"], Qualifier=version)
        except Exception as exc:
            observation = {"poll": poll_number, "error_class": type(exc).__name__,
                           "error_code": _error_code(exc), "observed_utc": datetime.now(timezone.utc).isoformat()}
            observations.append(observation)
            if journal_dir is not None and readiness_poll:
                _write_new(journal_dir / f"readback-poll-m{memory}-attempt-{attempt}-{poll_number:02}.json", observation)
            if not readiness_poll or _error_code(exc) != "ResourceNotFoundException":
                raise
            if time.monotonic() - started >= READY_POLL_MAX_SECONDS:
                _write_new(journal_dir / f"readiness-m{memory}-attempt-{attempt}-terminal.json", {
                    "status": "PUBLISHED_READBACK_NOT_VISIBLE_WITHIN_BOUND",
                    "observations": observations, "poll_count": poll_number,
                    "lambda_invocation_count": 0})
                raise DeploymentRefusal("PUBLISHED_READBACK_NOT_VISIBLE_WITHIN_BOUND") from exc
            time.sleep(READY_POLL_INTERVAL_SECONDS)
            continue
        observation = {"poll": poll_number, "configuration": config,
                       "observed_utc": datetime.now(timezone.utc).isoformat()}
        observations.append(observation)
        if journal_dir is not None and readiness_poll:
            _write_new(journal_dir / f"readback-poll-m{memory}-attempt-{attempt}-{poll_number:02}.json", observation)
        state, update = config.get("State"), config.get("LastUpdateStatus")
        if state in (None, "Active") and update in (None, "Successful"):
            _need(_configuration_matches(config, candidate, memory, version), "PUBLISHED_CONFIGURATION_MISMATCH")
            break
        _need(readiness_poll and state in ("Pending", "Creating")
              or readiness_poll and update in ("InProgress", "Pending"),
              "PUBLISHED_FUNCTION_FAILED_OR_UNEXPECTED_STATE")
        if time.monotonic() - started >= READY_POLL_MAX_SECONDS:
            _write_new(journal_dir / f"readiness-m{memory}-attempt-{attempt}-terminal.json", {
                "status": "PUBLISHED_FUNCTION_NOT_ACTIVE_WITHIN_BOUND",
                "observations": observations, "poll_count": poll_number,
                "lambda_invocation_count": 0})
            raise DeploymentRefusal("PUBLISHED_FUNCTION_NOT_ACTIVE_WITHIN_BOUND")
        time.sleep(READY_POLL_INTERVAL_SECONDS)
    tags = client.list_tags(Resource=_function_arn(candidate, row["function_name"])).get("Tags")
    _need(tags == _expected_tags(candidate, memory), "PUBLISHED_FUNCTION_TAGS_MISMATCH")
    return {"memory_mb": memory, "function_name": row["function_name"], "version": version,
            "configuration": config, "tags": tags, "readiness_poll_count": poll_number}


def _make_index_and_readbacks(root: Path, journal_dir: Path, candidate: dict,
                              candidate_ref: dict, captures: list[dict],
                              freshness: dict) -> tuple[dict, dict]:
    identity = candidate["output_worker_identity"]
    prefix = candidate["function_candidates"][0]["function_name"].rsplit("-m", 1)[0]
    index = {"schema": "current-output-role-deployment-index-v1",
             "status": "OUTPUT_ROLE_LIVE_METADATA_CAPTURED", "role": "output",
             "function_prefix": prefix,
             "source_freeze_sha256": identity["source_manifest_ref"]["sha256"],
             "build_manifest_sha256": identity["role_build_binding_ref"]["sha256"],
             "package_sha256": identity["package_ref"]["sha256"],
             "telemetry_layer_sha256": identity["layer_ref"]["sha256"],
             "telemetry_layer_arn": candidate["main_identity"]["telemetry_layer_arn"],
             "catalog_sha256": identity["output_cell_catalog_sha256"],
             "fixture_catalog_sha256": identity["fixture_catalog_ref"]["sha256"],
             "account": candidate["account"], "region": candidate["region"],
             "main_identity": candidate["main_identity"], "candidate_ref": candidate_ref,
             "fresh_account_layer_check": freshness,
             "functions": [{"role": "output", **capture,
                 "package_sha256": identity["package_ref"]["sha256"],
                 "source_freeze_sha256": identity["source_manifest_ref"]["sha256"],
                 "build_manifest_sha256": identity["role_build_binding_ref"]["sha256"],
                 "telemetry_layer_sha256": identity["layer_ref"]["sha256"],
                 "telemetry_layer_arn": candidate["main_identity"]["telemetry_layer_arn"]}
                 for capture in captures]}
    index_ref = _write_new(journal_dir / "output-deployment-index-v1.json", index)
    readbacks = {"schema": "current-output-role-getfunction-readbacks-v1",
                 "status": "CAPTURED_GET_FUNCTION_CONFIGURATION_AND_TAGS",
                 "account": candidate["account"], "region": candidate["region"],
                 "function_invocation_count": 0, "index_ref": index_ref,
                 "functions": captures, "fresh_account_layer_check": freshness,
                 "candidate_ref": candidate_ref,
                 "root_readback_review_pending": True,
                 "deployment_authorized": False, "campaign_admission": False}
    readback_ref = _write_new(journal_dir / "getfunction-readbacks-v1.json", readbacks)
    return index_ref, readback_ref


def deploy_reviewed(root: Path, candidate_ref: dict, review_ref: dict,
                    journal_dir: Path, sts, client, *, resume: bool = False,
                    reconciliation_ref: dict | None = None) -> dict:
    candidate = load_candidate(root, candidate_ref)
    journal_path = journal_dir.relative_to(root).as_posix()
    review = validate_review(root, candidate_ref, candidate, review_ref,
                             resume=resume, reconciliation_ref=reconciliation_ref,
                             journal_path=journal_path)
    _need(not journal_dir.exists() or resume, "JOURNAL_DIR_ALREADY_EXISTS")
    if not resume:
        journal_dir.mkdir(parents=True, exist_ok=False)
    else:
        _need(journal_dir.is_dir(), "RESUME_JOURNAL_REQUIRED")
        _validate_resume_journal(journal_dir, candidate_ref)
    freshness = _assert_live_account_and_layer(sts, client, candidate)
    names = [row["function_name"] for row in candidate["function_candidates"]]
    if resume:
        rec, _ = _read_ref(root, reconciliation_ref, "RECONCILIATION")
        _need([row.get("function_name") for row in rec.get("functions", [])] == names,
              "RECONCILIATION_FUNCTION_SET")
        states = {row["function_name"]: row for row in rec["functions"]}
        captures: list[dict] = []
        for memory in MEMORIES:
            row, _ = _expected_config(candidate, memory)
            state = states[row["function_name"]]
            if state["state"] == "MATCHED_PUBLISHED_VERSION":
                capture = _read_published_configuration(client, candidate, memory, state["version"])
                captures.append(capture)
            else:
                _need(state["state"] == "CONFIRMED_ABSENT", "RESUME_PRESENT_MISMATCH")
        already_present = {row["function_name"] for row in captures}
    else:
        already_present = set()
        captures = []
    # The complete two-name absence check is before the first create. Resume is
    # the sole path that can accept a present name, and only after exact read-only
    # reconciliation was bound by a separate root review.
    if not resume:
        for name in names:
            _need(_name_absent(client, name), "OUTPUT_FUNCTION_NAME_ALREADY_EXISTS")
    package_ref = candidate["output_worker_identity"]["package_ref"]
    package_path = _safe_file(root, package_ref["path"])
    package_raw = package_path.read_bytes()
    _need(len(package_raw) == package_ref["bytes"] and _sha(package_raw) == package_ref["sha256"],
          "OUTPUT_PACKAGE_CHANGED")
    _need(len(package_raw) <= MAX_INLINE_ZIP_BYTES, "OUTPUT_PACKAGE_EXCEEDS_INLINE_LIMIT")
    attempt = 1
    if resume:
        for prior in journal_dir.glob("create-m*-attempt-*-started.json"):
            match = re.search(r"attempt-(\d+)-started\.json$", prior.name)
            if match:
                attempt = max(attempt, int(match.group(1)) + 1)
    for memory in MEMORIES:
        row, config = _expected_config(candidate, memory)
        name = row["function_name"]
        if name in already_present:
            continue
        # Recheck the next name immediately before its mutation to guard against
        # changes after the mandatory complete preflight.
        _need(_name_absent(client, name), "OUTPUT_FUNCTION_NAME_APPEARED_AFTER_PREFLIGHT")
        mutation = {"function_name": name, "memory_mb": memory, "configuration": config,
                    "tags": _expected_tags(candidate, memory), "package_sha256": package_ref["sha256"]}
        started = _write_started(journal_dir, candidate_ref, review_ref, mutation,
                                 action="create", attempt=attempt)
        request = _create_request(candidate, memory, package_raw)
        try:
            response = client.create_function(**request)
        except Exception as exc:
            code = _error_code(exc)
            outcome = "CREATE_REFUSED_CONFLICT" if code in ("ResourceConflictException", "ConflictException") else "CREATE_OUTCOME_UNKNOWN_NO_RETRY"
            _record_terminal(started, {"schema": "current-output-role-create-mutation-terminal-v1",
                "status": outcome, "function_name": name, "memory_mb": memory,
                "error_class": type(exc).__name__, "error_code": code,
                "retry_authorized": False, "lambda_invocation_count": 0,
                "finished_utc": datetime.now(timezone.utc).isoformat()})
            raise DeploymentRefusal(outcome) from exc
        version = response.get("Version")
        if (response.get("CodeSha256") != base64.b64encode(bytes.fromhex(package_ref["sha256"])).decode()
                or not isinstance(version, str) or not version.isdigit() or int(version) < 1):
            _record_terminal(started, {"schema": "current-output-role-create-mutation-terminal-v1",
                "status": "CREATE_RESPONSE_UNEXPECTED_RECONCILIATION_REQUIRED", "function_name": name,
                "memory_mb": memory, "version": version,
                "code_sha256": response.get("CodeSha256"), "retry_authorized": False,
                "lambda_invocation_count": 0, "finished_utc": datetime.now(timezone.utc).isoformat()})
            raise DeploymentRefusal("CREATE_RESPONSE_UNEXPECTED_RECONCILIATION_REQUIRED")
        # Never serialize API response wholesale; Lambda responses can include
        # signed code URLs. Retain only nonsecret identity fields.
        _record_terminal(started, {"schema": "current-output-role-create-mutation-terminal-v1",
            "status": "CREATE_FUNCTION_PUBLISHED", "function_name": name,
            "function_arn": response.get("FunctionArn"), "version": version,
            "code_sha256": response.get("CodeSha256"), "retry_authorized": False,
            "lambda_invocation_count": 0, "finished_utc": datetime.now(timezone.utc).isoformat()})
        try:
                captures.append(_read_published_configuration(client, candidate, memory, version,
                    readiness_poll=True, journal_dir=journal_dir, attempt=attempt))
        except Exception as exc:
            # Function creation is recorded as complete; no retry or follow-on
            # function creation after an incomplete readback.
            _write_new(journal_dir / f"readback-m{memory}-unknown.json", {
                "status": "PUBLISHED_READBACK_INCOMPLETE_RECONCILIATION_REQUIRED",
                "function_name": name, "version": version, "error_class": type(exc).__name__,
                "lambda_invocation_count": 0})
            raise
        attempt += 1
    _need({row["memory_mb"] for row in captures} == set(MEMORIES), "OUTPUT_TWO_PUBLISHED_READBACKS_REQUIRED")
    captures.sort(key=lambda row: row["memory_mb"])
    index_ref, readbacks_ref = _make_index_and_readbacks(root, journal_dir, candidate,
                                                          candidate_ref, captures, freshness)
    result = {"schema": "current-output-role-deployment-result-v1",
              "status": "TWO_OUTPUT_FUNCTIONS_PUBLISHED_READBACK_REVIEW_PENDING",
              "candidate_ref": candidate_ref, "root_create_review_ref": review_ref,
              "deployment_index_ref": index_ref, "getfunction_readbacks_ref": readbacks_ref,
              "fresh_account_layer_check": freshness,
              "function_invocation_count": 0, "campaign_admission": False,
              "deployment_authorized": False, "readback_root_review_pending": True,
              "lambda_invocation_authorized": False}
    result_ref = _write_new(journal_dir / "deployment-result-v1.json", result)
    return {**result, "result_ref": result_ref}


def reconcile(root: Path, candidate_ref: dict, journal_dir: Path, sts, client) -> dict:
    candidate = load_candidate(root, candidate_ref)
    _need(journal_dir.is_dir(), "RECONCILE_JOURNAL_REQUIRED")
    freshness = _assert_live_account_and_layer(sts, client, candidate)
    result = reconcile_readonly(client, candidate, candidate_ref)
    result["fresh_account_layer_check"] = freshness
    path = journal_dir / f"reconciliation-{uuid.uuid4().hex}.json"
    ref = _write_new(path, result)
    return {**result, "reconciliation_ref": ref}


def _boto_clients(candidate: dict):
    try:
        import boto3
        from botocore.config import Config
    except ImportError as exc:
        raise DeploymentRefusal("PINNED_BOTO3_RUNTIME_REQUIRED") from exc
    session = boto3.Session(profile_name=candidate["profile"], region_name=candidate["region"])
    config = Config(retries={"total_max_attempts": 1, "mode": "standard"},
                    connect_timeout=10, read_timeout=30)
    return session.client("sts", config=config), session.client("lambda", config=config)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--create-reviewed", action="store_true")
    mode.add_argument("--reconcile-readonly", action="store_true")
    mode.add_argument("--resume-reviewed", action="store_true")
    parser.add_argument("--candidate-ref", type=Path, required=True)
    parser.add_argument("--root-review-ref", type=Path)
    parser.add_argument("--reconciliation-ref", type=Path)
    parser.add_argument("--journal-dir", type=Path, required=True)
    args = parser.parse_args(argv)
    candidate_ref = _ref(CAP, _arg_rel(args.candidate_ref))
    candidate = load_candidate(CAP, candidate_ref)
    journal_dir = _inside_output_runs(args.journal_dir)
    if args.reconcile_readonly:
        sts, client = _boto_clients(candidate)
        result = reconcile(CAP, candidate_ref, journal_dir, sts, client)
    else:
        if not args.root_review_ref:
            raise DeploymentRefusal("ROOT_CREATE_REVIEW_REQUIRED")
        review_ref = _ref(CAP, _arg_rel(args.root_review_ref))
        reconciliation_ref = None
        if args.resume_reviewed:
            if not args.reconciliation_ref:
                raise DeploymentRefusal("ROOT_RESUME_RECONCILIATION_BINDING")
            reconciliation_ref = _ref(CAP, _arg_rel(args.reconciliation_ref))
        sts, client = _boto_clients(candidate)
        result = deploy_reviewed(CAP, candidate_ref, review_ref, journal_dir, sts, client,
                                 resume=args.resume_reviewed, reconciliation_ref=reconciliation_ref)
    print(json.dumps(result, sort_keys=True, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
