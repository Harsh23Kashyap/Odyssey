import hashlib
import json
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
H = ROOT / "evidence/qualification/remote-trace-session-lifecycle-candidate-v2/native-helper-test-harness"
HISTORY = H / "source-history"
if not H.is_dir() or not (H / "Cargo.toml").is_file():
    raise SystemExit("minimal helper harness not found")
HISTORY.mkdir(exist_ok=True)
for name in ("src/lib.rs", "harness-manifest.json"):
    old = H / name
    saved = HISTORY / ("stub-" + name.replace("/", "-") + ".v1")
    if not saved.exists():
        shutil.copy2(old, saved)

root_lib = (ROOT / "src/lib.rs").read_text()
def source_slice(start, end):
    begin = root_lib.index(start)
    finish = root_lib.index(end, begin)
    content = root_lib[begin:finish]
    return content, root_lib.count("\n", 0, begin) + 1, root_lib.count("\n", 0, finish)

traced_and_sha, traced_start, traced_end = source_slice(
    "pub async fn traced<F: std::future::Future>",
    "pub const PLAN_CANONICALIZATION_VERSION",
)
elapsed, elapsed_start, elapsed_end = source_slice(
    "pub fn elapsed(start: Instant) -> u64 {",
    "/// Preserve concrete resource failures",
)
input_start = root_lib.rfind("#[derive(Clone, Debug, Serialize, Deserialize)]", 0, root_lib.index("pub struct InputFile {"))
input_end = root_lib.index("pub fn input_identity(inputs: &[InputFile])", input_start)
input_file = root_lib[input_start:input_end]
input_start_line = root_lib.count("\n", 0, input_start) + 1
input_end_line = root_lib.count("\n", 0, input_end)

prefix = "\n".join([
    "extern crate self as edinburgh_granular_v3;",
    "",
    "use serde::{Deserialize, Serialize};",
    "use sha2::{Digest, Sha256};",
    "use std::time::Instant;",
    "",
    "pub mod resources;",
    "pub mod s3;",
    "",
    "",
])
lib = prefix + traced_and_sha + elapsed + input_file
(H / "src/lib.rs").write_text(lib)
shutil.copy2(ROOT / "src/s3.rs", H / "src/s3.rs")
shutil.copy2(ROOT / ".cargo/config.toml", H / ".cargo/config.toml")
# The template is the authoritative pinned minimal manifest after this correction.
shutil.copy2(ROOT / "evidence/qualification/remote-trace-session-lifecycle-candidate-v1/native-helper-test-template/Cargo.toml", H / "Cargo.toml")

refs = {
    "source": "src/lib.rs",
    "source_sha256": hashlib.sha256(root_lib.encode()).hexdigest(),
    "slices": {
        "traced_and_sha256": {"line_start": traced_start, "line_end": traced_end, "sha256": hashlib.sha256(traced_and_sha.encode()).hexdigest()},
        "elapsed": {"line_start": elapsed_start, "line_end": elapsed_end, "sha256": hashlib.sha256(elapsed.encode()).hexdigest()},
        "InputFile": {"line_start": input_start_line, "line_end": input_end_line, "sha256": hashlib.sha256(input_file.encode()).hexdigest()},
    },
    "actual_s3_module": {"path": "src/s3.rs", "sha256": hashlib.sha256((ROOT / "src/s3.rs").read_bytes()).hexdigest()},
}
(H / "source-history/root-helper-source-slices.json").write_text(json.dumps(refs, indent=2, sort_keys=True) + "\n")
print(json.dumps({"copied_s3_sha256": refs["actual_s3_module"]["sha256"], "root_helper_slices": refs["slices"], "manifest_sha256": hashlib.sha256((H / "Cargo.toml").read_bytes()).hexdigest()}, sort_keys=True))
