#!/usr/bin/env python3
"""Review-gated Linux x86_64 native build driver; never deploys or invokes Lambda."""
from __future__ import annotations
import argparse, hashlib, importlib.util, json, os, platform, re, shutil, signal, stat, subprocess, sys, tempfile, threading, time
from pathlib import Path, PurePosixPath

HERE=Path(__file__).resolve().parent
SOURCE_POLICY_SHA256="3bdbb60f62288fe6ec878cabfb6dcaf85f92c68b1d9cc80063f2feab09dfb48d"
_policy_path=HERE/"source_closure_v2_policy.py"
if hashlib.sha256(_policy_path.read_bytes()).hexdigest()!=SOURCE_POLICY_SHA256: raise RuntimeError("SOURCE_POLICY_SHA")
_policy_spec=importlib.util.spec_from_file_location("corrected_native_source_policy",_policy_path)
_policy=importlib.util.module_from_spec(_policy_spec);_policy_spec.loader.exec_module(_policy)
LINUX_PINS=HERE/"official-linux-tool-pins-v1.json"
RUST_PINS=HERE/"official-rust-linux-pins-v1.json"
RUST_CHANNEL=HERE/"channel-rust-1.96.0.toml"
BASE_FREEZE="cf534fcb0c32da20b21dd7d5667628cf71af82464f3f8eb4a921e724b67b7a76"
EXPECTED_COMMIT="a4c9219ddb338da339d20e98e8debee32188b5d2"
EXPECTED_OVERLAYS={
 "crates/granular-trace/src/lib.rs":{"sha256":"638a819058813d8216dd6e6c13937083e5c8431ef76c0cdbed42fba592fe2563","bytes":182263},
 "crates/granular-trace/src/tests.rs":{"sha256":"f15df8c88981d238bda412f7b05a3d23627a4372ea6944ce503a296771b39a77","bytes":123870},
 "src/bin/remote_trace_session.rs":{"sha256":"a4ba0002914ee35cb75800744450aa587c998833ec4cde64693182e2e13f92ab","bytes":93515},
}
ROOT_FILES=("Cargo.toml","Cargo.lock")
TEST_SUPPLEMENT_SCHEMA="hosted-native-test-source-supplement-v1"
TEST_SUPPLEMENT_STATUS="ROOT_APPROVED_HOSTED_NATIVE_TEST_SOURCE"
TEST_REVIEW_SCHEMA="hosted-native-test-source-supplement-review-v1"
TEST_FILES=("tests/execute_result_allocator_ownership.rs","tests/rust_instrumentation_fixture.rs","python/trace_reader.py")
INCLUDED_ROOTS=(".cargo/","config/","crates/","src/","vendor/")
EXCLUDED_DIRS={"target","__pycache__"}
MAX_MANIFEST=16*1024*1024
MAX_MEMBERS=50000
MAX_SOURCE_BYTES=2*1024**3
LOG_CAP=64*1024*1024
START_FREE=10*1024**3
STOP_FREE=2*1024**3
BUILD_TIMEOUT=85*60
NATIVE_TEST_TIMEOUT=110*60
POLL_SECONDS=1
CHUNK=1024*1024
SOURCE_SCHEMA="hosted-native-build-source-candidate-v2"
SOURCE_REVIEW_SCHEMA="hosted-native-build-source-input-review-v2"
SOURCE_REVIEW_STATUS="ROOT_APPROVED_HOSTED_NATIVE_BUILD_INPUTS"
TOOLCHAIN_SCHEMA="hosted-native-build-linux-toolchain-v1"
TOOLCHAIN_STATUS="ROOT_REVIEWED_HOSTED_NATIVE_LINUX_TOOLCHAIN"
TOOL_REVIEW_SCHEMA="hosted-native-build-linux-toolchain-review-v1"
TOOL_REVIEW_STATUS="ROOT_APPROVED_HOSTED_NATIVE_BUILD_TOOLCHAIN"
TARGET="x86_64-unknown-linux-gnu"
EXTENSION_OVERRIDE='profile.release.package."edinburgh-granular-v3".opt-level="z"'
PROFILE_ENV_DENY=("RUSTFLAGS","CARGO_ENCODED_RUSTFLAGS","CARGO_BUILD_RUSTFLAGS","RUSTDOCFLAGS","CARGO_ENCODED_RUSTDOCFLAGS")
COMPILER_ENV_DENY={"CC","CXX","AR","CFLAGS","CPPFLAGS","CXXFLAGS","LDFLAGS","RUSTC_WRAPPER",
 "RUSTC_WORKSPACE_WRAPPER","RUSTC_BOOTSTRAP","RUSTDOC","CARGO_BUILD_RUSTC","CARGO_BUILD_RUSTDOC",
 "CARGO_BUILD_TARGET","CARGO_BUILD_JOBS","RUSTUP_TOOLCHAIN"}
COMPILER_ENV_PREFIXES=("CC_","CXX_","AR_","CFLAGS_","CPPFLAGS_","CXXFLAGS_","LDFLAGS_")
TARGET_OVERRIDE_SUFFIXES=("_RUSTFLAGS","_LINKER","_RUNNER","_AR","_RUSTC")

class DriverError(RuntimeError): pass

def canonical(obj):
 return (json.dumps(obj,sort_keys=True,separators=(",",":"),ensure_ascii=False)+"\n").encode()

def sha_bytes(data):
 return hashlib.sha256(data).hexdigest()

