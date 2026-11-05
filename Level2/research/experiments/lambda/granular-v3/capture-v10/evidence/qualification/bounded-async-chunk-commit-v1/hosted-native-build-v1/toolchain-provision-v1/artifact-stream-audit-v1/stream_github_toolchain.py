#!/usr/bin/env python3
"""Bounded range-reader verification of one GitHub toolchain artifact; no extraction."""
import argparse,hashlib,http.client,io,json,re,ssl,subprocess,tarfile,time,urllib.error,urllib.request,zipfile
from pathlib import Path,PurePosixPath
MAX_ZIP=1024**3
RANGE_CACHE_BYTES=16*1024**2
MAX_EXPANDED=8*1024**3
PREFIX="edinburgh-granular-v3-toolchain"
class AuditError(Exception): pass
class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs): return None
def api_json(repo,suffix):
    p=subprocess.run(["gh","api","repos/"+repo+"/"+suffix],stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=30)
    if p.returncode or len(p.stdout)>1024**2: raise AuditError("GITHUB_METADATA_FAILED")
    return json.loads(p.stdout)
def signed_download(repo,artifact):
    p=subprocess.run(["gh","auth","token","--hostname","github.com"],stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=15)
    if p.returncode or len(p.stdout)>8192: raise AuditError("GITHUB_AUTH_FAILED")
    token=p.stdout.decode().strip()
    req=urllib.request.Request("https://api.github.com/repos/"+repo+"/actions/artifacts/"+str(artifact)+"/zip",headers={"Authorization":"Bearer "+token,"Accept":"application/vnd.github+json"})
    try: urllib.request.build_opener(NoRedirect()).open(req,timeout=30)
    except urllib.error.HTTPError as e:
        if e.code!=302: raise AuditError("GITHUB_REDIRECT_FAILED")
        url=e.headers.get("Location","")
        if not url.startswith("https://"): raise AuditError("GITHUB_DOWNLOAD_SCHEME")
        return url
    raise AuditError("GITHUB_REDIRECT_MISSING")
