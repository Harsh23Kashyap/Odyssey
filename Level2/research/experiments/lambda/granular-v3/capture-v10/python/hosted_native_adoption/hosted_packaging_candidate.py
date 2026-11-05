"""Inactive hosted packaging recipe. No CLI execution or campaign manifest writes."""
import hashlib,io,json,stat,zipfile
from pathlib import Path
STAMP=(2026,1,1,0,0,0)
MEMBERS={"worker.zip":[("bootstrap","bootstrap",0o100755)],
 "telemetry-layer.zip":[("extensions/granular-telemetry","static-telemetry-launcher",0o100755),
 ("granular-telemetry/telemetry-extension","telemetry-extension",0o100755),
 ("granular-telemetry/musl-COPYRIGHT.txt","license",0o100644)]}
class Refused(ValueError):pass
def need(ok,code):
 if not ok:raise Refused(code)
def sha(data):return hashlib.sha256(data).hexdigest()
def file_sha(p):
 h=hashlib.sha256()
 with p.open("rb") as f:
  for b in iter(lambda:f.read(1024**2),b""):h.update(b)
 return h.hexdigest()
def validate_elf(data,static=False):
 need(len(data)>=64 and data[:7]==b"\x7fELF\x02\x01\x01" and int.from_bytes(data[18:20],"little")==62,"ELF_ARCHITECTURE")
 if static:
  off=int.from_bytes(data[32:40],"little");size=int.from_bytes(data[54:56],"little");count=int.from_bytes(data[56:58],"little")
  need(off>=64 and size>=56 and count>0 and off+size*count<=len(data),"ELF_HEADERS")
  need(all(int.from_bytes(data[off+i*size:off+i*size+4],"little")!=3 for i in range(count)),"LAUNCHER_PT_INTERP")
def package_bytes(bodies):
 # Exact campaign.build lines674-696 semantics, including member insertion order.
 result={}
 for name,items in MEMBERS.items():
  buffer=io.BytesIO()
  with zipfile.ZipFile(buffer,"w",zipfile.ZIP_DEFLATED) as package:
   for entry,role,mode in items:
    item=zipfile.ZipInfo(entry,date_time=STAMP);item.external_attr=mode<<16
    item.compress_type=zipfile.ZIP_DEFLATED;package.writestr(item,bodies[role])
  result[name]=buffer.getvalue()
 return result
def read_staged(staged,expected):
 bodies={}
 need(set(staged)==set(expected),"STAGED_ROLE_SET")
 for role,p in staged.items():
  p=Path(p);need(not p.is_symlink() and p.is_file(),"STAGED_REGULAR")
  row=expected[role];need(p.stat().st_size==row["bytes"] and file_sha(p)==row["sha256"],"STAGED_IDENTITY")
  need(stat.S_IMODE(p.stat().st_mode)==row["mode"],"STAGED_MODE")
  data=p.read_bytes();need(len(data)<=96*1024**2,"STAGED_SIZE")
  if role!="license":validate_elf(data,role=="static-telemetry-launcher")
  bodies[role]=data
 return bodies
def prepare_packages(staged,recipe,outer_zip,metadata,output):
 # Output is a fresh isolated runner directory, never evidence/build/manifest.json.
 outer_zip=Path(outer_zip);output=Path(output)
 need(not output.exists(),"OUTPUT_EXISTS")
 need(not outer_zip.is_symlink() and outer_zip.is_file(),"ARCHIVE_REGULAR")
 raw=recipe["raw_archive"]
 need(outer_zip.stat().st_size==raw["bytes"] and file_sha(outer_zip)==raw["sha256"],"RAW_ARCHIVE_IDENTITY")
 need(metadata["artifact_sha256"]==raw["sha256"] and metadata["artifact_id"]==raw["artifact_id"]
      and metadata["nested_archive"]==recipe["nested_archive"]
      and metadata["ordered_member_ledger_sha256"]==recipe["ordered_member_ledger_sha256"],"RAW_PROVENANCE")
 need(all(x["matching_archived_elf"] is True for x in metadata["terminal_artifact_bindings"])
      and len(metadata["terminal_artifact_bindings"])==3,"ARCHIVED_ELF_BINDINGS")
 expected=recipe["staged_identities"]
 archived={x["sha256"]:(x["bytes"],x["mode"]) for x in metadata["elf_identities"]}
 for role,row in expected.items():
  if role!="license":need(archived.get(row["sha256"])==(row["bytes"],row["mode"]),"ARCHIVED_ELF_IDENTITY")
 bodies=read_staged(staged,expected);packages=package_bytes(bodies)
 output.mkdir()
 rows=[]
 for name,data in packages.items():
  p=output/name
  with p.open("xb") as f:f.write(data)
  rows.append({"name":name,"bytes":len(data),"sha256":sha(data)})
 receipt={"status":"PACKAGED_NOT_FROZEN_NOT_ADMITTED","campaign_admission":False,"execution_allowed":False,
          "source_manifest_sha256":recipe["source_manifest_sha256"],"raw_archive":raw,
          "nested_archive":recipe["nested_archive"],"ordered_member_ledger_sha256":recipe["ordered_member_ledger_sha256"],
          "staged_identities":expected,"packages":rows,"fresh_campaign_freeze_sha256":None,
          "build_profiles":recipe["build_profiles"],"remaining":"Fresh freeze, reviewed adoption and qualification gates required"}
 (output/"raw-provenance-receipt.json").write_text(json.dumps(receipt,indent=2,sort_keys=True)+"\n")
 return receipt