def hash_file(path,limit=None):
 p=Path(path); st=p.lstat()
 if not stat.S_ISREG(st.st_mode) or stat.S_ISLNK(st.st_mode): raise DriverError("NOT_REGULAR_FILE:"+str(p))
 if limit is not None and st.st_size>limit: raise DriverError("FILE_SIZE_LIMIT:"+str(p))
 h=hashlib.sha256(); n=0
 with p.open("rb") as f:
  for block in iter(lambda:f.read(CHUNK),b""): h.update(block); n+=len(block)
 after=p.stat()
 if (st.st_dev,st.st_ino,st.st_size,st.st_mtime_ns,stat.S_IMODE(st.st_mode))!=(after.st_dev,after.st_ino,after.st_size,after.st_mtime_ns,stat.S_IMODE(after.st_mode)):
  raise DriverError("FILE_CHANGED_DURING_HASH:"+str(p))
 return h.hexdigest(),n,after

def read_json(path,limit):
 p=Path(path); before=p.lstat()
 if not stat.S_ISREG(before.st_mode) or stat.S_ISLNK(before.st_mode): raise DriverError("NOT_REGULAR_FILE:"+str(p))
 if before.st_size>limit: raise DriverError("FILE_SIZE_LIMIT:"+str(p))
 flags=os.O_RDONLY|getattr(os,"O_NOFOLLOW",0)
 fd=os.open(p,flags)
 try:
  opened=os.fstat(fd)
  identity=lambda st:(st.st_dev,st.st_ino,st.st_size,st.st_mtime_ns,stat.S_IMODE(st.st_mode))
  if identity(before)!=identity(opened): raise DriverError("JSON_CHANGED_BEFORE_READ:"+str(p))
  chunks=[]; total=0
  while True:
   block=os.read(fd,min(CHUNK,limit-total+1))
   if not block: break
   total+=len(block)
   if total>limit: raise DriverError("FILE_SIZE_LIMIT:"+str(p))
   chunks.append(block)
  after_fd=os.fstat(fd); after_path=p.lstat()
  if identity(opened)!=identity(after_fd) or identity(opened)!=identity(after_path) or total!=opened.st_size:
   raise DriverError("JSON_CHANGED_DURING_READ:"+str(p))
 finally: os.close(fd)
 raw=b"".join(chunks); digest=sha_bytes(raw)
 try: obj=json.loads(raw)
 except Exception as e: raise DriverError("JSON_INVALID:"+str(path)+":"+type(e).__name__) from e
 if not isinstance(obj,dict): raise DriverError("JSON_OBJECT_REQUIRED:"+str(path))
 return obj,digest,total

def safe_relative(root,relative):
 q=PurePosixPath(relative)
 if q.is_absolute() or not q.parts or any(x in ("",".","..") for x in q.parts): raise DriverError("SOURCE_PATH_UNSAFE")
 p=Path(root)
 for part in q.parts:
  p=p/part; st=p.lstat()
  if stat.S_ISLNK(st.st_mode): raise DriverError("SOURCE_SYMLINK:"+relative)
 if not stat.S_ISREG(p.stat().st_mode): raise DriverError("SOURCE_NOT_REGULAR:"+relative)
 return p

def source_pathset(root):
 try:return _policy.full_source_pathset(root)
 except _policy.ClosureError as e:raise DriverError(str(e)) from None

