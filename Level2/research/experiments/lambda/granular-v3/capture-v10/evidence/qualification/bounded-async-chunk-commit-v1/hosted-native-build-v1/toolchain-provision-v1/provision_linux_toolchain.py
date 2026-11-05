#!/usr/bin/env python3
"""Root-review-gated installer for the pinned Linux native-build toolchain.

No network or filesystem mutation occurs unless --provision is supplied with a
valid external root review. The review binds this recipe and all official pin
inputs. Output is compatible with build_native_driver.py.
"""
from __future__ import annotations
import argparse, hashlib, json, os, platform, re, shutil, stat, subprocess, sys, tarfile, tempfile, time, urllib.request
from pathlib import Path, PurePosixPath

BASE = Path(__file__).resolve().parent.parent
LINUX = BASE / "official-linux-tool-pins-v1.json"
RUST = BASE / "official-rust-linux-pins-v1.json"
CHANNEL = BASE / "channel-rust-1.96.0.toml"
TARGET = "x86_64-unknown-linux-gnu"
REVIEW_SCHEMA = "hosted-native-toolchain-provision-review-v1"
REVIEW_STATUS = "ROOT_APPROVED_HOSTED_NATIVE_TOOLCHAIN_PROVISION"
TOOLCHAIN_SCHEMA = "hosted-native-build-linux-toolchain-v1"
TOOLCHAIN_STATUS = "PROVISIONED_AWAITING_ROOT_TOOLCHAIN_REVIEW"
MAX_MANIFEST = 65536
MAX_COMPONENTS = {"zig": 128 * 1024**2, "cargo_lambda": 64 * 1024**2,
                  "rustc": 1024 * 1024**2, "cargo": 256 * 1024**2,
                  "rust-std": 1024 * 1024**2}
MAX_TOTAL_ARCHIVE = 3 * 1024**3
MAX_MEMBERS = 200000
MAX_MEMBER = 2 * 1024**3
MAX_EXPANDED = 8 * 1024**3

class ProvisionError(Exception):
    def __init__(self,message,detail=None):
        super().__init__(message)
        self.detail=detail

def canonical(obj): return (json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False) + "\n").encode()
def sha_file(path, cap):
    h=hashlib.sha256(); n=0
    with Path(path).open("rb") as f:
        while True:
            b=f.read(1024*1024)
            if not b: break
            n+=len(b)
            if n>cap: raise ProvisionError("FILE_SIZE_LIMIT")
            h.update(b)
    return h.hexdigest(),n
def read_json(path):
    with Path(path).open("rb") as f: raw=f.read(MAX_MANIFEST+1)
    if len(raw)>MAX_MANIFEST: raise ProvisionError("PIN_MANIFEST_SIZE_LIMIT")
    try: return json.loads(raw),hashlib.sha256(raw).hexdigest(),len(raw)
    except Exception as e: raise ProvisionError("PIN_MANIFEST_INVALID") from e

def pins():
    lp,lsha,_=read_json(LINUX); rp,rsha,_=read_json(RUST)
    chsha,chbytes=sha_file(CHANNEL,2*1024*1024)
    if rp.get("target")!=TARGET or rp.get("channel_manifest_sha256")!=chsha:
        raise ProvisionError("RUST_CHANNEL_PIN_MISMATCH")
    if lp.get("schema_version")!=1 or not lp.get("zig") or not lp.get("cargo_lambda"):
        raise ProvisionError("LINUX_PIN_MANIFEST_INVALID")
    try:
        import tomllib
        channel=tomllib.loads(CHANNEL.read_text())
    except Exception as e: raise ProvisionError("CHANNEL_TOML_INVALID") from e
    for name in ("rustc","cargo","rust-std"):
        row=rp["components"][name]
        meta=channel["pkg"][name]["target"][TARGET]
        if meta.get("xz_hash")!=row["sha256"] or meta.get("xz_url")!=row["url"]:
            raise ProvisionError("CHANNEL_COMPONENT_PIN_MISMATCH:"+name)
    expected={"linux_tool_pins_sha256":lsha,"rust_pins_sha256":rsha,
              "channel_manifest_sha256":chsha,"channel_manifest_bytes":chbytes}
    archive_rows={}
    for name in ("zig","cargo_lambda"):
        row=lp[name]; archive_rows[name]={"url":row["url"],"sha256":row["sha256"],"bytes":row["bytes"]}
    for name in ("rustc","cargo","rust-std"):
        row=rp["components"][name]; archive_rows[name]={"url":row["url"],"sha256":row["sha256"],"bytes":None}
    return lp,rp,expected,archive_rows

