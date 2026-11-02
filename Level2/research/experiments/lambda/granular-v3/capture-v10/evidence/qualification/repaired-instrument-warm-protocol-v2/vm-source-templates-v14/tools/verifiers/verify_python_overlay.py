import hashlib,importlib,json,os,pathlib,stat,sys
root=pathlib.Path("/var/lang"); mp=root/"overlay-files.sha256.json"; raw=mp.read_bytes()
assert hashlib.sha256(raw).hexdigest()=="44773d5ce97f8f5c015d5ba75a4b1f5d52fdb5796d092081c06f1ed97f02ca04"
m=json.loads(raw); files={r["path"]:r for r in m["entries"] if r.get("type")=="file"}; dirs={r["path"] for r in m["entries"] if r.get("type")=="directory"}; seen=set(); seen_dirs=set()
for rel in list(dirs)+list(files):
 parts=pathlib.PurePosixPath(rel).parts; dirs.update(pathlib.PurePosixPath(*parts[:i]).as_posix() for i in range(1,len(parts)))
for base,ds,fs in os.walk(root,followlinks=False):
 p=pathlib.Path(base)
 for n in ds:
  x=p/n; assert not x.is_symlink(); seen_dirs.add(x.relative_to(root).as_posix())
 for n in fs:
  x=p/n
  if x==mp: continue
  assert x.is_file() and not x.is_symlink(); rel=x.relative_to(root).as_posix(); row=files[rel]; data=x.read_bytes()
  assert len(data)==row["bytes"] and hashlib.sha256(data).hexdigest()==row["sha256"] and stat.S_IMODE(x.stat().st_mode)==int(row["mode"],8),rel; seen.add(rel)
assert seen==set(files) and seen_dirs==dirs
assert sys.version_info[:2]==(3,12),sys.version
mods={name:importlib.import_module(name).__name__ for name in ("ssl","hashlib","http.server","sqlite3","ctypes","controller","output_fixture_contract","trace_reader")}
pathlib.Path("/output-root/python-runtime-probe.json").write_text(json.dumps({"python":sys.version,"modules":mods,"overlay_manifest_sha256":hashlib.sha256(raw).hexdigest(),"verified_files":len(seen),"verified_directories":len(seen_dirs)},sort_keys=True)+"\n")