def inspect_source(root,manifest_path,manifest_sha,review_path,review_sha):
 raw_root=Path(root).absolute()
 if raw_root.is_symlink() or not raw_root.is_dir(): raise DriverError("SOURCE_ROOT_UNSAFE")
 cursor=raw_root
 for parent in reversed(raw_root.parents):
  if parent.is_symlink(): raise DriverError("SOURCE_ROOT_ANCESTOR_SYMLINK")
 root=raw_root.resolve(strict=True)
 m,msha,_=read_json(manifest_path,MAX_MANIFEST)
 if msha!=manifest_sha: raise DriverError("SOURCE_MANIFEST_SHA_MISMATCH")
 if m.get("schema")!=SOURCE_SCHEMA or m.get("classification")!="CANDIDATE_BUILD_CLOSURE_NOT_CAMPAIGN_FREEZE_OR_ADMISSION":
  raise DriverError("SOURCE_MANIFEST_SCHEMA_OR_CLASSIFICATION")
 if m.get("base_freeze_sha256")!=BASE_FREEZE or m.get("git_commit")!=EXPECTED_COMMIT:
  raise DriverError("SOURCE_MANIFEST_BASE_BINDING")
 if m.get("included_roots")!=list(INCLUDED_ROOTS) or m.get("included_root_files")!=list(ROOT_FILES):
  raise DriverError("SOURCE_SCOPE_MISMATCH")
 expected_overlays=[{"path":p,**v} for p,v in sorted(EXPECTED_OVERLAYS.items())]
 if m.get("overlay_reviewed_sources")!=expected_overlays: raise DriverError("SOURCE_OVERLAY_REVIEW_MISMATCH")
 members=m.get("members")
 if not isinstance(members,list) or len(members)>MAX_MEMBERS or len(members)!=m.get("path_count"):
  raise DriverError("SOURCE_MEMBER_COUNT_MISMATCH")
 paths=[row.get("path") for row in members]
 if paths!=sorted(set(paths)): raise DriverError("SOURCE_MEMBER_ORDER_OR_DUPLICATE")
 if set(paths)!=source_pathset(root): raise DriverError("SOURCE_PATHSET_MISMATCH")
 raw_bytes=0; rows=[]
 for row in members:
  if not isinstance(row,dict): raise DriverError("SOURCE_MEMBER_SCHEMA")
  rel=row.get("path",""); p=safe_relative(root,rel)
  digest,size,st=hash_file(p,MAX_SOURCE_BYTES)
  if (digest,size,stat.S_IMODE(st.st_mode))!=(row.get("sha256"),row.get("bytes"),row.get("mode")):
   raise DriverError("SOURCE_MEMBER_IDENTITY_MISMATCH:"+rel)
  expected_kind=("cargo_checksum_verified_vendor_recovery" if rel in _policy.RECOVERED else "root_reviewed_overlay" if rel in EXPECTED_OVERLAYS else "cf_freeze")
  if row.get("source_kind")!=expected_kind: raise DriverError("SOURCE_MEMBER_KIND_MISMATCH:"+rel)
  if rel in EXPECTED_OVERLAYS and (digest,size)!=(EXPECTED_OVERLAYS[rel]["sha256"],EXPECTED_OVERLAYS[rel]["bytes"]):
   raise DriverError("SOURCE_OVERLAY_CONTENT_MISMATCH:"+rel)
  raw_bytes+=size
  rows.append({"path":rel,"bytes":size,"sha256":digest,"mode":stat.S_IMODE(st.st_mode)})
 historical=m.get("historical_baseline",{})
 if historical.get("manifest_sha256")!="076218b532785bf4dcb033db095e51e384f7acade094dc39db5e774977f8a600" or historical.get("complete_build_closure") is not False or historical.get("member_count")!=24404:
  raise DriverError("HISTORICAL_INCOMPLETE_SOURCE_BINDING")
 recovery=[r for r in members if r["path"] in _policy.RECOVERED]
 if tuple(r["path"] for r in recovery)!=_policy.RECOVERED or recovery!=m.get("recovered_vendor_sources") or sum(r["bytes"] for r in recovery)!=57286:
  raise DriverError("VENDOR_RECOVERY_DELTA_BINDING")
 try:coverage=_policy.checksum_coverage(members,lambda rel:safe_relative(root,rel).read_bytes())
 except _policy.ClosureError as e:raise DriverError(str(e)) from None
 if coverage!=m.get("vendor_checksum_coverage") or (coverage["package_checksum_manifests"],coverage["declared_files"])!=(440,21302):
  raise DriverError("CARGO_VENDOR_CHECKSUM_COVERAGE")
 if raw_bytes!=m.get("path_bytes") or raw_bytes>MAX_SOURCE_BYTES: raise DriverError("SOURCE_BYTE_COUNT_MISMATCH")
 if raw_bytes!=sum(x["bytes"] for x in members): raise DriverError("SOURCE_MEMBER_SUM_MISMATCH")
 if not (root/"src/bin/telemetry_limit_launcher.c").is_file() or not (root/"src/bin/musl-COPYRIGHT.txt").is_file():
  raise DriverError("STATIC_LAUNCHER_SOURCE_OR_LICENSE_MISSING")
 try:
  import tomllib
  cargo_toml=tomllib.loads((root/"Cargo.toml").read_text())
 except Exception as e: raise DriverError("CARGO_TOML_INVALID") from e
 if cargo_toml.get("package",{}).get("name")!="edinburgh-granular-v3": raise DriverError("CARGO_PACKAGE_NAME_MISMATCH")
 release=cargo_toml.get("profile",{}).get("release",{})
 if release.get("lto")!="thin" or release.get("codegen-units")!=1: raise DriverError("RELEASE_PROFILE_THIN_LTO1_MISMATCH")
 package_profile=release.get("package",{}).get("edinburgh-granular-v3",{})
 if package_profile.get("opt-level",release.get("opt-level",3))!=3: raise DriverError("BOOTSTRAP_OPT_LEVEL_MISMATCH")
 review,rsha,_=read_json(review_path,128*1024)
 if rsha!=review_sha or review.get("schema")!=SOURCE_REVIEW_SCHEMA or review.get("status")!=SOURCE_REVIEW_STATUS:
  raise DriverError("SOURCE_INPUT_REVIEW_NOT_APPROVED")
 expected={"candidate_manifest_sha256":msha,"base_freeze_sha256":BASE_FREEZE,"git_commit":EXPECTED_COMMIT,
  "path_count":len(members),"path_bytes":raw_bytes,"overlay_reviewed_sources":expected_overlays,
  "historical_manifest_sha256":historical["manifest_sha256"],"vendor_checksum_coverage":coverage,"recovered_vendor_sources":recovery}
 for key,value in expected.items():
  if review.get(key)!=value: raise DriverError("SOURCE_REVIEW_BINDING_MISMATCH:"+key)
 root_stat=root.stat()
 identity={"path":str(root),"dev":root_stat.st_dev,"inode":root_stat.st_ino,"mode":stat.S_IMODE(root_stat.st_mode),"mtime_ns":root_stat.st_mtime_ns}
 return {"root":root,"manifest":m,"manifest_sha256":msha,"review_sha256":rsha,"member_rows":rows,
         "path_count":len(rows),"path_bytes":raw_bytes,"root_identity":identity}

def validate_official_pins():
 lp,lsha,_=read_json(LINUX_PINS,64*1024)
 rp,rsha,_=read_json(RUST_PINS,64*1024)
 channel_sha,channel_bytes,_=hash_file(RUST_CHANNEL,2*1024*1024)
 if lp.get("schema_version")!=1 or not lp.get("zig") or not lp.get("cargo_lambda"): raise DriverError("OFFICIAL_LINUX_PINS_INVALID")
 if rp.get("target")!=TARGET or rp.get("channel_manifest_sha256")!=channel_sha: raise DriverError("OFFICIAL_RUST_PINS_INVALID")
 return lp,rp,{"linux_tool_pins_sha256":lsha,"rust_pins_sha256":rsha,"channel_manifest_sha256":channel_sha,"channel_manifest_bytes":channel_bytes}

def executable_info(row,role):
 p=Path(row.get("path",""))
 if not p.is_absolute() or p.is_symlink() or not p.is_file() or str(p.resolve())!=str(p): raise DriverError("TOOL_PATH_UNSAFE:"+role)
 digest,size,st=hash_file(p,512*1024*1024)
 if digest!=row.get("sha256") or size!=row.get("bytes") or not (st.st_mode&0o111): raise DriverError("TOOL_FILE_IDENTITY_MISMATCH:"+role)
 return p

def _probe(argv):
 p=subprocess.run(argv,stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=15,check=False)
 if p.returncode!=0 or len(p.stdout)>16384 or len(p.stderr)>16384: raise DriverError("TOOL_VERSION_PROBE_FAILED:"+argv[0])
 return p.stdout.decode("utf-8","replace").strip()

