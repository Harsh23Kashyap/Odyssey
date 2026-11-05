"""Hosted-only native54 deterministic package job. No AWS, deployment or gates."""
import argparse,hashlib,importlib.util,json,os,platform,shutil,tarfile,time,zipfile,zlib
from pathlib import Path,PurePosixPath
HERE=Path(__file__).resolve().parent
def need(x,c):
 if not x:raise ValueError(c)
def sha(p):
 h=hashlib.sha256()
 with Path(p).open("rb") as f:
  for b in iter(lambda:f.read(1024**2),b""):h.update(b)
 return h.hexdigest()
def load(p,pin,name):
 need(sha(p)==pin,"IMPLEMENTATION_PIN")
 s=importlib.util.spec_from_file_location(name,p);m=importlib.util.module_from_spec(s);s.loader.exec_module(m);return m
def extract_three(raw,stage,recipe,deadline):
 selected={x["native_archive_member_path"]:(role,x) for role,x in recipe["staged_identities"].items() if role!="license"}
 found={};seen=set()
 with zipfile.ZipFile(raw) as z:
  need(z.namelist().count("hosted-native-result.tar.gz")==1,"NESTED_ARCHIVE_COUNT")
  with z.open("hosted-native-result.tar.gz") as f,tarfile.open(fileobj=f,mode="r|gz") as t:
   for member in t:
    need(time.monotonic()<deadline,"EXTRACTION_DEADLINE")
    name=member.name.rstrip("/");p=PurePosixPath(name)
    need(not p.is_absolute() and "\\" not in name and not any(x in ("",".","..") for x in name.split("/")) and name not in seen,"ARCHIVE_PATH")
    seen.add(name);need(member.isdir() or member.isreg(),"ARCHIVE_MEMBER_TYPE")
    if name not in selected:continue
    role,row=selected[name]
    need(member.isreg() and member.size==row["bytes"] and member.mode==row["mode"],"SELECTED_MEMBER_IDENTITY")
    dest=stage/role
    with t.extractfile(member) as src,dest.open("xb") as out:
     shutil.copyfileobj(src,out,1024**2)
    dest.chmod(member.mode);need(sha(dest)==row["sha256"],"SELECTED_MEMBER_SHA")
    found[role]=dest
 need(set(found)=={x[0] for x in selected.values()},"MISSING_SELECTED_ELF")
 return found
def run(root,temp,output,review,review_sha):
 need(os.environ.get("GITHUB_ACTIONS")=="true" and os.environ.get("RUNNER_OS")=="Linux" and platform.machine()=="x86_64","HOSTED_X86_REQUIRED")
 need(os.environ.get("GITHUB_REF")=="refs/heads/codex/lambda-granular-v3-r10","BRANCH_GUARD")
 root=Path(root).resolve();temp=Path(temp).resolve();output=Path(output).resolve()
 runner_temp=Path(os.environ["RUNNER_TEMP"]).resolve()
 need(temp.is_relative_to(runner_temp) and output.is_relative_to(runner_temp) and not temp.exists() and not output.exists(),"FRESH_RUNNER_TEMP")
 need(sha(review)==review_sha,"ROOT_REVIEW_SHA")
 review=json.loads(Path(review).read_text());need(review["status"]=="ROOT_APPROVED_HOSTED_NATIVE_PACKAGING" and review["execution_authorized"] is True and review["output_cap_bytes"]==128*1024**2,"ROOT_REVIEW")
 for row in review["files"]:
  p=root/row["path"];need(not p.is_symlink() and p.is_file() and p.stat().st_size==row["bytes"] and sha(p)==row["sha256"],"REVIEWED_FILE_IDENTITY")
 deadline=time.monotonic()+1080;temp.mkdir();output.mkdir()
 recipe=json.loads((HERE/"hosted-packaging-recipe-v1.json").read_text())
 base=HERE.parent
 retainer=load(base/"native-result-retention-v1/retain_native_result.py",review["retainer_sha256"],"native_retainer")
 downloader=load(base/"toolchain-hosted-archive-audit-v1/hosted_audit.py",review["downloader_sha256"],"native_downloader")
 pack=load(HERE/"hosted_packaging_candidate.py",review["packager_sha256"],"native_packager")
 raw=temp/"native.zip"
 downloader.bounded_gh(["repos/Harsh23Kashyap/Odyssey/actions/artifacts/13417555770/zip"],raw,111820620,180,deadline)
 need(raw.stat().st_size==111820620 and sha(raw)=="d4ca8ba0c46015091c524c84b89859d85eae32ffc6013d47b5ae98fa8f18f5bd","OUTER_ARCHIVE_IDENTITY")
 metadata,_=retainer.inspect_native_zip(raw,deadline)
 metadata.update(artifact_id=13417555770,artifact_bytes=111820620,artifact_sha256=sha(raw))
 need(metadata["nested_archive"]==recipe["nested_archive"] and metadata["ordered_member_ledger_sha256"]==recipe["ordered_member_ledger_sha256"],"FULL_NESTED_LEDGER")
 stage=temp/"stage";stage.mkdir();staged=extract_three(raw,stage,recipe,deadline)
 license=root/"src/bin/musl-COPYRIGHT.txt";staged["license"]=license
 packages=temp/"packages";receipt=pack.prepare_packages(staged,recipe,raw,metadata,packages)
 for name in ("worker.zip","telemetry-layer.zip","raw-provenance-receipt.json"):shutil.copyfile(packages/name,output/name)
 env={"python":platform.python_version(),"zlib_compile_version":zlib.ZLIB_VERSION,"zlib_runtime_version":zlib.ZLIB_RUNTIME_VERSION,"ImageOS":os.environ.get("ImageOS"),"ImageVersion":os.environ.get("ImageVersion"),"platform":platform.platform(),"machine":platform.machine(),"head_sha":os.environ.get("GITHUB_SHA"),"root_review_sha256":review_sha,"source_manifest_sha256":recipe["source_manifest_sha256"],"raw_zip_sha256":sha(raw),"raw_zip_bytes":raw.stat().st_size,"nested_archive":metadata["nested_archive"],"ordered_member_ledger_sha256":metadata["ordered_member_ledger_sha256"],"campaign_admission":False,"lambda_invoked":False}
 (output/"environment.json").write_text(json.dumps(env,indent=2,sort_keys=True)+"\n")
 need(sum(p.stat().st_size for p in output.iterdir())<=128*1024**2,"OUTPUT_128_MIB_CAP")
 need(set(p.name for p in output.iterdir())=={"worker.zip","telemetry-layer.zip","raw-provenance-receipt.json","environment.json"},"OUTPUT_ALLOWLIST")
 return receipt
def main():
 p=argparse.ArgumentParser();p.add_argument("--root",type=Path,default=Path.cwd());p.add_argument("--temp",type=Path,required=True);p.add_argument("--output",type=Path,required=True);p.add_argument("--review",type=Path,required=True);p.add_argument("--review-sha256",required=True);a=p.parse_args();run(a.root,a.temp,a.output,a.review,a.review_sha256)
if __name__=="__main__":main()
