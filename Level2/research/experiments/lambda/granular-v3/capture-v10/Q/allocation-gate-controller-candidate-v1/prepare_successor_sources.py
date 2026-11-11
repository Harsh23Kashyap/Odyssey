"""Verify and materialize the exact staged controller source delta."""

import argparse
import hashlib
import json
import subprocess
import sys
import tempfile
from pathlib import Path

STAGE = Path(__file__).resolve().parent
ROOT = STAGE.parents[1]
PLAN = STAGE / "combined-model-allocation-overlay-v10.json"
MODEL = ROOT / "Q/model-confirmation-closure-builder-review-20261111-v1/candidate-v3"
sys.path.insert(0, str(ROOT / "python"))

from actions import atomic_create


def source_identity(path, raw):
    digest = hashlib.sha256(raw).hexdigest()
    return {"path": path, "bytes": len(raw), "sha256": digest,
            "archived_path": "evidence/source/objects/" + digest}


def prepare():
    changes = json.loads(PLAN.read_text())["source_patch"]
    with tempfile.TemporaryDirectory(prefix="allocation-successor-sources-") as directory:
        overlay = Path(directory)
        for relative, row in changes.items():
            source = ROOT / relative
            if not source.resolve().is_relative_to(ROOT) or source.is_symlink():
                raise ValueError("Invalid successor target: " + relative)
            before = source_identity(relative, source.read_bytes()) if source.exists() else None
            if before != row["before"]:
                raise ValueError("Successor source preimage changed: " + relative)
            patch = STAGE / (Path(relative).stem + ".patch")
            target = overlay / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            if patch.is_file():
                target.write_bytes(source.read_bytes())
                subprocess.run(["patch", "-p1", "-i", str(patch)], cwd=overlay,
                               capture_output=True, check=True)
            else:
                candidate = STAGE / relative
                if not candidate.is_file():
                    candidate = MODEL / relative
                target.write_bytes(candidate.read_bytes())
            raw = target.read_bytes()
            if source_identity(relative, raw) != row["after"]:
                raise ValueError("Successor source postimage changed: " + relative)
            if target.suffix == ".py":
                compile(raw, relative, "exec")
        return {relative: (overlay / relative).read_bytes() for relative in changes}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, help="Write verified candidate bytes into a new staging directory")
    args = parser.parse_args()
    if args.output is None:
        payload = prepare()
    else:
        output = args.output.absolute()
        if output.resolve().is_relative_to(ROOT) and not output.resolve().is_relative_to(STAGE):
            raise ValueError("Candidate output inside project must stay in staging")
        if output.exists() or output.is_symlink():
            raise ValueError("Candidate output must be a new directory")
        payload = prepare()
        for relative, raw in payload.items():
            atomic_create(output / relative, raw)
    print(json.dumps({"status": "EXACT_SUCCESSOR_SOURCES_VERIFIED", "paths": sorted(payload)}))


if __name__ == "__main__":
    main()
