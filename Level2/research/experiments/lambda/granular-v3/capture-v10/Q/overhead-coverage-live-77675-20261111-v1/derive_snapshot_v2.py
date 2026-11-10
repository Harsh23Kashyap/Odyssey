"""Correct category labels and derive true failure counts for a captured overhead prefix."""
from __future__ import annotations

import datetime
import hashlib
import json
import sys
from collections import Counter
from pathlib import Path

CAP = Path(__file__).resolve().parents[2]
INPUT = CAP / "Q/overhead-coverage-live-77675-20261111-v1/snapshot.json"
RAW = CAP / "evidence/raw/overhead.jsonl"
OUTPUT = CAP / "Q/overhead-coverage-live-77675-20261111-v1/snapshot-v2.json"
PINNED_BYTES = 462629982
PINNED_SHA256 = "a6de441af87194a32903f0dd936dbb8dec8e6c7e3913f724c59c49fd2861058a"
PINNED_PYTHON_ENTRY = "/Users/harshkashyap/.cache/edinburgh-granular-v3/controller-runtime-v1/bin/python"
PINNED_PYTHON = Path(PINNED_PYTHON_ENTRY).resolve()
INDEX = CAP / "evidence/deployment/generations/99a0fdc081f4435d23820418dc2d0b8ba85c9f2a2e208ce276e8dc2f0078b084/2731cf75f942e937a06d874f624c940b7031f5c4836ddde087cdb0d80fa04b3b/index.json"
INDEX_SHA256 = "ee0745761bfaf68125cf4051736e0e11ea2b5455d81b5fc21cee3af650ef7fee"


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def pin_file(path: Path, expected: str) -> dict:
    if path.is_symlink() or not path.is_file():
        raise RuntimeError("INPUT_NOT_REGULAR:" + str(path))
    data = path.read_bytes()
    actual = sha(data)
    if actual != expected:
        raise RuntimeError("INPUT_PIN_MISMATCH:" + str(path))
    return {"path": str(path.relative_to(CAP)), "bytes": len(data), "sha256": actual}


if Path(sys.executable).resolve() != PINNED_PYTHON:
    raise RuntimeError("PINNED_PYTHON_REQUIRED:" + sys.executable)
prior = json.loads(INPUT.read_text())
prior_sha = sha(INPUT.read_bytes())
if OUTPUT.exists():
    old_output = json.loads(OUTPUT.read_text())
    old_provenance = old_output.get("derivation_v2", {})
    if (old_provenance.get("source_snapshot_sha256") != prior_sha
            or old_provenance.get("captured_raw_prefix_sha256") != PINNED_SHA256):
        raise RuntimeError("REFUSE_UNRELATED_OUTPUT_OVERWRITE:" + str(OUTPUT))
if prior["raw_prefix"]["bytes"] != PINNED_BYTES or prior["raw_prefix"]["sha256"] != PINNED_SHA256:
    raise RuntimeError("PRIOR_PREFIX_PIN_MISMATCH")
if RAW.is_symlink() or not RAW.is_file() or RAW.stat().st_size < PINNED_BYTES:
    raise RuntimeError("RAW_PREFIX_UNAVAILABLE")
with RAW.open("rb") as stream:
    raw = stream.read(PINNED_BYTES)
if len(raw) != PINNED_BYTES or sha(raw) != PINNED_SHA256 or not raw.endswith(b"\n"):
    raise RuntimeError("CAPTURED_PREFIX_HASH_OR_TERMINATION_MISMATCH")

sys.path.insert(0, str(CAP / "python"))
import controller

config_raw = (CAP / "config/campaign.json").read_bytes()
config = json.loads(config_raw)
order_file = CAP / "evidence/orders/overhead.json"
order_raw = order_file.read_bytes()
order = controller.cells(config, "overhead")
if json.loads(order_raw) != order or len(order) != 320:
    raise RuntimeError("OVERHEAD_ORDER_MISMATCH")
if sha(config_raw) != prior["pins"]["campaign_config"]["sha256"]:
    raise RuntimeError("CONFIG_PIN_MISMATCH")
if sha(order_raw) != prior["pins"]["saved_overhead_order"]["sha256"]:
    raise RuntimeError("SAVED_ORDER_PIN_MISMATCH")
pin_file(CAP / "python/controller.py", prior["pins"]["controller"]["sha256"])
pin_file(CAP / "python/fresh_qualification_budget_policy.py", prior["pins"]["fresh_budget_policy"]["sha256"])
pin_file(CAP / "evidence/source/freeze.json", prior["pins"]["current_source_freeze"]["sha256"])
pin_file(CAP / "evidence/build/manifest.json", prior["pins"]["current_build_manifest"]["sha256"])
index_pin = pin_file(INDEX, INDEX_SHA256)
index = json.loads(INDEX.read_bytes())

lines = raw.splitlines(keepends=True)
if any(not line.endswith(b"\n") for line in lines):
    raise RuntimeError("TORN_LINE")
