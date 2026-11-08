"""Validate standalone synthetic T witness provenance; never a memory/Lambda claim."""
import json
import hashlib
from pathlib import Path
import zipfile
SOURCE_MANIFEST='a796dff3405a03e1bb96571604716621f306135f97da89aa98d93b5a7c4b1482'
FIXED_WITNESS_REFS={'verified_result': {'path': 'evidence/qualification/local-t-wrapper-vm-v1/verified-result-r1.json', 'sha256': '725785ff43133b8f0f236164f5ee6972f4a4ede8f71ca3104d9bb23921c0fcce'}, 'vm_preparation': {'path': 'evidence/qualification/local-t-wrapper-vm-v1/guest-run-r1/preparation.json', 'sha256': '08fca0c68dbcae7ec9464db58749ee3b6531deed23a1f2f177fb9d2a5bafcc4a'}, 'wrapper_preparation': {'path': 'evidence/qualification/local-t-stream-wrapper-v3/prepared-r1/preparation.json', 'sha256': 'c5a0fb1f1900cb7f2f4dc2fb30e4fb77cf12ce5139a3d5805fc598718c8f791b'}, 'wrapper_build': {'path': 'evidence/qualification/local-t-wrapper-build-v1/build-r1/result.json', 'sha256': '09af9e8b035c1f0f88c14fb42ef908195b0fceeb318f46f681001d26c8513856'}, 'worker_source_freeze': {'path': 'evidence/qualification/output-only-deployment-v2/source-freezes/output-digest-windowed-r1/freeze.json', 'sha256': 'bc925309bb10bd913566c2ad3757680709636c2f346780847173c16cabdeb3f2'}}
BINARY='4afe5b44d4b151a1d35875ada8ad74dc1ee7bdc237b055418552f550d0e55cb3'
def need(ok,code):
 if not ok:raise ValueError(code)
def _validate_legacy(root,qualification,shared_identity,bound):
 refs=qualification.get('local_t_witness_chain')
 need(isinstance(refs,dict) and set(refs)=={'verified_result','vm_preparation','wrapper_preparation','wrapper_build','worker_source_freeze'},'T_WITNESS_CHAIN_REQUIRED')
 need(refs==FIXED_WITNESS_REFS,'T_EXACT_WITNESS_REFS_CHANGED')
 docs={name:json.loads(bound(root,ref).read_bytes()) for name,ref in refs.items()}
 result=docs['verified_result'];vm=docs['vm_preparation'];prepared=docs['wrapper_preparation'];build=docs['wrapper_build'];freeze=docs['worker_source_freeze']
 need(refs['worker_source_freeze']['sha256']==shared_identity['source_freeze_sha256'] and freeze.get('source_candidate_manifest_sha256')==SOURCE_MANIFEST,'T_WITNESS_WORKER_SOURCE_CHANGED')
 need(result.get('status')=='SYNTHETIC_LOCAL_OPERATOR_CODEPATH_WITNESS_PASSED' and result.get('expected_rows')==257 and result.get('aws_calls')==0 and result.get('bootstrap_helper_memory_qualified') is False and result.get('benchmark_cell_executed') is False and result.get('tpch_scale_factor') is None,'T_WITNESS_SCOPE_INVALID')
 audit=result.get('trace_audit',{});need(audit.get('complete') is True and audit.get('errors')==[] and audit.get('unfinished_spans')==0 and audit.get('events')==445 and audit.get('identity_coverage',{}).get('complete') is True,'T_WITNESS_TRACE_INVALID')
 need(prepared.get('status')=='WRAPPER_PREPARED_NOT_BUILT' and prepared.get('source_manifest_sha256')==SOURCE_MANIFEST and prepared.get('production_source_changed') is False,'T_WRAPPER_SOURCE_CHANGED')
 need(build.get('status')=='BUILD_EXITED' and build.get('returncode')==0 and build.get('binary',{}).get('sha256')==BINARY and build.get('qualification_claim') is False and build.get('aws_calls')==0,'T_WRAPPER_BUILD_INVALID')
 need(vm.get('status')=='PREPARED_NOT_LAUNCHED' and vm.get('scope')=='SYNTHETIC_LOCAL_OPERATOR_CODEPATH_WITNESS' and vm.get('binary_sha256')==BINARY and vm.get('aws_calls')==0 and vm.get('production_bootstrap_helper_qualification') is False,'T_VM_BINARY_SCOPE_INVALID')
 need(vm.get('reference_sha256')==result.get('reference_sha256'),'T_WITNESS_REFERENCE_CHANGED')
 need(qualification.get('scope')=='LOCAL_FUNCTIONAL_W_AND_SYNTHETIC_T01_SHARED_SOURCE_ONLY' and qualification.get('bootstrap_helper_memory_qualified') is False,'T_QUALIFICATION_SCOPE_OVERCLAIM')
 return list(refs.values())


