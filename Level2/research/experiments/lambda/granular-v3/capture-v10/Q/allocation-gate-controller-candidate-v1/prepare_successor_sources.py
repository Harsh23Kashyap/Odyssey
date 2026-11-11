"""Verify and materialize the exact staged controller source delta."""

import argparse
import hashlib
import json
import os
import stat
import subprocess
import sys
import tempfile
from pathlib import Path

STAGE = Path(__file__).resolve().parent
ROOT = STAGE.parents[1]
PLAN = STAGE / "combined-model-allocation-overlay-v11.json"
MODEL = ROOT / "Q/model-confirmation-closure-builder-review-20261111-v1/candidate-v3"
sys.path[:0] = [str(STAGE / "python"), str(ROOT / "python")]

from actions import atomic_create, atomic_create_json, campaign_lock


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


def prepare_revision():
    revision = STAGE / "readiness-compatibility-successor-v12/overlay.json"
    plan = json.loads(revision.read_text())
    if (plan["parent_overlay"] != PLAN.name
            or plan["replacement_patch_apply"] != "git apply --unidiff-zero"):
        raise ValueError("Unexpected readiness compatibility revision")
    payload = prepare()
    with tempfile.TemporaryDirectory(prefix="readiness-successor-revision-") as directory:
        mirror = Path(directory)
        for relative, patch_path in plan["replacement_patches"].items():
            source = ROOT / relative
            patch = STAGE / patch_path
            if (source.resolve() != source or not source.is_relative_to(ROOT)
                    or patch.resolve() != patch or not patch.is_relative_to(revision.parent)):
                raise ValueError("Invalid compatibility revision path: " + relative)
            raw = source.read_bytes()
            if source_identity(relative, raw) != plan["source_patch"][relative]["before"]:
                raise ValueError("Compatibility revision preimage changed: " + relative)
            target = mirror / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(raw)
            subprocess.run(["git", "apply", "--unidiff-zero", str(patch)], cwd=mirror,
                           capture_output=True, check=True)
            payload[relative] = target.read_bytes()
    if payload.keys() != plan["source_patch"].keys():
        raise ValueError("Compatibility revision paths differ from manifest")
    for relative, raw in payload.items():
        if source_identity(relative, raw) != plan["source_patch"][relative]["after"]:
            raise ValueError("Compatibility revision postimage changed: " + relative)
        if relative.endswith(".py"):
            compile(raw, relative, "exec")
    return payload, plan["source_patch"]


def replace_source(path, raw, mode):
    with tempfile.NamedTemporaryFile(dir=path.parent, prefix=".successor-", delete=False) as stream:
        temporary = Path(stream.name)
        try:
            os.fchmod(stream.fileno(), mode)
            stream.write(raw)
            stream.flush()
            os.fsync(stream.fileno())
            os.replace(temporary, path)
        finally:
            temporary.unlink(missing_ok=True)


def install_sources(root, payload, before, receipt_directory):
    """Preserve every preimage before replacing any active source file."""
    previous = {}
    for relative in payload:
        path = root / relative
        raw = path.read_bytes() if path.exists() else None
        observed = source_identity(relative, raw) if raw is not None else None
        if observed != before[relative]:
            raise ValueError("Successor preimage changed before install: " + relative)
        mode = stat.S_IMODE(path.stat().st_mode) if raw is not None else 0o644
        previous[relative] = (raw, mode)
    receipt_directory.mkdir(parents=True)
    for relative, (raw, _) in previous.items():
        if raw is not None:
            atomic_create(receipt_directory / "before" / relative, raw)
    atomic_create_json(receipt_directory / "intent.json", {"before": before,
        "after": {relative: source_identity(relative, raw) for relative, raw in payload.items()}})
    changed = []
    try:
        for relative, raw in payload.items():
            path = root / relative
            changed.append(relative)
            replace_source(path, raw, previous[relative][1])
        for relative, raw in payload.items():
            if (root / relative).read_bytes() != raw:
                raise ValueError("Successor source readback changed: " + relative)
    except BaseException:
        for relative in reversed(changed):
            raw, mode = previous[relative]
            path = root / relative
            if raw is None:
                path.unlink(missing_ok=True)
            else:
                replace_source(path, raw, mode)
        atomic_create_json(receipt_directory / "terminal.json", {"status": "ROLLED_BACK"})
        raise
    atomic_create_json(receipt_directory / "terminal.json", {"status": "SOURCE_INSTALLED_NOT_VERIFIED"})


def verify_install_review(review, plan):
    from combined_allocation_qualification import PARENT_INDEX_REF, read_ref

    read_ref(ROOT, PARENT_INDEX_REF)
    if (review.get("status") != "REVIEWED_COMBINED_ALLOCATION_CONTROLLER_PATCH"
            or review.get("parent") != PARENT_INDEX_REF or review.get("source_patch") != plan):
        raise ValueError("Prefreeze review does not authorize the exact staged patch and parent")


def install(review_path, expected_review_sha, readiness_compatibility_revision=False):
    from controller import ledger_path, read_records

    with campaign_lock(ROOT):
        if readiness_compatibility_revision:
            payload, plan = prepare_revision()
        else:
            payload = prepare()
            plan = json.loads(PLAN.read_text())["source_patch"]
        review_path = review_path.resolve(strict=True)
        if not review_path.is_relative_to(STAGE):
            raise ValueError("Prefreeze review must be in the staged successor directory")
        raw = review_path.read_bytes()
        if hashlib.sha256(raw).hexdigest() != expected_review_sha:
            raise ValueError("Prefreeze review checksum differs")
        review = json.loads(raw)
        verify_install_review(review, plan)
        config = json.loads((ROOT / "config/campaign.json").read_text())
        for block in config["blocks"]:
            if block == "reserve":
                continue
            records = read_records(ledger_path(ROOT, block))
            pending = {row["attempt_id"] for row in records if row["record_type"] == "DISPATCH"}
            pending -= {row["attempt_id"] for row in records if row["record_type"] in ("OUTCOME", "RESOLUTION")}
            if pending:
                raise ValueError("Unresolved non-reserve dispatches: " + block)
        install_sources(ROOT, payload, {path: row["before"] for path, row in plan.items()},
                        STAGE / ("installation-" + expected_review_sha[:16]))
    return payload


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, help="Write verified candidate bytes into a new staging directory")
    parser.add_argument("--install-review", type=Path)
    parser.add_argument("--install-review-sha256")
    parser.add_argument("--readiness-compatibility-revision", action="store_true")
    args = parser.parse_args()
    if args.install_review is not None:
        if args.output is not None or not args.install_review_sha256:
            parser.error("Installation requires the review checksum and has no output directory option")
        payload = install(args.install_review, args.install_review_sha256, args.readiness_compatibility_revision)
        print(json.dumps({"status": "SOURCE_INSTALLED_NOT_VERIFIED", "paths": sorted(payload)}))
        return
    payload = prepare_revision()[0] if args.readiness_compatibility_revision else prepare()
    if args.output is not None:
        output = args.output.absolute()
        if output.resolve().is_relative_to(ROOT) and not output.resolve().is_relative_to(STAGE):
            raise ValueError("Candidate output inside project must stay in staging")
        if output.exists() or output.is_symlink():
            raise ValueError("Candidate output must be a new directory")
        for relative, raw in payload.items():
            atomic_create(output / relative, raw)
    print(json.dumps({"status": "EXACT_SUCCESSOR_SOURCES_VERIFIED", "paths": sorted(payload)}))


if __name__ == "__main__":
    main()
