"""Exercise a staged predicate in a disposable fixture; no owner approval is issued."""
import copy
import hashlib
import importlib.util
import json
import shutil
import subprocess
import tempfile
from pathlib import Path

CASE = Path(__file__).resolve().parent
ROOT = CASE.parents[1]

def run():
    checks = []
    with tempfile.TemporaryDirectory(prefix="staged-crash-recovery-") as directory:
        root = Path(directory).resolve()
        case = root / CASE.relative_to(ROOT)
        case.mkdir(parents=True)
        for name in ("staged_recovery_predicate.py", "verify_recovery_evidence.py",
                     "minimum-recovery-amendment-proposal.json"):
            shutil.copyfile(CASE / name, case / name)
        proposal = json.loads((CASE / "minimum-recovery-amendment-proposal.json").read_bytes())
        def duplicate(ref):
            source = ROOT / ref["path"]
            target = root / ref["path"]
            target.parent.mkdir(parents=True, exist_ok=True)
            if not target.exists():
                if source.stat().st_size > 100_000_000:
                    subprocess.run(["cp", "-c", str(source), str(target)], check=True)
                else:
                    shutil.copyfile(source, target)
        for ref in proposal["evidence"].values():
            duplicate(ref)
        assessment = json.loads((ROOT / proposal["evidence"]["assessment"]["path"]).read_bytes())
        for key in ("ledger", "terminal_receipt", "artifact_index"):
            duplicate(assessment[key])
        rows = []
        with (root / assessment["ledger"]["path"]).open("rb") as stream:
            for raw in stream:
                if assessment["attempt_id"].encode() in raw:
                    row = json.loads(raw)
                    if row.get("attempt_id") == assessment["attempt_id"]:
                        rows.append(row)
        dispatch, outcome = rows
        duplicate({"path": dispatch["request_path"]})
        paths = {"config_sha256": "config/campaign.json",
                 "source_freeze_sha256": "evidence/source/freeze.json",
                 "controller_sha256": "python/controller.py",
                 "build_sha256": "evidence/build/manifest.json",
                 "deployment_sha256": "evidence/gates/deploy.json"}
        for relative in paths.values():
            duplicate({"path": relative})
        identity = {key: hashlib.sha256((root / relative).read_bytes()).hexdigest()
                    for key, relative in paths.items()}
        approval = {"decision": "APPROVE_EXACT_CRASH_RECOVERY_AND_CELL_CAP",
                    "attempt_id": assessment["attempt_id"], "cell_id": assessment["cell_id"],
                    "block": "overhead", "old_cell_cap": 8, "new_cell_cap": 9,
                    "shared_overhead_ceiling": 2291, "global_ceiling": 15584,
                    "proposal_sha256": hashlib.sha256((case / "minimum-recovery-amendment-proposal.json").read_bytes()).hexdigest(),
                    "budget_refunded": False, "automatic_future_recovery": False,
                    "trace_promoted": False, "cell_declared_infeasible": False}
        # Synthetic authorization exists only inside this deleted test fixture.
        owner = root / "test-only-owner-approval.json"
        owner.write_text(json.dumps({"status": "EXPLICIT_OWNER_APPROVAL", "approved_scope": approval}))
        approval = dict(approval, active_identity=identity,
                        owner_approval_ref={"path": owner.name, "bytes": owner.stat().st_size,
                                            "sha256": hashlib.sha256(owner.read_bytes()).hexdigest()})
        spec = importlib.util.spec_from_file_location("staged_predicate_test", case / "staged_recovery_predicate.py")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        def call(review=approval, row=outcome, active=identity, block="overhead"):
            return module.validate_review(root, block, row, review, active)
        assert call() is True
        checks.append("exact preserved evidence with synthetic fixture approval")
        assert call(review=None) is False
        checks.append("missing approval rejected")
        assert call(row=dict(outcome, attempt_id="unrelated")) is False
        checks.append("unrelated attempt rejected")
        def rejects(name, **kwargs):
            try:
                call(**kwargs)
            except ValueError:
                checks.append(name)
            else:
                raise AssertionError(name)
        for key, bad in [("new_cell_cap", 10), ("budget_refunded", True),
                         ("automatic_future_recovery", True), ("global_ceiling", 15585),
                         ("cell_id", "unrelated"), ("old_cell_cap", True)]:
            rejects("reject altered " + key, review=dict(approval, **{key: bad}))
        rejects("reject changed outcome", row=dict(outcome, cohort="retained"))
        rejects("reject forged active identity", active=dict(identity, controller_sha256="0" * 64))
        rejects("reject mismatched review identity", review=dict(approval, active_identity={}))
        owner.write_text("{}")
        rejects("reject changed owner evidence")
        (root / paths["controller_sha256"]).write_text("changed")
        rejects("reject changed active source")
    return {"status": "STAGED_PREDICATE_FIXTURE_CHECKS_PASSED", "checks": checks,
            "count": len(checks), "actual_owner_approval": False,
            "controller_integrated": False, "dispatch_authorized": False}

if __name__ == "__main__":
    print(json.dumps(run(), indent=2))