def recipe_identity():
    script_sha,script_bytes=sha_file(Path(__file__),4*1024*1024)
    _,_,official,archives=pins()
    return {"schema":"hosted-native-toolchain-provision-recipe-v1",
            "recipe_sha256":script_sha,"recipe_bytes":script_bytes,
            "host_target":TARGET,"official_pins":official,"archives":archives,
            "limits":{"total_archive_bytes":MAX_TOTAL_ARCHIVE,"archive_member_count":MAX_MEMBERS,
                      "single_member_bytes":MAX_MEMBER,"expanded_bytes":MAX_EXPANDED},
            "install_prefix_policy":"new isolated absolute directory; exact path must be bound by root review and must not exist",
            "network_policy":"HTTPS fixed official origins only; archive hashes verified before extraction",
            "output_contract":{"toolchain_manifest_schema":TOOLCHAIN_SCHEMA,"toolchain_status":TOOLCHAIN_STATUS,
                               "root_review_schema":"hosted-native-build-linux-toolchain-review-v1",
                               "root_review_status":"ROOT_APPROVED_HOSTED_NATIVE_BUILD_TOOLCHAIN"}}

def check_review(path, digest, recipe, install_prefix):
    review,rsha,_=read_json(path)
    expected={"schema":REVIEW_SCHEMA,"status":REVIEW_STATUS,
              "recipe_sha256":recipe["recipe_sha256"],
              "official_pins":recipe["official_pins"],
              "archive_pins":recipe["archives"],
              "host_target":TARGET,"rust_target":TARGET,
              "install_prefix":str(install_prefix)}
    if rsha!=digest: raise ProvisionError("ROOT_PROVISION_REVIEW_SHA_MISMATCH")
    for k,v in expected.items():
        if review.get(k)!=v: raise ProvisionError("ROOT_PROVISION_REVIEW_BINDING:"+k)
    return rsha

def safe_url(url):
    from urllib.parse import urlparse
    u=urlparse(url)
    if u.scheme!="https" or u.username or u.password or u.port not in (None,443):
        raise ProvisionError("ARCHIVE_URL_UNSAFE")
    allowed={"static.rust-lang.org","ziglang.org","github.com",
             "release-assets.githubusercontent.com","objects.githubusercontent.com"}
    if (u.hostname or "").lower() not in allowed: raise ProvisionError("ARCHIVE_HOST_UNAPPROVED")
    return url

def verify_archive(path,expected_sha,expected_bytes,cap):
    digest,n=sha_file(path,cap)
    if expected_bytes is not None and n!=expected_bytes: raise ProvisionError("ARCHIVE_BYTES_MISMATCH")
    if digest!=expected_sha: raise ProvisionError("ARCHIVE_SHA256_MISMATCH")
    return digest,n

def download(url,dest,expected_sha,expected_bytes,cap,deadline=None,minimum_free=1024**3):
    url=safe_url(url); dest=Path(dest); dest.parent.mkdir(parents=True,exist_ok=True)
    tmp=dest.with_name("."+dest.name+".part")
    if tmp.exists() or dest.exists(): raise ProvisionError("ARCHIVE_DESTINATION_EXISTS")
    req=urllib.request.Request(url,headers={"User-Agent":"hosted-native-toolchain-provision/1"})
    h=hashlib.sha256(); n=0
    try:
        with urllib.request.urlopen(req,timeout=20) as response, tmp.open("xb") as out:
            final=safe_url(response.geturl())
            if final!=url and not final.startswith("https://release-assets.githubusercontent.com/") and not final.startswith("https://objects.githubusercontent.com/"):
                raise ProvisionError("ARCHIVE_REDIRECT_UNAPPROVED")
            while True:
                if deadline is not None and time.monotonic()>deadline: raise ProvisionError("PROVISION_DEADLINE")
                if shutil.disk_usage(dest.parent).free<minimum_free: raise ProvisionError("DISK_FREE_BELOW_PROVISION_FLOOR")
                b=response.read(1024*1024)
                if not b: break
                n+=len(b)
                if n>cap or n>MAX_TOTAL_ARCHIVE: raise ProvisionError("ARCHIVE_DOWNLOAD_SIZE_LIMIT")
                out.write(b); h.update(b)
            out.flush(); os.fsync(out.fileno())
        digest=h.hexdigest()
        if expected_bytes is not None and n!=expected_bytes: raise ProvisionError("ARCHIVE_BYTES_MISMATCH")
        if digest!=expected_sha: raise ProvisionError("ARCHIVE_SHA256_MISMATCH")
        os.chmod(tmp,0o444); os.replace(tmp,dest)
        return {"path":str(dest.resolve()),"bytes":n,"sha256":digest,"url":url}
    except BaseException:
        try: tmp.unlink()
        except FileNotFoundError: pass
        raise

