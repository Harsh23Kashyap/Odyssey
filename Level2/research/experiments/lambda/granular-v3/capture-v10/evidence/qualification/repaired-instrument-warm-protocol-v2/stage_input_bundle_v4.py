#!/usr/bin/env python3
"""Stage v2 guest inputs only after binding the rebuilt probe and full disk budget."""
from __future__ import annotations
import argparse,hashlib,json,shutil,re,sys
from pathlib import Path
HERE=Path(__file__).resolve().parent
V1=HERE.parent/"repaired-instrument-warm-protocol-v1"
sys.path.insert(0,str(V1))
import prepare_guest as binding
from stage_input_bundle import digest,write_manifest,frozen_source_bundle
ROOT=binding.ROOT
PREPARED_BUILD=HERE/"build-input-v2/prepared-build.json"
ACTUAL_BUILD=HERE/"build-actual-v1/build-result.json"
V2_SOURCE=HERE/"source/warm_protocol_probe.rs"
V2_CARGO_TOML=HERE/"source/Cargo.toml"
V2_CARGO_LOCK=HERE/"source/Cargo.lock"
V2_RUN_MATRIX=HERE/"run_matrix.py"
V4_PRESSURE_FIXTURE=HERE/"pressure_fixture_v4.py"
EXPECTED_PRESSURE_FIXTURE_SHA256="41e21801d4f65c1dca8d02bb41ddf17007ce5bbafdcaeb6a76bd748e99e7b444"
EXPECTED_SOURCE_CARGO_TOML="f849a6d6bf69da100e8118dec96c8730b2b41b4c5b4de70975372e6407ed80f1"
EXPECTED_PROBE_BINARY_SHA256="b9646288e8b0bea83623212a7df670e9a0506327952a90ce7cc740b059820f01"
EXPECTED_PROBE_SOURCE_SHA256="f9915cf63a6250342d02d94d35a2a1a8689b35c8dd565d6a44d0a2685983bad8"
EXPECTED_RUN_MATRIX_SHA256="79047ba901246ccb93dfb572626c8c90b001907aa4467622b71d6b193b0094d9"
EXPECTED_PREPARED_RECEIPT_SHA256="dea3e004efecf7559919d140e76cb1633a9277f1ccbc7e45682c61339accf879"
EXPECTED_ACTUAL_RECEIPT_SHA256="0f00b15efebbdbfca3affb25a04a90efd067cc6cbeb20e7fe923ef86632a3e31"
EXPECTED_PREPARED_PROJECT_MANIFEST_SHA256="57ce952cb6e7ffc92a7f13328dafb5c117e3c8a96360aab889aee0f1f8eb6bf3"
EXPECTED_PREPARED_PROJECT_LOCK_SHA256="67379cfc42627d6c293fd2158728085d110e5ca0cde96401d41eef03883a99ed"
EXPECTED_PREPARED_MAIN_SHA256="14392991fdbbb7f7cc46a6fce5c30629711dceb9dac7b1c329824a91ba842652"
REQUIRED_FREE_BYTES=51539607552+3*1024**3
MANIFEST_RESERVE_BYTES=2*1024**2
MAX_BUILD_RECEIPT_BYTES=128*1024

def read_json_capped(path):
 path=Path(path)
 if path.is_symlink() or not path.is_file():raise ValueError("BUILD_RECEIPT_MISSING_OR_UNSAFE:"+str(path))
 size=path.stat().st_size
 if not 0<size<=MAX_BUILD_RECEIPT_BYTES:raise ValueError("BUILD_RECEIPT_SIZE:"+str(path))
 raw=path.read_bytes()
 if len(raw)!=size:raise ValueError("BUILD_RECEIPT_CHANGED:"+str(path))
 try:return json.loads(raw),hashlib.sha256(raw).hexdigest()
 except Exception as error:raise ValueError("BUILD_RECEIPT_JSON:"+str(path)) from error

def receipt_path(value):
 path=Path(value)
 if not path.is_absolute():path=ROOT/path
 return path.resolve(strict=True)

