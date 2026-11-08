from __future__ import annotations

import hashlib
import json
from pathlib import Path

root = Path(__file__).resolve().parents[3]
here = Path(__file__).resolve().parent
source = root / "Q/runtime99-cohort-observer-transition-v1/metadata-publisher-v1/publish_runtime99_build_rekey_v7_candidate.py"
target = here / "publish_runtime99_build_rekey_v8_candidate.py"
target.parent.mkdir(parents=True, exist_ok=True)
raw = source.read_bytes()
target.write_bytes(raw)
print(json.dumps({"source": source.relative_to(root).as_posix(), "source_sha256": hashlib.sha256(raw).hexdigest(),
                  "target": target.relative_to(root).as_posix(), "target_sha256": hashlib.sha256(target.read_bytes()).hexdigest()}))
