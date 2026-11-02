import hashlib,json,os,shutil,stat,subprocess
from pathlib import Path
R=Path.cwd().resolve(); O=R/"evidence/qualification/repaired-local-test-cache-preservation-v1"; T=R/"target/debug"; FREEZE="0f600b9cf95860030e78cbe7e6185b48375ae82c8960982322393a0e19f6c039"; FLOOR=51539607552
def sha(p):
 h=hashlib.sha256()
 with p.open("rb") as f:
  for b in iter(lambda:f.read(1048576),b""): h.update(b)
 return h.hexdigest()
assert not (O/"intent.json").exists() and T.is_dir() and not T.is_symlink() and shutil.disk_usage(R).free>=FLOOR
names={Path(x.strip()).name for x in subprocess.check_output(["ps","-axo","comm="],text=True).splitlines()}
assert not names & {"cargo","rustc","cargo-lambda","zig"}
l=subprocess.run(["/usr/sbin/lsof","-t","+D",str(T)],capture_output=True,text=True); assert l.returncode==1 and not l.stdout.strip()
rootst=T.stat(); rows=[]; first={}
for p in sorted(T.rglob("*")):
 assert not p.is_symlink()
 if p.is_dir(): continue
 s=p.stat(); assert stat.S_ISREG(s.st_mode); rel=p.relative_to(T).as_posix(); k=(s.st_dev,s.st_ino)
 link=first.get(k); first.setdefault(k,rel)
 rows.append(dict(path=rel,bytes=s.st_size,sha256=sha(p),mode=stat.S_IMODE(s.st_mode),mtime_ns=s.st_mtime_ns,uid=s.st_uid,gid=s.st_gid,dev=s.st_dev,inode=s.st_ino,nlink=s.st_nlink,hardlink_to=link))
bins=[x for x in rows if x["mode"]&0o111]; build=hashlib.sha256("".join(x["path"]+":"+x["sha256"]+"\n" for x in bins).encode()).hexdigest()
i=dict(source=str(T),dev=rootst.st_dev,inode=rootst.st_ino,files=rows,source_bytes=sum(x["bytes"] for x in rows),source_freeze=FREEZE,build_identity_sha256=build,build_executables=len(bins),floor_bytes=FLOOR)
with (O/"intent.json").open("x") as f: json.dump(i,f,indent=2,sort_keys=True); f.write("\n"); f.flush(); os.fsync(f.fileno())
print("INVENTORY_PINNED",len(rows),i["source_bytes"],build)