records = [controller._recorder_review_strict_json(line) for line in lines]
dispatches = {r["attempt_id"]: r for r in records if r.get("record_type") == "DISPATCH"}
outcomes = [r for r in records if r.get("record_type") in ("OUTCOME", "RESOLUTION")]
if len(dispatches) != prior["raw_prefix"]["dispatches"] or len(outcomes) != prior["raw_prefix"]["settlements"]:
    raise RuntimeError("CAPTURED_PREFIX_ROW_COUNTS_MISMATCH")

# Mirror deployment_generation_cohort's overhead identity comparison using its pinned index.
by_memory = {r["memory_mb"]: r for r in index["functions"]}
cell_memory = {r["cell_id"]: r["memory_mb"] for r in order}
eligible_ids = set()
for attempt_id in {r["attempt_id"] for r in outcomes}:
    dispatch = dispatches[attempt_id]
    expected = by_memory.get(cell_memory[dispatch["cell_id"]])
    expected_identity = None if expected is None else {
        "function_name": expected.get("function_name"),
        "version": expected.get("version"),
        "package_sha256": expected.get("package_sha256"),
    }
    if dispatch.get("deployment_identity") == expected_identity:
        eligible_ids.add(attempt_id)

states = controller.cell_terminal_states(config["blocks"]["overhead"], order, records, eligible_ids)
by_cell: dict[str, dict] = {}
global_failure_counts: Counter[str] = Counter()
global_exclusion_counts: Counter[str] = Counter()
for cell in order:
    cid = cell["cell_id"]
    related = [r for r in records if r.get("cell_id") == cid]
    all_outcomes = [r for r in related if r.get("record_type") == "OUTCOME"]
    noneligible = [r for r in related
                   if r.get("record_type") in ("OUTCOME", "RESOLUTION")
                   and r.get("attempt_id") in eligible_ids
                   and r.get("qualification", {}).get("benchmark_eligible") is not True]
    actual_failures = Counter((r.get("observation", {}).get("failure") or {}).get("category", "UNKNOWN")
                              for r in noneligible)
    exclusions = Counter((r.get("qualification", {}).get("qualification_errors") or ["NOT_BENCHMARK_ELIGIBLE"])[0]
                         for r in noneligible)
    global_failure_counts.update(actual_failures)
    global_exclusion_counts.update(exclusions)
    state = controller.CellState(config["blocks"]["overhead"], related, eligible_ids, cell_id=cid)
    previous = prior["per_cell"][cid]
    if previous["status"] != states[cid]["terminal_status"] or previous["retained"] != state.retained:
        raise RuntimeError("CLASSIFICATION_OR_RETAINED_DRIFT:" + cid)
    row = dict(previous)
    row.pop("failure_counts", None)
    row["installed_outcome_category_counts"] = states[cid]["failure_counts"]
    row["actual_failure_counts"] = dict(sorted(actual_failures.items()))
    row["actual_non_benchmark_eligible_outcomes"] = len(noneligible)
    row["actual_qualification_exclusion_counts"] = dict(sorted(exclusions.items()))
    by_cell[cid] = row

if dict(sorted(global_failure_counts.items())) != prior["excluded_failure_counts"]:
    raise RuntimeError("GLOBAL_FAILURE_COUNTS_DO_NOT_MATCH_PRIOR")
if sum(global_exclusion_counts.values()) != sum(prior["qualification_exclusion_counts"].values()):
    raise RuntimeError("GLOBAL_EXCLUSION_COUNT_DRIFT")

result = dict(prior)
result["per_cell"] = by_cell
result["derivation_v2"] = {
    "status": "CATEGORY_LABEL_AND_FAILURE_COUNT_CORRECTION",
    "derived_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
    "source_snapshot": str(INPUT.relative_to(CAP)),
    "source_snapshot_sha256": prior_sha,
    "captured_raw_prefix_bytes_read": PINNED_BYTES,
    "captured_raw_prefix_sha256": PINNED_SHA256,
    "raw_read_mode": "one bounded in-memory read of exactly the captured prefix; no full-ledger reread or plaintext copy",
    "current_generation_filter": "dispatch deployment_identity equals pinned overhead generation index identity by cell memory, matching deployment_generation_cohort is_current semantics",
    "installed_category_field": "installed_outcome_category_counts mirrors cell_terminal_states category aggregation over OUTCOME rows, including UNKNOWN for outcomes without a failure object",
    "actual_failure_field": "actual_failure_counts includes only current-generation OUTCOME/RESOLUTION rows with qualification.benchmark_eligible is not true",
    "pins": {"controller": prior["pins"]["controller"], "campaign_config": prior["pins"]["campaign_config"],
             "saved_overhead_order": prior["pins"]["saved_overhead_order"], "generation_index": index_pin},
    "argv": [PINNED_PYTHON_ENTRY, str(Path(__file__).relative_to(CAP))],
    "working_directory": str(CAP),
    "coverage_and_classification_totals_unchanged": True,
    "reserve_access": False,
    "cloud_calls": False,
}
OUTPUT.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n")
print(json.dumps({"status": result["status"], "output": str(OUTPUT), "coverage": result["coverage"],
                  "global_actual_failure_counts": dict(sorted(global_failure_counts.items())),
                  "global_noneligible_outcomes": sum(global_failure_counts.values()),
                  "snapshot_sha256": sha(OUTPUT.read_bytes())}, sort_keys=True))