def validate_toolchain(manifest_path,manifest_sha,review_path,review_sha,probe_fn=_probe):
 m,msha,_=read_json(manifest_path,256*1024)
 if msha!=manifest_sha or m.get("schema")!=TOOLCHAIN_SCHEMA or m.get("status")!=TOOLCHAIN_STATUS: raise DriverError("TOOLCHAIN_MANIFEST_NOT_ROOT_REVIEWED")
 lp,rp,pin_hashes=validate_official_pins()
 if m.get("host_target")!=TARGET or m.get("official_pins")!=pin_hashes: raise DriverError("TOOLCHAIN_OFFICIAL_PINS_MISMATCH")
 if m.get("rust_target")!=TARGET or m.get("rust_std_archive_sha256")!=rp["components"]["rust-std"]["sha256"]: raise DriverError("RUST_STD_COMPONENT_BINDING")
 tools=m.get("tools",{})
 required=("cargo","rustc","cargo_lambda","zig")
 if set(tools)!=set(required): raise DriverError("TOOLCHAIN_TOOL_SET_MISMATCH")
 for role in required: executable_info(tools[role],role)
 review,rsha,_=read_json(review_path,128*1024)
 if rsha!=review_sha or review.get("schema")!=TOOL_REVIEW_SCHEMA or review.get("status")!=TOOL_REVIEW_STATUS: raise DriverError("TOOLCHAIN_REVIEW_NOT_APPROVED")
 review_expected={"toolchain_manifest_sha256":msha,"host_target":TARGET,"official_pins":pin_hashes,
  "tools":{k:{x:tools[k][x] for x in ("path","sha256","bytes","version")} for k in required}}
 for k,v in review_expected.items():
  if review.get(k)!=v: raise DriverError("TOOLCHAIN_REVIEW_BINDING_MISMATCH:"+k)
 cargo_metadata=rp["components"]["cargo"]["version"]
 cargo_suffix=re.fullmatch(r"\d+\.\d+\.\d+ \(([^)]+)\)",cargo_metadata)
 if not cargo_suffix: raise DriverError("RUST_CHANNEL_CARGO_METADATA_INVALID")
 cargo_cli_version=rp["components"]["rustc"]["version"].split(" ",1)[0]+" ("+cargo_suffix.group(1)+")"
 expected_versions={"cargo":cargo_cli_version,"rustc":rp["components"]["rustc"]["version"],
  "cargo_lambda":lp["cargo_lambda"]["version"],"zig":lp["zig"]["version"]}
 observed={"cargo":probe_fn([tools["cargo"]["path"],"--version"]),
  "rustc":probe_fn([tools["rustc"]["path"],"--version"]),
  "rustc_verbose":probe_fn([tools["rustc"]["path"],"-vV"]),
  "rust_std_libdir":probe_fn([tools["rustc"]["path"],"--print","target-libdir","--target",TARGET]),
  "cargo_channel_package_version":cargo_metadata,
  "cargo_lambda":probe_fn([tools["cargo_lambda"]["path"],"lambda","--version"]),
  "zig":probe_fn([tools["zig"]["path"],"version"])}
 rust_libdir=Path(observed["rust_std_libdir"])
 if not rust_libdir.is_dir() or not list(rust_libdir.glob("libstd-*.rlib")): raise DriverError("RUST_STD_TARGET_NOT_INSTALLED")
 for role,want in expected_versions.items():
  if want not in observed[role]: raise DriverError("TOOL_VERSION_MISMATCH:"+role)
 if "host: x86_64-unknown-linux-gnu" not in observed["rustc_verbose"]: raise DriverError("RUSTC_HOST_MISMATCH")
 for role in required: executable_info(tools[role],role)
 return {"manifest":m,"manifest_sha256":msha,"review_sha256":rsha,"official_pins":pin_hashes,
         "tools":tools,"observed_versions":observed}

def native_test_command(cargo):
 return [cargo,"test","--offline","--locked","--workspace","--features","lambda","-j","2"]

def native_test_env(base,tools,out):
 env=sanitized_build_env(base,tools,out)
 env["CARGO_PROFILE_TEST_DEBUG"]="0"
 env["CARGO_INCREMENTAL"]="0"
 return env

def inspect_test_supplement(root,source_info,manifest_path,manifest_sha,review_path,review_sha):
 m,msha,_=read_json(manifest_path,2*1024*1024)
 if msha!=manifest_sha or m.get("schema")!=TEST_SUPPLEMENT_SCHEMA or m.get("status")!=TEST_SUPPLEMENT_STATUS:
  raise DriverError("NATIVE_TEST_SUPPLEMENT_NOT_APPROVED")
 if m.get("candidate_manifest_sha256")!=source_info["manifest_sha256"] or m.get("base_freeze_sha256")!=BASE_FREEZE:
  raise DriverError("NATIVE_TEST_SUPPLEMENT_SOURCE_BINDING")
 rows=m.get("members")
 if not isinstance(rows,list) or [r.get("path") for r in rows]!=list(TEST_FILES) or m.get("member_count")!=len(TEST_FILES):
  raise DriverError("NATIVE_TEST_SUPPLEMENT_FILESET")
 checked=[]; total=0
 for row in rows:
  path=safe_relative(root,row["path"]); digest,size,st=hash_file(path,16*1024*1024)
  if (digest,size,stat.S_IMODE(st.st_mode))!=(row.get("sha256"),row.get("bytes"),row.get("mode")):
   raise DriverError("NATIVE_TEST_SUPPLEMENT_MEMBER_MISMATCH:"+row["path"])
  checked.append({"path":row["path"],"sha256":digest,"bytes":size,"mode":stat.S_IMODE(st.st_mode)})
  total+=size
 if total!=m.get("source_bytes"): raise DriverError("NATIVE_TEST_SUPPLEMENT_BYTE_COUNT")
 review,rsha,_=read_json(review_path,128*1024)
 if rsha!=review_sha or review.get("schema")!=TEST_REVIEW_SCHEMA or review.get("status")!=TEST_SUPPLEMENT_STATUS:
  raise DriverError("NATIVE_TEST_SUPPLEMENT_REVIEW_NOT_APPROVED")
 expected={"supplement_sha256":msha,"candidate_manifest_sha256":source_info["manifest_sha256"],
  "base_freeze_sha256":BASE_FREEZE,"members":checked,"member_count":len(checked),"source_bytes":total}
 for key,value in expected.items():
  if review.get(key)!=value: raise DriverError("NATIVE_TEST_SUPPLEMENT_REVIEW_BINDING:"+key)
 return {"manifest_sha256":msha,"review_sha256":rsha,"members":checked,"source_bytes":total}

