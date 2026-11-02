#!/usr/bin/env python3
"""Stage v2 guest inputs; requires rebuilt v2 probe; never launches."""
from __future__ import annotations
import argparse,json,shutil,re,sys
from pathlib import Path
HERE=Path(__file__).resolve().parent;V1=HERE.parent/"repaired-instrument-warm-protocol-v1"
sys.path.insert(0,str(V1));import prepare_guest as binding
sys.path.insert(0,str(V1));from stage_input_bundle import digest,write_manifest,frozen_source_bundle
ROOT=binding.ROOT
def stage(destination,probe_binary,probe_sha256):
 destination=Path(destination);probe_binary=Path(probe_binary)
 if destination.exists() or destination.is_symlink():raise ValueError("destination already exists")
 if not re.fullmatch(r"[0-9a-f]{64}",probe_sha256):raise ValueError("probe sha256 must be lowercase hex")
 if probe_binary.is_symlink() or not probe_binary.is_file() or digest(probe_binary)!=probe_sha256:raise ValueError("rebuilt v2 probe binary pin mismatch")
 plan=binding.build_plan();free=shutil.disk_usage(ROOT).free;required=51539607552+3*1024**3
 if free<required:raise ValueError("disk preflight below 48 GiB plus 3 GiB")
 source=HERE/"source"
 paths={"probe/bootstrap":probe_binary,"candidate/telemetry-extension/bootstrap":ROOT/plan["bindings"]["helper"]["path"],"candidate/telemetry-limit-launcher":ROOT/plan["bindings"]["launcher"]["path"],"pressure_fixture.py":V1/"source/pressure_fixture.py","run_matrix.py":V1/"run_matrix.py","source/warm_protocol_probe.rs":source/"warm_protocol_probe.rs","Cargo.toml":source/"Cargo.toml","Cargo.lock":source/"Cargo.lock","current-binding-plan-v6.json":V1/"current-binding-plan-v6.json","verify_input_bundle.py":V1/"verify_input_bundle.py"}
 expected={"probe/bootstrap":probe_sha256,"candidate/telemetry-extension/bootstrap":binding.EXPECTED["helper"],"candidate/telemetry-limit-launcher":binding.EXPECTED["launcher"],"current-binding-plan-v6.json":"27fe9c65843893e945762c65ce7eb40c1f9509525c1d4fb872b0f37507fb0e32","verify_input_bundle.py":"c0fcff9925fce64ee6efeb9b1e55b20d43135673532e0e69bdf6275cca56295c"}
 for target,(src,sha) in frozen_source_bundle().items():paths[target]=src;expected[target]=sha
 fixture_pins=json.loads(binding.PLAN.read_text())["fixture_sources"]
 for rel,src in paths.items():
  if src.is_symlink() or not src.is_file():raise ValueError("unsafe or absent input:"+rel)
  actual=digest(src)
  if expected.get(rel) and actual!=expected[rel]:raise ValueError("pinned source mismatch:"+rel)
  r=str(src.relative_to(ROOT)) if ROOT in src.parents else None
  if r in fixture_pins and actual!=fixture_pins[r]:raise ValueError("fixture source changed:"+r)
 destination.mkdir(parents=True,mode=0o700);rows=[]
 for rel,src in paths.items():
  if shutil.disk_usage(ROOT).free<required+src.stat().st_size:raise ValueError("staging would consume reserved VM headroom")
  target=destination/rel;target.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(src,target);actual=digest(target)
  if actual!=digest(src):raise ValueError("copy verification failed:"+rel)
  if rel.endswith("/bootstrap") or rel.endswith("telemetry-limit-launcher"):target.chmod(0o755)
  rows.append({"path":rel,"bytes":target.stat().st_size,"sha256":actual})
 manifest={"status":"INPUT_BUNDLE_STAGED_NOT_RUN","classification":"CURRENT_PROTOCOL_SOURCE_V2_ONLY","files":rows,"source_freeze_sha256":binding.EXPECTED["freeze"],"build_manifest_sha256":binding.EXPECTED["build"],"probe_sha256":probe_sha256,"helper_sha256":binding.EXPECTED["helper"],"launcher_sha256":binding.EXPECTED["launcher"],"disk_free_before_bytes":free,"disk_preflight_required_bytes":required}
 write_manifest(destination/"input-manifest.json",manifest);return manifest
def main():
 ap=argparse.ArgumentParser();ap.add_argument("--destination",type=Path,required=True);ap.add_argument("--probe-binary",type=Path,required=True);ap.add_argument("--probe-sha256",required=True);a=ap.parse_args();print(json.dumps(stage(a.destination,a.probe_binary,a.probe_sha256),sort_keys=True))
if __name__=="__main__":main()