# Current W-backed T01 supplementary proof validator, with raw root audit pin.
CURRENT_W = {
    "worker_zip_sha256": "3a752e0890675c609568b258d1b99e7b52bfd7aacfec9fde7c5d28b4c9f57f3b",
    "worker_elf_sha256": "1124d184e1c5224b0da1b2a6de78536e5c766efe7489c609f7b547b662d1e994",
    "telemetry_layer_sha256": "eba0ae73fd2ec7a82d466fab5e705ae3e3a6ec94d5fdda2e679349fffe00224a",
    "source_manifest_sha256": "13285c62e000909415cdc6b2c71ef1ff10d011a6cb0b2e73da9cdf1716b704b9",
    "overlay_sha256": "0818b7dcb83918e92907289b1d7e6ee18d8ef3bc6e72dba8b5b9e3c4bc26de79",
    "parent_main_source_sha256": "99a0fdc081f4435d23820418dc2d0b8ba85c9f2a2e208ce276e8dc2f0078b084",
    "parent_main_build_sha256": "2731cf75f942e937a06d874f624c940b7031f5c4836ddde087cdb0d80fa04b3b",
    "build_manifest_sha256": "09a3d7a8cf11f3ad3ddbd7d6385cd6d00688ab8039320f9ab85eb5044d5d418a",
    "helper_sha256": "180feaee2d1a6281c99b9fc7b3c1fb70f69eba0ae54220e0c84d263548703430",
    "launcher_sha256": "171b69ce291245c2585ee45546f4e2e77bdbced1dd27a58ad0c16190d269989b",
}

# Immutable historical T01 pin preserved before the current controller source advanced.
HISTORICAL_T01_REVIEW_REF = {'path': 'Q/current-t01-bootstrap-witness-v7/root-review-v7.json', 'bytes': 7806, 'sha256': 'bc368a2b3ab2429041cf63a40deca2dc2382b1632b5da06c2bbc777ee541fb8f'}
HISTORICAL_T01_FREEZE_PIN = {'path': 'evidence/source/freeze.json', 'bytes': 15145652, 'sha256': 'c0c072092a217efc6bf4edbcf8cbc90fcc6d0f4d18358edf190321114ae66e4c'}
HISTORICAL_T01_PRESERVED_FREEZE_REF = {'path': 'Q/current-output-role-pretransition-source-bytes-v1/evidence/source/freeze.json', 'bytes': 15145652, 'sha256': 'c0c072092a217efc6bf4edbcf8cbc90fcc6d0f4d18358edf190321114ae66e4c'}
HISTORICAL_T01_PRESERVATION_RECEIPT_REF = {'path': 'Q/current-output-role-pretransition-source-bytes-v1/receipt-v1.json', 'bytes': 1502, 'sha256': 'f2cd45994d73bf7cb0e5c98b2a7aedebeb71091e725bbf18a2e99b5a46aebe3b'}

CURRENT_RAW_AUDIT_REF = {
    "path": "Q/current-t01-bootstrap-witness-v7-raw-audit-v1/root-execution-v4/proof-v1.json",
    "bytes": 31094,
    "sha256": "5e1bd9894dae32f5ece5ee48d61c985fc0741c83f9d68604750e2f4d172b1b69",
}
INPUT = {
    "bucket": "harsh-lambda-full-v1-356764711652",
    "key": "inputs/378aa63a88b12a968e2ac336cd841928a449cc3e3bb9e2b8c53966417c3b296b/sf1/lineitem.parquet",
    "bytes": 231669547,
    "sha256": "fb17456ab8b1da1c2c6563f72b7253fac9aa9a5de226bd79b41a2c5fe782c151",
    "rows": 6001215,
    "columns": 16,
}
REFERENCE = {
    "path": "evidence/references/auxiliary/T01-SF1.json",
    "sha256": "4193494857ec35e6ce323f5f24cd8bfc7d830bd9ee8dab903438082f64bc724e",
    "sql_sha256": "f825faa9bd9897b66dd58825b3e3ea44d4ee9baaab456305ccf26c66226c6661",
}
CHAIN_KEYS = {
    "contract", "request_plan", "witness", "terminal", "root_review",
    "input_fetch_receipt", "image_fetch_receipt", "overlay_fetch_receipt",
    "hosted_run_receipt",
}
PINNED_CODE_KEYS = {
    "contract", "plan", "container_harness", "fixture_helper", "fetcher",
    "derivation", "tls_helper", "runner", "workflow",
}


