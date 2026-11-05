"""Strict reviewed rich-probe ZIP/nested-tar closure. No C407 fallback."""
import hashlib,io,json,os,stat,tarfile,tempfile,zipfile
from pathlib import Path,PurePosixPath
MAX_ZIP=128*1024**2;MAX_EXPANDED=256*1024**2
class Refused(ValueError):pass
def need(ok,code):
 if not ok:raise Refused(code)
def sha_file(p):
 h=hashlib.sha256();n=0
 with Path(p).open("rb") as f:
  for b in iter(lambda:f.read(1024**2),b""):n+=len(b);need(n<=MAX_EXPANDED,"FILE_CAP");h.update(b)
 return h.hexdigest(),n
def safe(name):
 p=PurePosixPath(name);need(name and not p.is_absolute() and "\\" not in name and all(x not in ("",".","..") for x in name.rstrip("/").split("/")),"ARCHIVE_PATH");return name.rstrip("/")
class Hashed:
 def __init__(self,f):self.f=f;self.h=hashlib.sha256();self.n=0
 def read(self,n=-1):
  data=self.f.read(n);self.n+=len(data);need(self.n<=MAX_ZIP,"NESTED_COMPRESSED_CAP");self.h.update(data);return data
def extract_probe_archive(archive,destination,layout):
 destination=Path(destination)
 need(not Path(archive).is_symlink() and Path(archive).is_file(),"ARCHIVE_REGULAR")
 need(not any(p.is_symlink() for p in destination.parents),"DESTINATION_PARENT_SYMLINK")
 need(layout.get("status")=="ROOT_REVIEWED_RICH_PRESSURE_PROBE_ARCHIVE" and layout.get("run_id")==42102905403,"REVIEWED_LAYOUT_REQUIRED")
 need(not destination.exists() and not destination.is_symlink(),"DESTINATION_EXISTS")
 a=layout["artifact"];need(0<a["bytes"]<=MAX_ZIP and sha_file(archive)==(a["sha256"],a["bytes"]),"OUTER_ARTIFACT_IDENTITY")
 expected=layout["zip_entries"];nested=layout["nested_archive"];probe=layout["probe"];smoke_ref=layout["smoke_receipt"]
 need(probe["sha256"]!="c40750c7df38ba754c546adc193fc9765d06abc211ae72ae2a8c45d6f63bb2cc" and probe["source_sha256"]=="4d68d99634ed75ec9be889a3d6f23ca084349ccfc9c0c05e6210e8bfc9f6edc7" and probe.get("source_bytes")==7008 and probe.get("mode")==0o755,"RICH_SOURCE_IDENTITY")
 destination.parent.mkdir(parents=True,exist_ok=True)
 with tempfile.TemporaryDirectory(prefix="rich-probe-",dir=destination.parent) as scratch:
  staged=Path(scratch)/"probe";count=0;expanded=0;seen=set();ledger=hashlib.sha256();smoke=None;smoke_stdout=None;selected=False
  with zipfile.ZipFile(archive) as z:
   entries=z.infolist();need(len(entries)<=128,"ZIP_ENTRY_CAP");actual=[]
   for e in entries:
    safe(e.filename);need(not e.flag_bits&1,"ENCRYPTED_ZIP")
    mode=(e.external_attr>>16)&0xffff
    need(stat.S_IFMT(mode) in (0,stat.S_IFREG,stat.S_IFDIR),"ZIP_SPECIAL")
    actual.append({"path":e.filename,"bytes":e.file_size,"compressed_bytes":e.compress_size,"mode":mode,"crc32":format(e.CRC,"08x")})
   need(actual==expected and len({x["path"] for x in actual})==len(actual),"EXACT_REVIEWED_ZIP_LAYOUT")
   info=z.getinfo(nested["path"]);need(info.file_size==nested["bytes"],"NESTED_SIZE")
   with z.open(info) as raw:
    stream=Hashed(raw)
    with tarfile.open(fileobj=stream,mode="r|gz") as t:
     for member in t:
      name=safe(member.name);need(name not in seen,"TAR_DUPLICATE");seen.add(name)
      need(len(seen)<=512 and (member.isdir() or member.isreg()),"TAR_SPECIAL_OR_COUNT")
      if member.isdir():continue
      need(0<=member.size<=64*1024**2 and expanded+member.size<=MAX_EXPANDED,"TAR_EXPANSION")
      count+=1;expanded+=member.size;h=hashlib.sha256();n=0;capture=bytearray() if name in (smoke_ref["path"],layout["smoke_stdout"]["path"]) else None
      target=staged.open("xb") if name==probe["member"] else None
      try:
       with t.extractfile(member) as src:
        for data in iter(lambda:src.read(1024**2),b""):
         n+=len(data);need(n<=member.size,"TAR_MEMBER_SIZE");h.update(data)
         if target:target.write(data)
         if capture is not None:need(n<=65536,"SMOKE_RECEIPT_CAP");capture.extend(data)
      finally:
       if target:target.close()
      need(n==member.size,"TAR_MEMBER_LENGTH")
      row={"path":name,"bytes":n,"sha256":h.hexdigest(),"mode":member.mode};ledger.update((json.dumps(row,sort_keys=True,separators=(",",":"))+"\n").encode())
      if name==probe["member"]:
       need((n,h.hexdigest(),member.mode)==(probe["bytes"],probe["sha256"],0o755),"PROBE_ELF_IDENTITY");selected=True
      if capture is not None:
       if name==smoke_ref["path"]:
        need((n,h.hexdigest())==(smoke_ref["bytes"],smoke_ref["sha256"]),"SMOKE_RECEIPT_IDENTITY");smoke=json.loads(capture)
       else:
        sr=layout["smoke_stdout"]
        need((n,h.hexdigest())==(sr["bytes"],sr["sha256"]),"SMOKE_STDOUT_IDENTITY");smoke_stdout=bytes(capture)
    while stream.read(1024**2):pass
    need((stream.n,stream.h.hexdigest())==(nested["bytes"],nested["sha256"]),"FULL_NESTED_HASH")
   need((count,expanded,ledger.hexdigest())==(nested["regular_members"],nested["expanded_bytes"],nested["ordered_member_ledger_sha256"]),"FULL_MEMBER_LEDGER")
   need(selected and smoke and smoke.get("status")=="PROBE_SMOKE_PASSED" and smoke.get("exit_code")==0 and smoke.get("timed_out") is False and smoke.get("observed_marker") is True and smoke.get("fallback_marker") is True,"RICH_PROBE_SMOKE_REQUIRED")
   need(smoke_stdout is not None and b"observed=true" in smoke_stdout and b"IN_SCOPE_NULL_NO_SYSTEM_FALLBACK_SOURCE_BOUND" in smoke_stdout,"ACTUAL_SMOKE_STDOUT_MARKERS")
   with staged.open("rb") as f:header=f.read(64)
   need(len(header)==64 and header[:7]==b"\x7fELF\x02\x01\x01" and int.from_bytes(header[18:20],"little")==62,"ELF_X86_64")
   staged.chmod(0o755);os.link(staged,destination,follow_symlinks=False)
 return {"status":"REVIEWED_RICH_PROBE_FULL_ARCHIVE_AND_SMOKE_VERIFIED","probe_sha256":probe["sha256"],"source_sha256":probe["source_sha256"],"artifact_sha256":a["sha256"],"campaign_admission":False}