def safe_extract(archive, dest, max_member=MAX_MEMBER, max_expanded=MAX_EXPANDED, max_members=MAX_MEMBERS, minimum_free=1024**3, deadline=None):
    """Extract regular files/directories only; reject all links and special nodes."""
    dest=Path(dest)
    if dest.exists(): raise ProvisionError("EXTRACTION_DESTINATION_EXISTS")
    dest.mkdir(parents=True,mode=0o700)
    total=0; seen=set(); count=0
    try:
        with tarfile.open(archive,"r:*") as tf:
            for m in tf:
                if deadline is not None and time.monotonic()>deadline: raise ProvisionError("PROVISION_DEADLINE")
                if shutil.disk_usage(dest.parent).free<minimum_free: raise ProvisionError("DISK_FREE_BELOW_PROVISION_FLOOR")
                count+=1
                if count>max_members: raise ProvisionError("ARCHIVE_MEMBER_COUNT_LIMIT")
                name=PurePosixPath(m.name)
                if name.is_absolute() or not name.parts or any(x in ("..","") for x in name.parts):
                    raise ProvisionError("ARCHIVE_PATH_TRAVERSAL")
                rel=Path(*name.parts)
                if rel in seen: raise ProvisionError("ARCHIVE_DUPLICATE_PATH")
                seen.add(rel); target=dest/rel
                if dest.resolve() not in target.parent.resolve().parents and target.parent.resolve()!=dest.resolve():
                    raise ProvisionError("ARCHIVE_PATH_ESCAPE")
                if m.issym() or m.islnk(): raise ProvisionError("ARCHIVE_LINK_REJECTED")
                if not (m.isdir() or m.isfile()): raise ProvisionError("ARCHIVE_SPECIAL_FILE_REJECTED")
                if m.isfile():
                    if m.size<0 or m.size>max_member: raise ProvisionError("ARCHIVE_MEMBER_SIZE_LIMIT")
                    total+=m.size
                    if total>max_expanded: raise ProvisionError("ARCHIVE_EXPANDED_SIZE_LIMIT")
                    target.parent.mkdir(parents=True,exist_ok=True)
                    src=tf.extractfile(m)
                    if src is None: raise ProvisionError("ARCHIVE_MEMBER_UNREADABLE")
                    mode=(m.mode & 0o777) & ~0o6000
                    if shutil.disk_usage(dest.parent).free < minimum_free + m.size:
                        raise ProvisionError("DISK_FREE_BELOW_PROVISION_FLOOR")
                    copied=0
                    with src,target.open("xb") as out:
                        while True:
                            if deadline is not None and time.monotonic()>deadline: raise ProvisionError("PROVISION_DEADLINE")
                            if shutil.disk_usage(dest.parent).free<minimum_free: raise ProvisionError("DISK_FREE_BELOW_PROVISION_FLOOR")
                            chunk=src.read(1024*1024)
                            if not chunk: break
                            copied+=len(chunk)
                            if copied>m.size: raise ProvisionError("ARCHIVE_MEMBER_LENGTH_MISMATCH")
                            out.write(chunk)
                        if copied!=m.size: raise ProvisionError("ARCHIVE_MEMBER_LENGTH_MISMATCH")
                        out.flush(); os.fsync(out.fileno())
                    os.chmod(target,mode)
                else:
                    target.mkdir(parents=True,exist_ok=True)
                    os.chmod(target,(m.mode & 0o777) & ~0o6000)
        return {"members":count,"expanded_bytes":total}
    except BaseException:
        shutil.rmtree(dest,ignore_errors=True)
        raise

def expected_cargo_cli_version(rust_version,cargo_package_version):
    match=re.fullmatch(r"\d+\.\d+\.\d+ \(([^)]+)\)",cargo_package_version)
    if not match: raise ProvisionError("CARGO_CHANNEL_METADATA_INVALID")
    return rust_version.split(" ",1)[0]+" ("+match.group(1)+")"

