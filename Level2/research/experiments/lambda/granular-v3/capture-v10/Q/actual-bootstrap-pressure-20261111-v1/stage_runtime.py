"""Derive the trace-cap fault fixture from the reviewed actual-bootstrap runtime."""

import hashlib
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
CAPTURE = HERE.parents[1]
PARENT = (
    CAPTURE / "evidence/qualification/bounded-async-chunk-commit-v1"
    / "post-phase-b-admission-audit-v1/current-bootstrap-qualification-v1"
)
PARENT_SHA256 = "a40e99ed6a2a74822d45283dab9800f917287a724380e7b78ed7407ac1a2aec6"
REQUEST_SHA256 = "6d9d72502ec0ca26f8a1176b409d4e9b19d689c3193197b9826ff15c5f8d6e37"


def replace_once(source, before, after):
    if source.count(before) != 1:
        raise ValueError(f"expected exactly one parent anchor: {before!r}")
    return source.replace(before, after, 1)


def derive_runtime():
    parent = PARENT / "full_bootstrap_container-runtime-v4.py"
    raw = parent.read_bytes()
    if hashlib.sha256(raw).hexdigest() != PARENT_SHA256:
        raise ValueError("reviewed bootstrap fixture source changed")
    source = raw.decode()
    replacements = [
        ("import exporter_memory_fixture as base\n",
         "import exporter_memory_fixture as base\nfrom pressure_window import PressureWindow\n"),
        ("MAX_TOTAL_PUT_BYTES = 16 * 1024 ** 3", "MAX_TOTAL_PUT_BYTES = 512 * 1024 ** 2"),
        ("total_put_bytes_cap=MAX_TOTAL_PUT_BYTES):",
         "total_put_bytes_cap=MAX_TOTAL_PUT_BYTES, before_put_ack=None):"),
        ("                events.append({\"method\": \"PUT\",",
         "                if before_put_ack is not None:\n"
         "                    before_put_ack(key)\n"
         "                events.append({\"method\": \"PUT\","),
        ("    request_id = plan[\"request_id\"]\n",
         "    if request.get(\"block\") != \"faults\" or request.get(\"fault_case\") != \"trace_cap\":\n"
         "        raise ValueError(\"expected actual bootstrap trace_cap fault request\")\n"
         "    request_id = plan[\"request_id\"]\n"),
        ("    s3_events = []\n    s3_api, s3_thread",
         "    s3_events = []\n    pressure = PressureWindow(prefix)\n    s3_api, s3_thread"),
        ("total_put_bytes_cap=output_cap), context)",
         "total_put_bytes_cap=output_cap, before_put_ack=pressure.before_put_ack), context)"),
        ("        def drain_worker():",
         "        pressure.bind(worker_process.pid, extension.pid)\n        def drain_worker():"),
        ("        require_complete_capture(receipt)\n        artifacts",
         "        if receipt.get(\"trace_complete\") is not False:\n"
         "            raise ValueError(\"helper did not preserve the trace as incomplete\")\n"
         "        artifacts"),
        ("        (args.output / \"observation.json\").write_bytes(observation_raw)",
         "        if observation.get(\"fault_case\") != \"trace_cap\" or observation.get(\"trace_complete\") is not False:\n"
         "            raise ValueError(\"worker did not preserve the requested trace-cap failure\")\n"
         "        reasons = observation.get(\"trace_index\", {}).get(\"failure_reasons\", [])\n"
         "        if not any(isinstance(reason, str) and (\"CAP\" in reason or \"BUDGET\" in reason) for reason in reasons):\n"
         "            raise ValueError(\"worker did not report a trace capacity or budget failure\")\n"
         "        heap = observation[\"worker_telemetry_heap\"]\n"
         "        if heap[\"capacity_bytes\"] != 16 * 1024 ** 2 or not 0 <= heap[\"charged_peak_bytes\"] <= heap[\"capacity_bytes\"]:\n"
         "            raise ValueError(\"worker heap observation exceeded its fixed capacity\")\n"
         "        transcript[\"pressure_window\"] = pressure.report()\n"
         "        transcript[\"worker_telemetry_heap_after_trace_finalization\"] = heap\n"
         "        transcript[\"trace_failure_reasons\"] = reasons\n"
         "        (args.output / \"observation.json\").write_bytes(observation_raw)"),
    ]
    for before, after in replacements:
        source = replace_once(source, before, after)
    compile(source, str(parent), "exec")
    return source


def derive_request():
    raw = (PARENT / "current-request-v1.json").read_bytes()
    if hashlib.sha256(raw).hexdigest() != REQUEST_SHA256:
        raise ValueError("reviewed bootstrap fixture request changed")
    request = json.loads(raw)
    request["block"] = "faults"
    request["fault_case"] = "trace_cap"
    request["attempt_id"] = "fixture-actual-bootstrap-trace-cap-v1"
    request["artifact_prefix"] = "/".join(
        ("campaigns", request["campaign_id"], "faults", request["cell_id"], request["attempt_id"])
    )
    return request


if __name__ == "__main__":
    runtime = derive_runtime()
    request = derive_request()
    print(json.dumps({
        "status": "SOURCE_DERIVATION_CHECKED",
        "parent_sha256": PARENT_SHA256,
        "runtime_sha256": hashlib.sha256(runtime.encode()).hexdigest(),
        "fault_case": request["fault_case"],
        "artifact_prefix": request["artifact_prefix"],
    }, indent=2))