def test_supplement_unchanged(root,supplement):
 for row in supplement["members"]:
  p=safe_relative(root,row["path"]); digest,size,st=hash_file(p,16*1024*1024)
  if (digest,size,stat.S_IMODE(st.st_mode))!=(row["sha256"],row["bytes"],row["mode"]): return False
 return True

def python_runtime_info(path):
 script="import json,sqlite3,sys; print(json.dumps({\"executable\":sys.executable,\"version\":sys.version,\"sqlite\":sqlite3.sqlite_version}))"
 return json.loads(_probe([path,"-c",script]))

def build_commands(source_root,out,tools):
 lambda_dir=Path(out)/"lambda"
 cargo=tools["cargo"]["path"]; zig=tools["zig"]["path"]
 bootstrap=[cargo,"lambda","build","--release","--locked","--offline","--x86-64","--features","lambda","--bin","bootstrap",
            "--lambda-dir",str(lambda_dir),"--output-format","binary","-j","2"]
 extension=[cargo,"lambda","build","--release","--locked","--offline","--x86-64","--features","lambda","--bin","telemetry-extension",
            "--lambda-dir",str(lambda_dir),"--output-format","binary","-j","2","--config",EXTENSION_OVERRIDE]
 launcher=[zig,"cc","-target","x86_64-linux-musl","-static","-Os","-fno-stack-protector","-Wl,--build-id=none",
           str(Path(source_root)/"src/bin/telemetry_limit_launcher.c"),"-o",str(Path(out)/"telemetry-limit-launcher")]
 return [{"name":"bootstrap","argv":bootstrap},{"name":"telemetry-extension","argv":extension},{"name":"static-telemetry-launcher","argv":launcher}]

def compiler_override_key(key):
 return (key.startswith("CARGO_PROFILE_") or key in PROFILE_ENV_DENY or key in COMPILER_ENV_DENY
  or any(key.startswith(prefix) for prefix in COMPILER_ENV_PREFIXES)
  or (key.startswith("CARGO_TARGET_") and key.endswith(TARGET_OVERRIDE_SUFFIXES)))

def sanitized_build_env(base,tools,out):
 env=dict(base)
 for key in list(env):
  if compiler_override_key(key) or key=="CARGO_INCREMENTAL":
   env.pop(key,None)
 dirs=[str(Path(tools[k]["path"]).parent) for k in ("cargo","rustc","cargo_lambda","zig")]
 env["PATH"]=os.pathsep.join(dirs+[env.get("PATH","/usr/bin:/bin")])
 env["RUSTC"]=tools["rustc"]["path"]
 env["CARGO_HOME"]=str(Path(out)/"cargo-home")
 env["CARGO_TARGET_DIR"]=str(Path(out)/"target")
 env["CARGO_NET_OFFLINE"]="true"
 return env

def elf_identity(path,static=False):
 p=Path(path); digest,size,st=hash_file(p,1024**3)
 with p.open("rb") as f: data=f.read(1024*1024)
 if len(data)<64 or data[:4]!=b"\x7fELF" or data[4]!=2 or data[5]!=1 or int.from_bytes(data[18:20],"little")!=62 or int.from_bytes(data[20:24],"little")!=1:
  raise DriverError("OUTPUT_NOT_ELF64_LINUX_X86_64:"+str(p))
 if not (st.st_mode&0o111): raise DriverError("OUTPUT_ELF_NOT_EXECUTABLE:"+str(p))
 result={"path":str(p),"bytes":size,"sha256":digest,"mode":stat.S_IMODE(st.st_mode),"elf_class":"ELF64","endianness":"little","machine":"EM_X86_64"}
 if static:
  ehsize=int.from_bytes(data[52:54],"little"); phoff=int.from_bytes(data[32:40],"little"); phentsize=int.from_bytes(data[54:56],"little"); phnum=int.from_bytes(data[56:58],"little")
  if ehsize<64 or phnum==0 or phentsize<56 or phoff+phentsize*phnum>len(data): raise DriverError("STATIC_LAUNCHER_PROGRAM_HEADERS_INVALID")
  if any(int.from_bytes(data[phoff+i*phentsize:phoff+i*phentsize+4],"little")==3 for i in range(phnum)):
   raise DriverError("STATIC_LAUNCHER_HAS_PT_INTERP")
  result["static_no_pt_interp"]=True
 return result

def source_unchanged(source_info):
 current=inspect_source(source_info["root"],source_info["manifest_path"],source_info["manifest_sha256"],
                        source_info["review_path"],source_info["review_input_sha256"])
 return current["root_identity"]==source_info["root_identity"] and current["member_rows"]==source_info["member_rows"]

def atomic_json(path,value):
 path=Path(path); tmp=path.with_name("."+path.name+".tmp-"+str(os.getpid()))
 with tmp.open("xb") as f:
  f.write(canonical(value)); f.flush(); os.fsync(f.fileno())
 os.replace(tmp,path); fd=os.open(path.parent,os.O_RDONLY)
 try: os.fsync(fd)
 finally: os.close(fd)

