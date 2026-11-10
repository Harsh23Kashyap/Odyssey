#!/usr/bin/env python3
"""Build and run only the helper Rust GlobalAlloc boundary component probe.

No worker build, AWS call, Lambda invocation, deployment, or campaign action.
The exact production allocator source is copied after SHA verification.
"""
import argparse,hashlib,json,os,platform,subprocess,tempfile,shutil,shlex
from pathlib import Path
HERE=Path(__file__).resolve().parent
CAP=HERE.parents[1]
ALLOCATOR_REL=Path("src/bin/telemetry_extension_allocator.rs")
EXPECTED_ALLOCATOR_SHA="ab4f61a819f6b142cb56d7472fa63bab818cdc9afc85114878da433210a3dad6"
EXPECTED_ALLOCATOR_BYTES=18297
PROBE_REL=Path("Q/telemetry-64m-native-qualification-addendum-20261111-v1/helper-rust-allocator-probe.rs")
EXPECTED_PROBE_SHA="5235fbd010ed3855b8ea540ac8a169a726002027772e591e3cf58473dc46ccb8"
CARGO_LIBC="=0.2.189"
def sha(p):
 h=hashlib.sha256()
 with Path(p).open("rb") as f:
  for b in iter(lambda:f.read(1024*1024),b""):h.update(b)
 return h.hexdigest()
def need(ok,code):
 if not ok:raise ValueError(code)
def main():
 ap=argparse.ArgumentParser();ap.add_argument("--output",type=Path,required=True);a=ap.parse_args()
 need(platform.system()=="Linux" and platform.machine() in ("x86_64","AMD64"),"HOSTED_LINUX_X86_REQUIRED")
 root=CAP.resolve(strict=True);runner_temp=Path(os.environ.get("RUNNER_TEMP", "")).resolve(strict=True);out=a.output.absolute();need(out.is_relative_to(runner_temp),"OUTPUT_OUTSIDE_RUNNER_TEMP");need(not out.exists() and not out.is_symlink(),"OUTPUT_MUST_BE_NEW");out.parent.mkdir(parents=True,exist_ok=True);need(not out.parent.is_symlink(),"OUTPUT_PARENT_SYMLINK");out.mkdir()
 src=root/ALLOCATOR_REL;probe=root/PROBE_REL
 need(src.is_file() and not src.is_symlink() and src.stat().st_size==EXPECTED_ALLOCATOR_BYTES and sha(src)==EXPECTED_ALLOCATOR_SHA,"PRODUCTION_ALLOCATOR_SOURCE_IDENTITY")
 need(probe.is_file() and not probe.is_symlink() and sha(probe)==EXPECTED_PROBE_SHA,"PROBE_SOURCE_IDENTITY")
 work=out/"helper-rust-probe-work";work.mkdir()
 (work/"src").mkdir();shutil.copyfile(src,work/"src/telemetry_extension_allocator.rs");shutil.copyfile(probe,work/"src/main.rs")
 (work/"Cargo.toml").write_text('[package]\nname="telemetry-helper-allocator-probe"\nversion="0.1.0"\nedition="2021"\n[dependencies]\nlibc="'+CARGO_LIBC+'"\n')
 (work/"src/telemetry_extension_allocator.rs").chmod(0o444)
 cargo=shutil.which("cargo");rustc=shutil.which("rustc")
 need(cargo is not None and rustc is not None,"RUST_TOOLCHAIN_MISSING")
 cargo_path=str(Path(cargo).resolve());rustc_path=str(Path(rustc).resolve())
 cargo_ver=subprocess.run([cargo_path,"--version"],check=True,text=True,stdout=subprocess.PIPE,timeout=10).stdout.strip()
 rustc_ver=subprocess.run([rustc_path,"--version","--verbose"],check=True,text=True,stdout=subprocess.PIPE,timeout=10).stdout.strip()
 env=os.environ.copy();env["CARGO_TARGET_DIR"]=str(work/"target");env["CARGO_NET_OFFLINE"]="true";env.pop("RUSTC_WRAPPER",None)
 cmd=[cargo_path,"build","--offline","--release","--manifest-path",str(work/"Cargo.toml")]
 cp=subprocess.run(cmd,text=True,stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=180,env=env)
 (out/"cargo.stdout.txt").write_text(cp.stdout);(out/"cargo.stderr.txt").write_text(cp.stderr)
 need(cp.returncode==0,"HELPER_PROBE_BUILD_FAILED")
 lock=work/"Cargo.lock";need(lock.is_file() and not lock.is_symlink(),"CARGO_LOCK_MISSING")
 lockdoc=json.loads(json.dumps({"raw":lock.read_text()}))
 need('name = "libc"\nversion = "0.2.189"' in lockdoc["raw"],"LIBC_LOCK_VERSION_MISMATCH")
 binary=work/"target/release/telemetry-helper-allocator-probe"
 need(binary.is_file() and not binary.is_symlink(),"HELPER_PROBE_BINARY_MISSING")
 run=subprocess.run([str(binary)],text=True,stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=30)
 (out/"probe.stdout.txt").write_text(run.stdout);(out/"probe.stderr.txt").write_text(run.stderr)
 need(run.returncode==0,"HELPER_PROBE_EXECUTION_FAILED")
 report=json.loads(run.stdout)
 need(report.get("status")=="PASS_COMPONENT_ONLY" and report.get("cap_bytes")==32505856 and report.get("denied_allocations",0)>0 and report.get("high_water_bytes",32505857)<=32505856 and report.get("recovery_after_denial") is True,"HELPER_CAP_ASSERTIONS_FAILED")
 result={"schema":"telemetry-helper-allocator-component-result-v1","status":"PASS_COMPONENT_ONLY_NOT_CAMPAIGN_ADMISSION","probe_binary":{"bytes":binary.stat().st_size,"sha256":sha(binary)},"source_allocator":{"path":str(ALLOCATOR_REL),"bytes":src.stat().st_size,"sha256":sha(src)},"probe_source":{"path":str(PROBE_REL),"bytes":probe.stat().st_size,"sha256":sha(probe)},"host":{"os":platform.system(),"arch":platform.machine(),"python":platform.python_version()},"toolchain":{"cargo_path":cargo_path,"cargo_version":cargo_ver,"rustc_path":rustc_path,"rustc_version_verbose":rustc_ver,"cargo_lock_sha256":sha(work/"Cargo.lock"),"network":"offline-enforced","cargo_target_dir":str(work/"target")},"command":cmd,"report":report,"network_calls":False,"lambda_invoked":False,"campaign_admission":False,"physical_rss_claim":False,"capture_freeze_or_build_changed":False}
 (out/"helper-rust-allocator-probe.json").write_text(json.dumps(result,indent=2,sort_keys=True)+"\n")
 print(json.dumps(result,sort_keys=True))
if __name__=="__main__":main()