def verify_probe_build_identity(probe_binary,probe_sha256,prepared_path=PREPARED_BUILD,actual_path=ACTUAL_BUILD):
 probe_binary=Path(probe_binary)
 if not re.fullmatch(r"[0-9a-f]{64}",probe_sha256):raise ValueError("probe sha256 must be lowercase hex")
 if probe_binary.is_symlink() or not probe_binary.is_file():raise ValueError("v2 probe binary is unsafe or absent")
 if digest(probe_binary)!=probe_sha256:raise ValueError("rebuilt v2 probe binary pin mismatch")
 prepared,prepared_receipt_sha=read_json_capped(prepared_path)
 actual,actual_receipt_sha=read_json_capped(actual_path)
 if prepared_receipt_sha!=EXPECTED_PREPARED_RECEIPT_SHA256:raise ValueError("PREPARED_V2_BUILD_RECEIPT_HASH")
 if actual_receipt_sha!=EXPECTED_ACTUAL_RECEIPT_SHA256:raise ValueError("ACTUAL_V2_BUILD_RECEIPT_HASH")
 if probe_sha256!=EXPECTED_PROBE_BINARY_SHA256:raise ValueError("V2_PROBE_BINARY_EXPECTED_HASH")
 source_sha=digest(V2_SOURCE)
 if source_sha!=EXPECTED_PROBE_SOURCE_SHA256:raise ValueError("V2_PROBE_SOURCE_EXPECTED_HASH")
 if prepared.get("status")!="PROBE_V2_BUILD_INPUT_PREPARED_NOT_BUILT" or prepared.get("build_executed") is not False:
  raise ValueError("PREPARED_V2_BUILD_RECEIPT_STATUS")
 if prepared.get("probe_source_v2_sha256")!=source_sha:raise ValueError("PREPARED_V2_SOURCE_MISMATCH")
 if prepared.get("source_freeze_sha256")!=binding.EXPECTED["freeze"] or prepared.get("build_manifest_sha256")!=binding.EXPECTED["build"]:
  raise ValueError("PREPARED_V2_FREEZE_OR_MANIFEST_MISMATCH")
 prepared_output=receipt_path(prepared.get("output_binary",""))
 actual_output=receipt_path(actual.get("path",""))
 if prepared_output!=actual_output or actual_output!=probe_binary.resolve(strict=True):raise ValueError("V2_BUILD_OUTPUT_PATH_MISMATCH")
 rows=prepared.get("prepared_inputs")
 if not isinstance(rows,list) or len(rows)!=3:raise ValueError("PREPARED_V2_INPUT_ROWS")
 prepared_root=HERE/"build-input-v2"
 # Receipts carry hashes for the exact generated Cargo project and transformed source.
 row_map={}
 for row in rows:
  if not isinstance(row,dict) or not isinstance(row.get("path"),str) or row["path"] in row_map:raise ValueError("PREPARED_V2_INPUT_ROW")
  row_map[row["path"]]=row
 required_rows={"probe/Cargo.toml","probe/Cargo.lock","probe/src/main.rs"}
 if set(row_map)!=required_rows:raise ValueError("PREPARED_V2_INPUT_SET")
 source_inputs={"probe/Cargo.toml":prepared_root/"probe/Cargo.toml",
                "probe/Cargo.lock":prepared_root/"probe/Cargo.lock",
                "probe/src/main.rs":prepared_root/"probe/src/main.rs"}
 for rel,path in source_inputs.items():
  row=row_map[rel]
  if path.is_symlink() or not path.is_file() or path.stat().st_size!=row.get("bytes") or digest(path)!=row.get("sha256"):
   raise ValueError("PREPARED_V2_INPUT_MISMATCH:"+rel)
 if row_map["probe/Cargo.toml"]["sha256"]!=EXPECTED_PREPARED_PROJECT_MANIFEST_SHA256:raise ValueError("PREPARED_V2_CARGO_MANIFEST_EXPECTED_HASH")
 if row_map["probe/Cargo.lock"]["sha256"]!=EXPECTED_PREPARED_PROJECT_LOCK_SHA256:raise ValueError("PREPARED_V2_CARGO_LOCK_EXPECTED_HASH")
 if row_map["probe/src/main.rs"]["sha256"]!=EXPECTED_PREPARED_MAIN_SHA256:raise ValueError("PREPARED_V2_MAIN_EXPECTED_HASH")
 if prepared.get("cargo_lock_sha256")!=row_map["probe/Cargo.lock"]["sha256"]:raise ValueError("PREPARED_V2_CARGO_LOCK_RECEIPT_MISMATCH")
 if prepared.get("prepared_main_sha256")!=row_map["probe/src/main.rs"]["sha256"]:raise ValueError("PREPARED_V2_MAIN_RECEIPT_MISMATCH")
 if digest(V2_CARGO_TOML)!=EXPECTED_SOURCE_CARGO_TOML:raise ValueError("V2_SOURCE_CARGO_MANIFEST_MISMATCH")
 if digest(V2_CARGO_LOCK)!=prepared.get("cargo_lock_sha256"):raise ValueError("V2_SOURCE_CARGO_LOCK_MISMATCH")
 if actual.get("status")!="CURRENT_PROTOCOL_PROBE_V2_BUILT_NOT_EXECUTED" or actual.get("canonical_worker_changed") is not False:
  raise ValueError("ACTUAL_V2_BUILD_RECEIPT_STATUS")
 if actual.get("bytes")!=probe_binary.stat().st_size or actual.get("sha256")!=probe_sha256:
  raise ValueError("ACTUAL_V2_BINARY_IDENTITY_MISMATCH")
 if actual.get("probe_source_v2_sha256")!=source_sha or actual.get("source_freeze_sha256")!=binding.EXPECTED["freeze"]:
  raise ValueError("ACTUAL_V2_SOURCE_OR_FREEZE_MISMATCH")
 if actual_output!=prepared_output:raise ValueError("ACTUAL_PREPARED_V2_PATH_DISAGREEMENT")
 if prepared.get("source_freeze_sha256")!=actual.get("source_freeze_sha256"):raise ValueError("ACTUAL_PREPARED_V2_FREEZE_DISAGREEMENT")
 if prepared.get("build_manifest_sha256")!=binding.EXPECTED["build"]:raise ValueError("ACTUAL_V2_BUILD_MANIFEST_MISMATCH")
 return {"probe_sha256":probe_sha256,"probe_bytes":probe_binary.stat().st_size,
         "probe_source_v2_sha256":source_sha,"source_cargo_toml_sha256":digest(V2_CARGO_TOML),
         "source_cargo_lock_sha256":digest(V2_CARGO_LOCK),
         "prepared_main_sha256":prepared["prepared_main_sha256"],
         "prepared_cargo_manifest_sha256":row_map["probe/Cargo.toml"]["sha256"],
         "prepared_cargo_lock_sha256":row_map["probe/Cargo.lock"]["sha256"],
         "prepared_build_receipt_sha256":prepared_receipt_sha,
         "actual_build_receipt_sha256":actual_receipt_sha,
         "source_freeze_sha256":binding.EXPECTED["freeze"],
         "build_manifest_sha256":binding.EXPECTED["build"]}

