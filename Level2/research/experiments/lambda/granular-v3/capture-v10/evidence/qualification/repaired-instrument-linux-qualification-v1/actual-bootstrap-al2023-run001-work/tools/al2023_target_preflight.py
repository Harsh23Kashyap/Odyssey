#!/usr/bin/env python3
import hashlib,json,os,pathlib,platform,ssl,subprocess,sys
bundle=pathlib.Path(sys.argv[1]); out=pathlib.Path(sys.argv[2]); overlay=pathlib.Path("/var/lang")
out.mkdir(parents=True,exist_ok=True)
def sha(p):
 h=hashlib.sha256()
 with p.open("rb") as f:
  for b in iter(lambda:f.read(1024*1024),b""):h.update(b)
 return h.hexdigest()
raw=(overlay/"overlay-files.sha256.json").read_bytes()
if hashlib.sha256(raw).hexdigest()!=os.environ["AL2023_OVERLAY_MANIFEST_SHA256"]: raise SystemExit("overlay manifest SHA mismatch")
m=json.loads(raw); entries=m.get("entries")
if not isinstance(entries,list) or len(entries)>10000: raise SystemExit("overlay manifest invalid")
files={r["path"]:r for r in entries if r.get("type")=="file"}
for rel,row in files.items():
 p=overlay/rel
 if p.is_symlink() or not p.is_file() or p.stat().st_size!=row["bytes"] or sha(p)!=row["sha256"]: raise SystemExit("overlay file mismatch: "+rel)
actual={p.relative_to(overlay).as_posix() for p in overlay.rglob("*") if p.is_file() and not p.is_symlink() and p.name!="overlay-files.sha256.json"}
if actual!=set(files): raise SystemExit("overlay file set mismatch")
osrelease=pathlib.Path("/etc/os-release").read_text()
if not any(x in osrelease.splitlines() for x in ('ID="amzn"','ID=amzn')) or not any(x in osrelease.splitlines() for x in ('VERSION_ID="2023"','VERSION_ID=2023')): raise SystemExit("target is not Amazon Linux 2023")
glibc=subprocess.run(["getconf","GNU_LIBC_VERSION"],text=True,capture_output=True,check=True).stdout.strip()
if glibc!="glibc 2.34": raise SystemExit("target glibc differs from verified AL2023 baseline: "+glibc)
(out/"target-os-release.txt").write_text(osrelease)
(out/"target-glibc.txt").write_text(glibc+"\n")
(out/"target-python.txt").write_text(sys.version+"\n"+sys.executable+"\n")
(out/"target-openssl.txt").write_text(ssl.OPENSSL_VERSION+"\n")
(out/"target-platform.txt").write_text(platform.platform()+"\n")
def ldd(name,dynamic):
 p=bundle/"binaries"/name
 r=subprocess.run(["ldd","-v",str(p)],text=True,capture_output=True,check=False)
 text=r.stdout+r.stderr;(out/("ldd-"+name+".txt")).write_text(text)
 if dynamic and (r.returncode!=0 or "not found" in text):raise SystemExit("ELF dependencies failed: "+name)
 if not dynamic:
  if r.returncode==0 or not any(s in text.lower() for s in ("not a dynamic executable","statically linked")):raise SystemExit("launcher not confirmed static")
  b=p.read_bytes(); import struct
  if b[:4]!=b"\x7fELF" or b[4]!=2 or b[5]!=1:raise SystemExit("launcher not ELF64 little endian")
  machine=struct.unpack_from("<H",b,18)[0]; off=struct.unpack_from("<Q",b,32)[0]; entsize=struct.unpack_from("<H",b,54)[0]; count=struct.unpack_from("<H",b,56)[0]
  types=[struct.unpack_from("<I",b,off+i*entsize)[0] for i in range(count)]
  if machine!=62 or 3 in types:raise SystemExit("launcher not static x86_64 (PT_INTERP present)")
  (out/"launcher-elf-static.json").write_text(json.dumps({"elf_class":64,"machine":"x86_64","pt_interp_present":False,"ldd_exit_code":r.returncode},sort_keys=True)+"\n")
ldd("bootstrap",True);ldd("telemetry-extension",True);ldd("telemetry-limit-launcher",False)
(out/"al2023-target-preflight.json").write_text(json.dumps({"schema_version":1,"status":"AL2023_IMAGE_OVERLAY_CURRENT_ELF_PREFLIGHT_PASSED","glibc":glibc,"python_version":sys.version,"openssl":ssl.OPENSSL_VERSION,"overlay_manifest_sha256":hashlib.sha256(raw).hexdigest(),"overlay_file_count":len(files),"current_elf_checks":{"bootstrap":"ldd -v passed","telemetry-extension":"ldd -v passed","telemetry-limit-launcher":"expected static ldd rejection plus ELF64 x86_64 without PT_INTERP"},"worker_started":False,"helper_started":False,"classification":"PRESTART_LOADER_PREFLIGHT_ONLY"},indent=2,sort_keys=True)+"\n")