def need(condition: bool, code: str) -> None:
    if not condition:
        raise ValueError(code)


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def load_ref(root: Path, ref: dict, bound) -> tuple[dict, Path, bytes]:
    need(isinstance(ref, dict) and set(ref) == {"path", "bytes", "sha256"},
         "T01_WITNESS_REF_FIELDS")
    path = bound(root, {"path": ref["path"], "sha256": ref["sha256"]})
    raw = path.read_bytes()
    need(len(raw) == ref["bytes"] and sha(raw) == ref["sha256"], "T01_WITNESS_REF_IDENTITY")
    try:
        value = json.loads(raw)
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise ValueError("T01_WITNESS_JSON_INVALID:" + ref["path"]) from None
    need(isinstance(value, dict), "T01_WITNESS_JSON_OBJECT_REQUIRED")
    return value, path, raw


def load_artifact_ref(root: Path, ref: dict, bound) -> tuple[Path, bytes]:
    need(isinstance(ref, dict) and set(ref) == {"path", "bytes", "sha256"},
         "CURRENT_W_ARTIFACT_REF_FIELDS")
    path = bound(root, {"path": ref["path"], "sha256": ref["sha256"]})
    raw = path.read_bytes()
    need(len(raw) == ref["bytes"] and sha(raw) == ref["sha256"],
         "CURRENT_W_ARTIFACT_REF_IDENTITY")
    return path, raw



def resolve_historical_t01_freeze_ref(root: Path, root_review_ref: dict, pinned_ref: dict, bound) -> tuple[dict, dict | None]:
    """Resolve only the exact immutable T01 review pin to its retained pretransition bytes."""
    if root_review_ref != HISTORICAL_T01_REVIEW_REF:
        return pinned_ref, None
    need(pinned_ref == HISTORICAL_T01_FREEZE_PIN, "HISTORICAL_T01_FREEZE_PIN_CHANGED")
    receipt_path = bound(root, {"path": HISTORICAL_T01_PRESERVATION_RECEIPT_REF["path"],
                                "sha256": HISTORICAL_T01_PRESERVATION_RECEIPT_REF["sha256"]})
    receipt_raw = receipt_path.read_bytes()
    need(len(receipt_raw) == HISTORICAL_T01_PRESERVATION_RECEIPT_REF["bytes"] and
         sha(receipt_raw) == HISTORICAL_T01_PRESERVATION_RECEIPT_REF["sha256"],
         "HISTORICAL_T01_PRESERVATION_RECEIPT_IDENTITY")
    receipt = json.loads(receipt_raw)
    rows = receipt.get("files")
    need(receipt.get("schema") == "output-role-pretransition-source-bytes-v1" and
         receipt.get("status") == "EXACT_BYTES_PRESERVED_NO_SOURCE_TRANSITION_OR_DEPLOYMENT" and
         receipt.get("canonical_source_changed") is False and
         receipt.get("deployment_authorized") is False and receipt.get("lambda_invoked") is False and
         isinstance(rows, list) and any(row.get("historical_ref") == HISTORICAL_T01_FREEZE_PIN and
             row.get("preserved_ref") == HISTORICAL_T01_PRESERVED_FREEZE_REF for row in rows),
         "HISTORICAL_T01_PRESERVATION_PROVENANCE_INVALID")
    stored_path = bound(root, {"path": HISTORICAL_T01_PRESERVED_FREEZE_REF["path"],
                               "sha256": HISTORICAL_T01_PRESERVED_FREEZE_REF["sha256"]})
    stored_raw = stored_path.read_bytes()
    need(len(stored_raw) == HISTORICAL_T01_PRESERVED_FREEZE_REF["bytes"] and
         sha(stored_raw) == HISTORICAL_T01_PRESERVED_FREEZE_REF["sha256"],
         "HISTORICAL_T01_PRESERVED_FREEZE_IDENTITY")
    return HISTORICAL_T01_PRESERVED_FREEZE_REF, HISTORICAL_T01_PRESERVATION_RECEIPT_REF

def _check_fetch_receipt(receipt: dict, name: str, expected: dict) -> None:
    need(receipt.get("schema") == "current-t01-sf1-input-fetch-v1" and
         receipt.get("status") == "FULL_OBJECT_SHA256_VERIFIED" and
         receipt.get("object") == name and receipt.get("key") == expected["key"] and
         receipt.get("bytes") == expected["bytes"] and
         receipt.get("sha256") == expected["sha256"] and
         receipt.get("version_id") is None and
         receipt.get("request_url_recorded") is False and
         receipt.get("aws_credentials_used") is False and
         receipt.get("lambda_invoked") is False,
         "T01_FETCH_RECEIPT_INVALID:" + name)