def collect_paths(probe_binary,probe_sha256):
 probe_identity=verify_probe_build_identity(probe_binary,probe_sha256)
 plan=binding.build_plan()
 source=HERE/"source"
 paths={"probe/bootstrap":Path(probe_binary),
  "candidate/telemetry-extension/bootstrap":ROOT/plan["bindings"]["helper"]["path"],
  "candidate/telemetry-limit-launcher":ROOT/plan["bindings"]["launcher"]["path"],
  "pressure_fixture.py":V4_PRESSURE_FIXTURE,"run_matrix.py":V2_RUN_MATRIX,
  "source/warm_protocol_probe.rs":V2_SOURCE,"Cargo.toml":V2_CARGO_TOML,"Cargo.lock":V2_CARGO_LOCK,
  "current-binding-plan-v6.json":V1/"current-binding-plan-v6.json",
  "verify_input_bundle.py":V1/"verify_input_bundle.py"}
 expected={"probe/bootstrap":probe_identity["probe_sha256"],
  "run_matrix.py":EXPECTED_RUN_MATRIX_SHA256,"pressure_fixture.py":EXPECTED_PRESSURE_FIXTURE_SHA256,
  "candidate/telemetry-extension/bootstrap":binding.EXPECTED["helper"],
  "candidate/telemetry-limit-launcher":binding.EXPECTED["launcher"],
  "source/warm_protocol_probe.rs":probe_identity["probe_source_v2_sha256"],
  "Cargo.toml":probe_identity["source_cargo_toml_sha256"],
  "Cargo.lock":probe_identity["source_cargo_lock_sha256"],
  "current-binding-plan-v6.json":"27fe9c65843893e945762c65ce7eb40c1f9509525c1d4fb872b0f37507fb0e32",
  "verify_input_bundle.py":"c0fcff9925fce64ee6efeb9b1e55b20d43135673532e0e69bdf6275cca56295c"}
 frozen=frozen_source_bundle()
 for target,(src,sha) in frozen.items():paths[target]=src;expected[target]=sha
 fixture_pins=json.loads(binding.PLAN.read_text())["fixture_sources"]
 for rel,src in paths.items():
  if src.is_symlink() or not src.is_file():raise ValueError("unsafe or absent input:"+rel)
  fixture_rel=str(src.relative_to(ROOT)) if ROOT in src.parents else None
  if fixture_rel in fixture_pins:
   fixture_sha=fixture_pins[fixture_rel]
   if rel in expected and expected[rel]!=fixture_sha:raise ValueError("fixture pin conflicts with input authority:"+rel)
   expected[rel]=fixture_sha
  if rel not in expected:raise ValueError("INPUT_PIN_AUTHORITY_MISSING:"+rel)
  actual=digest(src)
  if actual!=expected[rel]:raise ValueError("pinned source mismatch:"+rel)
 return paths,expected,probe_identity

