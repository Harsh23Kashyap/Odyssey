"""Isolated readiness budget epoch verifier; no canonical writes or gate issuance."""
from __future__ import annotations
import hashlib
import json
import re
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

_SHA = re.compile(r"^[0-9a-f]{64}$")
DRAFT_SHA256 = "87aa57378c25394bddb85f68bc50bc92c4867dc23d16c89bba4d2e72759f8b69"
BASELINE_IDENTITY = {
    "source_freeze_sha256": "0f600b9cf95860030e78cbe7e6185b48375ae82c8960982322393a0e19f6c039",
    "build_manifest_sha256": "0e6407e2ea1166faad0e02eae50fda4177fc3460cc875f6a9ec7d57e12c01715",
    "bootstrap_sha256": "6d958f2a5d10b19ae850653b6e1381c52d714dfeadbddd5b3ac63d20a71f4bc3",
    "helper_sha256": "8fbd1ad2b3e62b2ce728d6b416e423027529eacc7b89f10786154b59305bd1e9",
    "launcher_sha256": "171b69ce291245c2585ee45546f4e2e77bdbced1dd27a58ad0c16190d269989b",
    "worker_package_sha256": "20a7d986c6f94d6704402bd7a7e91727300aa224d523934917f3137cac5c6b8c",
    "telemetry_layer_sha256": "f9058d855509641c22fe3e85373b807c0f6520cc7addd6ef2ffe5f903b42bac8",
}
BASELINE_LEDGER_SHA256 = "df5df1e3859e14ea9194d4b07489582772c8e60fd367de76d9d83fa107b279d8"
BASELINE_LEDGER_BYTES = 27262026
CONTROLLER_PATHS = frozenset({
    "python/hosted_native_adoption/hosted_native_adoption_candidate.py",
    "evidence/qualification/in-region-archive-auditor-v1/deploy-stage-v1/admission.py",
    "python/archive.py",
    "python/budget_policy.py",
    "python/campaign.py",
    "python/controller.py",
    "python/native_test_evidence_reuse.py",
    "python/fresh_qualification_budget_policy.py",
    "python/fresh_qualification_budget_contract.json",
    "python/fresh_qualification_budget_approval.json",
    "python/current_generation_archive_auditor.py",
    "python/current_generation_archive_auditor_policy.json",
    "python/local_native_qualification_compatibility.py",
    "python/readiness_budget_epoch_admission.py",
    "python/readiness_cell_cap_extension.py",
    "python/readiness_budget_epoch_approval.json",
    "python/readiness_budget_epoch_contract.json",
    "python/readiness_budget_epoch_policy.py",
    "tests/test_budget_reallocation.py",
    "tests/test_cell_cap_amendment.py",
    "tests/test_controller_current_generation_auditor.py",
    "tests/test_native_test_evidence_reuse.py",
    "tests/test_current_generation_archive_auditor.py",
    "tests/test_local_native_qualification_compatibility.py",
    "tests/test_readiness_budget_epoch_admission.py",
    "tests/test_readiness_budget_epoch_policy.py",
    "tests/test_telemetry_memory_pool.py",
    "tests/test_worker_build_inputs.py",
    "tests/test_phase_continuation.py",
    "tests/test_fresh_qualification_budget_policy.py",
})
ARTIFACT_FIELDS = (
    "bootstrap_sha256", "helper_sha256", "launcher_sha256",
    "worker_package_sha256", "telemetry_layer_sha256",
)
PROFILE_FIELDS = (
    "architecture", "bootstrap_build_profile", "extension_build_profile",
    "extension_profile_override", "launcher_rlimit_as_bytes",
    "extension_payload_install_path", "remote_trace_memory_identity",
)
class PolicyError(ValueError):
    pass
def need(ok, code):
    if not ok:
        raise PolicyError(code)
def is_sha(value):
    return isinstance(value, str) and _SHA.fullmatch(value) is not None
def parse_jsonl(raw, label):
    need(isinstance(raw, bytes), label + "_BYTES_REQUIRED")
    need(len(raw) <= 64 * 1024 * 1024, label + "_SIZE_LIMIT")
    if not raw:
        return []
    need(raw.endswith(b"\n"), label + "_FINAL_NEWLINE")
    rows = []
    for line in raw.splitlines():
        need(bool(line), label + "_BLANK_LINE")
        try:
            row = json.loads(line)
        except (UnicodeDecodeError, json.JSONDecodeError):
            raise PolicyError(label + "_INVALID_JSONL") from None
        need(isinstance(row, dict), label + "_ROW_NOT_OBJECT")
        rows.append(row)
    return rows
def ledger_accounting(rows, label):
    counts = Counter()
    dispatches = {}
    outcomes = set()
    for row in rows:
        kind = row.get("record_type")
        need(kind in ("DISPATCH", "OUTCOME", "RESOLUTION"), label + "_UNKNOWN_RECORD_TYPE")
        need(row.get("block") == "readiness", label + "_WRONG_BLOCK")
        attempt = row.get("attempt_id")
        need(isinstance(attempt, str) and attempt, label + "_ATTEMPT_ID")
        if kind == "DISPATCH":
            cell = row.get("cell_id")
            need(isinstance(cell, str) and cell, label + "_CELL_ID")
            need(attempt not in dispatches, label + "_DUPLICATE_DISPATCH")
            dispatches[attempt] = row
            counts[cell] += 1
        else:
            need(attempt in dispatches, label + "_ORPHAN_OUTCOME")
            need(attempt not in outcomes, label + "_DUPLICATE_OUTCOME")
            need(dispatches[attempt].get("cell_id") == row.get("cell_id"), label + "_OUTCOME_CELL")
            if kind == "RESOLUTION":
                need(row.get("outcome") == "DEFINITE_REJECTION_NO_EXECUTION"
                     and row.get("cohort") == "excluded"
                     and isinstance(row.get("proof_path"), str) and row.get("proof_path")
                     and is_sha(row.get("proof_sha256"))
                     and row.get("attempt_cap_refunded") is False
                     and row.get("qualification") == {"benchmark_eligible": False},
                     label + "_RESOLUTION_NOT_CONTROLLER_VERIFIED")
            outcomes.add(attempt)
    return counts, dispatches, outcomes
