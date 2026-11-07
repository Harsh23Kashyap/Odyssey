#!/usr/bin/env python3
"""Check that the issuer is syntactically valid and refuses unresolved closure."""
from __future__ import annotations

import ast
import json
import runpy
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
ISSUER = ROOT / "Q/runtime99-bridge-cap-graph-issuer-v3/issue_graph_v3_candidate.py"
INPUT = ROOT / "Q/runtime99-bridge-cap-graph-issuer-v3/issuer-input-manifest-draft-v1.json"


def main() -> int:
    source = ISSUER.read_text("utf-8")
    tree = ast.parse(source, filename=str(ISSUER))
    compile(tree, str(ISSUER), "exec")
    functions = {node.name: node for node in tree.body if isinstance(node, ast.FunctionDef)}
    lock_guarded = any(
        isinstance(node, ast.With)
        and any(isinstance(item.context_expr, ast.Call)
                and isinstance(item.context_expr.func, ast.Attribute)
                and item.context_expr.func.attr == "campaign_lock"
                for item in node.items)
        for node in ast.walk(functions["apply_root_reviewed_graph"])
    )
    if not lock_guarded:
        raise AssertionError("root-reviewed apply path is not guarded by campaign_lock")
    namespace = runpy.run_path(str(ISSUER), run_name="issuer_v3_test")
    safe_path = namespace["safe_path"]
    for blocked in (
        "reserve/reserve.jsonl", "sealed/data.json", "evidence/sealed-reserve/x",
        "confirmation/confirmation.json", "sealed-confirmation/result.json",
    ):
        try:
            safe_path(blocked)
        except RuntimeError as exc:
            if not str(exc).startswith("PATH_RESERVED_SCOPE:"):
                raise
        else:
            raise AssertionError(f"reserved path was accepted: {blocked}")
    for allowed in ("python/campaign.py", "evidence/source/freeze.json",
                    "Q/runtime99-bridge-cap-graph-issuer-v3/runs/x"):
        safe_path(allowed)
    result = subprocess.run(
        [sys.executable, "-B", str(ISSUER), "--input-manifest", str(INPUT.relative_to(ROOT))],
        cwd=ROOT, capture_output=True, text=True, check=False,
    )
    if result.returncode != 2:
        raise AssertionError(f"expected fail-closed exit 2, got {result.returncode}")
    refusal = json.loads(result.stderr)
    if refusal.get("reason") != "SOURCE_PACKAGE_CLOSURE_PENDING":
        raise AssertionError(f"unexpected refusal: {refusal!r}")
    if refusal.get("writes_performed") is not False:
        raise AssertionError("issuer did not report zero writes")
    print(json.dumps({
        "status": "PASS_PENDING_CLOSURE_FAILS_CLOSED",
        "issuer_compiles": True,
        "reserved_paths_refused": 5,
        "ordinary_paths_accepted": 3,
        "apply_under_campaign_lock": lock_guarded,
        "exit_code": result.returncode,
        "reason": refusal["reason"],
        "writes_performed": refusal["writes_performed"],
        "campaign_admission": refusal.get("campaign_admission"),
        "deployment_authorized": refusal.get("deployment_authorized"),
        "query_invoked": refusal.get("query_invoked"),
    }, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