def command_logs_complete(result):
 streams=(result.get("stdout"),result.get("stderr"))
 return all(isinstance(item,dict) and item.get("truncated") is False and
            isinstance(item.get("bytes_seen"),int) and item.get("bytes_seen")==item.get("bytes_saved")
            for item in streams)

def revalidate_tool_files(tools):
 rows={}; ok=True
 for role,row in tools.items():
  try:
   p=executable_info(row,role); digest,size,st=hash_file(p,512*1024*1024)
   unchanged=digest==row["sha256"] and size==row["bytes"]
   rows[role]={"path":str(p),"expected_sha256":row["sha256"],"actual_sha256":digest,
    "expected_bytes":row["bytes"],"actual_bytes":size,"unchanged":unchanged}
   ok=ok and unchanged
  except Exception as e:
   rows[role]={"path":row.get("path"),"unchanged":False,"error_type":type(e).__name__,"error":str(e)[:300]}
   ok=False
 return ok,rows

def _drain(pipe,path,cap,stats,key):
 h=hashlib.sha256(); seen=saved=0
 with Path(path).open("xb") as out:
  while True:
   b=pipe.read(65536)
   if not b: break
   h.update(b); seen+=len(b)
   if saved<cap:
    chunk=b[:cap-saved]; out.write(chunk); saved+=len(chunk)
  out.flush(); os.fsync(out.fileno())
 stats[key]={"bytes_seen":seen,"bytes_saved":saved,"truncated":seen>saved,"sha256_seen":h.hexdigest()}

def execute_command(argv,cwd,env,logs_dir,name,timeout,free_bytes_fn):
 logs_dir=Path(logs_dir); stdout=logs_dir/(name+".stdout.log"); stderr=logs_dir/(name+".stderr.log")
 started=time.monotonic(); deadline=started+timeout
 p=subprocess.Popen(argv,cwd=cwd,env=env,stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.PIPE,start_new_session=True)
 stats={}; threads=[threading.Thread(target=_drain,args=(p.stdout,stdout,LOG_CAP,stats,"stdout"),daemon=True),
                    threading.Thread(target=_drain,args=(p.stderr,stderr,LOG_CAP,stats,"stderr"),daemon=True)]
 for t in threads:t.start()
 stop_reason=None
 while p.poll() is None:
  if time.monotonic()>=deadline: stop_reason="BUILD_TIMEOUT"; break
  try: free=free_bytes_fn()
  except Exception: free=-1
  if free<0 or free<STOP_FREE: stop_reason="DISK_FREE_BELOW_STOP"; break
  time.sleep(POLL_SECONDS)
 if stop_reason:
  try: os.killpg(p.pid,signal.SIGTERM)
  except ProcessLookupError: pass
  try: p.wait(timeout=5)
  except subprocess.TimeoutExpired:
   try: os.killpg(p.pid,signal.SIGKILL)
   except ProcessLookupError: pass
   p.wait(timeout=5)
 else:p.wait()
 for t in threads:
  t.join(timeout=10)
  if t.is_alive(): raise DriverError("BUILD_LOG_DRAIN_STUCK:"+name)
 for pipe in (p.stdout,p.stderr):
  if pipe is not None: pipe.close()
 return {"name":name,"argv":list(argv),"exit_code":p.returncode,"stop_reason":stop_reason,
  "duration_seconds":round(time.monotonic()-started,3),"stdout":stats.get("stdout"),"stderr":stats.get("stderr"),
  "stdout_path":str(stdout),"stderr_path":str(stderr)}

def output_parent(path):
 p=Path(path)
 if p.exists() or p.is_symlink(): raise DriverError("OUTPUT_PATH_ALREADY_EXISTS")
 parent=p.parent.resolve(strict=True)
 if not parent.is_dir() or p.is_absolute() is False: raise DriverError("OUTPUT_PARENT_INVALID")
 return p, parent

def driver_timeout(mode,maximum=None):
 cap=NATIVE_TEST_TIMEOUT if mode=="native-tests" else BUILD_TIMEOUT if mode=="build" else None
 if cap is None: raise DriverError("MODE_UNSUPPORTED")
 if maximum is None: return cap
 if type(maximum) is not int or maximum<=0 or maximum>cap: raise DriverError("MAX_RUN_TIMEOUT_MUST_ONLY_LOWER_CAP")
 return maximum