def run_version(path,args,output_dir=None,log_prefix=None):
    try:
        receipt=run_bounded([str(path),*args],str(Path(path).parent),
                            {"PATH":str(Path(path).parent)+os.pathsep+"/usr/bin:/bin","LC_ALL":"C","LANG":"C"},
                            timeout=15,cap=16384,output_dir=output_dir,
                            log_prefix=log_prefix or "version-"+Path(path).name)
    except ProvisionError as e:
        raise ProvisionError("TOOL_VERSION_PROBE_FAILED:"+Path(path).name+":"+str(e)[:300],detail=e.detail) from e
    return receipt["stdout"].strip()

def _kill_process_group(proc):
    import signal
    try: os.killpg(proc.pid,signal.SIGTERM)
    except ProcessLookupError: pass
    try: proc.wait(timeout=0.5)
    except subprocess.TimeoutExpired: pass
    try: os.killpg(proc.pid,signal.SIGKILL)
    except ProcessLookupError: pass
    try: proc.wait(timeout=2)
    except subprocess.TimeoutExpired: pass

def run_bounded(argv,cwd,env,timeout=300,cap=2*1024*1024,output_dir=None,log_prefix="installer"):
    import selectors
    proc=subprocess.Popen(argv,cwd=cwd,env=env,stdin=subprocess.DEVNULL,
                          stdout=subprocess.PIPE,stderr=subprocess.PIPE,start_new_session=True)
    sel=selectors.DefaultSelector()
    sel.register(proc.stdout,selectors.EVENT_READ,"stdout"); sel.register(proc.stderr,selectors.EVENT_READ,"stderr")
    buffers={"stdout":bytearray(),"stderr":bytearray()}; seen={"stdout":0,"stderr":0}
    deadline=time.monotonic()+timeout
    def receipt():
        rows={}
        for label in ("stdout","stderr"):
            body=bytes(buffers[label]); digest=hashlib.sha256(body).hexdigest()
            logpath=None
            if output_dir is not None:
                folder=Path(output_dir); folder.mkdir(parents=True,exist_ok=True)
                dest=folder/(log_prefix+"."+label+".log")
                with dest.open("wb") as f: f.write(body); f.flush(); os.fsync(f.fileno())
                os.chmod(dest,0o600); logpath=str(dest.resolve())
            rows[label]={"bytes_seen":seen[label],"bytes_saved":len(body),
                         "sha256_saved_prefix":digest,"truncated":seen[label]>len(body),
                         "path":logpath}
        return rows
    try:
        while sel.get_map():
            remaining=deadline-time.monotonic()
            if remaining<=0: raise ProvisionError("INSTALL_COMMAND_TIMEOUT")
            for key,_ in sel.select(timeout=min(0.25,remaining)):
                chunk=os.read(key.fileobj.fileno(),65536)
                if not chunk:
                    sel.unregister(key.fileobj); key.fileobj.close(); continue
                label=key.data; seen[label]+=len(chunk)
                room=max(0,cap-len(buffers[label])); buffers[label].extend(chunk[:room])
                if seen[label]>cap: raise ProvisionError("INSTALL_OUTPUT_LIMIT")
        code=proc.wait(timeout=max(0.1,deadline-time.monotonic()))
        # No installer or probe descendants may outlive the recorded command.
        import signal
        try: os.killpg(proc.pid,signal.SIGKILL)
        except ProcessLookupError: pass
    except BaseException as e:
        _kill_process_group(proc)
        rows=receipt()
        for stream in (proc.stdout,proc.stderr):
            try: stream.close()
            except Exception: pass
        detail={"logs":rows,"exit_code":proc.poll(),"reason":str(e)}
        if isinstance(e,ProvisionError): raise ProvisionError(str(e),detail=detail) from e
        raise ProvisionError("INSTALL_COMMAND_EXCEPTION:"+type(e).__name__,detail=detail) from e
    for stream in (proc.stdout,proc.stderr):
        try: stream.close()
        except Exception: pass
    rows=receipt()
    if code:
        raise ProvisionError("INSTALL_COMMAND_FAILED:"+str(code),detail={"logs":rows,"exit_code":code,"reason":"NONZERO_EXIT"})
    return {"argv0":Path(argv[0]).name,"exit_code":code,"stdout_bytes":seen["stdout"],"stderr_bytes":seen["stderr"],
            "stdout_truncated":False,"stderr_truncated":False,"logs":rows,
            "stdout":bytes(buffers["stdout"]).decode("utf-8","replace"),
            "stderr":bytes(buffers["stderr"]).decode("utf-8","replace")}