def required_stage_bytes(paths):
 return sum(path.stat().st_size for path in paths.values())+MANIFEST_RESERVE_BYTES

def require_aggregate_headroom(free_bytes,payload_bytes):
 needed=REQUIRED_FREE_BYTES+payload_bytes
 if free_bytes<needed:raise ValueError(f"disk preflight requires floor+3GiB+aggregate bundle ({needed} bytes); available {free_bytes}")
 return needed

def stage(destination,probe_binary,probe_sha256):
 destination=Path(destination);probe_binary=Path(probe_binary)
 if destination.exists() or destination.is_symlink():raise ValueError("destination already exists")
 paths,expected,probe_identity=collect_paths(probe_binary,probe_sha256)
 total_bytes=sum(src.stat().st_size for src in paths.values())
 required_payload=total_bytes+MANIFEST_RESERVE_BYTES
 free=shutil.disk_usage(ROOT).free
 preflight_needed=require_aggregate_headroom(free,required_payload)
 destination.mkdir(parents=True,mode=0o700)
 rows=[];remaining_bytes=total_bytes
 for rel,src in paths.items():
  remaining_reserve=remaining_bytes+MANIFEST_RESERVE_BYTES
  current_free=shutil.disk_usage(ROOT).free
  if current_free<REQUIRED_FREE_BYTES+remaining_reserve:
   raise ValueError("staging would violate floor+3GiB with remaining aggregate inputs")
  target=destination/rel;target.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(src,target)
  actual=digest(target)
  if actual!=expected[rel]:raise ValueError("copy verification failed:"+rel)
  if rel.endswith("/bootstrap") or rel.endswith("telemetry-limit-launcher"):target.chmod(0o755)
  rows.append({"path":rel,"bytes":target.stat().st_size,"sha256":actual})
  remaining_bytes-=src.stat().st_size
 manifest={"status":"INPUT_BUNDLE_STAGED_NOT_RUN","classification":"CURRENT_PROTOCOL_PROBE_V2_WITH_PRESSURE_FIXTURE_V4","files":rows,
  "source_freeze_sha256":binding.EXPECTED["freeze"],"build_manifest_sha256":binding.EXPECTED["build"],
  "probe_sha256":probe_identity["probe_sha256"],"probe_source_v2_sha256":probe_identity["probe_source_v2_sha256"],
  "probe_prepared_build_receipt_sha256":probe_identity["prepared_build_receipt_sha256"],
  "probe_actual_build_receipt_sha256":probe_identity["actual_build_receipt_sha256"],
  "helper_sha256":binding.EXPECTED["helper"],"launcher_sha256":binding.EXPECTED["launcher"],
  "staged_payload_bytes":total_bytes,"manifest_reserve_bytes":MANIFEST_RESERVE_BYTES,
  "disk_free_before_bytes":free,"disk_preflight_required_bytes":preflight_needed}
 if shutil.disk_usage(ROOT).free<REQUIRED_FREE_BYTES+MANIFEST_RESERVE_BYTES:
  raise ValueError("manifest write would violate floor+3GiB")
 write_manifest(destination/"input-manifest.json",manifest)
 return manifest

def main():
 ap=argparse.ArgumentParser();ap.add_argument("--destination",type=Path,required=True)
 ap.add_argument("--probe-binary",type=Path,required=True);ap.add_argument("--probe-sha256",required=True);a=ap.parse_args()
 print(json.dumps(stage(a.destination,a.probe_binary,a.probe_sha256),sort_keys=True))
if __name__=="__main__":main()
