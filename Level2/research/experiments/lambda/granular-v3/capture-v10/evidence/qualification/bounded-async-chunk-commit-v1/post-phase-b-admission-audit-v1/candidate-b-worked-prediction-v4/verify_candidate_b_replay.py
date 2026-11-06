#!/usr/bin/env python3
"""Offline verifier and note renderer for one archived historical v2 Candidate B replay.

Run from capture-v10 via python3 -B verify_candidate_b_replay.py.
It reads only the fixed local source paths below and writes proof.json plus meeting-note.md
beside this script. It performs no fit, network call, Lambda invocation, or journal edit.
"""
from __future__ import annotations

import hashlib
import importlib.util
import json
import math
import pathlib
import sys
from typing import Any

sys.dont_write_bytecode = True

ROOT = pathlib.Path.cwd()
OUT = pathlib.Path(__file__).resolve().parent
CURRENT_CAMPAIGN_ID = "lambda-granular-v3-capture-r10"
HISTORICAL_CAMPAIGN_ID = "lambda-model-v2"

PINS = {
    "snapshot": {
        "path": "evidence/qualification/meeting-example-root-review-v1/historical-q3-sf10-preexecution.json",
        "bytes": 5807,
        "sha256": "6a608ed81927cf22a5153ab84c505140a789e14b1acffb80db4a865944fa0644",
    },
    "frozen_bundle": {
        "path": "evidence/historical-import/v2/metadata/frozen.json",
        "bytes": 288714,
        "sha256": "626311e4ebee4bb9b148470b50427457a70e6eba75dfde7459eec0b56b308c73",
    },
    "adapter": {
        "path": "python/historical_v2_inference.py",
        "bytes": 9729,
        "sha256": "14aec48587a3e5eb649fec6d4c709190a638877a3dcf97b8fbafb4b7feb11343",
    },
    "recovery_receipt": {
        "path": "evidence/qualification/meeting-example-root-review-v1/historical-q3-sf10-preexecution-recovery.json",
        "bytes": 1024,
        "sha256": "bf608c4c38d45b2f509ac75f33b7f74f3f9803cf631868b841e1121003bb9fc9",
    },
    "raw_ledger": {
        "path": "evidence/historical-import/v2/raw/confirmation.jsonl",
        "bytes": 109229365,
        "sha256": "92c4f721fdcf60c615a8b0fc566bea5c1ac4c8c501f9d11506b9cc8c29ce477b",
    },
    "archive_manifest": {
        "path": "evidence/historical-import/v2/metadata/FINAL-ARCHIVE-MANIFEST.json",
        "bytes": 71322,
        "sha256": "fd542dec4d8580519c859be8220d0cc8ea2dbcbd7ca080c3a3d046636591abae",
    },
}

EXPECTED = {
    "line_number": 26,
    "raw_line_sha256_including_newline": "21a44cd6f0437b3d15bef67dab0e28069f6edc30a6dd86025cead489b6d8525c",
    "raw_record_sha256_without_newline": "57456e33ff4d5185dace1ef34b6e4c7268b1a061b2be5fcc677b97b71a0f8f9a",
    "attempt_id": "821a8229-885e-4026-9ca1-37704dd7cf89",
    "preexecution_key": "pre-execution/lambda-model-v2/confirmation/Q3-sf10-m6144-n2/821a8229-885e-4026-9ca1-37704dd7cf89.json",
    "request_id": "85adfcd5-e8d1-4f7b-ae4c-4afffaa48c17",
    "cell_id": "Q3-sf10-m6144-n2",
    "selected_candidate": "B",
    "replay_max_delta_ns": 0.0001,
}


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def read_pinned(name: str) -> tuple[pathlib.Path, bytes]:
    row = PINS[name]
    path = ROOT / row["path"]
    if path.is_symlink() or not path.is_file():
        raise RuntimeError(f"PINNED_SOURCE_NOT_REGULAR_FILE:{name}")
    data = path.read_bytes()
    if len(data) != row["bytes"] or sha256(data) != row["sha256"]:
        raise RuntimeError(f"PINNED_SOURCE_HASH_MISMATCH:{name}")
    return path, data