def install_component(tree,prefix):
    installers=list(Path(tree).glob("*/install.sh"))
    if len(installers)!=1: raise ProvisionError("RUST_INSTALLER_LAYOUT_INVALID")
    env={"PATH":os.environ.get("PATH","/usr/bin:/bin"),"HOME":str(prefix/".installer-home"),
         "LC_ALL":"C","LANG":"C","TZ":"UTC"}
    (prefix/".installer-home").mkdir(mode=0o700,exist_ok=True)
    return run_bounded([str(installers[0]),"--prefix="+str(prefix),"--disable-ldconfig"],
                       str(installers[0].parent),env,timeout=300,cap=2*1024*1024,
                       output_dir=prefix/"logs",log_prefix="install-"+Path(tree).name)

def atomic_progress(path,value):
    path=Path(path); tmp=path.with_name("."+path.name+".tmp")
    with tmp.open("wb") as f: f.write(canonical(value)); f.flush(); os.fsync(f.fileno())
    os.replace(tmp,path)

def provision(prefix,review_path,review_sha):
    if platform.system()!="Linux" or platform.machine() not in ("x86_64","AMD64"):
        raise ProvisionError("HOST_MUST_BE_LINUX_X86_64")
    lp,rp,official,archive_rows=pins()
    recipe=recipe_identity(); prefix=Path(prefix)
    if not prefix.is_absolute() or prefix.exists() or str(prefix.resolve())!=str(prefix):
        raise ProvisionError("INSTALL_PREFIX_MUST_BE_NEW_ABSOLUTE_CANONICAL_PATH")
    review_digest=check_review(review_path,review_sha,recipe,prefix)
    if not prefix.is_absolute() or prefix.exists() or str(prefix.resolve())!=str(prefix):
        raise ProvisionError("INSTALL_PREFIX_MUST_BE_NEW_ABSOLUTE_CANONICAL_PATH")
    if shutil.disk_usage(prefix.parent).free<1024**3:
        raise ProvisionError("DISK_FREE_BELOW_PROVISION_FLOOR")
    prefix.mkdir(parents=True,mode=0o700)
    (prefix/"archives").mkdir(mode=0o700); (prefix/"stage").mkdir(mode=0o700); (prefix/"bin").mkdir(mode=0o700)
    archive_records={}; progress={"schema":"hosted-native-toolchain-provision-progress-v1",
        "status":"PROVISIONING","completed_archives":[],"completed_installs":[],"lambda_invoked":False}
    progress_path=prefix/"provision-progress.json"; atomic_progress(progress_path,progress)
    deadline=time.monotonic()+1800
    try:
        total=0
        for name in ("rustc","cargo","rust-std","zig","cargo_lambda"):
            row=archive_rows[name]; cap=MAX_COMPONENTS[name]; expected_bytes=row["bytes"]
            record=download(row["url"],prefix/"archives"/(name+".archive"),row["sha256"],expected_bytes,cap,deadline)
            progress["completed_archives"].append({"name":name,**record}); atomic_progress(progress_path,progress)
            total+=record["bytes"]
            if total>MAX_TOTAL_ARCHIVE: raise ProvisionError("TOTAL_ARCHIVE_BYTES_LIMIT")
            archive_records[name]=record
        for name in ("rustc","cargo","rust-std","zig","cargo_lambda"):
            tree=prefix/"stage"/name
            safe_extract(archive_records[name]["path"],tree,deadline=deadline)
            if name in ("rustc","cargo","rust-std"):
                progress["active_install"]=name; atomic_progress(progress_path,progress)
                receipt=install_component(tree,prefix)
                progress["completed_installs"].append({"name":name,**receipt}); atomic_progress(progress_path,progress)
        zig_candidates=list((prefix/"stage"/"zig").glob("*/zig"))
        if len(zig_candidates)!=1: raise ProvisionError("ZIG_BINARY_LAYOUT_INVALID")
        lambda_candidates=[p for p in (prefix/"stage"/"cargo_lambda").rglob("*")
                           if p.is_file() and p.name in ("cargo-lambda","cargo_lambda")]
        if len(lambda_candidates)!=1: raise ProvisionError("CARGO_LAMBDA_BINARY_LAYOUT_INVALID")
        shutil.copyfile(lambda_candidates[0],prefix/"bin"/"cargo-lambda"); os.chmod(prefix/"bin"/"cargo-lambda",0o755)
        toolpaths={"cargo":prefix/"bin/cargo","rustc":prefix/"bin/rustc",
                   "cargo_lambda":prefix/"bin/cargo-lambda","zig":zig_candidates[0]}
        expected={"cargo":expected_cargo_cli_version(rp["components"]["rustc"]["version"],rp["components"]["cargo"]["version"]),
                  "rustc":rp["components"]["rustc"]["version"],"cargo_lambda":lp["cargo_lambda"]["version"],
                  "zig":lp["zig"]["version"]}
        logs_dir=prefix/"logs"
        probes={"cargo":run_version(toolpaths["cargo"],["--version"],logs_dir,"cargo-version"),
                "rustc":run_version(toolpaths["rustc"],["--version"],logs_dir,"rustc-version"),
                "cargo_lambda":run_version(toolpaths["cargo_lambda"],["lambda","--version"],logs_dir,"cargo-lambda-version"),
                "zig":run_version(toolpaths["zig"],["version"],logs_dir,"zig-version")}
        tools={}
        for role,path in toolpaths.items():
            digest,n=sha_file(path,512*1024*1024)
            if not st_exec(path): raise ProvisionError("TOOL_NOT_EXECUTABLE:"+role)
            if expected[role] not in probes[role]: raise ProvisionError("TOOL_VERSION_MISMATCH:"+role)
            tools[role]={"path":str(path.resolve()),"sha256":digest,"bytes":n,"version":expected[role]}
        rust_v=run_version(toolpaths["rustc"],["-vV"],logs_dir,"rustc-verbose")
        libdir=run_version(toolpaths["rustc"],["--print","target-libdir","--target",TARGET],logs_dir,"rustc-target-libdir")
        if "host: "+TARGET not in rust_v or not list(Path(libdir).glob("libstd-*.rlib")):
            raise ProvisionError("RUST_TARGET_STD_VALIDATION_FAILED")
        manifest={"schema":TOOLCHAIN_SCHEMA,"status":TOOLCHAIN_STATUS,
                  "host_target":TARGET,"rust_target":TARGET,"official_pins":official,
                  "rust_std_archive_sha256":rp["components"]["rust-std"]["sha256"],
                  "tools":tools,"observed_versions":probes,"rustc_verbose":rust_v,
                  "rust_std_libdir":libdir,"archive_records":archive_records,
                  "provision_recipe_sha256":recipe["recipe_sha256"],
                  "provision_review_sha256":review_digest,
                  "provision_scope":"candidate hosted compiler toolchain; no build or deployment"}
        out=prefix/"toolchain-manifest.json"; out.write_bytes(canonical(manifest)); os.chmod(out,0o444)
        progress["status"]="PROVISIONED_AWAITING_ROOT_TOOLCHAIN_REVIEW"; progress["toolchain_manifest_sha256"]=hashlib.sha256(canonical(manifest)).hexdigest()
        atomic_progress(progress_path,progress)
        return manifest
    except BaseException as e:
        # Preserve the partial prefix and verified archive bytes for explicit recovery.
        progress["status"]="PROVISION_FAILED_REQUIRES_RECONCILIATION"
        progress["failure"]={"type":type(e).__name__,"message":str(e)[:300],
                             "detail":getattr(e,"detail",None)}
        atomic_progress(progress_path,progress)
        raise

