"""Archive the complete pinned-source delta, including manually integrated probes."""
from pathlib import Path
import datetime
import difflib
import hashlib
import json
import re

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT / "vendor"
PACKAGES = [
    "lambda_runtime-0.14.4",
    "datafusion-physical-expr-50.3.0",
    "tempfile-3.27.0",
    "parquet-56.2.1",
    "datafusion-physical-plan-50.3.0",
    "datafusion-datasource-parquet-50.3.0",
    "datafusion-50.3.0",
    "datafusion-optimizer-50.3.0",
]
changes, patches, hooks, originals = [], [], [], []
for package in PACKAGES:
    candidates = list((Path.home() / ".cargo/registry/src").glob("*/" + package))
    if len(candidates) != 1:
        raise RuntimeError((package, candidates))
    original = candidates[0]
    for path in sorted((BASE / package).rglob("*")):
        if not path.is_file():
            continue
        relative = path.relative_to(BASE)
        old = original / path.relative_to(BASE / package)
        current = path.read_bytes()
        previous = old.read_bytes() if old.exists() else b""
        if old.exists():
            originals.append({"path": str(relative), "sha256": hashlib.sha256(previous).hexdigest()})
        if current != previous:
            changes.append({"file": str(relative), "upstream_sha256": hashlib.sha256(previous).hexdigest() if old.exists() else None, "instrumented_sha256": hashlib.sha256(current).hexdigest()})
            try:
                patches.extend(difflib.unified_diff(previous.decode().splitlines(True), current.decode().splitlines(True), fromfile="a/" + str(relative), tofile="b/" + str(relative)))
            except UnicodeError:
                pass
        if path.suffix == ".rs":
            text = current.decode()
            pattern = r'(?:granular_trace::(?:measure(?:\s*::\s*<[^;]*?>)?|span|counter|event|instrument_current|instrument_current_with_ids|instrument_optional|contextual_stream)|context\.(?:span|event|counter)|self\.context\.event|ctx\.(?:event|span))\s*\(\s*"([^"]+)"'
            for match in re.finditer(pattern, text):
                hooks.append({"boundary": match.group(1), "file": str(relative), "line": text.count("\n", 0, match.start()) + 1})
patch = "".join(patches)
(BASE / "granular-v3-source.patch").write_text(patch)
(BASE / "upstream-source-manifest.json").write_text(json.dumps({"source": "local Cargo registry pinned release source", "files": originals}, indent=2) + "\n")
(BASE / "instrumented-source-manifest.json").write_text(json.dumps({"schema_version": 3, "generated_at": datetime.datetime.now(datetime.timezone.utc).isoformat(), "source_packages": PACKAGES, "changed_files": changes, "patch_sha256": hashlib.sha256(patch.encode()).hexdigest(), "qualification": "Actual source qualification is receipt-bound; inventory alone does not admit any runtime boundary"}, indent=2) + "\n")
path = BASE / "instrumented-hook-catalog.json"
catalog = json.loads(path.read_text())
catalog["source_locations"] = hooks
catalog["admission"] = "REQUIRES_CURRENT_SOURCE_BOUND_SCENARIO_RECEIPTS"
catalog["semantics"] = {
    "sync_inclusive": "nested wall elapsed and optional same-thread CPU; never additive across nesting or parallel tasks",
    "async_elapsed": "elapsed future lifetime including suspension; no whole-future thread CPU attribution; individual polls are synchronous and separately measured",
    "page_id": "invocation-local unique observed page ID; fixed-size counters preserve reader ID, observed-page ordinal, native data-page index, physical page type and byte offsets; repeated dictionary/data indices remain distinct",
    "batch_id": "invocation-local unique decode-call ID; reader ID and sequential call ordinal are retained; end outcome distinguishes returned batch, EOF and error; broad batch scopes have no invented column/page ID",
    "scope_identity": "per-page value/level/codec scopes retain file, row-group, column and page; broad column scopes may span pages; read ranges and row-group/batch scopes may span columns",
    "unknown_metrics": "native metric names, types and labels remain in final plan snapshot",
    "patch_reproduction": "granular-v3-source.patch is the complete source delta; older edit helper scripts alone do not reproduce all changes",
}
path.write_text(json.dumps(catalog, indent=2) + "\n")
print(json.dumps({"changed_files": len(changes), "source_hook_locations": len(hooks), "patch_lines": len(patch.splitlines()), "patch_sha256": hashlib.sha256(patch.encode()).hexdigest()}))