def file_sha256(path: pathlib.Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def retain_selected_line_fragment(
    block: bytes, line_number: int, target_line: int, selected: bytearray, max_line_bytes: int
) -> int:
    """Retain fragments only while consuming the target line across chunk boundaries."""
    start = 0
    while True:
        end = block.find(b"\n", start)
        is_target = line_number + 1 == target_line
        if end < 0:
            if is_target:
                fragment = block[start:]
                if len(selected) + len(fragment) > max_line_bytes:
                    raise RuntimeError("SELECTED_RAW_LINE_SIZE_CAP_EXCEEDED")
                selected.extend(fragment)
            return line_number
        if is_target:
            fragment = block[start:end + 1]
            if len(selected) + len(fragment) > max_line_bytes:
                raise RuntimeError("SELECTED_RAW_LINE_SIZE_CAP_EXCEEDED")
            selected.extend(fragment)
        line_number += 1
        start = end + 1


def checked_replay_delta_metrics(deltas: list[float], tolerance: float) -> dict[str, Any]:
    """Accept exact or sub-tolerance replay and reject non-finite/out-of-bound deltas."""
    if not deltas or any(not math.isfinite(float(value)) for value in deltas):
        raise RuntimeError("REPLAY_DELTA_MISSING_OR_NONFINITE")
    max_delta = max(abs(float(value)) for value in deltas)
    if max_delta >= tolerance:
        raise RuntimeError("REPLAY_FLOAT_DELTA_LIMIT_EXCEEDED")
    return {"max_absolute_delta": max_delta, "bit_exact_match": all(float(value) == 0.0 for value in deltas)}


def read_pinned_raw_ledger() -> tuple[str, int, int, bytes]:
    """Hash the whole ledger in bounded memory and retain only the pinned row."""
    row = PINS["raw_ledger"]
    path = ROOT / row["path"]
    if path.is_symlink() or not path.is_file():
        raise RuntimeError("PINNED_SOURCE_NOT_REGULAR_FILE:raw_ledger")
    digest = hashlib.sha256()
    total = 0
    line_number = 0
    selected = bytearray()
    with path.open("rb") as stream:
        while block := stream.read(1024 * 1024):
            digest.update(block)
            total += len(block)
            line_number = retain_selected_line_fragment(
                block, line_number, EXPECTED["line_number"], selected, 1024 * 1024
            )
    if total != row["bytes"] or digest.hexdigest() != row["sha256"]:
        raise RuntimeError("PINNED_SOURCE_HASH_MISMATCH:raw_ledger")
    if line_number != 3943 or not selected.endswith(b"\n"):
        raise RuntimeError("RAW_LEDGER_LINE_COUNT_OR_TERMINATOR_MISMATCH")
    return digest.hexdigest(), total, line_number, bytes(selected)


def f64(value: float) -> str:
    return repr(float(value))


def main() -> None:
    # Rehash all required primary inputs before parsing or importing the adapter.
    snapshot_path, snapshot_bytes = read_pinned("snapshot")
    frozen_path, frozen_bytes = read_pinned("frozen_bundle")
    adapter_path, adapter_bytes = read_pinned("adapter")
    receipt_path, receipt_bytes = read_pinned("recovery_receipt")
    raw_digest, raw_bytes, raw_line_count, raw_line = read_pinned_raw_ledger()
    archive_manifest_path, archive_manifest_bytes = read_pinned("archive_manifest")

    snapshot = json.loads(snapshot_bytes)
    bundle = json.loads(frozen_bytes)
    receipt = json.loads(receipt_bytes)
    archive_manifest = json.loads(archive_manifest_bytes)

    # Confirm the copy/index describes the same frozen model and historical input.
    archive_files = {row["path"]: row for row in archive_manifest["files"]}
    for name, row in (
        ("evidence/models/frozen.json", PINS["frozen_bundle"]),
        ("evidence/pre-execution-confirmation.jsonl", {
            "bytes": 827370,
            "sha256": "842cb0dde869a301992cdfe0553c79bc330614f35638a628a8e166b38019209c",
        }),
        ("evidence/pre-execution-confirmation-manifest.json", {
            "bytes": 683,
            "sha256": "3e638a6846c45e8b3c6e80f374de6413edfb7765c14f2372f319416a673d8619",
        }),
        ("evidence/raw/confirmation.jsonl", PINS["raw_ledger"]),
    ):
        indexed = archive_files.get(name)
        if indexed is None or indexed["bytes"] != row["bytes"] or indexed["sha256"] != row["sha256"]:
            raise RuntimeError(f"ARCHIVE_MANIFEST_MEMBER_MISMATCH:{name}")

    if bundle.get("campaign_id") != HISTORICAL_CAMPAIGN_ID:
        raise RuntimeError("WRONG_HISTORICAL_MODEL_CAMPAIGN")
    if bundle.get("status") != "FROZEN" or bundle.get("schema_version") != 2:
        raise RuntimeError("MODEL_BUNDLE_NOT_FROZEN_SCHEMA_V2")
    if bundle.get("selected_candidate") != EXPECTED["selected_candidate"]:
        raise RuntimeError("MODEL_SELECTION_MISMATCH")
    if bundle.get("selection_block") != "discovery":
        raise RuntimeError("UNEXPECTED_SELECTION_BLOCK")

    if snapshot.get("campaign_id") != HISTORICAL_CAMPAIGN_ID:
        raise RuntimeError("WRONG_SNAPSHOT_CAMPAIGN")
    if snapshot.get("prediction_status") != "FROZEN_PRE_EXECUTION":
        raise RuntimeError("SNAPSHOT_NOT_PRE_EXECUTION")
    if snapshot.get("selected_candidate") != EXPECTED["selected_candidate"]:
        raise RuntimeError("SNAPSHOT_SELECTION_MISMATCH")
    if snapshot.get("attempt_id") != EXPECTED["attempt_id"] or snapshot.get("cell_id") != EXPECTED["cell_id"]:
        raise RuntimeError("SNAPSHOT_OBSERVATION_IDENTITY_MISMATCH")
    if snapshot.get("frozen_model_sha256") != PINS["frozen_bundle"]["sha256"]:
        raise RuntimeError("SNAPSHOT_MODEL_SHA_MISMATCH")

    if receipt.get("status") != "EXACT_HISTORICAL_PREEXECUTION_BYTES_RECOVERED_NOT_CURRENT_CAMPAIGN_ADMISSION":
        raise RuntimeError("RECOVERY_RECEIPT_STATUS_MISMATCH")
    if (receipt.get("bytes"), receipt.get("sha256")) != (len(snapshot_bytes), sha256(snapshot_bytes)):
        raise RuntimeError("RECOVERY_RECEIPT_BODY_IDENTITY_MISMATCH")
    if receipt.get("key") != EXPECTED["preexecution_key"] or receipt.get("bucket") != "harsh-lambda-full-v1-356764711652":
        raise RuntimeError("RECOVERY_RECEIPT_OBJECT_IDENTITY_MISMATCH")
    if receipt.get("source_ledger_sha256") != PINS["raw_ledger"]["sha256"]:
        raise RuntimeError("RECOVERY_RECEIPT_LEDGER_MISMATCH")
    if receipt.get("source_line") != EXPECTED["line_number"]:
        raise RuntimeError("RECOVERY_RECEIPT_LINE_MISMATCH")
    if receipt.get("lambda_invoked") is not False or receipt.get("model_fit") is not False or receipt.get("reserve_access") is not False:
        raise RuntimeError("RECOVERY_RECEIPT_SCOPE_MISMATCH")

    # Verify the exact raw confirmation source line and bind its attempt and preexec key.
    if raw_line_count != 3943:
        raise RuntimeError("RAW_LEDGER_LINE_COUNT_MISMATCH")
    if sha256(raw_line) != EXPECTED["raw_line_sha256_including_newline"]:
        raise RuntimeError("RAW_LEDGER_SELECTED_LINE_HASH_MISMATCH")
    raw_record_bytes = raw_line.rstrip(b"\r\n")
    if sha256(raw_record_bytes) != EXPECTED["raw_record_sha256_without_newline"]:
        raise RuntimeError("RAW_LEDGER_SELECTED_RECORD_HASH_MISMATCH")
    record = json.loads(raw_record_bytes)
    observation = record["observation"]
    payload = observation["payload"]
    if observation.get("attempt_id") != EXPECTED["attempt_id"] or observation.get("request_id") != EXPECTED["request_id"]:
        raise RuntimeError("RAW_OBSERVATION_IDENTITY_MISMATCH")
    if observation.get("cell_id") != EXPECTED["cell_id"]:
        raise RuntimeError("RAW_OBSERVATION_CELL_MISMATCH")
    if payload.get("pre_execution_key") != EXPECTED["preexecution_key"] or payload.get("pre_execution_sha256") != sha256(snapshot_bytes):
        raise RuntimeError("RAW_TO_PREEXEC_SNAPSHOT_BINDING_MISMATCH")
    if payload.get("features") != snapshot.get("features"):
        raise RuntimeError("SNAPSHOT_FEATURES_DIFFER_FROM_SOURCE_OBSERVATION")
    if payload.get("spec") != {
        "query": "Q3", "scale_factor": 10, "memory_mb": 6144, "target_partitions": 2
    }:
        raise RuntimeError("RAW_QUERY_SPEC_MISMATCH")
    if observation.get("outcome") != "SUCCESS" or observation.get("correctness") != "PASS":
        raise RuntimeError("HISTORICAL_OBSERVATION_NOT_SUCCESSFUL")

    # Load only the byte-pinned pure inference adapter; no network-capable modules are used.
    spec = importlib.util.spec_from_file_location("pinned_historical_v2_inference", adapter_path)
    if spec is None or spec.loader is None:
        raise RuntimeError("ADAPTER_IMPORT_UNAVAILABLE")
    adapter = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(adapter)

    adapter.validate_bundle(bundle)
    replay = adapter.predict_selected(bundle, snapshot["features"])
    candidate_b = bundle["candidates"]["B"]
    saved_predictions = snapshot["candidate_predictions"]["B"]
    if snapshot.get("predictions") != saved_predictions:
        raise RuntimeError("SNAPSHOT_SELECTED_PREDICTION_NOT_CANDIDATE_B")

    # Reconstruct every standardized term and ordered score from the frozen coefficients.
    stage_evidence: list[dict[str, Any]] = []
    expected_stage_order = ("fetch", "execution", "other_sequential_stages")
    actual_stage_order = tuple(row["name"] for row in candidate_b["stages"])
    if actual_stage_order != expected_stage_order:
        raise RuntimeError("CANDIDATE_B_STAGE_ORDER_MISMATCH")

    for stage_row in candidate_b["stages"]:
        stage_name = stage_row["name"]
        model = stage_row["model"]
        adapter.validate_model(model, 2)
        transformed = adapter.transform_features(model["feature_specs"], snapshot["features"])
        score = float(model["intercept"])
        terms = []
        for index, (feature_spec, transformed_value) in enumerate(zip(model["feature_specs"], transformed)):
            mean = float(model["mean"][index])
            std = float(model["std"][index])
            coefficient = float(model["coefficients"][index])
            standardized = (transformed_value - mean) / std
            contribution = standardized * coefficient
            score += contribution
            terms.append({
                "index": index,
                "feature": feature_spec["name"],
                "source": feature_spec["source"],
                "transform": feature_spec["transform"],
                "raw_value": snapshot["features"][feature_spec["source"]],
                "transformed_value": transformed_value,
                "mean": mean,
                "std": std,
                "coefficient": coefficient,
                "standardized_value": standardized,
                "score_contribution": contribution,
                "score_after_term": score,
            })

        clamped_score = max(-20.0, min(700.0, score))
        exact_stage_formula = max(0.0, math.expm1(clamped_score))
        adapter_stage = adapter.predict_model(model, snapshot["features"], version=2)
        if exact_stage_formula != adapter_stage or adapter_stage != replay[stage_name + "_ns"]:
            raise RuntimeError(f"STAGE_FORMULA_REPLAY_MISMATCH:{stage_name}")
        archived_value = saved_predictions[stage_name + "_ns"]
        delta = adapter_stage - archived_value
        if abs(delta) >= EXPECTED["replay_max_delta_ns"]:
            raise RuntimeError(f"ARCHIVED_STAGE_PREDICTION_DELTA_TOO_LARGE:{stage_name}")
        stage_evidence.append({
            "stage": stage_name,
            "target": model["target"],
            "target_transform": model["target_transform"],
            "alpha": model["alpha"],
            "intercept": model["intercept"],
            "ordered_terms": terms,
            "score_before_clamp": score,
            "clamped_score": clamped_score,
            "replay_prediction_ns": adapter_stage,
            "archived_snapshot_prediction_ns": archived_value,
            "delta_ns": delta,
        })

    stage_sum = sum(replay[name + "_ns"] for name in expected_stage_order)
    if stage_sum != replay["handler_ns"]:
        raise RuntimeError("HANDLER_STAGE_SUM_MISMATCH")
    handler_delta = replay["handler_ns"] - saved_predictions["handler_ns"]
    if abs(handler_delta) >= EXPECTED["replay_max_delta_ns"]:
        raise RuntimeError("ARCHIVED_HANDLER_PREDICTION_DELTA_TOO_LARGE")
    max_delta = max(abs(row["delta_ns"]) for row in stage_evidence)
    if max(abs(handler_delta), max_delta) >= EXPECTED["replay_max_delta_ns"]:
        raise RuntimeError("REPLAY_FLOAT_DELTA_LIMIT_EXCEEDED")
    delta_metrics = checked_replay_delta_metrics(
        [row["delta_ns"] for row in stage_evidence] + [handler_delta],
        EXPECTED["replay_max_delta_ns"],
    )

    # The adapter replay is offline: it reads local files, uses math, and performs no I/O over a socket.
    # The separate recovery receipt proves the earlier archive GET, not this replay command.
    proof = {
        "schema": "historical-v2-candidate-b-offline-replay-proof-v4",
        "status": "VERIFIED_HISTORICAL_REPLAY_BIT_EXACT" if delta_metrics["bit_exact_match"] else "VERIFIED_HISTORICAL_REPLAY_WITH_SUB_0_0001_NS_FLOAT_DELTA",
        "current_campaign_id": CURRENT_CAMPAIGN_ID,
        "classification": "HISTORICAL_V2_CANDIDATE_B_NOT_CURRENT_CAMPAIGN_PREDICTION",
        "prediction_timing": "saved before collection for the historical attempt; replay performed later",
        "resource_selection_claim": False,
        "fit_performed": False,
        "network_during_replay": False,
        "lambda_invoked_during_replay": False,
        "reserve_access_during_replay": False,
        "historical_model": {
            "campaign_id": bundle["campaign_id"],
            "model_bundle_path": PINS["frozen_bundle"]["path"],
            "model_bundle_bytes": len(frozen_bytes),
            "model_bundle_sha256": sha256(frozen_bytes),
            "status": bundle["status"],
            "selection_block": bundle["selection_block"],
            "selected_candidate": bundle["selected_candidate"],
            "model_format_version": bundle["model_format_version"],
            "adapter_path": PINS["adapter"]["path"],
            "adapter_bytes": len(adapter_bytes),
            "adapter_sha256": sha256(adapter_bytes),
        },
        "input": {
            "source": "recovered exact per-attempt pre-execution snapshot",
            "snapshot_path": PINS["snapshot"]["path"],
            "snapshot_bytes": len(snapshot_bytes),
            "snapshot_sha256": sha256(snapshot_bytes),
            "snapshot_status": snapshot["prediction_status"],
            "snapshot_attempt_id": snapshot["attempt_id"],
            "snapshot_request_id": snapshot["request_id"],
            "snapshot_cell_id": snapshot["cell_id"],
            "raw_features": snapshot["features"],
            "input_identity": snapshot["input_identity"],
            "plan_sha256": snapshot["plan_sha256"],
            "sql_sha256": snapshot["sql_sha256"],
        },
        "source_observation": {
            "ledger_path": PINS["raw_ledger"]["path"],
            "ledger_bytes": raw_bytes,
            "ledger_sha256": raw_digest,
            "line_number": EXPECTED["line_number"],
            "line_sha256_including_newline": sha256(raw_line),
            "record_sha256_without_newline": sha256(raw_record_bytes),
            "attempt_id": observation["attempt_id"],
            "request_id": observation["request_id"],
            "cell_id": observation["cell_id"],
            "query": payload["spec"]["query"],
            "scale_factor": payload["spec"]["scale_factor"],
            "memory_mb": payload["spec"]["memory_mb"],
            "target_partitions": payload["spec"]["target_partitions"],
            "outcome": observation["outcome"],
            "correctness": observation["correctness"],
            "actual_handler_total_ns": observation["handler_total_ns"],
        },
        "recovery": {
            "receipt_path": PINS["recovery_receipt"]["path"],
            "receipt_bytes": len(receipt_bytes),
            "receipt_sha256": sha256(receipt_bytes),
            "receipt_status": receipt["status"],
            "s3_key": receipt["key"],
            "etag": receipt["etag"],
            "get_request_id": receipt["get_request_id"],
            "body_sha256": receipt["sha256"],
            "lambda_invoked_by_recovery": receipt["lambda_invoked"],
            "model_fit_by_recovery": receipt["model_fit"],
            "reserve_access_by_recovery": receipt["reserve_access"],
            "note": "This proves the earlier exact snapshot GET. The Candidate B replay itself reads the recovered local file and performs no network call.",
        },
        "prediction_equation": "max(0, expm1(clamp(score, -20, 700)))",
        "score_equation": "intercept + sequential_sum(((transformed_feature - mean) / std) * coefficient)",
        "stages": stage_evidence,
        "adapter_replay_ns": replay,
        "archived_snapshot_candidate_b_ns": saved_predictions,
        "replay_delta_ns": {
            **{row["stage"] + "_ns": row["delta_ns"] for row in stage_evidence},
            "handler_ns": handler_delta,
        },
        "max_absolute_delta_ns": delta_metrics["max_absolute_delta"],
        "bit_exact_match": delta_metrics["bit_exact_match"],
        "archived_prediction_is_authoritative": True,
        "handler_stage_sum_ns": stage_sum,
        "observed_handler_minus_archived_prediction_ns": observation["handler_total_ns"] - saved_predictions["handler_ns"],
        "archive_manifest": {
            "path": PINS["archive_manifest"]["path"],
            "bytes": len(archive_manifest_bytes),
            "sha256": sha256(archive_manifest_bytes),
            "frozen_model_member_verified": True,
            "raw_confirmation_member_verified": True,
            "preexecution_ledger_member_verified": True,
        },
        "provenance": {
            name: {"path": row["path"], "bytes": row["bytes"], "sha256": row["sha256"]}
            for name, row in PINS.items()
        },
    }

    def fmt(x: float | int) -> str:
        return repr(x)

    note = [
        "# Historical v2 Candidate B pre-execution replay",
        "",
        "This is a worked replay of the archived historical Candidate B prediction, saved before collection for one successful Q3/SF10 confirmation attempt. The replay is performed now. It is not a current v3 prediction, and does not establish that the prediction preceded or drove a resource-selection choice or Lambda invocation.",
        "",
        "Current campaign ID: " + CURRENT_CAMPAIGN_ID + " (artifact/provenance namespace only). Historical model campaign ID: " + HISTORICAL_CAMPAIGN_ID + ".",
        "",
        "## Source and recovery",
        "",
        "The source observation is confirmation ledger line 26, cell " + observation["cell_id"] + ", attempt " + observation["attempt_id"] + ", request " + observation["request_id"] + ". Its raw ledger SHA-256 is " + raw_digest + "; the selected line hash including newline is " + sha256(raw_line) + ".",
        "",
        "The exact per-attempt pre-execution body was separately recovered and verified: " + str(snapshot_path) + ", " + str(len(snapshot_bytes)) + " bytes, SHA-256 " + sha256(snapshot_bytes) + ". Recovery receipt: " + str(receipt_path) + ", SHA-256 " + sha256(receipt_bytes) + ". The snapshot feature map exactly matches the completed observation feature map.",
        "",
        "The frozen historical model bundle is schema version 2, FROZEN, selected candidate B, SHA-256 " + sha256(frozen_bytes) + ". The pinned adapter SHA-256 is " + sha256(adapter_bytes) + ". The replay is offline and reads only these local files; the prior S3 GET is documented by the separate recovery receipt.",
        "",
        "## Candidate B formula",
        "",
        "For each ordered feature, the frozen transform is applied, then the value is standardized as (transformed - mean) / std and multiplied by the stored coefficient. The score starts from the intercept and adds each contribution in stored feature order. The stage prediction is max(0, expm1(clamp(score, -20, 700))) nanoseconds. The handler prediction is the sum of fetch, execution, and other sequential stages.",
        "",
    ]
    for stage in stage_evidence:
        note.extend([
            "### " + stage["stage"] + " stage",
            "",
            "Target: " + stage["target"] + "; target transform: " + stage["target_transform"] + "; alpha: " + fmt(stage["alpha"]) + "; intercept: " + fmt(stage["intercept"]) + ".",
            "",
            "| # | Feature/source | Transform | Raw value | Transformed | Mean | Std | Coefficient | Standardized | Contribution | Score after term |",
            "|---:|---|---|---:|---:|---:|---:|---:|---:|---:|---:|",
        ])
        for term in stage["ordered_terms"]:
            note.append(
                "| " + str(term["index"] + 1) +
                " | " + term["feature"] + " / " + term["source"] +
                " | " + term["transform"] +
                " | " + fmt(term["raw_value"]) +
                " | " + fmt(term["transformed_value"]) +
                " | " + fmt(term["mean"]) +
                " | " + fmt(term["std"]) +
                " | " + fmt(term["coefficient"]) +
                " | " + fmt(term["standardized_value"]) +
                " | " + fmt(term["score_contribution"]) +
                " | " + fmt(term["score_after_term"]) + " |"
            )
        note.extend([
            "",
            "Unclipped score: " + fmt(stage["score_before_clamp"]) + "; clipped score: " + fmt(stage["clamped_score"]) + "; replay: " + fmt(stage["replay_prediction_ns"]) + " ns; archived pre-execution value: " + fmt(stage["archived_snapshot_prediction_ns"]) + " ns; delta: " + fmt(stage["delta_ns"]) + " ns.",
            "",
        ])
    note.extend([
        "## Replay and archived values",
        "",
        "| Stage | Offline adapter replay (ns) | Archived snapshot value (ns) | Replay minus archived (ns) |",
        "|---|---:|---:|---:|",
        "| fetch | " + fmt(replay["fetch_ns"]) + " | " + fmt(saved_predictions["fetch_ns"]) + " | " + fmt(replay["fetch_ns"] - saved_predictions["fetch_ns"]) + " |",
        "| execution | " + fmt(replay["execution_ns"]) + " | " + fmt(saved_predictions["execution_ns"]) + " | " + fmt(replay["execution_ns"] - saved_predictions["execution_ns"]) + " |",
        "| other sequential stages | " + fmt(replay["other_sequential_stages_ns"]) + " | " + fmt(saved_predictions["other_sequential_stages_ns"]) + " | " + fmt(replay["other_sequential_stages_ns"] - saved_predictions["other_sequential_stages_ns"]) + " |",
        "| handler total | " + fmt(replay["handler_ns"]) + " | " + fmt(saved_predictions["handler_ns"]) + " | " + fmt(handler_delta) + " |",
        "",
        "The maximum absolute floating-point delta is " + fmt(delta_metrics["max_absolute_delta"]) + " ns, below the verifier's 0.0001 ns bound. " + ("The replay is bit-exact. " if delta_metrics["bit_exact_match"] else "The replay is not bit-exact. ") + "The exact archived snapshot value remains authoritative. The observed historical handler total was " + fmt(observation["handler_total_ns"]) + " ns; this one-row comparison is not a model-selection or campaign-level accuracy result.",
        "",
        "## Scope",
        "",
        "This is a historical v2 pre-execution prediction replay only. It is not evidence that Candidate B selected a memory setting or preceded a resource-selection action. The current campaign ID above identifies where this note is stored, not which campaign produced the model or prediction.",
    ])

    proof_path = OUT / "proof.json"
    note_path = OUT / "meeting-note.md"
    if proof_path.exists() or note_path.exists():
        raise RuntimeError("REFUSE_OVERWRITE_EXISTING_OUTPUT")
    proof_bytes = (json.dumps(proof, sort_keys=True, indent=2, ensure_ascii=False) + "\n").encode()
    note_bytes = ("\n".join(note) + "\n").encode()
    proof_path.write_bytes(proof_bytes)
    note_path.write_bytes(note_bytes)
    print(json.dumps({
        "proof_path": str(proof_path),
        "proof_bytes": len(proof_bytes),
        "proof_sha256": sha256(proof_bytes),
        "note_path": str(note_path),
        "note_bytes": len(note_bytes),
        "note_sha256": sha256(note_bytes),
        "max_absolute_delta_ns": proof["max_absolute_delta_ns"],
        "bit_exact_match": proof["bit_exact_match"],
        "current_campaign_id": CURRENT_CAMPAIGN_ID,
        "historical_campaign_id": HISTORICAL_CAMPAIGN_ID,
    }, sort_keys=True))


if __name__ == "__main__":
    main()