MAX_LEDGER_BYTES = 4 * 1024 * 1024 * 1024
MAX_LEDGER_LINE_BYTES = 16 * 1024 * 1024
_VALIDATED_LEDGER_SEAL = object()
_VALIDATED_NATIVE_EPOCH_SEAL = object()
READINESS_CONTRACT_SHA256 = "66b474bd05d52410ee378eda697ac2c3d242b494305d4efccb6677936ec3db6d"
READINESS_APPROVAL_SHA256 = "ac1ab33417af56d37c4aacec2ce025bcb5e09aac07240c4f5111ba86aa9c5cd5"

@dataclass(frozen=True)
class ValidatedNativeEpochBinding:
    """Sealed result of the candidate's reviewed native chain verifier."""
    contract_sha256: str
    approval_sha256: str
    generation: dict
    build_identity: dict
    generation_index_sha256: str
    deployment_identity: dict
    transition_sha256: str
    review_sha256: str
    activation_sha256: str
    verifier_status: str
    _seal: object = field(default=None, repr=False, compare=False)

def _seal_validated_native_epoch_binding(*, contract_sha256, approval_sha256,
                                         generation, build_identity,
                                         generation_index_sha256, deployment_identity,
                                         transition_sha256, review_sha256,
                                         activation_sha256, verifier_result):
    """Candidate-only constructor; callers must first verify the pinned review chain."""
    need(contract_sha256 == READINESS_CONTRACT_SHA256, "NATIVE_EPOCH_CONTRACT_BINDING")
    need(approval_sha256 == READINESS_APPROVAL_SHA256, "NATIVE_EPOCH_APPROVAL_BINDING")
    need(all(is_sha(x) for x in (generation_index_sha256, transition_sha256,
                                 review_sha256, activation_sha256)), "NATIVE_EPOCH_REVIEW_HASH")
    need(isinstance(generation, dict) and isinstance(build_identity, dict)
         and isinstance(deployment_identity, dict), "NATIVE_EPOCH_ACTIVE_IDENTITY")
    need(isinstance(verifier_result, dict)
         and verifier_result.get("status") == "NATIVE_QUALIFIED_READINESS_EPOCH_TRANSITION_VERIFIED_NOT_ADMISSION"
         and verifier_result.get("qualified_parent") == {
             "source_freeze_sha256": "7b316c7d04ca2a7cc6ae1fe656ec9a4176aff6c481116c3e14ab06d883482e5d",
             "build_manifest_sha256": "4dcfc75e032868568a72e37f04247dacb9c52db8e90602a9c08f9483e6725f17"}
         and verifier_result.get("active_current") == {
             "source_freeze_sha256": generation.get("source_freeze_sha256"),
             "build_manifest_sha256": generation.get("build_manifest_sha256"),
             "deployment_index_sha256": generation_index_sha256}
         and verifier_result.get("successor") == {
             "source_freeze_sha256": generation.get("source_freeze_sha256"),
             "build_manifest_sha256": generation.get("build_manifest_sha256"),
             "deployment_index_sha256": generation_index_sha256}
         and isinstance(verifier_result.get("changed_paths"), list)
         and verifier_result["changed_paths"] == sorted(set(verifier_result["changed_paths"]))
         and bool(verifier_result["changed_paths"])
         and isinstance(verifier_result.get("native_artifacts"), dict)
         and isinstance(verifier_result.get("proof_refs"), list) and bool(verifier_result["proof_refs"])
         and verifier_result.get("scientific_qualification_reuse") is False
         and verifier_result.get("campaign_admission") is False
         and verifier_result.get("deployment_authorized") is False,
         "NATIVE_EPOCH_CHAIN_NOT_VERIFIED")
    return ValidatedNativeEpochBinding(
        contract_sha256, approval_sha256, dict(generation), dict(build_identity),
        generation_index_sha256, dict(deployment_identity), transition_sha256,
        review_sha256, activation_sha256, verifier_result["status"],
        _VALIDATED_NATIVE_EPOCH_SEAL)

@dataclass
class ValidatedLedgerState:
    path: str
    baseline_bytes: int
    baseline_sha256: str
    total_bytes: int
    offset: int
    dev: int
    inode: int
    mtime_ns: int
    ctime_ns: int
    prefix_sha256: str
    prefix_hasher: object = field(repr=False)
    baseline_counts: dict = field(default_factory=dict)
    baseline_dispatches: dict = field(default_factory=dict)
    baseline_outcomes: set = field(default_factory=set)
    counts: Counter = field(default_factory=Counter)
    dispatches: dict = field(default_factory=dict)
    outcomes: set = field(default_factory=set)
    _seal: object = field(default=None, repr=False)

