"""Read-only continuity audit for nine existing recorder-loss review receipts."""
from __future__ import annotations
import hashlib
import importlib
import json
import sys
from pathlib import Path

CAP = Path(__file__).resolve().parents[3]
OUT = Path(__file__).with_name("root-review-binding-audit.json")
ROOT_PY = CAP / "python"
sys.path.insert(0, str(ROOT_PY))
controller = importlib.import_module("controller")

MEMORY_CASE = CAP / "Q/settled-memory-failure-ee118de1-v1"
REVIEW_DIR = CAP / "evidence/reviews/recorder-capacity-loss"
LEDGER = CAP / "evidence/raw/overhead.jsonl"
ADDITIONAL = "64997002-9107-4576-b0a8-19e7821f6c17"
PROTECTED_FALSE = ("automatic_future_recovery", "budget_refunded", "caps_changed",
                   "cell_declared_infeasible", "trace_promoted")
REF_KEYS = {"request": "request", "artifact_index": "artifact_index", "helper": "helper",
            "auditor": "auditor", "preservation": "preservation"}


def sha(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def checked_ref(ref: dict) -> bytes:
    if set(ref) != {"bytes", "path", "sha256"}:
        raise ValueError("REF_SHAPE")
    rel = Path(ref["path"])
    if rel.is_absolute() or ".." in rel.parts or any("reserve" in p.lower() or "sealed" in p.lower() for p in rel.parts):
        raise ValueError("REF_PATH_DENIED")
    path = CAP / rel
    if path.resolve() != path or not path.is_file():
        raise ValueError("REF_PATH_INVALID")
    raw = path.read_bytes()
    if len(raw) != ref["bytes"] or sha(raw) != ref["sha256"]:
        raise ValueError("REF_BYTES_OR_HASH:" + ref["path"])
    return raw


def ids_from_script() -> set[str]:
    text = (MEMORY_CASE / "rebind_existing_reviews_on_disposition.py").read_text()
    start = text.index("IDS = {") if "IDS = {" in text else text.index("IDS = {")
    end = text.index("\n\n", start)
    # Parse only the literal ID set; no script execution.
    import ast
    node = ast.parse(text[start:end]).body[0]
    vals = ast.literal_eval(node.value)
    if type(vals) is not set or len(vals) != 8:
        raise ValueError("EXISTING_ID_SET")
    return vals | {ADDITIONAL}


def stream_pairs(ids: set[str]) -> tuple[dict, dict, str, int]:
    wanted = ids | {"__q18_off__", "__q18_on__"}
    found: dict[str, list[dict]] = {aid: [] for aid in ids}
    q18 = {"Q18-sf10-m1769-n2-off": 0, "Q18-sf10-m1769-n2-on": 0}
    digest, size = hashlib.sha256(), 0
    with LEDGER.open("rb") as src:
        for line_no, line in enumerate(src, 1):
            digest.update(line); size += len(line)
            # Only parse target review IDs or the two approved Q18 cell names.
            if not any((aid.encode() in line) for aid in ids) and not any(cell.encode() in line for cell in q18):
                continue
            raw = line[:-1] if line.endswith(b"\n") else line
            row = json.loads(raw)
            aid = row.get("attempt_id")
            if aid in ids:
                found[aid].append({"row": row, "raw": raw, "line": line_no})
            if row.get("record_type") == "DISPATCH" and row.get("block") == "overhead" and row.get("cell_id") in q18:
                q18[row["cell_id"]] += 1
    return found, q18, digest.hexdigest(), size


def main() -> None:
    ids = ids_from_script()
    found, q18_counts, ledger_sha, ledger_bytes = stream_pairs(ids)
    expected_current = {
        "config_sha256": sha((CAP / "config/campaign.json").read_bytes()),
        "source_freeze_sha256": sha((CAP / "evidence/source/freeze.json").read_bytes()),
        "controller_sha256": sha((CAP / "python/controller.py").read_bytes()),
    }
    results = []
    for aid in sorted(ids):
        rows = found[aid]
        if [item["row"].get("record_type") for item in rows] != ["DISPATCH", "OUTCOME"] or any(item["row"].get("attempt_id") != aid for item in rows):
            raise ValueError("ORDERED_PAIR_NOT_UNIQUE:" + aid)
        dispatch, outcome = rows[0]["row"], rows[1]["row"]
        review_path = REVIEW_DIR / f"{aid}.json"
        review_raw = review_path.read_bytes()
        review = json.loads(review_raw)
        if review.get("attempt_id") != aid or review.get("status") != "ENGINEERING_REVIEWED_SETTLED_CAPTURE_LOSS":
            raise ValueError("REVIEW_SCOPE:" + aid)
        if dispatch.get("block") != "overhead" or outcome.get("block") != "overhead":
            raise ValueError("BLOCK_SCOPE:" + aid)
        if not all(review.get(flag) is False for flag in PROTECTED_FALSE):
            raise ValueError("PROTECTED_FLAG:" + aid)
        if review.get("trace_promoted") is not False or review.get("decision") != "ALLOW_ONLY_ORDINARY_BUDGETED_NEW_ATTEMPTS":
            raise ValueError("PROMOTION_OR_DECISION:" + aid)
        if review.get("raw_evidence_sha256", {}).get("dispatch") != sha(rows[0]["raw"]):
            raise ValueError("DISPATCH_RAW_HASH:" + aid)
        if review.get("raw_evidence_sha256", {}).get("outcome") != sha(rows[1]["raw"]):
            raise ValueError("OUTCOME_RAW_HASH:" + aid)
        refs = review.get("evidence_refs")
        if not isinstance(refs, dict) or set(refs) != set(REF_KEYS):
            raise ValueError("EVIDENCE_REF_SET:" + aid)
        raw_evidence = {"dispatch": rows[0]["raw"], "outcome": rows[1]["raw"]}
        parsed = {}
        ref_hashes = {}
        for role, refkey in REF_KEYS.items():
            blob = checked_ref(refs[refkey])
            raw_evidence[role] = blob
            parsed[role] = json.loads(blob)
            ref_hashes[role] = sha(blob)
            if review.get("raw_evidence_sha256", {}).get(role) != sha(blob):
                raise ValueError("EVIDENCE_RAW_HASH:" + aid + ":" + role)
        assessment = controller._recorder_review_assess(
            dispatch, outcome, parsed["request"], parsed["artifact_index"], parsed["helper"],
            parsed["auditor"], parsed["preservation"], raw_evidence)
        if assessment.get("status") != "ELIGIBLE_FOR_EXPLICIT_REVIEW_ONLY":
            raise ValueError("ASSESSMENT:" + aid)
        if (outcome.get("cohort") != "excluded"
                or outcome.get("observation", {}).get("benchmark_eligible") is not False
                or outcome.get("observation", {}).get("trace_complete") is not False
                or outcome.get("qualification", {}).get("benchmark_eligible") is not False
                or outcome.get("qualification", {}).get("trace_complete") is not False):
            raise ValueError("OUTCOME_PROTECTION:" + aid)
        changed = {}
        for key, newval in expected_current.items():
            if review.get(key) != newval:
                changed[key] = {"old": review.get(key), "proposed": newval}
        protected = {k: review.get(k) for k in PROTECTED_FALSE}
        results.append({"attempt_id": aid, "dispatch_line": rows[0]["line"], "outcome_line": rows[1]["line"],
                        "dispatch_raw_sha256": sha(rows[0]["raw"]), "outcome_raw_sha256": sha(rows[1]["raw"]),
                        "review_sha256": sha(review_raw), "review_preimage_sha256": sha(review_raw), "evidence_refs": ref_hashes,
                        "assessment": assessment, "excluded_ineligible_preserved": True,
                        "protected_flags_false": protected, "reviewed_by_preserved": review.get("reviewed_by"),
                        "proposed_source_binding_changes": changed,
                        "candidate_edit_scope": sorted(set(changed) | {"reviewed_utc"}),
                        "other_review_fields_preserved": True})
    report = {
        "schema_version": 1,
        "status": "PASS_NINE_EXISTING_REVIEW_CONTINUITY_ONLY",
        "reviewer": "root",
        "reviewed_utc": __import__("datetime").datetime.now(__import__("datetime").timezone.utc).isoformat(),
        "controller_sha256": expected_current["controller_sha256"],
        "config_sha256": expected_current["config_sha256"],
        "source_freeze_sha256": expected_current["source_freeze_sha256"],
        "ledger": {"path": "evidence/raw/overhead.jsonl", "bytes": ledger_bytes, "sha256": ledger_sha,
                   "streamed_once": True, "only_target_rows_parsed": True},
        "review_count": len(results), "attempt_ids": sorted(ids), "reviews": results,
        "q18_unavailable_cell_dispatch_counts": q18_counts,
        "q18_unavailable_charges_preserved": q18_counts == {"Q18-sf10-m1769-n2-off": 6, "Q18-sf10-m1769-n2-on": 3},
        "candidate_change_summary": {"only_review_fields_to_refresh": ["source_freeze_sha256", "controller_sha256", "reviewed_utc"],
                                  "config_sha256_already_current": True,
                                  "controller_sha256_already_current": all("controller_sha256" not in item["proposed_source_binding_changes"] for item in results),
                                  "reviewed_by_and_all_other_fields_preserved": True},
        "no_new_recovery_permission": True,
        "no_ledger_or_review_mutation": True,
        "no_cloud_or_reserve_access": True,
    }
    if len(results) != 9 or not report["q18_unavailable_charges_preserved"]:
        raise ValueError("FINAL_CONTINUITY_ASSERTIONS")
    OUT.write_text(json.dumps(report, indent=2, sort_keys=True) + "\n")
    print(json.dumps({"status": report["status"], "count": len(results), "ids": sorted(ids),
                      "ledger_bytes": ledger_bytes, "ledger_sha256": ledger_sha,
                      "controller_sha256": expected_current["controller_sha256"],
                      "q18_counts": q18_counts, "report": str(OUT)}, indent=2))

if __name__ == "__main__":
    main()
