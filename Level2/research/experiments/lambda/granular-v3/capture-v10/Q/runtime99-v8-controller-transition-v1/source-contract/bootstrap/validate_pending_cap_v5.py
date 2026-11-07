#!/usr/bin/env python3
"""Read-only normal campaign.configuration check for pending TRI cap-v5.

Builds a temporary hard-link view of config/evidence/python, excluding reserve
trees before scanning them, overlays the reviewed staged source bytes, and
calls campaign.configuration normally. Temporary names are removed on exit.
"""
from __future__ import annotations

import hashlib
import importlib.util
import json
import os
import shutil
import stat
import sys
import tempfile
import unittest
from pathlib import Path

CAP = Path(__file__).resolve().parents[4]
STAGE = CAP / "Q/runtime99-v8-controller-transition-v1/source-contract/staged"
PENDING = CAP / "Q/runtime99-v8-controller-transition-v1/source-contract/bootstrap/candidate-v5.json"
SNAPSHOT = CAP / "evidence/qualification/readiness-budget-epoch-v1/cell-cap-extension-three-cells-v1/controller-runtime99-bridge-candidate-v1/history/current_native_qualification_transition-parent99.py"
SNAPSHOT_SHA = "d2777eddfb96e094ee5441a37bf7364c1c905fcbdcc155c173698d3f1f9f416d"
SNAPSHOT_BYTES = 51223
SNAPSHOT_DEST = "evidence/qualification/readiness-budget-epoch-v1/cell-cap-extension-three-cells-v1/controller-runtime99-bridge-candidate-v2/history/current_native_qualification_transition-parent99.py"
EXCLUDED = {"reserve", "sealed-reserve"}


def sha(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def hardlink_tree(src: Path, dst: Path) -> int:
    """Hard-link regular files only; never enter excluded directories/symlinks."""
    linked = 0
    dst.mkdir(parents=True, exist_ok=True)
    stack = [(src, dst)]
    while stack:
        source_dir, target_dir = stack.pop()
        with os.scandir(source_dir) as entries:
            for entry in entries:
                if entry.name in EXCLUDED:
                    continue
                source = Path(entry.path)
                target = target_dir / entry.name
                if entry.is_symlink():
                    continue
                if entry.is_dir(follow_symlinks=False):
                    target.mkdir(exist_ok=True)
                    stack.append((source, target))
                elif entry.is_file(follow_symlinks=False):
                    os.link(source, target)
                    linked += 1
    return linked


def install_overlay_file(view: Path, rel: str, source: Path) -> None:
    target = view / rel
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.exists():
        target.unlink()
    raw = source.read_bytes()
    target.write_bytes(raw)
    os.chmod(target, stat.S_IMODE(source.stat().st_mode))


def main() -> int:
    pending_raw = PENDING.read_bytes()
    pending = json.loads(pending_raw)
    assert pending["schema"] == "readiness-cell-cap-extension-three-cell-candidate-v5"
    assert pending["status"] == "OWNER_APPROVED_ROOT_REVIEW_PENDING"
    assert "runtime99_bridge_refs" not in pending
    assert sha(SNAPSHOT.read_bytes()) == SNAPSHOT_SHA and SNAPSHOT.stat().st_size == SNAPSHOT_BYTES

    with tempfile.TemporaryDirectory(prefix="pending-cap-v5-view-") as td:
        view = Path(td) / "campaign"
        view.mkdir()
        counts = {}
        for name in ("config", "python", "evidence", "tests", "src", "crates", "tools", "vendor", ".cargo"):
            source = CAP / name
            if source.is_dir():
                counts[name] = hardlink_tree(source, view / name)
        for name in ("Cargo.toml", "Cargo.lock", "build.rs", "rust-toolchain.toml"):
            source = CAP / name
            if source.is_file() and not source.is_symlink():
                (view / name).parent.mkdir(parents=True, exist_ok=True)
                os.link(source, view / name)
                counts[name] = 1

        # Replace source files with exact staged candidate bytes using new files,
        # never write through the canonical hard links.
        for source in STAGE.rglob("*"):
            if not source.is_file() or source.is_symlink():
                continue
            rel = source.relative_to(STAGE).as_posix()
            if rel.startswith(("python/", "config/", "tests/")):
                install_overlay_file(view, rel, source)

        install_overlay_file(view, "evidence/qualification/readiness-budget-epoch-v1/cell-cap-extension-three-cells-v1/candidate-v5.json", PENDING)
        snapshot_target = view / SNAPSHOT_DEST
        snapshot_target.parent.mkdir(parents=True, exist_ok=True)
        snapshot_target.write_bytes(SNAPSHOT.read_bytes())
        assert sha(snapshot_target.read_bytes()) == SNAPSHOT_SHA

        # Load exactly the staged campaign module and its normal dependencies.
        sys.path.insert(0, str(view / "python"))
        campaign_path = view / "python/campaign.py"
        raw = campaign_path.read_bytes()
        campaign = type(sys)("pending_cap_campaign")
        campaign.__file__ = str(campaign_path)
        exec(compile(raw, str(campaign_path), "exec"), campaign.__dict__)
        cfg = campaign.configuration(view)
        caps = cfg["blocks"]["readiness"].get("approved_cell_caps")
        assert isinstance(caps, dict) and len(caps) == 40, ("READINESS_CAPS_MISSING_OR_WRONG_SIZE", caps)
        expected = {"Q6-sf2-m10240-n1": 5, "Q1-sf5-m10240-n1": 5,
                    "Q6-sf5-m10240-n2": 4, "Q3-sf2-m10240-n1": 9}
        assert {cell: caps[cell] for cell in expected} == expected
        assert not any(caps[cell] in (7, 6) for cell in ("Q6-sf2-m10240-n1", "Q1-sf5-m10240-n1", "Q6-sf5-m10240-n2"))
        old_cwd = Path.cwd()
        try:
            os.chdir(view)
            suite = unittest.defaultTestLoader.discover(str(view / "tests"), pattern="test_*.py", top_level_dir=str(view))
            result = unittest.TextTestRunner(verbosity=1).run(suite)
        finally:
            os.chdir(old_cwd)
        assert result.wasSuccessful(), {"tests_run": result.testsRun, "failures": len(result.failures), "errors": len(result.errors)}
        print(json.dumps({"status":"PENDING_CANDIDATE_NORMAL_CONFIGURATION_CONSERVATIVE_CAPS",
                          "candidate_ref":{"path":"Q/runtime99-v8-controller-transition-v1/source-contract/bootstrap/candidate-v5.json","bytes":len(pending_raw),"sha256":sha(pending_raw)},
                          "overlay_hardlinks":counts,"reserve_subtrees_traversed":False,
                          "returned_readiness_caps":caps,"activation_present":False,
                          "unittest_discover_tests_run":result.testsRun,
                          "unittest_failures":len(result.failures),"unittest_errors":len(result.errors),
                          "campaign_admission":False,"dispatch_authorized":False,
                          "temporary_overlay_removed_on_exit":True},sort_keys=True,indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