def build(args,platform_fn=lambda:(sys.platform,platform.machine()),disk_usage_fn=shutil.disk_usage,
          probe_fn=_probe,command_runner=execute_command,base_env=None,max_run_seconds=None):
 plat,machine=platform_fn()
 if plat!="linux" or machine.lower() not in ("x86_64","amd64"): raise DriverError("BUILD_HOST_MUST_BE_LINUX_X86_64")
 source=inspect_source(args.source_root,args.source_manifest,args.source_manifest_sha256,args.source_review,args.source_review_sha256)
 mode=getattr(args,"mode","build")
 if mode not in ("build","native-tests"): raise DriverError("MODE_UNSUPPORTED")
 supplement=None
 if mode=="native-tests":
  required=("test_supplement","test_supplement_sha256","test_supplement_review","test_supplement_review_sha256")
  if any(not getattr(args,key,None) for key in required): raise DriverError("NATIVE_TEST_SUPPLEMENT_REQUIRED")
  supplement=inspect_test_supplement(source["root"],source,args.test_supplement,args.test_supplement_sha256,args.test_supplement_review,args.test_supplement_review_sha256)
 tool=validate_toolchain(args.toolchain_manifest,args.toolchain_manifest_sha256,args.toolchain_review,args.toolchain_review_sha256,probe_fn)
 python_info=None
 if mode=="native-tests":
  base=base_env or os.environ
  tool_dirs=[str(Path(tool["tools"][k]["path"]).parent) for k in ("cargo","cargo_lambda","zig")]
  python_path=shutil.which("python3",path=os.pathsep.join(tool_dirs+[base.get("PATH","/usr/bin:/bin")]))
  if not python_path: raise DriverError("NATIVE_TEST_PYTHON3_MISSING")
  python_info=python_runtime_info(python_path)
 out,out_parent=output_parent(args.output)
 free_start=disk_usage_fn(out_parent).free
 if free_start<START_FREE: raise DriverError("DISK_START_FREE_BELOW_10_GIB")
 if out.resolve() == source["root"] or source["root"] in out.resolve().parents: raise DriverError("OUTPUT_MUST_BE_OUTSIDE_SOURCE")
 out.mkdir(mode=0o700)
 (out/"logs").mkdir(mode=0o700)
 cargo_home=out/"cargo-home"; cargo_home.mkdir(mode=0o700)
 free_now=disk_usage_fn(out_parent).free
 source["manifest_path"]=str(Path(args.source_manifest).resolve())
 source["review_path"]=str(Path(args.source_review).resolve())
 source["review_input_sha256"]=args.source_review_sha256
 run_timeout=driver_timeout(mode,max_run_seconds)
 start={"schema":"hosted-native-linux-build-start-v1","status":"STARTED_NOT_DEPLOYED","mode":mode,"source_manifest_sha256":source["manifest_sha256"],
  "source_review_sha256":source["review_sha256"],"source_freeze_sha256":BASE_FREEZE,"toolchain_manifest_sha256":tool["manifest_sha256"],
  "toolchain_review_sha256":tool["review_sha256"],"output_directory":str(out.resolve()),"disk_free_start_bytes":free_start,
  "disk_free_post_setup_bytes":free_now,"minimum_start_free_bytes":START_FREE,"stop_free_bytes":STOP_FREE,"timeout_seconds":run_timeout,
  "profile_environment_removed":[k for k in (base_env or os.environ) if compiler_override_key(k) or k=="CARGO_INCREMENTAL"],
  "lambda_invoked":False,"aws_called":False}
 if supplement:
  start["test_supplement_sha256"]=supplement["manifest_sha256"]; start["test_supplement_review_sha256"]=supplement["review_sha256"]
 atomic_json(out/"started.json",start)
 if free_now<START_FREE:
  terminal={"schema":"hosted-native-linux-build-terminal-v1","status":"BLOCKED_DISK_START_AFTER_SETUP",
   "disk_free_start_bytes":free_start,"disk_free_post_setup_bytes":free_now,"minimum_start_free_bytes":START_FREE,
   "commands":[],"artifacts":[],"source_unchanged_after_build":True,"aws_called":False,"lambda_invoked":False,"deployed":False}
  atomic_json(out/"terminal.json",terminal); return terminal
 progress={"schema":"hosted-native-linux-build-progress-v1","status":"BUILDING","commands":[]}
 atomic_json(out/"progress.json",progress)
 overall=time.monotonic()+run_timeout
 env=(native_test_env(base_env or os.environ,tool["tools"],out) if mode=="native-tests"
      else sanitized_build_env(base_env or os.environ,tool["tools"],out))
 fixture_dir=None
 if mode=="native-tests":
  fixture_dir=out/"test-fixture-evidence"
  env["CAPTURE_FIXTURE_EVIDENCE_DIR"]=str(fixture_dir)
 def disk_free(): return disk_usage_fn(out_parent).free
 def runner(cmd):
  left=overall-time.monotonic()
  if left<=0:return {"name":cmd["name"],"argv":cmd["argv"],"exit_code":None,"stop_reason":"BUILD_TIMEOUT","duration_seconds":0}
  try: result=command_runner(cmd["argv"],source["root"],env,out/"logs",cmd["name"],min(left,run_timeout),disk_free)
  except Exception as error:
   result={"name":cmd["name"],"argv":cmd["argv"],"exit_code":None,"stop_reason":"COMMAND_LAUNCH_OR_MONITOR_ERROR",
    "failure_type":type(error).__name__,"failure":str(error)[:400]}
  progress["commands"].append(result); atomic_json(out/"progress.json",progress)
  return result
 terminal={"schema":"hosted-native-linux-build-terminal-v1","status":"BUILD_FAILED","source_manifest_sha256":source["manifest_sha256"],
  "source_review_sha256":source["review_sha256"],"source_freeze_sha256":BASE_FREEZE,"toolchain_manifest_sha256":tool["manifest_sha256"],
  "toolchain_review_sha256":tool["review_sha256"],"host_target":TARGET,"commands":[],"artifacts":[],
  "source_unchanged_after_build":None,"aws_called":False,"lambda_invoked":False,"deployed":False}
 try:
  if mode=="native-tests":
   fixture_dir.mkdir(mode=0o700)
   command={"name":"native-workspace-tests","argv":native_test_command(tool["tools"]["cargo"]["path"])}
   result=runner(command); terminal["commands"].append(result)
   terminal["test_supplement_sha256"]=supplement["manifest_sha256"]
   terminal["test_supplement_review_sha256"]=supplement["review_sha256"]
   terminal["test_supplement_unchanged_after_run"]=test_supplement_unchanged(source["root"],supplement)
   terminal["test_python_runtime"]=python_info
   terminal["fixture_evidence_directory"]=str(fixture_dir)
   terminal["artifacts"]=[]
   terminal["source_unchanged_after_build"]=source_unchanged(source)
   if not terminal["source_unchanged_after_build"] or not terminal["test_supplement_unchanged_after_run"]:
    raise DriverError("NATIVE_TEST_INPUT_CHANGED")
   if result.get("stop_reason") in ("BUILD_TIMEOUT","DISK_FREE_BELOW_STOP"):
    terminal["status"]="NATIVE_TESTS_ABORTED_RESOURCE_GUARD"; terminal["failure"]=result["stop_reason"]
   elif not command_logs_complete(result):
    terminal["status"]="NATIVE_TESTS_FAILED"; terminal["failure"]="COMMAND_LOG_INCOMPLETE_OR_TRUNCATED"
   elif result.get("exit_code")==0:
    terminal["status"]="NATIVE_TESTS_PASSED_NOT_RELEASE_BUILD"
   else:
    terminal["status"]="NATIVE_TESTS_FAILED"
    terminal["failure"]={"command":command["name"],"exit_code":result.get("exit_code")}
  else:
   commands=build_commands(source["root"],out,tool["tools"])
   for command in commands:
    result=runner(command); terminal["commands"].append(result)
    if result.get("stop_reason"):
     if result["stop_reason"] in ("BUILD_TIMEOUT","DISK_FREE_BELOW_STOP"):
      terminal["status"]="BUILD_ABORTED_RESOURCE_GUARD"
     else:
      terminal["status"]="BUILD_FAILED_COMMAND"
     terminal["failure"]=result["stop_reason"]; break
    if result.get("exit_code")!=0:
     terminal["status"]="BUILD_FAILED_COMMAND"; terminal["failure"]={"command":command["name"],"exit_code":result.get("exit_code")}; break
    if not command_logs_complete(result):
     terminal["status"]="BUILD_FAILED_COMMAND"; terminal["failure"]={"command":command["name"],"reason":"COMMAND_LOG_INCOMPLETE_OR_TRUNCATED"}; break
   bootstrap=out/"lambda/bootstrap/bootstrap"
   extension=out/"lambda/telemetry-extension/bootstrap"
   if not extension.is_file(): extension=out/"lambda/telemetry-extension/telemetry-extension"
   launcher=out/"telemetry-limit-launcher"
   artifacts=[]; artifact_errors=[]
   for role,path,static in (("bootstrap",bootstrap,False),("telemetry-extension",extension,False),("static-telemetry-launcher",launcher,True)):
    if path.is_file():
     try: artifacts.append({"role":role,**elf_identity(path,static)})
     except Exception as artifact_error:
      h,n,_=hash_file(path,1024**3)
      artifacts.append({"role":role,"path":str(path),"bytes":n,"sha256":h,"valid_elf":False})
      artifact_errors.append(role+":"+type(artifact_error).__name__+":"+str(artifact_error)[:200])
   terminal["artifacts"]=artifacts
   terminal["artifact_validation_errors"]=artifact_errors
   terminal["source_unchanged_after_build"]=source_unchanged(source)
   if not terminal["source_unchanged_after_build"]: raise DriverError("SOURCE_CHANGED_DURING_NATIVE_BUILD")
   if terminal["status"]=="BUILD_FAILED":
    if len(artifacts)!=3 or artifact_errors: raise DriverError("NATIVE_BUILD_ARTIFACT_SET_INCOMPLETE_OR_INVALID")
    terminal["status"]="BUILT_NOT_DEPLOYED"
 except Exception as e:
  terminal["status"]="BUILD_FAILED"
  terminal["failure"]={"type":type(e).__name__,"message":str(e)[:1000]}
  try: terminal["source_unchanged_after_build"]=source_unchanged(source)
  except Exception as source_error: terminal["source_postcheck_error"]=type(source_error).__name__+":"+str(source_error)[:300]
 finally:
  tool_files_ok,tool_file_rows=revalidate_tool_files(tool["tools"])
  terminal["toolchain_unchanged_after_run"]=tool_files_ok
  terminal["tool_executable_rechecks"]=tool_file_rows
  if not tool_files_ok and terminal.get("status") in ("BUILT_NOT_DEPLOYED","NATIVE_TESTS_PASSED_NOT_RELEASE_BUILD"):
   terminal["status"]="BUILD_FAILED_TOOLCHAIN_CHANGED"
   terminal["failure"]="PINNED_TOOL_EXECUTABLE_CHANGED_DURING_RUN"
  terminal["commands"]=progress["commands"]
  terminal["disk_free_end_bytes"]=disk_free()
  terminal["duration_seconds"]=round(time.monotonic()- (overall-run_timeout),3)
  terminal["output_directory"]=str(out.resolve())
  terminal["partial_outputs_retained"]=True
  atomic_json(out/"terminal.json",terminal)
 return terminal