class RangeReader(io.RawIOBase):
    def __init__(self,url,size,deadline,opener=urllib.request.urlopen):
        if not 0<size<=MAX_ZIP: raise AuditError("ZIP_SIZE_LIMIT")
        self.url=url;self.size=size;self.deadline=deadline;self.opener=opener;self.pos=0
        self.cache=b"";self.start=0;self.network_bytes=0;self.requests=0;self.observed_response_bytes=0;self.last_progress=time.monotonic();self.last_progress_bytes=0
    def progress(self):
        now=time.monotonic()
        if self.network_bytes-self.last_progress_bytes>=32*1024**2 or now-self.last_progress>=60:
            print(json.dumps({"network_bytes":self.network_bytes,"requests":self.requests}),file=__import__("sys").stderr,flush=True)
            self.last_progress=now;self.last_progress_bytes=self.network_bytes
    def account(self,n):
        self.network_bytes+=n
        if self.network_bytes>2*MAX_ZIP:raise AuditError("NETWORK_BYTE_LIMIT")
        self.progress()
    def fetch(self,start,end):
        for attempt in range(3):
            remaining=self.deadline-time.monotonic()
            if remaining<=0:raise AuditError("NETWORK_DEADLINE")
            self.requests+=1
            # Charge every attempt its complete requested range, including failed reads.
            self.account(end-start+1)
            req=urllib.request.Request(self.url,headers={"Range":f"bytes={start}-{end}","Accept-Encoding":"identity"})
            try:
                with self.opener(req,timeout=min(30,remaining)) as r:
                    if r.status!=206 or r.headers.get("Content-Range")!=f"bytes {start}-{end}/{self.size}":raise AuditError("HTTP_RANGE_NOT_EXACT")
                    data=r.read(end-start+2);self.observed_response_bytes+=len(data)
                    if len(data)!=end-start+1:raise AuditError("HTTP_RANGE_LENGTH")
                    return data
            except AuditError:raise
            except urllib.error.HTTPError as e:
                # Error response bodies are never read; status is safe to report.
                code=e.code;e.close();self.progress()
                if code not in (408,429) and not 500<=code<=599:raise AuditError("HTTP_RANGE_STATUS_"+str(code)) from None
                failure="HTTP_STATUS_"+str(code)
            except http.client.IncompleteRead as e:
                self.observed_response_bytes+=len(e.partial);failure="IncompleteRead"
            except ssl.SSLCertVerificationError:
                raise AuditError("HTTP_RANGE_ERROR_SSLCertVerificationError") from None
            except urllib.error.URLError as e:
                reason=e.reason
                if isinstance(reason,ssl.SSLCertVerificationError):raise AuditError("HTTP_RANGE_ERROR_SSLCertVerificationError") from None
                if not isinstance(reason,(TimeoutError,ConnectionError,OSError)):raise AuditError("HTTP_RANGE_ERROR_URLError") from None
                failure=type(reason).__name__
            except (TimeoutError,ConnectionError,OSError) as e:
                failure=type(e).__name__
            self.progress()
            if attempt==2:raise AuditError("HTTP_RANGE_RETRY_EXHAUSTED_"+failure) from None
            delay=min(0.2*(attempt+1),max(0,self.deadline-time.monotonic()))
            if delay:time.sleep(delay)
        raise AuditError("HTTP_RANGE_RETRY_UNREACHABLE")
    def readable(self): return True
    def seekable(self): return True
    def tell(self): return self.pos
    def seek(self,offset,whence=0):
        new=offset if whence==0 else self.pos+offset if whence==1 else self.size+offset if whence==2 else -1
        if not 0<=new<=self.size: raise AuditError("ZIP_SEEK_RANGE")
        self.pos=new;return new
    def read(self,n=-1):
        if n<0:n=self.size-self.pos
        n=min(n,self.size-self.pos)
        if n>4*1024**2: raise AuditError("ZIP_SINGLE_READ_LIMIT")
        out=bytearray()
        while n:
            if time.monotonic()>self.deadline: raise AuditError("NETWORK_DEADLINE")
            if not self.start<=self.pos<self.start+len(self.cache):
                end=min(self.size-1,self.pos+RANGE_CACHE_BYTES-1)
                data=self.fetch(self.pos,end)
                self.start=self.pos;self.cache=data
            offset=self.pos-self.start;take=min(n,len(self.cache)-offset)
            out.extend(self.cache[offset:offset+take]);self.pos+=take;n-=take
        return bytes(out)
class HashReader:
    def __init__(self,f):self.f=f;self.h=hashlib.sha256();self.n=0
    def read(self,n=-1):
        if n<0 or n>1024**2:n=1024**2
        data=self.f.read(n);self.h.update(data);self.n+=len(data);return data
def safe_name(name):
    p=PurePosixPath(name)
    if "\\" in name or p.is_absolute() or any(x in ("",".","..") for x in name.rstrip("/").split("/")) or not p.parts or p.parts[0]!=PREFIX:raise AuditError("TAR_PATH_UNSAFE")
    return str(p)
