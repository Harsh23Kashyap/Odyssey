"""Import exact owner-approved artifacts from the predecessor campaign."""
from pathlib import Path
import shutil
import sys

import json

from actions import digest, run_action, supersede_json
from budget_policy import HISTORICAL_ROOTS

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT.parent / "capture-v9/evidence/receipts/approvals"
DESTINATION = ROOT / "evidence/receipts/approvals"
EXPECTED = {
    "shared-readiness-121-2026-10-19.json":
        "e04f9a66d42e6ef958ae1b74f37c6cf8f112668a328d94b6913ea141e581ec1d",
    "s3-bounded-local-cache-2026-10-19.json":
        "de50cc79b17b3c79be64a61105975373d00163eb5d8305c31fd0406939091569",
}
DERIVATION = {
    "path": "phase-continuation-r9/derivation.json",
    "sha256": "ed78af084cf8dbe711ed6a4f83ec4f7c29ecb2715ab51fc5675d68c87d42f935",
}


def run(_directory):
    DESTINATION.mkdir(parents=True, exist_ok=True)
    imported = []
    for name, expected in EXPECTED.items():
        source = SOURCE / name
        if digest(source) != expected:
            raise ValueError(f"PREDECESSOR_APPROVAL_HASH_MISMATCH: {name}")
        destination = DESTINATION / name
        if destination.exists() and digest(destination) != expected:
            raise ValueError(f"R10_APPROVAL_PATH_CONFLICT: {name}")
        if not destination.exists():
            shutil.copyfile(source, destination)
        if digest(destination) != expected:
            raise ValueError(f"R10_APPROVAL_COPY_MISMATCH: {name}")
        imported.append({"path": str(destination.relative_to(ROOT)), "sha256": expected,
                         "bytes": destination.stat().st_size,
                         "source_path": str(source.relative_to(ROOT.parent))})
    derivation_source = SOURCE / DERIVATION["path"]
    derivation_destination = DESTINATION / DERIVATION["path"]
    if digest(derivation_source) != DERIVATION["sha256"]:
        raise ValueError("PREDECESSOR_DERIVATION_HASH_MISMATCH")
    if derivation_destination.exists() and digest(derivation_destination) != DERIVATION["sha256"]:
        raise ValueError("R10_DERIVATION_PATH_CONFLICT")
    derivation_destination.parent.mkdir(parents=True, exist_ok=True)
    if not derivation_destination.exists():
        shutil.copyfile(derivation_source, derivation_destination)
    if digest(derivation_destination) != DERIVATION["sha256"]:
        raise ValueError("R10_DERIVATION_COPY_MISMATCH")
    imported.append({"path": str(derivation_destination.relative_to(ROOT)),
                     "sha256": DERIVATION["sha256"], "bytes": derivation_destination.stat().st_size,
                     "source_path": str(derivation_source.relative_to(ROOT.parent))})

    config_path = ROOT / "config/campaign.json"
    config = json.loads(config_path.read_text())
    if config.get("campaign_id") != "lambda-granular-v3-capture-r10":
        raise ValueError("R10_CAMPAIGN_ID_MISMATCH")
    if config.get("related_campaign_roots") != list(HISTORICAL_ROOTS):
        if config.get("related_campaign_roots") != [*HISTORICAL_ROOTS, "../capture-v9"]:
            raise ValueError("R10_HISTORICAL_ROOTS_UNEXPECTED")
    else:
        config["related_campaign_roots"] = [*HISTORICAL_ROOTS, "../capture-v9"]
    # The approved source proof remains the R9 proof, byte-for-byte. R10 adds
    # the exact predecessor root so shared accounting includes its dispatches.
    config["shared_budget_amendment"]["derivation_path"] = str(
        derivation_destination.relative_to(ROOT))
    config["shared_budget_amendment"]["derivation_sha256"] = DERIVATION["sha256"]
    config["local_archive_cache"]["derivation_path"] = str(
        derivation_destination.relative_to(ROOT))
    config["local_archive_cache"]["derivation_sha256"] = DERIVATION["sha256"]
    supersede_json(config_path, config, ROOT / "evidence/config-history")
    return {"status": "EXACT_PREDECESSOR_APPROVAL_BYTES_COPIED_NO_NEW_CONSENT",
            "artifacts": imported + [{"path": str(config_path.relative_to(ROOT)),
                "sha256": digest(config_path), "bytes": config_path.stat().st_size}],
            "shared_readiness_cap": 121, "global_attempt_ceiling": 15584,
            "prior_readiness_dispatches": 101, "remaining_readiness_dispatches": 20,
            "new_owner_consent": False}


if __name__ == "__main__":
    run_action(ROOT, "import-owner-approved-receipt-bytes",
               [sys.executable, str(Path(__file__).resolve())], run,
        inputs=[SOURCE / name for name in EXPECTED] + [SOURCE / DERIVATION["path"], ROOT / "config/campaign.json"],
               why="Bind existing owner-approved readiness and S3 bounded-cache bytes into R10 without changing scope or limits.")
