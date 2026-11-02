#!/usr/bin/env python3
"""Bind an isolated full-bootstrap fixture to the current canonical x86 build.

The default --bind mode writes only small scripts and receipts. --stage may copy
the 232 MB canonical SF1 input plus package/source files, but first enforces the
48 GiB floor, 1 GiB start headroom, and the entire projected staging write set.
It never launches Docker, QEMU, or cloud work.
"""
from __future__ import annotations
import argparse, ast, hashlib, json, os, shutil, subprocess, sys, zipfile
from pathlib import Path

HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[3]
Q=ROOT/"evidence/qualification"
TEMPLATE=Q/"memory-probe/full-bootstrap-x86-v6"
TEMPLATE_RUN=Q/"memory-probe/full-bootstrap-x86-v6-prepared/run-001"
BUNDLE=Q/"repaired-instrument-linux-qualification-v1/actual-bootstrap-al2023-bundle"
REQUIREMENTS=Q/"repaired-instrument-linux-admission-v1/requirements.json"
FREEZE_SHA="0f600b9cf95860030e78cbe7e6185b48375ae82c8960982322393a0e19f6c039"
BUILD_SHA="0e6407e2ea1166faad0e02eae50fda4177fc3460cc875f6a9ec7d57e12c01715"
DATASET_SHA="378aa63a88b12a968e2ac336cd841928a449cc3e3bb9e2b8c53966417c3b296b"
INPUT_SHA="fb17456ab8b1da1c2c6563f72b7253fac9aa9a5de226bd79b41a2c5fe782c151"
INPUT_BYTES=231669547
BOOTSTRAP_SHA="6d958f2a5d10b19ae850653b6e1381c52d714dfeadbddd5b3ac63d20a71f4bc3"
HELPER_SHA="8fbd1ad2b3e62b2ce728d6b416e423027529eacc7b89f10786154b59305bd1e9"
LAUNCHER_SHA="171b69ce291245c2585ee45546f4e2e77bdbced1dd27a58ad0c16190d269989b"
WORKER_ZIP_SHA="20a7d986c6f94d6704402bd7a7e91727300aa224d523934917f3137cac5c6b8c"
LAYER_ZIP_SHA="f9058d855509641c22fe3e85373b807c0f6520cc7addd6ef2ffe5f903b42bac8"
FLOOR=51539607552
START=1024**3
STOP=512*1024**2
EXPECTED_TEMPLATE={
 "full_bootstrap_fixture.py":"30c186d03abd08adba199d5f1d0aa0423722624aa1569f997b165199a34cc26c",
 "full_bootstrap_container.py":"bef16ec05793abd508219803c52f580139c1e7cb4f0220d2f628d3352a25ddbd",
 "guest_second_run.sh":"95b51ae0e9bcc896924b9b1922a8db126d390e7c9b7bca3cd01458d4cf74158e",
 "prepare_second_boot.py":"067333277f70e5e42944091382d043a1a22d081d2fe90065a928be3c898800d7",
}

def sha(p):
 h=hashlib.sha256()
 with Path(p).open("rb") as f:
  for block in iter(lambda:f.read(1024*1024),b""):h.update(block)
 return h.hexdigest()
def pinned_current():
 if not __debug__:raise RuntimeError("OPTIMIZED_PYTHON_FORBIDDEN")
 freeze_path=ROOT/"evidence/source/freeze.json";build_path=ROOT/"evidence/build/manifest.json"
 if sha(freeze_path)!=FREEZE_SHA or sha(build_path)!=BUILD_SHA:
  raise RuntimeError("CURRENT_FREEZE_OR_BUILD_CHANGED")
 raw=freeze_path.read_bytes();build=json.loads(build_path.read_text());req=json.loads(REQUIREMENTS.read_text())
 expected={"source_freeze_sha256":FREEZE_SHA,"architecture":"x86_64",
           "bootstrap_sha256":BOOTSTRAP_SHA,"extension_sha256":HELPER_SHA,
           "launcher_sha256":LAUNCHER_SHA,"package_sha256":WORKER_ZIP_SHA,
           "telemetry_layer_sha256":LAYER_ZIP_SHA}
 if any(build.get(k)!=v for k,v in expected.items()):raise RuntimeError("BUILD_IDENTITY_MISMATCH")
 if req.get("source_freeze_sha256")!=FREEZE_SHA or req.get("build_manifest_sha256")!=BUILD_SHA:
  raise RuntimeError("ADMISSION_CHECKLIST_IDENTITY_MISMATCH")
 return build,raw,req
def main():
 parser=argparse.ArgumentParser(description=__doc__)
 parser.add_argument("--stage",action="store_true")
 args=parser.parse_args()
 pinned_current()
 fixture=HERE/"full_bootstrap_fixture.py"
 source=fixture.read_text()
 parsed=ast.parse(source)
 if 'REPO_ROOT = FIXTURE_ROOT.parents[3]' not in source:
  raise RuntimeError("FIXTURE_NAMESPACE_ROOT_MISMATCH")
 if 'public.ecr.aws/lambda/provided@sha256:612c98f126c2a95e77a016d56fed50a83055e11d636132ee6ebdd461f01b9617' not in source:
  raise RuntimeError("AL2023_IMAGE_REFERENCE_MISMATCH")
 if BUNDLE != Q/"repaired-instrument-linux-qualification-v1/actual-bootstrap-al2023-bundle":
  raise RuntimeError("AL2023_BUNDLE_NAMESPACE_MISMATCH")
 if not (HERE/"al2023_target_preflight.py").is_file():
  raise RuntimeError("AL2023_TARGET_PREFLIGHT_MISSING")
 guest=(HERE/"guest_second_run.sh").read_text()
 runner=(HERE/"al2023_guest_runner.py").read_text()
 for required in ("IMAGE_SHA","IMAGE_ID","OVERLAY_SHA","/var/lang/bin/python3.12","al2023_target_preflight.py"):
  if required not in runner: raise RuntimeError("GUEST_ADAPTER_BINDING_MISSING:"+required)
 for required in ("mount -t 9p","al2023_guest_runner.py"):
  if required not in guest: raise RuntimeError("GUEST_ADAPTER_BINDING_MISSING:"+required)
 for name in ("source-identity.json","source-binding-summary.json"):
  json.loads((HERE/name).read_text())
 if args.stage:
  from stage import stage
  stage()
 else:print("CURRENT_BINDINGS_VERIFIED_NOT_STAGED_NOT_EXECUTED")
 return 0
if __name__=="__main__":raise SystemExit(main())