def inspect_zip(reader,expected,deadline,official_pins=None):
    member_chain=hashlib.sha256();member_count=0;saved={};seen=set();total=0;tools={};archives={}
    with zipfile.ZipFile(reader) as z:
        entries=z.infolist()
        if len(entries)!=2 or {e.filename for e in entries}!={"hosted-native-toolchain.tar.gz","hosted-toolchain-package.json"}:raise AuditError("ZIP_ENTRY_SET")
        for e in entries:
            if e.flag_bits&1 or e.file_size>MAX_ZIP or e.compress_type not in (0,8):raise AuditError("ZIP_ENTRY_LIMIT")
        if z.getinfo("hosted-toolchain-package.json").file_size>65536:raise AuditError("PACKAGE_JSON_SIZE_LIMIT")
        package=json.loads(z.read("hosted-toolchain-package.json"))
        if package.get("status")!="PACKAGE_READY_FOR_ROOT_REVIEW" or package.get("package_exit_code")!=0:raise AuditError("PACKAGE_NOT_READY")
        expectedpaths={PREFIX+"/"+v["path"].split("/"+PREFIX+"/",1)[1]: (k,v) for k,v in expected["expected_tools"].items()}
        with z.open("hosted-native-toolchain.tar.gz") as raw:
            hashed=HashReader(raw)
            with tarfile.open(fileobj=hashed,mode="r|gz") as tar:
                for m in tar:
                    if time.monotonic()>deadline:raise AuditError("AUDIT_DEADLINE")
                    name=safe_name(m.name)
                    if name in seen:raise AuditError("TAR_DUPLICATE")
                    seen.add(name)
                    if len(seen)>200000 or not(m.isdir() or m.isfile()) or m.size>2*1024**3:raise AuditError("TAR_MEMBER_LIMIT")
                    if m.isdir():continue
                    total+=m.size
                    if total>MAX_EXPANDED:raise AuditError("TAR_EXPANSION_LIMIT")
                    retain=(name in (PREFIX+"/toolchain-manifest.json",PREFIX+"/provision-progress.json") or name.startswith(PREFIX+"/logs/"))
                    if retain and m.size>1024**2:raise AuditError("RETAINED_FILE_LIMIT")
                    f=tar.extractfile(m);h=hashlib.sha256();n=0;small=bytearray()
                    while True:
                        if time.monotonic()>deadline:raise AuditError("AUDIT_DEADLINE")
                        b=f.read(1024**2)
                        if not b:break
                        h.update(b);n+=len(b)
                        if retain:small.extend(b)
                    if n!=m.size:raise AuditError("TAR_MEMBER_LENGTH")
                    row={"path":name,"bytes":n,"sha256":h.hexdigest(),"mode":m.mode}
                    member_chain.update((json.dumps(row,sort_keys=True,separators=(",",":"))+"\n").encode());member_count+=1
                    if retain:saved[name]=bytes(small)
                    if sum(map(len,saved.values()))>1024**2:raise AuditError("RETAINED_TOTAL_LIMIT")
                    if name.startswith(PREFIX+"/archives/"):
                        archives[name]=row
                    if name in expectedpaths:
                        role,want=expectedpaths[name]
                        if row["sha256"]!=want["sha256"] or n!=want["bytes"] or m.mode!=want["mode"]:raise AuditError("INSTALLED_TOOL_IDENTITY:"+role)
                        tools[role]=row
            while hashed.read(1024**2):pass
            if hashed.n!=package.get("archive_bytes") or hashed.h.hexdigest()!=package.get("archive_sha256"):raise AuditError("INNER_ARCHIVE_IDENTITY")
    if set(tools)!=set(expected["expected_tools"]):raise AuditError("INSTALLED_TOOL_MISSING")
    manifest=json.loads(saved[PREFIX+"/toolchain-manifest.json"])
    if manifest.get("status")!="PROVISIONED_AWAITING_ROOT_TOOLCHAIN_REVIEW":raise AuditError("MANIFEST_STATUS")
    if manifest.get("provision_recipe_sha256")!=expected["provision_recipe_sha256"]:raise AuditError("MANIFEST_RECIPE")
    archive_records=manifest["archive_records"]
    if set(archive_records)!={"rustc","cargo","rust-std","zig","cargo_lambda"}:raise AuditError("ARCHIVE_RECORD_SET")
    if set(archives)!={PREFIX+"/archives/"+role+".archive" for role in archive_records}:raise AuditError("ARCHIVE_MEMBER_SET")
    for role,want in archive_records.items():
        row=archives[PREFIX+"/archives/"+role+".archive"]
        if row["sha256"]!=want["sha256"] or row["bytes"]!=want["bytes"]:raise AuditError("EMBEDDED_ARCHIVE_IDENTITY:"+role)
        if official_pins is not None:
            official=official_pins[role]
            if row["sha256"]!=official["sha256"] or (official.get("bytes") is not None and row["bytes"]!=official["bytes"]):raise AuditError("OFFICIAL_ARCHIVE_IDENTITY:"+role)
    for role,want in expected["expected_tools"].items():
        actual=manifest["tools"][role]
        for key in ("path","bytes","sha256","version"):
            if actual[key]!=want[key]:raise AuditError("MANIFEST_TOOL:"+role+":"+key)
    return {"status":"STREAMED_TOOLCHAIN_IDENTITIES_VERIFIED_PENDING_ROOT_REVIEW","archive_sha256":package["archive_sha256"],"archive_bytes":package["archive_bytes"],"regular_member_count":member_count,"ordered_member_ledger_sha256":member_chain.hexdigest(),"member_ledger_encoding":"one canonical sorted compact JSON row plus LF in tar order; row keys path bytes sha256 mode","expanded_bytes":total,"tools":tools,"archives":archives,"package":package,"campaign_admission":False,"lambda_invoked":False},saved