def validate_current_w_bootstrap(root: Path, qualification: dict, bound, shared_identity=None) -> list[dict]:
    """Validate full-SF1 proof bytes and exact W package identity; no admission claim."""
    refs = qualification.get("current_w_t01_bootstrap_chain")
    need(isinstance(refs, dict) and set(refs) == CHAIN_KEYS, "CURRENT_W_T01_CHAIN_REQUIRED")
    docs = {key: load_ref(root, refs[key], bound) for key in CHAIN_KEYS}
    contract, _, contract_raw = docs["contract"]
    plan, _, _ = docs["request_plan"]
    witness, _, _ = docs["witness"]
    terminal, _, _ = docs["terminal"]
    review, _, review_raw = docs["root_review"]
    input_fetch, _, _ = docs["input_fetch_receipt"]
    image_fetch, _, _ = docs["image_fetch_receipt"]
    overlay_fetch, _, _ = docs["overlay_fetch_receipt"]
    hosted, _, _ = docs["hosted_run_receipt"]

    need(contract.get("schema") == "current-t01-bootstrap-local-functional-contract-v3" and
         contract.get("scope") == "LOCAL_T01_SF1_FUNCTIONAL_ONLY",
         "CURRENT_W_T01_CONTRACT_SCOPE")
    need(sha(contract_raw) == review.get("contract_sha256"), "CURRENT_W_T01_REVIEW_CONTRACT_BINDING")
    need(review.get("schema") == "current-t01-bootstrap-local-root-review-v1" and
         review.get("status") == "ROOT_APPROVED_CURRENT_W_T01_LOCAL_BOOTSTRAP_WITNESS" and
         review.get("lambda_invoked") is False and review.get("campaign_admission") is False and
         review.get("benchmark_eligible") is False and review.get("performance_claim") is False and
         review.get("local_execution_authorized") is True and
         review.get("ci_execution_authorized") is True,
         "CURRENT_W_T01_ROOT_REVIEW_SCOPE")
    pins = review.get("pinned_files")
    need(isinstance(pins, dict) and PINNED_CODE_KEYS.issubset(pins),
         "CURRENT_W_T01_REVIEW_CODE_PIN_SET")
    returned_refs = [refs[k] for k in CHAIN_KEYS]
    for name, ref in pins.items():
        need(isinstance(ref, dict) and set(ref) == {"path", "bytes", "sha256"},
             "CURRENT_W_T01_REVIEW_CODE_REF_FIELDS")
        closure_ref = ref
        if name == "worker_source_freeze":
            closure_ref, provenance_ref = resolve_historical_t01_freeze_ref(
                root, refs["root_review"], ref, bound)
            if provenance_ref is not None:
                returned_refs.append(provenance_ref)
        p = bound(root, {"path": closure_ref["path"], "sha256": closure_ref["sha256"]})
        raw = p.read_bytes()
        need(len(raw) == closure_ref["bytes"] and sha(raw) == closure_ref["sha256"],
             "CURRENT_W_T01_REVIEW_CODE_DRIFT:" + name)
        returned_refs.append(closure_ref)
    for pin_name, chain_name in (("contract", "contract"), ("plan", "request_plan")):
        pin = pins[pin_name]
        chain_ref = refs[chain_name]
        need((pin["path"], pin["bytes"], pin["sha256"]) ==
             (chain_ref["path"], chain_ref["bytes"], chain_ref["sha256"]),
             "CURRENT_W_T01_REVIEW_CHAIN_JOIN:" + pin_name)

    current = contract.get("current_w_build", {})
    need(current.get("worker_zip_ref", {}).get("sha256") == CURRENT_W["worker_zip_sha256"] and
         current.get("worker_elf", {}).get("sha256") == CURRENT_W["worker_elf_sha256"] and
         current.get("layer_zip_ref", {}).get("sha256") == CURRENT_W["telemetry_layer_sha256"] and
         current.get("source_manifest_sha256") == CURRENT_W["source_manifest_sha256"] and
         current.get("overlay_sha256") == CURRENT_W["overlay_sha256"] and
         current.get("parent_main_source_sha256") == CURRENT_W["parent_main_source_sha256"] and
         current.get("parent_main_build_sha256") == CURRENT_W["parent_main_build_sha256"] and
         current.get("build_manifest_ref", {}).get("sha256") == CURRENT_W["build_manifest_sha256"] and
         current.get("helper_sha256") == CURRENT_W["helper_sha256"] and
         current.get("launcher_sha256") == CURRENT_W["launcher_sha256"],
         "CURRENT_W_T01_BUILD_IDENTITY")
    build_path, build_raw = load_artifact_ref(root, current["build_manifest_ref"], bound)
    worker_zip_path, worker_zip_raw = load_artifact_ref(root, current["worker_zip_ref"], bound)
    layer_zip_path, layer_zip_raw = load_artifact_ref(root, current["layer_zip_ref"], bound)
    build_doc = json.loads(build_raw)
    need(build_doc.get("status") == "BUILT_TESTED_NOT_QUALIFIED" and
         build_doc.get("main_source_mutated") is False and
         build_doc.get("helper_recompiled") is False and
         build_doc.get("worker_zip_sha256") == CURRENT_W["worker_zip_sha256"] and
         build_doc.get("worker_sha256") == CURRENT_W["worker_elf_sha256"] and
         build_doc.get("layer_sha256") == CURRENT_W["telemetry_layer_sha256"] and
         build_doc.get("output_source_manifest_sha256") == CURRENT_W["source_manifest_sha256"] and
         build_doc.get("overlay_sha256") == CURRENT_W["overlay_sha256"] and
         build_doc.get("parent_main_source_sha256") == CURRENT_W["parent_main_source_sha256"] and
         build_doc.get("parent_main_build_sha256") == CURRENT_W["parent_main_build_sha256"],
         "CURRENT_W_T01_BUILD_MANIFEST_CONTENT")
    with zipfile.ZipFile(worker_zip_path) as archive:
        need([item.filename for item in archive.infolist()] == ["bootstrap"],
             "CURRENT_W_T01_WORKER_ZIP_MEMBERS")
        worker_elf = archive.read("bootstrap")
    need(sha(worker_elf) == CURRENT_W["worker_elf_sha256"],
         "CURRENT_W_T01_WORKER_ELF_IDENTITY")
    with zipfile.ZipFile(layer_zip_path) as archive:
        need([item.filename for item in archive.infolist()] == [
            "extensions/granular-telemetry", "granular-telemetry/telemetry-extension",
            "granular-telemetry/musl-COPYRIGHT.txt"], "CURRENT_W_T01_LAYER_ZIP_MEMBERS")
        launcher = archive.read("extensions/granular-telemetry")
        helper = archive.read("granular-telemetry/telemetry-extension")
    need(sha(launcher) == CURRENT_W["launcher_sha256"] and
         sha(helper) == CURRENT_W["helper_sha256"], "CURRENT_W_T01_LAYER_BINARIES")
    returned_refs.extend((current["build_manifest_ref"], current["worker_zip_ref"],
                          current["layer_zip_ref"]))

    need(contract.get("input", {}).get("bucket") == INPUT["bucket"] and
         contract.get("input", {}).get("key") == INPUT["key"] and
         contract.get("input", {}).get("bytes") == INPUT["bytes"] and
         contract.get("input", {}).get("sha256") == INPUT["sha256"] and
         contract.get("input", {}).get("rows") == INPUT["rows"] and
         contract.get("input", {}).get("columns") == INPUT["columns"],
         "CURRENT_W_T01_INPUT_IDENTITY")
    need(contract.get("reference", {}).get("path") == REFERENCE["path"] and
         contract.get("reference", {}).get("sha256") == REFERENCE["sha256"] and
         contract.get("reference", {}).get("sql_sha256") == REFERENCE["sql_sha256"],
         "CURRENT_W_T01_REFERENCE_IDENTITY")
    reference_ref = {"path": REFERENCE["path"], "sha256": REFERENCE["sha256"]}
    ref_doc = json.loads(bound(root, reference_ref).read_bytes())
    need(ref_doc.get("identity") == "T01-SF1" and
         ref_doc.get("digest", {}).get("rows") == INPUT["rows"] and
         ref_doc.get("digest", {}).get("algorithm") == "v3-typed-row-v1" and
         ref_doc.get("digest", {}).get("validation_strength") == "PROBABILISTIC_FULL_ROW_MULTIPLICITY_SCREENING",
         "CURRENT_W_T01_REFERENCE_DOCUMENT")

    request = plan.get("request", {})
    need(plan.get("status") == "PLAN_DERIVED_NOT_INVOKED" and
         plan.get("scope") == "LOCAL_T01_SF1_FUNCTIONAL_ONLY" and
         request.get("mode") == "auxiliary" and
         request.get("cell_id") == "T01-sf1-m1769-n1" and
         request.get("auxiliary_cell_id") == "T01-sf1-m1769-n1" and
         request.get("attempt_id") == contract.get("case", {}).get("attempt_id") and
         request.get("spec") == {"query": "T01", "scale_factor": 1,
                                  "memory_mb": 1769, "target_partitions": 1} and
         request.get("inputs") == [{"table": "lineitem", "size_bytes": INPUT["bytes"],
             "sha256": INPUT["sha256"], "rows": INPUT["rows"], "columns": INPUT["columns"],
             "key": INPUT["key"], "version_id": None}],
         "CURRENT_W_T01_REQUEST_PLAN")
    expected_identities = {
        "build": CURRENT_W["worker_zip_sha256"],
        "telemetry": CURRENT_W["telemetry_layer_sha256"],
        "config": contract["config_sha256"],
        "data": contract["reference"]["input_manifest_sha256"],
        "reference": REFERENCE["sha256"],
        "sql": REFERENCE["sql_sha256"],
    }
    need(request.get("expected_identities") == expected_identities,
         "CURRENT_W_T01_REQUEST_IDENTITIES")
    inline = request.get("reference_json")
    need(isinstance(inline, str) and sha(inline.encode()) == REFERENCE["sha256"] and
         json.loads(inline) == ref_doc, "CURRENT_W_T01_INLINE_REFERENCE")

    need(witness.get("schema") == "current-t01-sf1-bootstrap-witness-result-v1" and
         witness.get("status") == "LOCAL_T01_SF1_BOOTSTRAP_FUNCTIONAL_PASSED_NOT_LAMBDA" and
         witness.get("scope") == "LOCAL_T01_SF1_FUNCTIONAL_ONLY" and
         witness.get("cell") == {"cell_id": "T01-sf1-m1769-n1", "scale_factor": 1,
             "memory_mb": 1769, "target_partitions": 1, "rows": INPUT["rows"]},
         "CURRENT_W_T01_WITNESS_SCOPE")
    identities = witness.get("identities", {})
    need(identities.get("worker_zip_sha256") == CURRENT_W["worker_zip_sha256"] and
         identities.get("worker_elf_sha256") == CURRENT_W["worker_elf_sha256"] and
         identities.get("telemetry_layer_sha256") == CURRENT_W["telemetry_layer_sha256"] and
         identities.get("helper_sha256") == CURRENT_W["helper_sha256"] and
         identities.get("launcher_sha256") == CURRENT_W["launcher_sha256"] and
         identities.get("source_manifest_sha256") == CURRENT_W["source_manifest_sha256"],
         "CURRENT_W_T01_WITNESS_IDENTITIES")
    need(witness.get("input", {}).get("sha256") == INPUT["sha256"] and
         witness.get("input", {}).get("bytes") == INPUT["bytes"] and
         witness.get("reference", {}).get("sha256") == REFERENCE["sha256"] and
         witness.get("result", {}).get("query_success") is True and
         witness.get("result", {}).get("correctness_success") is True and
         witness.get("result", {}).get("reference_match") is True and
         witness.get("result", {}).get("rows") == INPUT["rows"] and
         isinstance(witness.get("result", {}).get("digest"), dict) and
         witness["result"]["digest"].get("assurance") == "PROBABILISTIC_DIGEST_SCREENING_ONLY" and
         witness["result"]["digest"].get("exact_types_supported") is True and
         all(witness["result"]["digest"].get(k) == ref_doc["digest"].get(k)
             for k in ("algorithm", "ordered_sha256", "rows", "schema",
                       "second_sum_sha256_mod_2_256", "sorted_row_hashes_sha256",
                       "sum_sha256_mod_2_256")),
         "CURRENT_W_T01_RESULT_DIGEST")
    need(witness.get("runtime", {}).get("lambda_invoked") is False and
         witness.get("runtime", {}).get("campaign_ledger_written") is False and
         witness.get("claims", {}).get("lambda_memory_qualified") is False and
         witness.get("claims", {}).get("campaign_admission") is False and
         witness.get("claims", {}).get("benchmark_eligible") is False and
         witness.get("claims", {}).get("performance_claim") is False and
         witness.get("claims", {}).get("tpch_scale_factor_qualification") is False,
         "CURRENT_W_T01_NO_CAMPAIGN_CLAIMS")
    s3 = witness.get("s3", {})
    need(s3.get("remote_aws_worker_calls") == 0 and s3.get("input_get_count") == 1 and
         s3.get("input_get_sha256") == INPUT["sha256"] and
         s3.get("all_puts_local_and_hash_verified") is True and
         s3.get("host_presigned_source_get") is True,
         "CURRENT_W_T01_TRANSPORT_SCOPE")
    need(terminal.get("status") == "LOCAL_T01_SF1_FUNCTIONAL_PASSED_NOT_LAMBDA" and
         witness.get("status") == "LOCAL_T01_SF1_BOOTSTRAP_FUNCTIONAL_PASSED_NOT_LAMBDA" and
         terminal.get("scope") == witness["scope"] and
         terminal.get("witness_sha256") == refs["witness"]["sha256"] and
         terminal.get("lambda_invoked") is False and
         terminal.get("campaign_admission") is False and
         terminal.get("benchmark_eligible") is False,
         "CURRENT_W_T01_TERMINAL_BINDING")

    _check_fetch_receipt(input_fetch, "input", {**INPUT, "key": INPUT["key"]})
    runtime = contract["runtime"]
    for name, receipt in (("image", image_fetch), ("python_overlay", overlay_fetch)):
        expected = runtime[name]
        _check_fetch_receipt(receipt, name, expected)
    fetch_rows = witness.get("s3", {}).get("host_presigned_get_receipts")
    receipt_by_name = {"input": input_fetch, "image": image_fetch,
                       "python_overlay": overlay_fetch}
    need(isinstance(fetch_rows, list) and {row.get("object") for row in fetch_rows} == set(receipt_by_name),
         "CURRENT_W_T01_FETCH_RECEIPT_SET")
    for row in fetch_rows:
        receipt = receipt_by_name[row["object"]]
        ref = refs[{"input": "input_fetch_receipt", "image": "image_fetch_receipt",
                    "python_overlay": "overlay_fetch_receipt"}[row["object"]]]
        need(row.get("receipt_bytes") == ref["bytes"] and
             row.get("receipt_sha256") == ref["sha256"] and
             row.get("object_sha256") == receipt.get("sha256"),
             "CURRENT_W_T01_FETCH_RECEIPT_JOIN")

    audit_ref = qualification.get("current_w_t01_raw_audit")
    need(audit_ref == CURRENT_RAW_AUDIT_REF, "CURRENT_W_T01_RAW_AUDIT_REF_REQUIRED")
    audit, _, audit_raw = load_ref(root, audit_ref, bound)
    returned_refs.append(audit_ref)
    audit_proof = audit.get("proof", {})
    official = audit_proof.get("official_run_metadata", {})
    hosted_run = hosted.get("hosted_run", {})
    need(audit.get("schema") == "t7-raw-semantic-audit-v1" and
         audit.get("status") == "OFFLINE_RAW_ARTIFACT_AUDIT_PASSED_LOCAL_FUNCTIONAL_ONLY" and
         audit.get("scope") == "LOCAL_T01_SF1_FUNCTIONAL_ONLY" and
         audit.get("run") == hosted_run.get("run_id") and
         audit.get("head_sha") == hosted_run.get("sha") and
         audit.get("campaign_admission") is False and
         audit.get("deployment_authorized") is False and
         audit.get("lambda_invoked") is False,
         "CURRENT_W_T01_RAW_AUDIT_SCOPE")
    need(hosted.get("schema") == "current-t01-hosted-result-provenance-v1" and
         hosted.get("status") == "HOSTED_T01_RESULT_CLOSED_NOT_CAMPAIGN_ADMISSION" and
         hosted.get("scope") == "LOCAL_T01_SF1_FUNCTIONAL_ONLY" and
         hosted.get("root_review", {}).get("sha256") == refs["root_review"]["sha256"] and
         hosted.get("root_review", {}).get("bytes") == refs["root_review"]["bytes"] and
         hosted.get("result", {}).get("witness", {}).get("sha256") == refs["witness"]["sha256"] and
         hosted.get("result", {}).get("witness", {}).get("bytes") == refs["witness"]["bytes"] and
         hosted.get("result", {}).get("terminal", {}).get("sha256") == refs["terminal"]["sha256"] and
         hosted.get("result", {}).get("terminal", {}).get("bytes") == refs["terminal"]["bytes"],
         "CURRENT_W_T01_HOSTED_RESULT_BINDING")
    need(hosted_run.get("event_name") == "workflow_dispatch" and
         hosted_run.get("repository") == review.get("expected_repository") and
         hosted_run.get("ref") == review.get("expected_ref") and
         isinstance(hosted_run.get("run_id"), str) and hosted_run["run_id"].isdigit() and
         str(int(hosted_run["run_id"])) == hosted_run["run_id"] and
         isinstance(hosted_run.get("run_attempt"), str) and hosted_run["run_attempt"].isdigit() and
         str(int(hosted_run["run_attempt"])) == hosted_run["run_attempt"] and
         int(hosted_run["run_attempt"]) >= 1 and
         hosted_run.get("sha") == official.get("head_sha") and
         hosted_run.get("run_id") == str(official.get("run_id")) and
         hosted_run.get("run_attempt") == str(official.get("run_attempt")) and
         official.get("metadata_status") == "completed" and official.get("conclusion") == "success" and
         official.get("event") == "workflow_dispatch" and
         hosted.get("claims") == {"campaign_admission": False, "lambda_invoked": False,
                                  "memory_qualification": False, "performance_qualification": False},
         "CURRENT_W_T01_HOSTED_RUN_BINDING")
    need(audit_proof.get("contract_sha256") == refs["contract"]["sha256"] and
         audit_proof.get("request_plan_sha256") == refs["request_plan"]["sha256"] and
         audit_proof.get("root_review_sha256") == refs["root_review"]["sha256"] and
         audit_proof.get("provenance_sha256") == refs["hosted_run_receipt"]["sha256"] and
         audit_proof.get("worker_identities", {}).get("build") == CURRENT_W["worker_zip_sha256"] and
         audit_proof.get("worker_identities", {}).get("telemetry") == CURRENT_W["telemetry_layer_sha256"] and
         audit_proof.get("worker_result", {}).get("query_success") is True and
         audit_proof.get("worker_result", {}).get("correctness_success") is True and
         audit_proof.get("worker_result", {}).get("measured_digest_match") is True and
         audit_proof.get("worker_result", {}).get("rows") == INPUT["rows"] and
         audit_proof.get("trace_integrity", {}).get("complete") is True and
         audit_proof.get("trace_integrity", {}).get("unfinished_spans") == 0,
         "CURRENT_W_T01_RAW_AUDIT_CHAIN_JOIN")
    raw_members = {row.get("path"): row for row in audit_proof.get("raw_artifact_member_hashes", [])
                   if isinstance(row, dict)}
    for name, ref in (("witness-v1.json", refs["witness"]),
                      ("terminal.json", refs["terminal"])):
        row = raw_members.get(name, {})
        need(row.get("bytes") == ref["bytes"] and row.get("sha256") == ref["sha256"],
             "CURRENT_W_T01_RAW_MEMBER_JOIN:" + name)
    audited_fetches = {row.get("name"): row for row in audit_proof.get("fetch_receipts", [])
                       if isinstance(row, dict)}
    for name, chain_key in (("input-fetch.json", "input_fetch_receipt"),
                            ("image-fetch.json", "image_fetch_receipt"),
                            ("overlay-fetch.json", "overlay_fetch_receipt")):
        row = audited_fetches.get(name, {})
        ref = refs[chain_key]
        need(row.get("bytes") == ref["bytes"] and row.get("sha256") == ref["sha256"],
             "CURRENT_W_T01_RAW_FETCH_JOIN:" + name)

    # Do not allow a local witness for a different binary to qualify the T role
    # that will route to the output-role Lambda deployment.
    shared = shared_identity if shared_identity is not None else qualification.get("shared_worker_identity")
    if shared is not None:
        need(isinstance(shared, dict) and
             shared.get("package_sha256") == CURRENT_W["worker_zip_sha256"] and
             shared.get("telemetry_layer_sha256") == CURRENT_W["telemetry_layer_sha256"] and
             shared.get("source_freeze_sha256") == CURRENT_W["source_manifest_sha256"],
             "CURRENT_W_T01_NOT_THE_SHARED_DEPLOYED_WORKER")
    return returned_refs