def _ledger_row(raw_line, label):
    need(bool(raw_line) and raw_line.endswith(b"\n"), label + "_LINE_TERMINATION")
    need(len(raw_line) <= MAX_LEDGER_LINE_BYTES, label + "_LINE_SIZE_LIMIT")
    try:
        row=json.loads(raw_line)
    except (UnicodeDecodeError,json.JSONDecodeError):
        raise PolicyError(label + "_INVALID_JSONL") from None
    need(isinstance(row,dict),label + "_ROW_NOT_OBJECT")
    return row

def _apply_ledger_state_row(state,row,label,baseline=False):
    kind=row.get("record_type")
    need(kind in ("DISPATCH","OUTCOME","RESOLUTION"),label+"_UNKNOWN_RECORD_TYPE")
    need(row.get("block")=="readiness",label+"_WRONG_BLOCK")
    attempt=row.get("attempt_id")
    need(isinstance(attempt,str) and attempt,label+"_ATTEMPT_ID")
    if kind=="DISPATCH":
        cell=row.get("cell_id")
        need(isinstance(cell,str) and cell,label+"_CELL_ID")
        need(attempt not in state.dispatches,label+"_DUPLICATE_DISPATCH")
        state.dispatches[attempt]=row
        state.counts[cell]+=1
        if baseline:
            need(attempt not in state.baseline_dispatches,label+"_DUPLICATE_BASELINE_DISPATCH")
            state.baseline_dispatches[attempt]=row
            state.baseline_counts[cell]=state.baseline_counts.get(cell,0)+1
        return
    need(attempt in state.dispatches,label+"_ORPHAN_OUTCOME")
    need(attempt not in state.outcomes,label+"_DUPLICATE_OUTCOME")
    need(state.dispatches[attempt].get("cell_id")==row.get("cell_id"),label+"_OUTCOME_CELL")
    if kind=="RESOLUTION":
        need(row.get("outcome")=="DEFINITE_REJECTION_NO_EXECUTION"
             and row.get("cohort")=="excluded"
             and isinstance(row.get("proof_path"),str) and row.get("proof_path")
             and is_sha(row.get("proof_sha256"))
             and row.get("attempt_cap_refunded") is False
             and row.get("qualification")=={"benchmark_eligible":False},
             label+"_RESOLUTION_NOT_CONTROLLER_VERIFIED")
    state.outcomes.add(attempt)
    if baseline:
        state.baseline_outcomes.add(attempt)

def create_validated_ledger_state(path,contract):
    """Stream and account a bounded append-only JSONL ledger without retaining its bytes."""
    path=Path(path)
    if path.is_symlink() or not path.is_file():
        raise PolicyError("OBSERVED_LEDGER_MISSING_OR_SYMLINK")
    st=path.stat()
    if st.st_size>MAX_LEDGER_BYTES:
        raise PolicyError("OBSERVED_LEDGER_TOTAL_SIZE_LIMIT")
    ref=contract["baseline_ledger"]
    baseline_bytes=ref.get("bytes")
    need(type(baseline_bytes) is int and 0<baseline_bytes<=st.st_size,"BASELINE_LENGTH")
    prefix=hashlib.sha256()
    baseline_prefix=hashlib.sha256()
    state=ValidatedLedgerState(str(path.resolve()),baseline_bytes,ref.get("sha256"),0,0,
                               st.st_dev,st.st_ino,st.st_mtime_ns,st.st_ctime_ns,"",prefix,
                               _seal=_VALIDATED_LEDGER_SEAL)
    with path.open("rb") as stream:
        while True:
            line=stream.readline(MAX_LEDGER_LINE_BYTES+1)
            if not line:
                break
            need(len(line)<=MAX_LEDGER_LINE_BYTES,"OBSERVED_LINE_SIZE_LIMIT")
            end=state.total_bytes+len(line)
            need(end<=MAX_LEDGER_BYTES,"OBSERVED_LEDGER_TOTAL_SIZE_LIMIT")
            is_baseline=end<=baseline_bytes
            need(state.total_bytes>=baseline_bytes or end<=baseline_bytes,
                 "BASELINE_PREFIX_NOT_LINE_ALIGNED")
            row=_ledger_row(line,"OBSERVED")
            prefix.update(line)
            if is_baseline:
                baseline_prefix.update(line)
            _apply_ledger_state_row(state,row,"OBSERVED",baseline=is_baseline)
            state.total_bytes=end
    state.offset=state.total_bytes
    state.prefix_sha256=prefix.hexdigest()
    after=path.stat()
    need((after.st_dev,after.st_ino,after.st_size,after.st_mtime_ns,after.st_ctime_ns)
         ==(st.st_dev,st.st_ino,st.st_size,st.st_mtime_ns,st.st_ctime_ns),
         "OBSERVED_LEDGER_CHANGED_DURING_STREAM")
    need(state.total_bytes>=baseline_bytes and state.offset>=baseline_bytes,"BASELINE_LENGTH")
    need(baseline_prefix.hexdigest()==ref.get("sha256"),"BASELINE_HASH")
    need(len(state.baseline_dispatches)==50 and len(state.baseline_outcomes)==50
         and set(state.baseline_dispatches)==state.baseline_outcomes,"BASELINE_RECORD_COUNTS")
    need(state.baseline_counts==contract["scope"]["baseline_current_campaign_dispatches"],
         "BASELINE_CELL_COUNTS")
    need(set(state.dispatches)==state.outcomes,"UNRESOLVED_ATTEMPT_PRESENT")
    return state

