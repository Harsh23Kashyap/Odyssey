import hashlib
import json
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
V1 = Path(__file__).resolve().parent
DEST = ROOT / "evidence/qualification/remote-trace-session-lifecycle-candidate-v2"
if DEST.exists():
    raise SystemExit(f"refusing existing candidate directory: {DEST}")
DEST.mkdir(parents=True)
(DEST / "source").mkdir()
for name in ("remote_trace_session.rs", "worker_chunk_ipc.rs"):
    shutil.copy2(V1 / "source" / name, DEST / "source" / name)

def sha(path):
    h = hashlib.sha256(path.read_bytes()).hexdigest()
    return h

manifest = {
    "schema_version": 1,
    "candidate_id": DEST.name,
    "classification": "ISOLATED_SOURCE_CANDIDATE_NOT_BUILT_NOT_DEPLOYED",
    "parent_candidate": {
        "id": V1.name,
        "remote_trace_session_sha256": sha(V1 / "source/remote_trace_session.rs"),
        "worker_chunk_ipc_sha256": sha(V1 / "source/worker_chunk_ipc.rs"),
        "independent_review": "evidence/qualification/remote-trace-session-lifecycle-review-v2/review.json",
        "review_sha256": sha(ROOT / "evidence/qualification/remote-trace-session-lifecycle-review-v2/review.json"),
    },
    "source": {
        name: {"path": f"source/{name}", "sha256": sha(DEST / "source" / name)}
        for name in ("remote_trace_session.rs", "worker_chunk_ipc.rs")
    },
    "required_correction": "bounded owner shutdown drain under existing Shared::deadline_remaining; record explicit incomplete if workers remain; preserve active rejection while receipt_done=false",
    "compile_or_runtime": "NOT_RUN",
}
(DEST / "candidate-manifest.json").write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n")
print(DEST)