def validate_candidate(root, qualification, shared_identity, bound, legacy_validator) -> list[dict]:
    """Proposed versioned dispatch; caller supplies the unchanged v1 validator."""
    has_legacy = "local_t_witness_chain" in qualification
    has_current = "current_w_t01_bootstrap_chain" in qualification
    need(has_legacy or has_current, "T_WITNESS_CHAIN_REQUIRED")
    need(not has_current or has_legacy, "CURRENT_T01_LEGACY_WITNESS_REQUIRED")
    refs = []
    if has_legacy:
        need(callable(legacy_validator), "LEGACY_T_WITNESS_VALIDATOR_REQUIRED")
        # When current W evidence is also present, preserve the legacy proof as
        # historical evidence without relabeling it as the deployed worker.
        # Legacy-only callers retain the original shared-identity requirement.
        legacy_identity = (shared_identity if not has_current else
                           {"source_freeze_sha256": FIXED_WITNESS_REFS["worker_source_freeze"]["sha256"]})
        refs.extend(legacy_validator(root, qualification, legacy_identity, bound))
    if has_current:
        need(isinstance(shared_identity, dict), "CURRENT_W_T01_SHARED_IDENTITY_REQUIRED")
        refs.extend(validate_current_w_bootstrap(root, qualification, bound, shared_identity))
    unique = {}
    for ref in refs:
        previous = unique.get(ref["path"])
        need(previous is None or previous["sha256"] == ref["sha256"],
             "T_WITNESS_CHAIN_HASH_CONFLICT")
        unique[ref["path"]] = ref
    return [unique[path] for path in sorted(unique)]


def validate(root, qualification, shared_identity, bound):
    """Validate legacy 257-row witness and/or current full-SF1 T01 proof."""
    return validate_candidate(root, qualification, shared_identity, bound, _validate_legacy)