def refresh_validated_ledger_state(path,state):
    """Consume only newly appended complete rows while holding shared_budget_lock."""
    need(isinstance(state,ValidatedLedgerState) and state._seal is _VALIDATED_LEDGER_SEAL,
         "VALIDATED_LEDGER_STATE_REQUIRED")
    path=Path(path)
    need(not path.is_symlink() and path.is_file(),"OBSERVED_LEDGER_MISSING_OR_SYMLINK")
    st=path.stat()
    need((st.st_dev,st.st_ino)==(state.dev,state.inode),"OBSERVED_LEDGER_IDENTITY_CHANGED")
    need(state.offset<=st.st_size<=MAX_LEDGER_BYTES,"OBSERVED_LEDGER_SIZE_CHANGED")
    if st.st_size==state.offset:
        need((st.st_mtime_ns,st.st_ctime_ns)==(state.mtime_ns,state.ctime_ns),
             "OBSERVED_LEDGER_SAME_SIZE_METADATA_CHANGED")
        return state
    prefix=hashlib.sha256()
    remaining=state.offset
    with path.open("rb") as stream:
        while remaining:
            chunk=stream.read(min(1024*1024,remaining))
            need(bool(chunk),"OBSERVED_LEDGER_PREFIX_TRUNCATED")
            prefix.update(chunk);remaining-=len(chunk)
        need(prefix.hexdigest()==state.prefix_sha256,"OBSERVED_LEDGER_PREFIX_CHANGED")
        stream.seek(state.offset)
        while True:
            line=stream.readline(MAX_LEDGER_LINE_BYTES+1)
            if not line:
                break
            need(len(line)<=MAX_LEDGER_LINE_BYTES,"OBSERVED_LINE_SIZE_LIMIT")
            state.total_bytes+=len(line)
            need(state.total_bytes<=MAX_LEDGER_BYTES,"OBSERVED_LEDGER_TOTAL_SIZE_LIMIT")
            row=_ledger_row(line,"OBSERVED")
            _apply_ledger_state_row(state,row,"OBSERVED",baseline=False)
            state.prefix_hasher.update(line)
        state.offset=stream.tell()
    after=path.stat()
    need(state.offset==st.st_size and (after.st_dev,after.st_ino,after.st_size,after.st_mtime_ns,after.st_ctime_ns)
         ==(st.st_dev,st.st_ino,st.st_size,st.st_mtime_ns,st.st_ctime_ns),
         "OBSERVED_LEDGER_APPEND_NOT_ATOMIC")
    state.prefix_sha256=state.prefix_hasher.hexdigest()
    state.mtime_ns=st.st_mtime_ns
    state.ctime_ns=st.st_ctime_ns
    need(set(state.dispatches)==state.outcomes,"UNRESOLVED_ATTEMPT_PRESENT")
    return state