def main():
 ap=argparse.ArgumentParser(description=__doc__)
 ap.add_argument("--source-root",type=Path,required=True)
 ap.add_argument("--source-manifest",type=Path,required=True); ap.add_argument("--source-manifest-sha256",required=True)
 ap.add_argument("--source-review",type=Path,required=True); ap.add_argument("--source-review-sha256",required=True)
 ap.add_argument("--toolchain-manifest",type=Path,required=True); ap.add_argument("--toolchain-manifest-sha256",required=True)
 ap.add_argument("--toolchain-review",type=Path,required=True); ap.add_argument("--toolchain-review-sha256",required=True)
 ap.add_argument("--output",type=Path,required=True)
 ap.add_argument("--mode",choices=("build","native-tests"),default="build")
 ap.add_argument("--max-run-seconds",type=int,help="optional maximum runtime, only lower than the built-in mode cap")
 ap.add_argument("--test-supplement",type=Path); ap.add_argument("--test-supplement-sha256")
 ap.add_argument("--test-supplement-review",type=Path); ap.add_argument("--test-supplement-review-sha256")
 a=ap.parse_args()
 try:
  result=build(a,max_run_seconds=a.max_run_seconds); print(result["status"]); return 0 if result["status"] in ("BUILT_NOT_DEPLOYED","NATIVE_TESTS_PASSED_NOT_RELEASE_BUILD") else 1
 except Exception as e:
  print("build_native_driver:",type(e).__name__,str(e)[:500],file=sys.stderr); return 2
if __name__=="__main__": raise SystemExit(main())
