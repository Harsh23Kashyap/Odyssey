import difflib
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
CANDIDATE = Path(__file__).resolve().parent
V1 = ROOT / "evidence/qualification/remote-trace-session-lifecycle-candidate-v1"

def sha(path):
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()

pairs = {
    "src/bin/remote_trace_session.rs": "source/remote_trace_session.rs",
    "src/worker_chunk_ipc.rs": "source/worker_chunk_ipc.rs",
}
diff = []
entries = {}
for base_rel, candidate_rel in pairs.items():
    base = ROOT / base_rel
    candidate = CANDIDATE / candidate_rel
    entries[base_rel] = {
        "base_path": base_rel,
        "base_sha256": sha(base),
        "candidate_path": candidate_rel,
        "candidate_sha256": sha(candidate),
    }
    diff.extend(difflib.unified_diff(
        base.read_text().splitlines(True),
        candidate.read_text().splitlines(True),
        fromfile=f"a/{base_rel}", tofile=f"b/{base_rel}",
    ))
(CANDIDATE / "candidate.diff").write_text("".join(diff))
closure = {
    "schema_version": 1,
    "candidate_id": CANDIDATE.name,
    "classification": "ISOLATED_SOURCE_CANDIDATE_NOT_BUILT_NOT_DEPLOYED",
    "base_source_refs": entries,
    "candidate_diff_sha256": sha(CANDIDATE / "candidate.diff"),
    "candidate_v1_sha256": sha(V1 / "candidate-manifest.json"),
    "independent_v1_review_sha256": sha(ROOT / "evidence/qualification/remote-trace-session-lifecycle-review-v2/review.json"),
    "run_change": "bounded shutdown drain uses existing Shared::deadline_remaining; no new wait, memory cap, or instrumentation",
    "qualification_state": "SOURCE_CANDIDATE_ONLY_NO_BUILD_NO_VM_NO_DEPLOY",
}
(CANDIDATE / "source-closure.json").write_text(json.dumps(closure, indent=2, sort_keys=True) + "\n")
manifest = {
    "schema_version": 1,
    "candidate_id": CANDIDATE.name,
    "classification": "ISOLATED_SOURCE_CANDIDATE_NOT_BUILT_NOT_DEPLOYED",
    "parent_candidate": V1.name,
    "source_files": {
        Path(path).name: {"path": path, "sha256": sha(CANDIDATE / path)}
        for path in ("source/remote_trace_session.rs", "source/worker_chunk_ipc.rs")
    },
    "source_closure": {"path": "source-closure.json", "sha256": sha(CANDIDATE / "source-closure.json")},
    "candidate_diff": {"path": "candidate.diff", "sha256": sha(CANDIDATE / "candidate.diff")},
    "readme": {"path": "README.md", "sha256": sha(CANDIDATE / "README.md")},
    "tests": {
        "delayed_owned_thread_shutdown_drain": True,
        "finite_shutdown_deadline_exit": True,
        "receipt_in_progress_blocks_replacement": True,
        "compiled_or_run": False,
    },
    "timeouts": {"new_timeout_added": False, "uses_existing_shared_deadline_remaining": True},
    "telemetry_caps_changed": False,
    "instrumentation_removed": False,
    "qualification_state": "SOURCE_CANDIDATE_ONLY_NO_BUILD_NO_VM_NO_DEPLOY",
}
(CANDIDATE / "candidate-manifest.json").write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n")
print(json.dumps({"candidate": str(CANDIDATE), "diff_sha256": closure["candidate_diff_sha256"], "source_closure_sha256": sha(CANDIDATE / "source-closure.json"), "manifest_sha256": sha(CANDIDATE / "candidate-manifest.json")}, sort_keys=True))