def main():
    p=argparse.ArgumentParser();p.add_argument("--repo",required=True);p.add_argument("--run",type=int,required=True);p.add_argument("--artifact",type=int,required=True);p.add_argument("--expected",type=Path,required=True);p.add_argument("--recipe-review",type=Path,required=True);p.add_argument("--recipe-review-sha256",required=True);p.add_argument("--out",type=Path,required=True)
    a=p.parse_args()
    if not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+",a.repo):raise AuditError("REPO")
    if a.out.exists():raise AuditError("OUTPUT_EXISTS")
    reviewraw=a.recipe_review.read_bytes()
    if len(reviewraw)>65536 or hashlib.sha256(reviewraw).hexdigest()!=a.recipe_review_sha256:raise AuditError("RECIPE_REVIEW_SHA")
    review=json.loads(reviewraw)
    if review.get("status")!="ROOT_APPROVED_HOSTED_NATIVE_TOOLCHAIN_PROVISION":raise AuditError("RECIPE_REVIEW_STATUS")
    official=review["archive_pins"]
    if set(official)!={"rustc","cargo","rust-std","zig","cargo_lambda"}:raise AuditError("OFFICIAL_ARCHIVE_SET")
    expected=json.loads(a.expected.read_bytes())
    if expected["provision_recipe_sha256"]!=review["recipe_sha256"]:raise AuditError("EXPECTED_RECIPE_BINDING")
    meta=api_json(a.repo,"actions/artifacts/"+str(a.artifact));run=api_json(a.repo,"actions/runs/"+str(a.run))
    if meta.get("expired") or meta.get("workflow_run",{}).get("id")!=a.run or run.get("conclusion")!="success":raise AuditError("RUN_ARTIFACT_BINDING")
    url=signed_download(a.repo,a.artifact);deadline=time.monotonic()+1800
    reader=RangeReader(url,meta["size_in_bytes"],deadline);result,saved=inspect_zip(reader,expected,deadline,official)
    result.update({"recipe_review_sha256":a.recipe_review_sha256,"run_id":a.run,"artifact_id":a.artifact,"head_sha":run["head_sha"],"zip_bytes":meta["size_in_bytes"],"network_bytes":reader.network_bytes,"network_byte_accounting":"sum of full requested range lengths for all attempts; conservative payload upper bound, not wire traffic","observed_response_bytes":reader.observed_response_bytes,"range_requests":reader.requests,"expected_manifest_sha256":hashlib.sha256(a.expected.read_bytes()).hexdigest()})
    audit_bytes=(json.dumps(result,indent=2,sort_keys=True)+"\n").encode()
    if sum(map(len,saved.values()))+len(audit_bytes)>2*1024**2:raise AuditError("OUTPUT_TOTAL_LIMIT")
    a.out.mkdir(parents=True)
    for name,data in saved.items():
        dest=a.out/"selected"/name;dest.parent.mkdir(parents=True,exist_ok=True);dest.write_bytes(data)
    (a.out/"audit.json").write_bytes(audit_bytes)
    print(result["status"])
if __name__=="__main__":
    try:main()
    except Exception as e:
        # Never print URLs, tokens, request objects or exception text.
        print("artifact_stream_audit: "+(str(e) if isinstance(e,AuditError) else type(e).__name__),file=__import__("sys").stderr);raise SystemExit(2)
