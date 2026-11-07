#!/usr/bin/env python3
"""Run Python unittest discovery in a small isolated copy of source/config/tests."""
from __future__ import annotations
import json, os, shutil, sys, tempfile, unittest
from pathlib import Path

CAP=Path(__file__).resolve().parents[4]
STAGE=CAP/"Q/runtime99-v8-controller-transition-v1/source-contract/staged"

def main():
    # Keep the same CAP-relative depth expected by staged tests that resolve
    # immutable Q evidence through Path(__file__).parents[4].
    with tempfile.TemporaryDirectory(prefix="v8-thin-python-tests-",dir=CAP/"Q") as td:
        view=Path(td)/"campaign"
        view.mkdir()
        for name in ("config","python","tests","src"):
            src=CAP/name
            if src.is_dir(): shutil.copytree(src,view/name,symlinks=False)
        for source in STAGE.rglob("*"):
            if source.is_file() and not source.is_symlink():
                rel=source.relative_to(STAGE).as_posix()
                if rel.startswith(("config/","python/","tests/")):
                    dst=view/rel;dst.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(source,dst)
        # Small read-only inputs used by the ordinary suite. Never mirror the
        # evidence tree; add only these exact files and the one action folder.
        small_files=(
            "evidence/gates/platform-stress.json",
            "evidence/historical/model-transfer-sources/lib.rs",
            "evidence/qualification/native-test-parent-proof-v1/manifest-v1.json",
            "evidence/references/Q3-SF2.json",
            "evidence/sources/pricing/regional-price-index.json",
            "evidence/qualification/in-region-archive-auditor-v1/deploy-stage-v1/admission.py",
        )
        for rel in small_files:
            source=CAP/rel
            if source.is_file() and not source.is_symlink():
                dst=view/rel;dst.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(source,dst)
        orders=CAP/"evidence/orders"
        if orders.is_dir() and not orders.is_symlink():
            for source in orders.glob("*.json"):
                if source.is_file() and not source.is_symlink():
                    dst=view/"evidence/orders"/source.name;dst.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(source,dst)
        action=CAP/"evidence/actions/0bae2434f593412eb0c8f083a42fe3b0"
        if action.is_dir() and not action.is_symlink():
            for name in ("recorder-tests-started.json","rust-tests-started.json",
                         "telemetry-fixed-heap-tests-started.json","telemetry-shared-ring-tests-started.json"):
                source=action/name
                if source.is_file() and not source.is_symlink():
                    dst=view/"evidence/actions"/action.name/name;dst.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(source,dst)
        # This executable is checked by path and left inode-identical; tests do
        # not run or modify it.
        zig=CAP/"tools/zig/0.14.1/ziglang/zig"
        if zig.is_file() and not zig.is_symlink():
            dst=view/"tools/zig/0.14.1/ziglang/zig";dst.parent.mkdir(parents=True,exist_ok=True);os.link(zig,dst)
        sys.path.insert(0,str(view/"python"))
        sys.path.insert(0,str(view/"tests"))
        canonical_tests=str(CAP/"tests")
        sys.path[:]=[entry for entry in sys.path if Path(entry or os.getcwd()).resolve()!=Path(canonical_tests).resolve()]
        old=Path.cwd()
        try:
            os.chdir(view)
            suite=unittest.defaultTestLoader.discover(str(view/"tests"),pattern="test_*.py")
            result=unittest.TextTestRunner(verbosity=1).run(suite)
        finally:
            os.chdir(old)
        print(json.dumps({"schema":"runtime99-v8-thin-python-suite-result-v1",
                          "status":"PASSED" if result.wasSuccessful() else "FAILED",
                          "tests_run":result.testsRun,"failures":len(result.failures),"errors":len(result.errors),
                          "evidence_tree_materialized":False,"reserve_traversed":False,
                          "temp_overlay_removed":True},sort_keys=True))
        return 0 if result.wasSuccessful() else 1

if __name__=="__main__": raise SystemExit(main())
