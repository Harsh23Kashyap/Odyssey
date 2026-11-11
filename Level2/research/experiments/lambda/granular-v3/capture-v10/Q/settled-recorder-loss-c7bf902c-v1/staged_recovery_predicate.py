"""Staged recovery predicate. Not imported by the active controller."""
import hashlib
import importlib.util
import json
from pathlib import Path

ATTEMPT = "c7bf902c-0b1d-44f6-b077-7c3bbaeae70f"
CELL = "Q18-sf10-m1769-n2-off"
VERIFIER_SHA256 = "d6fa4a65be7a9b107d7ea73ff43bdabdc38f3be4fdcb588dc07af881b8f0f9d5"


def validate_review(root, block, outcome, approval, active_identity):
    """Validate an explicit review; never edit caps, ledgers, gates or dispatch."""
    if block != "overhead" or outcome.get("attempt_id") != ATTEMPT:
        return False
    if approval is None:
        return False
    if not isinstance(approval, dict):
        raise ValueError("invalid recovery approval")
    root = Path(root).resolve()
    case = Path(__file__).resolve().parent
    proposal_raw = (case / "minimum-recovery-amendment-proposal.json").read_bytes()
    expected = {
        "decision": "APPROVE_EXACT_CRASH_RECOVERY_AND_CELL_CAP",
        "attempt_id": ATTEMPT, "cell_id": CELL, "block": "overhead",
        "old_cell_cap": 8, "new_cell_cap": 9,
        "shared_overhead_ceiling": 2291, "global_ceiling": 15584,
        "proposal_sha256": hashlib.sha256(proposal_raw).hexdigest(),
        "budget_refunded": False, "automatic_future_recovery": False,
        "trace_promoted": False, "cell_declared_infeasible": False,
    }
    for key, value in expected.items():
        if type(approval.get(key)) is not type(value) or approval[key] != value:
            raise ValueError("recovery approval mismatch: " + key)
    if outcome.get("cell_id") != CELL or outcome.get("cohort") != "excluded":
        raise ValueError("recovery outcome mismatch")
    identity_keys = {"config_sha256", "source_freeze_sha256", "controller_sha256",
                     "build_sha256", "deployment_sha256"}
    if set(active_identity) != identity_keys or any(
            not isinstance(v, str) or len(v) != 64 or any(c not in "0123456789abcdef" for c in v)
            for v in active_identity.values()):
        raise ValueError("invalid active identity")
    identity_paths = {
        "config_sha256": "config/campaign.json",
        "source_freeze_sha256": "evidence/source/freeze.json",
        "controller_sha256": "python/controller.py",
        "build_sha256": "evidence/build/manifest.json",
        "deployment_sha256": "evidence/gates/deploy.json",
    }
    for key, relative in identity_paths.items():
        path = root / relative
        if path.resolve() != path or not path.is_file():
            raise ValueError("invalid active identity path")
        if hashlib.sha256(path.read_bytes()).hexdigest() != active_identity[key]:
            raise ValueError("active file identity mismatch: " + key)
    if approval.get("active_identity") != active_identity:
        raise ValueError("recovery active identity mismatch")
    evidence = approval.get("owner_approval_ref")
    if not isinstance(evidence, dict) or set(evidence) != {"path", "sha256", "bytes"}:
        raise ValueError("missing recorded owner approval")
    verifier_path = case / "verify_recovery_evidence.py"
    if hashlib.sha256(verifier_path.read_bytes()).hexdigest() != VERIFIER_SHA256:
        raise ValueError("recovery verifier changed")
    spec = importlib.util.spec_from_file_location("preserved_crash_verifier", verifier_path)
    verifier = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(verifier)
    owner_path = verifier.checked_path(root, evidence)
    owner_record = json.loads(owner_path.read_bytes())
    if (owner_record.get("status") != "EXPLICIT_OWNER_APPROVAL"
            or owner_record.get("approved_scope") != expected):
        raise ValueError("owner approval scope mismatch")
    verifier.verify(Path(root).resolve(), json.loads(proposal_raw))
    proposal = json.loads(proposal_raw)
    assessment_path = verifier.checked_path(root, proposal["evidence"]["assessment"])
    assessment = json.loads(assessment_path.read_bytes())
    with (Path(root) / assessment["ledger"]["path"]).open("rb") as stream:
        matches = [json.loads(raw) for raw in stream if ATTEMPT.encode() in raw
                   and json.loads(raw).get("attempt_id") == ATTEMPT
                   and json.loads(raw).get("record_type") == "OUTCOME"]
    if len(matches) != 1 or matches[0] != outcome:
        raise ValueError("recovery outcome differs from preserved settlement")
    return True