def validate_approval(contract, approval):
    need(contract.get("schema") == "readiness-budget-epoch-contract-v1", "CONTRACT_SCHEMA")
    need(contract.get("status") == "APPROVED_SOURCE_CANDIDATE_NOT_ACTIVE", "CONTRACT_STATUS")
    need(contract.get("draft_sha256") == DRAFT_SHA256 and contract.get("draft_ref", {}).get("sha256") == DRAFT_SHA256, "DRAFT_IDENTITY")
    canonical_approval = hashlib.sha256(json.dumps(approval, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    need(contract.get("approval_record_canonical_sha256") == canonical_approval, "APPROVAL_RECORD_CANONICAL_HASH")
    approval_ref = contract.get("approval_record_ref", {})
    need(approval_ref.get("path") == "evidence/qualification/readiness-budget-epoch-v1/approval-record.json"
         and approval_ref.get("sha256") == hashlib.sha256((json.dumps(approval, sort_keys=True, indent=2) + "\n").encode()).hexdigest(),
         "APPROVAL_RECORD_RAW_REFERENCE")
    need(contract.get("baseline_ledger", {}).get("sha256") == BASELINE_LEDGER_SHA256
         and contract.get("baseline_ledger", {}).get("bytes") == BASELINE_LEDGER_BYTES, "BASELINE_LEDGER_BINDING")
    expected_refs = {
        "budget_policy_source":("python/budget_policy.py","0b7a789120623e6b3b7673ed4a7bb0a4a2d8374af898df6d591261957bcd0e54"),
        "campaign_config":("config/campaign.json","68d26e8c6a005fe9054bf40c4bb4b0dccb923c082979c867f2401735563e43da"),
        "current_source_freeze":("evidence/source/freeze.json",BASELINE_IDENTITY["source_freeze_sha256"]),
        "current_build_manifest":("evidence/build/manifest.json",BASELINE_IDENTITY["build_manifest_sha256"]),
        "readiness_ledger":("evidence/raw/readiness.jsonl",BASELINE_LEDGER_SHA256),
        "historical_r10_budget_snapshot":("evidence/budget/r10-readiness-allocation-amendment.json","2ff4563edc82ea41eed43716ed6ed80e493431c0e3ee937d6e3978709b147d75"),
        "direct_r10_plus_60_approval":("evidence/receipts/approvals/r10-readiness-plus-60-2026-10-20.json","3894fade5a70fcb57cf6c97570ab7dadcbe23da33e1711bc431476e846a677d3"),
        "telemetry_allocation_contract":("config/telemetry-allocation-contract-v2.json","a3cc3cc9d0dc5da17849b20e0453ecb0b8ca1e46b5c36492497269a5062b130d"),
        "configured_within_global_decision_ref":("evidence/decisions/r10-within-global-reallocation-proposed.json","075ee4fa0727bb19540b8e02f809181829dfedc629cba3384afa58b8712aaa41"),
    }
    refs=contract.get("input_refs",{})
    need(all(refs.get(key,{}).get("path")==path and refs.get(key,{}).get("sha256")==digest
             for key,(path,digest) in expected_refs.items()), "INPUT_EVIDENCE_BINDING")
    build = contract.get("build_identity", {})
    generation = contract.get("generation", {})
    for field, value in BASELINE_IDENTITY.items():
        need(build.get(field) == value, "BASELINE_BUILD_IDENTITY:" + field)
    need(generation.get("source_freeze_sha256") == BASELINE_IDENTITY["source_freeze_sha256"]
         and generation.get("build_manifest_sha256") == BASELINE_IDENTITY["build_manifest_sha256"]
         and generation.get("worker_package_sha256") == BASELINE_IDENTITY["worker_package_sha256"]
         and generation.get("telemetry_layer_sha256") == BASELINE_IDENTITY["telemetry_layer_sha256"], "BASELINE_GENERATION_IDENTITY")
    need(contract.get("scientific_qualification_reuse") is False, "SCIENTIFIC_REUSE_FORBIDDEN")
    scope = contract.get("scope")
    need(isinstance(scope, dict), "SCOPE_MISSING")
    numeric_scope_fields = ("baseline_current_campaign_dispatch_count", "baseline_current_build_dispatches", "cell_count", "historical_readiness_dispatches", "charged_before", "max_additional_per_cell", "max_new_build_dispatches", "shared_ceiling_before", "shared_ceiling_after", "global_attempt_ceiling_before", "global_attempt_ceiling_after")
    need(all(type(scope.get(name)) is int for name in numeric_scope_fields), "SCOPE_NUMERIC_TYPES")
    need(scope.get("baseline_current_campaign_dispatch_count") == 50
         and scope.get("baseline_current_build_dispatches") == 0, "BASELINE_BUILD_DISPATCH_COUNT")
    need(scope.get("cell_count") == 40 and len(scope.get("baseline_current_campaign_dispatches", {})) == 40, "CELL_SCOPE")
    expected_cells = {f"Q{q}-sf{sf}-m10240-n{nodes}" for q in (1,3,6,9,18) for sf in (1,2,5,10) for nodes in (1,2)}
    need(set(scope["baseline_current_campaign_dispatches"]) == expected_cells, "CELL_NAMES")
    need(all(type(value) is int and value >= 0 for value in scope["baseline_current_campaign_dispatches"].values()), "CELL_COUNT_TYPES")
    need(sum(scope["baseline_current_campaign_dispatches"].values()) == 50, "BASELINE_CELL_SUM")
    need(scope.get("historical_readiness_dispatches") == 101, "HISTORICAL_CHARGES")
    need(scope.get("baseline_current_campaign_dispatch_count") == 50 and scope.get("baseline_current_build_dispatches") == 0, "CURRENT_BASELINE_CHARGES")
    need(scope.get("charged_before") == 151, "BASELINE_CHARGES")
    need(scope.get("max_additional_per_cell") == 2 and scope.get("max_new_build_dispatches") == 80, "ADDITION_LIMITS")
    need(scope.get("shared_ceiling_before") == 181 and scope.get("shared_ceiling_after") == 231, "SHARED_CEILINGS")
    need(scope.get("global_attempt_ceiling_before") == 15584
         and scope.get("global_attempt_ceiling_after") == 15584, "GLOBAL_CEILING_CHANGED")
    need(scope.get("dispatch_refunds") is False, "REFUND_POLICY")
    expected_other = {"auxiliary":992,"calibration":634,"confirmation":3840,"discovery":3840,
                      "faults":16,"overhead":2291,"reserve":3840,"stress":51}
    need(all(type(value) is int for value in scope.get("other_allocations_before", {}).values())
         and all(type(value) is int for value in scope.get("other_allocations_after", {}).values()), "OTHER_ALLOCATION_TYPES")
    need(scope.get("other_allocations_before") == expected_other
         and scope.get("other_allocations_after") == expected_other, "OTHER_ALLOCATIONS_CHANGED")
    expected = {
        "schema": "readiness-budget-user-approval-observation-v1",
        "status": "USER_APPROVED_RECORDED",
        "call_id": "call_b61bd67e4d5f436c98382020f532f024",
        "response": "Approve +50 readiness attempts; global ceiling unchanged",
        "authenticated_signature": False,
        "cryptographic_consent_claimed": False,
        "recorded_from": "conversation_response_relayed_by_parent",
        "scope": {
            "additional_shared_readiness_attempts": 50,
            "shared_readiness_ceiling_before": 181,
            "shared_readiness_ceiling_after": 231,
            "additional_limit_per_cell": 2,
            "cell_count": 40,
            "global_attempt_ceiling": 15584,
            "other_allocations_unchanged": True,
            "preserve_prior_charges": True,
        },
    }
    for key, value in expected.items():
        need(approval.get(key) == value, "APPROVAL_BINDING:" + key)
def validate_compatibility(old, new, changed_paths):
    """Compare full source/native closures; never grants old scientific gate reuse."""
    need(isinstance(old, dict) and isinstance(new, dict), "COMPAT_IDENTITIES")
    old_sources, new_sources = old.get("source_map"), new.get("source_map")
    old_inputs, new_inputs = old.get("worker_input_map"), new.get("worker_input_map")
    need(isinstance(old_sources, dict) and isinstance(new_sources, dict), "COMPAT_SOURCE_MAPS")
    need(isinstance(old_inputs, dict) and bool(old_inputs) and isinstance(new_inputs, dict), "COMPAT_INPUT_MAPS")
    for mapping, label in ((old_sources, "OLD_SOURCE"), (new_sources, "NEW_SOURCE"),
                           (old_inputs, "OLD_INPUT"), (new_inputs, "NEW_INPUT")):
        need(all(isinstance(p, str) and is_sha(h) for p, h in mapping.items()), label + "_HASHES")
    need(old_inputs == new_inputs, "COMPAT_NATIVE_INPUTS_CHANGED")
    delta = sorted(p for p in set(old_sources) | set(new_sources)
                   if old_sources.get(p) != new_sources.get(p))
    need(isinstance(changed_paths, list) and changed_paths == sorted(set(changed_paths)), "COMPAT_DELTA_CANONICAL")
    need(bool(delta) and delta == changed_paths, "COMPAT_DELTA_NOT_DERIVED")
    need(set(delta) <= CONTROLLER_PATHS, "COMPAT_NONCONTROLLER_PATH_CHANGED")
    for field in ARTIFACT_FIELDS + PROFILE_FIELDS:
        need(old.get(field) == new.get(field), "COMPAT_ARTIFACT_OR_PROFILE_CHANGED:" + field)
    need(old.get("generation", {}).get("source_freeze_sha256") != new.get("generation", {}).get("source_freeze_sha256")
         and old.get("generation", {}).get("build_manifest_sha256") != new.get("generation", {}).get("build_manifest_sha256"),
         "COMPAT_EPOCH_NOT_ADVANCED")
    need(old.get("function_base") == new.get("function_base") and isinstance(new.get("function_base"), str),
         "COMPAT_FUNCTION_BASE")
    for label, side in (("OLD", old), ("NEW", new)):
        gen = side.get("generation")
        need(isinstance(gen, dict), "COMPAT_" + label + "_GENERATION")
        required = ("source_freeze_sha256", "build_manifest_sha256", "worker_package_sha256",
                    "telemetry_layer_sha256", "function_prefix")
        need(set(gen) == set(required), "COMPAT_" + label + "_GENERATION_FIELDS")
        need(all(isinstance(gen.get(k), str) and gen[k] for k in required), "COMPAT_" + label + "_GENERATION_FIELDS")
        for field in required[:-1]:
            need(is_sha(gen[field]), "COMPAT_" + label + "_GENERATION_HASH:" + field)
        expected_prefix = side["function_base"] + "-g" + gen["source_freeze_sha256"][:12] + "-" + gen["build_manifest_sha256"][:8]
        need(gen["function_prefix"] == expected_prefix, "COMPAT_" + label + "_FUNCTION_PREFIX")
        need(gen["worker_package_sha256"] == side.get("worker_package_sha256"), "COMPAT_" + label + "_PACKAGE")
        need(gen["telemetry_layer_sha256"] == side.get("telemetry_layer_sha256"), "COMPAT_" + label + "_LAYER")
        need(side.get("scientific_qualification_reuse") is False, "COMPAT_SCIENTIFIC_REUSE_FORBIDDEN")
    need(new.get("requalification_required") is True, "COMPAT_REQUALIFICATION_REQUIRED")
    return {"status": "CONTROLLER_ONLY_NATIVE_BYTES_EQUAL_SCIENTIFIC_GATES_STALE",
            "changed_paths": delta, "worker_input_count": len(old_inputs),
            "scientific_qualification_reuse": False}
def recompute_epoch_absolute_caps(scope, root=None, config=None):
    """Recompute the exact optional extension from its authority chain, never caller caps."""
    original = {cell:count + scope["max_additional_per_cell"]
                for cell,count in scope["baseline_current_campaign_dispatches"].items()}
    if root is None and config is None:
        return original
    need(root is not None and isinstance(config,dict), "CAP_EXTENSION_CONTEXT_REQUIRED")
    need(config.get("campaign_id")==scope.get("campaign_id")
         and config.get("attempt_ceiling")==scope.get("global_attempt_ceiling_after")==15584,
         "CAP_EXTENSION_CONFIG_SCOPE_MISMATCH")
    from readiness_budget_epoch_admission import load_epoch_inputs
    pinned_contract,_approval,_raw = load_epoch_inputs(root)
    need(pinned_contract["scope"] == scope, "CAP_EXTENSION_PINNED_SCOPE_MISMATCH")
    from budget_policy import approved_cell_caps
    from readiness_cell_cap_extension import apply_readiness_cell_cap_extension
    prior = approved_cell_caps(root, config)
    return apply_readiness_cell_cap_extension(root, config, original, prior)

def validate_epoch(contract, approval, baseline_bytes, observed_bytes,
                   active_generation, active_build_identity, generation_index, deployment, budget_state,
                   compatibility_transition=None, ledger_state=None,
                   reviewed_historical_postbaseline=None, native_epoch_binding=None,
                   generation_index_sha256=None, cap_extension_root=None, cap_extension_config=None):
    """Validate exact baseline prefix, approved attempt ceilings, and active generation."""
    validate_approval(contract, approval)
    scope = contract["scope"]
    baseline_ref = contract.get("baseline_ledger")
    need(isinstance(baseline_ref, dict), "BASELINE_REF")
    if ledger_state is not None:
        need(isinstance(ledger_state,ValidatedLedgerState) and ledger_state._seal is _VALIDATED_LEDGER_SEAL,
             "VALIDATED_LEDGER_STATE_REQUIRED")
        need(ledger_state.baseline_bytes==baseline_ref.get("bytes")
             and ledger_state.baseline_sha256==baseline_ref.get("sha256"),"BASELINE_REF")
        need(ledger_state.offset==ledger_state.total_bytes and set(ledger_state.dispatches)==ledger_state.outcomes,
             "UNRESOLVED_ATTEMPT_PRESENT")
        base_counts=Counter(ledger_state.baseline_counts)
        base_dispatches=ledger_state.baseline_dispatches
        base_outcomes=ledger_state.baseline_outcomes
        counts=Counter(ledger_state.counts)
        dispatches=ledger_state.dispatches
        outcomes=ledger_state.outcomes
    else:
        need(len(baseline_bytes) == baseline_ref.get("bytes"), "BASELINE_LENGTH")
        need(hashlib.sha256(baseline_bytes).hexdigest() == baseline_ref.get("sha256"), "BASELINE_HASH")
        need(observed_bytes.startswith(baseline_bytes), "LEDGER_PREFIX_CHANGED")
        baseline_rows = parse_jsonl(baseline_bytes, "BASELINE")
        observed_rows = parse_jsonl(observed_bytes, "OBSERVED")
        base_counts, base_dispatches, base_outcomes = ledger_accounting(baseline_rows, "BASELINE")
        counts, dispatches, outcomes = ledger_accounting(observed_rows, "OBSERVED")
    need(len(base_dispatches) == 50 and len(base_outcomes) == 50 and set(base_dispatches) == base_outcomes, "BASELINE_RECORD_COUNTS")
    need(dict(base_counts) == scope["baseline_current_campaign_dispatches"], "BASELINE_CELL_COUNTS")
    current_package=contract["generation"]["worker_package_sha256"]
    current_prefix=contract["generation"]["function_prefix"]
    baseline_current_build=sum(
        row.get("deployment_identity",{}).get("package_sha256")==current_package
        or str(row.get("deployment_identity",{}).get("function_name","")).startswith(current_prefix)
        for row in base_dispatches.values())
    need(baseline_current_build == scope["baseline_current_build_dispatches"] == 0,
         "CURRENT_BUILD_BASELINE_COUNT")
    if ledger_state is None:
        need(len(observed_rows) >= len(baseline_rows) and observed_rows[:len(baseline_rows)] == baseline_rows,
             "LEDGER_ROWS_PREFIX_CHANGED")
    need(set(dispatches) == outcomes, "UNRESOLVED_ATTEMPT_PRESENT")
    new_count = len(dispatches) - len(base_dispatches)
    need(new_count >= 0 and new_count <= scope["max_new_build_dispatches"], "NEW_BUILD_CAP")
    need(scope["charged_before"] + new_count <= scope["shared_ceiling_after"], "SHARED_CAP")
    effective_caps = recompute_epoch_absolute_caps(scope, cap_extension_root, cap_extension_config)
    for cell, old_count in scope["baseline_current_campaign_dispatches"].items():
        need(counts.get(cell, 0) <= effective_caps[cell], "PER_CELL_CAP:" + cell)
    expected_generation = contract["generation"]
    expected_build = contract["build_identity"]
    if compatibility_transition is not None and native_epoch_binding is not None:
        need(False, "MULTIPLE_READINESS_EPOCH_BRIDGES")
    if native_epoch_binding is None and compatibility_transition is None:
        need(active_generation == expected_generation, "ACTIVE_GENERATION_MISMATCH")
        need(active_build_identity == expected_build, "ACTIVE_BUILD_IDENTITY_MISMATCH")
    elif compatibility_transition is not None:
        need(isinstance(compatibility_transition, dict)
             and isinstance(compatibility_transition.get("old"), dict)
             and isinstance(compatibility_transition.get("new"), dict), "COMPATIBILITY_TRANSITION_MISSING")
        transition = validate_compatibility(compatibility_transition["old"], compatibility_transition["new"],
                                            compatibility_transition.get("changed_paths"))
        old_side, new_side = compatibility_transition["old"], compatibility_transition["new"]
        need({k:old_side.get("generation",{}).get(k) for k in expected_generation} == expected_generation,
             "COMPATIBILITY_OLD_GENERATION")
        need({k:old_side.get(k) for k in expected_build} == expected_build, "COMPATIBILITY_OLD_BUILD")
        need({k:new_side.get("generation",{}).get(k) for k in active_generation} == active_generation,
             "COMPATIBILITY_NEW_GENERATION")
        need({k:new_side.get(k) for k in active_build_identity} == active_build_identity, "COMPATIBILITY_NEW_BUILD")
        need(transition.get("scientific_qualification_reuse") is False, "SCIENTIFIC_REUSE_FORBIDDEN")
        expected_generation = active_generation
    else:
        need(isinstance(native_epoch_binding, ValidatedNativeEpochBinding)
             and native_epoch_binding._seal is _VALIDATED_NATIVE_EPOCH_SEAL,
             "VALIDATED_NATIVE_EPOCH_BINDING_REQUIRED")
        need(native_epoch_binding.contract_sha256 == READINESS_CONTRACT_SHA256
             and native_epoch_binding.approval_sha256 == READINESS_APPROVAL_SHA256,
             "NATIVE_EPOCH_APPROVED_BUDGET_BINDING")
        need(native_epoch_binding.generation == active_generation
             and native_epoch_binding.build_identity == active_build_identity,
             "NATIVE_EPOCH_ACTIVE_IDENTITY_MISMATCH")
        need(generation_index_sha256 == native_epoch_binding.generation_index_sha256,
             "NATIVE_EPOCH_GENERATION_INDEX_MISMATCH")
        need(native_epoch_binding.deployment_identity == {
            key: deployment.get(key) for key in ("function_name", "version", "package_sha256")
        }, "NATIVE_EPOCH_DEPLOYMENT_IDENTITY_MISMATCH")
        expected_generation = active_generation
    need(isinstance(generation_index, dict) and type(generation_index.get("schema_version")) is int
         and generation_index.get("schema_version") == 1 and generation_index.get("generation") == expected_generation,
         "GENERATION_INDEX_MISMATCH")
    rows = generation_index.get("functions")
    need(isinstance(rows, list) and all(isinstance(row, dict) for row in rows), "GENERATION_FUNCTION_ROWS_MISSING")
    ten_gib_rows = [row for row in rows if type(row.get("memory_mb")) is int and row.get("memory_mb") == 10240]
    need(len(ten_gib_rows) == 1, "GENERATION_10G_FUNCTION_ROW_MISSING_OR_DUPLICATED")
    row = ten_gib_rows[0]
    need(isinstance(deployment, dict), "DEPLOYMENT_MISSING")
    expected_name = expected_generation["function_prefix"] + "-m10240"
    need(isinstance(deployment.get("version"), str) and deployment["version"].isdigit()
         and row.get("function_name") == expected_name
         and row.get("version") == deployment.get("version")
         and row.get("package_sha256") == expected_generation["worker_package_sha256"]
         and row.get("source_freeze_sha256") == expected_generation["source_freeze_sha256"]
         and row.get("build_manifest_sha256") == expected_generation["build_manifest_sha256"]
         and row.get("telemetry_layer_sha256") == expected_generation["telemetry_layer_sha256"]
         and deployment.get("function_name") == expected_name
         and deployment.get("package_sha256") == expected_generation["worker_package_sha256"]
         and deployment.get("version") == row.get("version"),
         "DEPLOYMENT_INDEX_ROW_IDENTITY_MISMATCH")
    reviewed_history = reviewed_historical_postbaseline or {}
    need(isinstance(reviewed_history, dict), "HISTORICAL_RESTART_REVIEW_INVALID")
    if native_epoch_binding is None:
        need(not reviewed_history or compatibility_transition is not None,
             "HISTORICAL_POSTBASELINE_REQUIRES_CONTROLLER_TRANSITION")
    else:
        need(not reviewed_history or native_epoch_binding._seal is _VALIDATED_NATIVE_EPOCH_SEAL,
             "HISTORICAL_POSTBASELINE_REQUIRES_REVIEWED_EPOCH_TRANSITION")
    need(all(isinstance(attempt, str) and attempt
             and isinstance(identity, dict)
             and set(identity) == {"function_name", "version", "package_sha256"}
             and isinstance(identity.get("function_name"), str)
             and isinstance(identity.get("version"), str)
             and identity["version"].isdigit()
             and is_sha(identity.get("package_sha256"))
             for attempt, identity in reviewed_history.items()),
         "HISTORICAL_RESTART_REVIEW_INVALID")
    new_attempt_ids = set(dispatches) - set(base_dispatches)
    need(set(reviewed_history).issubset(new_attempt_ids), "HISTORICAL_RESTART_ID_NOT_IN_LEDGER")
    for attempt, row in dispatches.items():
        if attempt in base_dispatches:
            continue
        need(row.get("block") == "readiness"
             and row.get("cell_id") in scope["baseline_current_campaign_dispatches"], "NEW_DISPATCH_SCOPE")
        observed_identity = row.get("deployment_identity")
        if attempt in reviewed_history:
            need(observed_identity == reviewed_history[attempt]
                 and observed_identity != deployment,
                 "HISTORICAL_RESTART_DEPLOYMENT_MISMATCH")
        else:
            need(observed_identity == deployment, "NEW_DISPATCH_GENERATION_MISMATCH")
    allocations = budget_state.get("effective_allocations")
    need(type(budget_state.get("global_attempt_ceiling")) is int and budget_state.get("global_attempt_ceiling") == 15584, "GLOBAL_CEILING")
    need(isinstance(allocations, dict) and all(type(value) is int for value in allocations.values())
         and allocations.get("readiness") == 231, "READINESS_CEILING")
    need({k:v for k,v in allocations.items() if k != "readiness"} == scope["other_allocations_after"],
         "OTHER_ALLOCATIONS")
    return {"status":"POLICY_VALID_NOT_DISPATCH_AUTHORITY",
            "baseline_dispatches":len(base_dispatches),
            "historical_charges_preserved":scope["historical_readiness_dispatches"],
            "new_dispatches":new_count,
            "reviewed_historical_postbaseline_dispatches":len(reviewed_history),
            "total_shared_charges":scope["charged_before"] + new_count,
            "generation":expected_generation,
            "readiness_epoch_bridge": ("NATIVE_REQUALIFICATION" if native_epoch_binding is not None else
                                        "CONTROLLER_ONLY" if compatibility_transition is not None else "NONE"),
            "scientific_qualification_reuse":False}