def st_exec(path): return bool(Path(path).stat().st_mode & 0o111)

def main(argv=None):
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--plan",action="store_true",help="print recipe identity only; no download or writes")
    ap.add_argument("--provision",action="store_true",help="download and install; requires external root review")
    ap.add_argument("--review",type=Path); ap.add_argument("--review-sha256")
    ap.add_argument("--install-prefix",type=Path)
    a=ap.parse_args(argv)
    try:
        recipe=recipe_identity()
        if a.plan:
            print(json.dumps(recipe,sort_keys=True,indent=2)); return 0
        if not a.provision or not a.review or not a.review_sha256 or not a.install_prefix:
            raise ProvisionError("PROVISION_REQUIRES_REVIEW_AND_NEW_PREFIX")
        result=provision(a.install_prefix,a.review,a.review_sha256)
        print(json.dumps({"status":"TOOLCHAIN_PROVISIONED_AWAITING_FINAL_DRIVER_REVIEW",
                          "toolchain_manifest":str((a.install_prefix/"toolchain-manifest.json").resolve()),
                          "toolchain_manifest_sha256":hashlib.sha256(canonical(result)).hexdigest(),
                          "tools":result["tools"]},sort_keys=True))
        return 0
    except Exception as e:
        print("toolchain_provision:",type(e).__name__,str(e)[:500],file=sys.stderr); return 2
if __name__=="__main__": raise SystemExit(main())
