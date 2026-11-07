"""Exercise actual candidate readiness context/admission under the shared lock only."""
from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
CANDIDATE = ROOT / "Q/readiness-dispatch-native-reference-fix-v1/candidate"
sys.path.insert(0, str(ROOT / "python"))

spec = importlib.util.spec_from_file_location(
    "readiness_budget_epoch_admission", CANDIDATE / "python/readiness_budget_epoch_admission.py")
if spec is None or spec.loader is None:
    raise RuntimeError("CANDIDATE_ADMISSION_IMPORT")
admission = importlib.util.module_from_spec(spec)
sys.modules["readiness_budget_epoch_admission"] = admission
spec.loader.exec_module(admission)

import campaign
import controller
from deployment_generation import load_generation_index

config = campaign.configuration(ROOT)
worker_package = controller.build_artifact_path(ROOT, "worker_package_path", "worker.zip")
layer_package = (None if controller.platform_capture_mode(config) in ("cloudwatch_only", "telemetry_api_internal")
                 else controller.build_artifact_path(ROOT, "telemetry_layer_path", "telemetry-layer.zip"))
generation, _bridge = controller.resolve_operation_generation(
    ROOT, config, worker_package, layer_package, purpose="readiness")
generation_index = load_generation_index(generation, config)
order = json.loads((ROOT / "evidence/orders/readiness.json").read_bytes())
if not order:
    raise RuntimeError("READINESS_ORDER_EMPTY")
records = controller.read_records(controller.ledger_path(ROOT, "readiness"))
counts = {}
for row in records:
    if row.get("record_type") == "DISPATCH":
        counts[row["cell_id"]] = counts.get(row["cell_id"], 0) + 1
caps = config["blocks"]["readiness"].get("approved_cell_caps", {})
available = [row for row in order if counts.get(row["cell_id"], 0) < caps.get(row["cell_id"], 0)]
if not available:
    raise RuntimeError("READINESS_NO_CELL_WITH_REMAINING_APPROVED_CAP")
cell = available[0]
memory = cell.get("memory_mb")
deployments = [row for row in generation_index.get("functions", [])
               if row.get("memory_mb") == memory]
if len(deployments) != 1:
    raise RuntimeError("READINESS_DEPLOYMENT_ROW_AMBIGUOUS")
deployment = deployments[0]
context = admission.prepare_readiness_context(
    ROOT, config, generation, generation_index, deployment)
with controller.shared_budget_lock(ROOT, config):
    result = admission.admit_readiness_dispatch(
        ROOT, config, cell, deployment, generation, generation_index, context)
print(json.dumps({
    "status": result["status"],
    "cell_id": result["cell_id"],
    "new_cell_dispatches_before": result["new_cell_dispatches_before"],
    "new_dispatches_before": result["new_dispatches_before"],
    "runtime_build_manifest_ref": context.runtime_build_manifest_ref,
    "dispatch_appended": False,
    "lambda_invoked": False,
}, sort_keys=True))
