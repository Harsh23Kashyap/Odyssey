#!/usr/bin/env python3
"""Offline validation and optional rebind of already-proved input gates.

The default invocation is read-only. ``--apply`` records fresh local gate
actions from archived input evidence; it does not contact S3 or claim a new
HEAD/full GET. The v5 proof index, old gates, and old action receipts remain
immutable evidence and are pinned by this revision.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[3]
BASE = ROOT / "evidence/qualification/final-input-gate-rebind-v6"
PINS_PATH = BASE / "rebind-pins-v6.json"
PROOF_INDEX = BASE / "preserved-input-proof-index-v6.json"
V5_INDEX = ROOT / "evidence/qualification/final-input-gate-rebind-v5/preserved-input-proof-index-v5.json"
EXPECTED = {
    "freeze": "84787cca4056e4dccb2a25575f8791582cb96430a7452d2d87bcb47e137bb64d",
    "build": "ed5a9284320e5822aa29f255439d72bf548b30a8d907e4da42df51fa594f09a3",
    "canonical": "47bdd9fda9adc15eef1ad3aa88e24603edc1f37d99cea976b21016016801041d",
    "dataset": "378aa63a88b12a968e2ac336cd841928a449cc3e3bb9e2b8c53966417c3b296b",
    "v5_index": "5b505454fde2bb52f3baea79f546617cb940c75ed0b407036991bec0348e0873",
    "proof_index": "42ffe31d232cc6c5d9ae5505fa152880027383739ddf3342c92fa827b4ee9f77",
    "heads": "8e8f7fb7f5e64a814c5cbed706de54883d0d1f8cbccf21dd5b564a5a7d31b044",
    "full": "abf4695f9da82f4b4f03ebb63de89c2bf28d85ca829a4e24d7bfabec66af4bc6",
    "campaign_config": "68d26e8c6a005fe9054bf40c4bb4b0dccb923c082979c867f2401735563e43da",
    "telemetry_contract": "a3cc3cc9d0dc5da17849b20e0453ecb0b8ca1e46b5c36492497269a5062b130d",
}
EXPECTED_OLD_GATES = {
    "inputs": ("95094c3366f2b0d0bfb13d51a8a42f690d488f21e3a4dd579dd89f6391b992a6",
               "evidence/actions/8023db4b342340ca8b66bfc6714e29b3/terminal.json",
               "3ee3906ccc92ff9b836bd127d5d201407aa6e2f5e195bd77b49cbd023f707501"),
    "input-heads": ("25021c9582a7048fa446c0e57890d82af9e1965e5de941810bcc92587b346ff8",
                    "evidence/actions/91909a54cae9442195d52504403e7d84/terminal.json",
                    "1eff6f23efa9ea0954ada2012efe22319f56c256ca8d8aa7d8ce65897aa7285b"),
}
EXPECTED_OBJECTS = 32
EXPECTED_BYTES = 6_932_308_562

sys.path.insert(0, str(ROOT / "python"))
from actions import digest, run_action  # noqa: E402
from campaign import (  # noqa: E402
    campaign_lock,
    configuration,
    mark_gate,
    require_gate,
    require_telemetry_allocation_qualification,
    telemetry_resource_contract,
)
from input_archive import (  # noqa: E402
    verify_archived_remote_inputs,
    verify_archived_remote_inputs_full,
)


def require(ok: bool, code: str) -> None:
    if not ok:
        raise RuntimeError(code)


def sha(path: Path) -> str:
    require(path.is_file() and not path.is_symlink(), "PINNED_FILE_MISSING_OR_SYMLINK:" + str(path))
    return digest(path)


def pinned_file(relpath: str, expected_sha: str) -> Path:
    path = ROOT / relpath
    require(sha(path) == expected_sha, "PINNED_SHA_MISMATCH:" + relpath)
    return path


def validate_old_gate_evidence() -> dict:
    checked = {}
    for name, (gate_sha, terminal_rel, terminal_sha) in EXPECTED_OLD_GATES.items():
        gate_path = ROOT / "evidence/gates" / (name + ".json")
        require(sha(gate_path) == gate_sha, "PRIOR_GATE_CHANGED:" + name)
        gate = json.loads(gate_path.read_text())
        require(gate.get("name") == name and gate.get("receipt_path") == terminal_rel
                and gate.get("receipt_sha256") == terminal_sha,
                "PRIOR_GATE_POINTER_MISMATCH:" + name)
        terminal = ROOT / terminal_rel
        require(sha(terminal) == terminal_sha, "PRIOR_GATE_TERMINAL_CHANGED:" + name)
        receipt = json.loads(terminal.read_text())
        require(receipt.get("status") == "SUCCEEDED", "PRIOR_GATE_NOT_SUCCEEDED:" + name)
        checked[name] = {"gate_sha256": gate_sha, "terminal_path": terminal_rel,
                         "terminal_sha256": terminal_sha, "status": "SUCCEEDED"}
    return checked


def validate_candidate() -> tuple[dict, dict]:
    pins = json.loads(PINS_PATH.read_text())
    require(pins.get("status") == "PREPARED_READ_ONLY_PINS_NOT_GATE_REBIND",
            "REBIND_PINS_STATUS_INVALID")
    require(pins.get("new_identity") == {
        "freeze": EXPECTED["freeze"], "build": EXPECTED["build"], "canonical": EXPECTED["canonical"]},
        "REBIND_PINS_IDENTITY_MISMATCH")
    expected_pin_map = {
        "config/campaign.json": EXPECTED["campaign_config"],
        "config/dataset-manifest.json": EXPECTED["dataset"],
        "config/telemetry-allocation-contract-v2.json": EXPECTED["telemetry_contract"],
        "evidence/actions/8023db4b342340ca8b66bfc6714e29b3/terminal.json": EXPECTED_OLD_GATES["inputs"][2],
        "evidence/actions/91909a54cae9442195d52504403e7d84/terminal.json": EXPECTED_OLD_GATES["input-heads"][2],
        "evidence/build/manifest.json": EXPECTED["build"],
        "evidence/gates/input-heads.json": EXPECTED_OLD_GATES["input-heads"][0],
        "evidence/gates/inputs.json": EXPECTED_OLD_GATES["inputs"][0],
        "evidence/inputs/remote-full.json": EXPECTED["full"],
        "evidence/inputs/remote-heads.json": EXPECTED["heads"],
        "evidence/qualification/final-input-gate-rebind-v5/preserved-input-proof-index-v5.json": EXPECTED["v5_index"],
        "evidence/qualification/final-input-gate-rebind-v6/preserved-input-proof-index-v6.json": EXPECTED["proof_index"],
        "evidence/qualification/telemetry-allocation-x86.json": EXPECTED["canonical"],
        "evidence/source/freeze.json": EXPECTED["freeze"],
    }
    require(pins.get("input_and_gate_files") == expected_pin_map,
            "REBIND_PINS_FILE_MAP_MISMATCH")
    require(pins.get("preservation", {}).get("network_or_aws") is False
            and pins["preservation"].get("prior_gate_pointers_or_receipts_modified") is False
            and pins["preservation"].get("v5_index_modified") is False,
            "REBIND_PINS_PRESERVATION_CLAIM_INVALID")

    pinned_file("evidence/source/freeze.json", EXPECTED["freeze"])
    build_path = pinned_file("evidence/build/manifest.json", EXPECTED["build"])
    canonical_path = pinned_file("evidence/qualification/telemetry-allocation-x86.json", EXPECTED["canonical"])
    dataset_path = pinned_file("config/dataset-manifest.json", EXPECTED["dataset"])
    full_path = pinned_file("evidence/inputs/remote-full.json", EXPECTED["full"])
    heads_path = pinned_file("evidence/inputs/remote-heads.json", EXPECTED["heads"])
    pinned_file("config/campaign.json", EXPECTED["campaign_config"])
    pinned_file("config/telemetry-allocation-contract-v2.json", EXPECTED["telemetry_contract"])
    pinned_file(str(V5_INDEX.relative_to(ROOT)), EXPECTED["v5_index"])
    proof_path = pinned_file(str(PROOF_INDEX.relative_to(ROOT)), EXPECTED["proof_index"])

    build = json.loads(build_path.read_text())
    canonical = json.loads(canonical_path.read_text())
    require(build.get("source_freeze_sha256") == EXPECTED["freeze"], "BUILD_FREEZE_BINDING_MISMATCH")
    require(canonical.get("outcome") == "PASS"
            and canonical.get("qualification_stage") == "LOCAL_PINNED_X86_READINESS"
            and canonical.get("source_freeze_sha256") == EXPECTED["freeze"]
            and canonical.get("build_manifest_sha256") == EXPECTED["build"]
            and canonical.get("worker_package_sha256") == build.get("package_sha256")
            and canonical.get("telemetry_layer_sha256") == build.get("telemetry_layer_sha256")
            and canonical.get("main_campaign_admitted") is False,
            "CANONICAL_NOT_PASS_OR_WRONGLY_BOUND")

    candidate = json.loads(proof_path.read_text())
    require(candidate.get("status") == "PREPARED_OFFLINE_REBIND_CANDIDATE_NOT_GATE_UPDATE",
            "PROOF_CANDIDATE_STATUS_INVALID")
    require(candidate.get("claims") == {
        "fresh_full_get_performed": False, "fresh_head_performed": False,
        "full_get_receipt_count": EXPECTED_OBJECTS,
        "historical_full_get_total_bytes": EXPECTED_BYTES,
        "new_input_bytes_downloaded": False, "preserved_only_from_v5": True},
        "PROOF_CANDIDATE_FRESH_OBSERVATION_CLAIM_INVALID")
    require(candidate.get("prior_v5_index", {}).get("sha256") == EXPECTED["v5_index"],
            "PROOF_CANDIDATE_V5_BINDING_MISMATCH")

    # Keep the historical receipt list byte/schema-identical to v5. Only the
    # outer candidate points at the new source/build/canonical generation.
    v5 = json.loads(V5_INDEX.read_text())
    v5_receipts = v5.get("preserved_full_get_proofs", [])
    rows = candidate.get("preserved_full_get_proofs", [])
    require(rows == v5_receipts, "HISTORICAL_FULL_GET_RECEIPTS_NOT_VERBATIM")
    require(len(rows) == EXPECTED_OBJECTS, "FULL_GET_RECEIPT_COUNT_MISMATCH")
    require(sum(int(row["object_bytes"]) for row in rows) == EXPECTED_BYTES,
            "FULL_GET_RECEIPT_BYTES_MISMATCH")
    for row in rows:
        receipt_path = ROOT / row["path"]
        require(sha(receipt_path) == row["sha256"], "FULL_GET_RECEIPT_CHANGED:" + row["path"])
        receipt = json.loads(receipt_path.read_text())
        identity = row["identity"]
        require(receipt.get("verification") == "DOWNLOADED_FULL_OBJECT_SHA256"
                and receipt.get("scale_factor") == identity["scale_factor"]
                and receipt.get("table") == identity["table"]
                and receipt.get("expected_sha256") == row["object_sha256"]
                and receipt.get("bytes") == row["object_bytes"]
                and receipt.get("key") == row["remote_key"],
                "FULL_GET_RECEIPT_CONTENT_MISMATCH:" + row["path"])

    prior_gates = validate_old_gate_evidence()
    require(candidate.get("prior_gate_receipts") == [
        {"action_id": "8023db4b342340ca8b66bfc6714e29b3", "gate_path": "evidence/gates/inputs.json",
         "gate_sha256": EXPECTED_OLD_GATES["inputs"][0], "name": "inputs", "status": "SUCCEEDED",
         "terminal_path": EXPECTED_OLD_GATES["inputs"][1], "terminal_sha256": EXPECTED_OLD_GATES["inputs"][2]},
        {"action_id": "91909a54cae9442195d52504403e7d84", "gate_path": "evidence/gates/input-heads.json",
         "gate_sha256": EXPECTED_OLD_GATES["input-heads"][0], "name": "input-heads", "status": "SUCCEEDED",
         "terminal_path": EXPECTED_OLD_GATES["input-heads"][1], "terminal_sha256": EXPECTED_OLD_GATES["input-heads"][2]},
    ], "PROOF_CANDIDATE_PRIOR_GATE_BINDING_MISMATCH")
    require(candidate.get("current_freeze", {}).get("sha256") == EXPECTED["freeze"]
            and candidate.get("current_build", {}).get("sha256") == EXPECTED["build"]
            and candidate.get("current_canonical_qualification", {}).get("sha256") == EXPECTED["canonical"],
            "PROOF_CANDIDATE_CURRENT_IDENTITY_MISMATCH")

    # These are local archive validators. They inspect the saved indexes and
    # frozen dataset manifest; neither performs a remote request.
    cfg = configuration(ROOT)
    require(cfg.get("_data_sha256") == EXPECTED["dataset"], "CURRENT_CONFIG_DATA_BINDING_MISMATCH")
    full_result = verify_archived_remote_inputs_full(ROOT, cfg)
    heads_result = verify_archived_remote_inputs(ROOT, cfg)
    return candidate, {
        "full": {"status": full_result["status"], "files": full_result["files"],
                 "bytes": full_result["bytes"], "index_sha256": full_result["full_read_archive_sha256"]},
        "heads": {"status": heads_result["status"], "files": heads_result["files"],
                  "index_sha256": heads_result["head_archive_sha256"]},
        "prior_gates": prior_gates,
        "full_index_sha256": sha(full_path), "heads_index_sha256": sha(heads_path),
        "dataset_sha256": sha(dataset_path),
    }


def application_inputs(candidate: dict) -> list[Path]:
    paths = [Path(__file__).resolve(), PINS_PATH, PROOF_INDEX, V5_INDEX,
             ROOT / "config/campaign.json", ROOT / "config/dataset-manifest.json",
             ROOT / "config/telemetry-allocation-contract-v2.json",
             ROOT / "evidence/source/freeze.json", ROOT / "evidence/build/manifest.json",
             ROOT / "evidence/qualification/telemetry-allocation-x86.json",
             ROOT / "evidence/inputs/remote-heads.json", ROOT / "evidence/inputs/remote-full.json"]
    paths.extend(ROOT / item["path"] for item in candidate["preserved_full_get_proofs"])
    return list(dict.fromkeys(p.resolve() for p in paths))


def apply_refresh(selected: tuple[str, ...], candidate: dict) -> dict:
    cfg = configuration(ROOT)
    telemetry_resource_contract(cfg, ROOT)
    allocation_ref = cfg.get("telemetry_allocation_contract", {})
    allocation_path = ROOT / allocation_ref.get("path", "")
    require(allocation_path.is_file() and not allocation_path.is_symlink()
            and digest(allocation_path) == allocation_ref.get("sha256"),
            "CANONICAL_TELEMETRY_ALLOCATION_CONTRACT_CHANGED")
    require_telemetry_allocation_qualification(ROOT, json.loads(allocation_path.read_text()))
    outputs = {}
    with campaign_lock(ROOT):
        # Recheck all immutable pins immediately before creating any action.
        candidate, _ = validate_candidate()
        verifiers = {
            "inputs": lambda: verify_archived_remote_inputs_full(ROOT, cfg),
            "input-heads": lambda: verify_archived_remote_inputs(ROOT, cfg),
        }
        for name in selected:
            receipt = run_action(ROOT, name,
                [sys.executable, str(Path(__file__).resolve()), "--apply", name],
                lambda _directory, fn=verifiers[name]: fn(),
                inputs=application_inputs(candidate),
                why=("Rebind existing historical input evidence to the current pinned freeze/build. "
                     "Local archived-index validation only; no fresh remote HEAD or full GET."))
            mark_gate(ROOT, name, receipt)
            require_gate(ROOT, name)
            outputs[name] = {"action_id": receipt["action_id"],
                "terminal_path": str((ROOT / "evidence/actions" / receipt["action_id"] / "terminal.json").relative_to(ROOT)),
                "result": receipt["result"]}
    return {"status": "INPUT_GATES_REBOUND_TO_CURRENT_FREEZE_BUILD",
            "gates": outputs, "fresh_head_performed": False,
            "fresh_full_get_performed": False, "new_input_bytes_downloaded": False}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--apply", choices=("inputs", "input-heads", "both"),
                        help="Explicitly create new local gate receipts from pinned archived evidence.")
    args = parser.parse_args()
    candidate, details = validate_candidate()
    if args.apply:
        selected = ("inputs", "input-heads") if args.apply == "both" else (args.apply,)
        result = apply_refresh(selected, candidate)
    else:
        result = {"status": "READ_ONLY_PREFLIGHT_PASSED",
                  "apply_ready": True,
                  "candidate_index_path": str(PROOF_INDEX.relative_to(ROOT)),
                  "candidate_index_sha256": sha(PROOF_INDEX),
                  "historical_full_get_receipts": EXPECTED_OBJECTS,
                  "historical_full_get_bytes": EXPECTED_BYTES,
                  "fresh_head_performed": False,
                  "fresh_full_get_performed": False,
                  "new_input_bytes_downloaded": False,
                  "details": details}
    print(json.dumps(result, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
