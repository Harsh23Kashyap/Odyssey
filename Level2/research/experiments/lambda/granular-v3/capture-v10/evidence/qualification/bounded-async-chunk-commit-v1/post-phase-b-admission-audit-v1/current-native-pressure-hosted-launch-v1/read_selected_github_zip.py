"""Selected-member GitHub artifact diagnostics. Never claims full ZIP verification."""
import argparse,hashlib,io,json,subprocess,time,urllib.request,urllib.error,urllib.parse,zipfile
class Refused(Exception):pass
def need(x,c):
 if not x:raise Refused(c)
class NoRedirect(urllib.request.HTTPRedirectHandler):
 def redirect_request(self,*args,**kwargs):return None
class RangeZip(io.RawIOBase):
 def __init__(self,url,size,deadline):
  self.url=url;self.size=size;self.deadline=deadline;self.pos=0;self.network_bytes=0;self.requests=0;self.cache_start=-1;self.cache=b""
 def readable(self):return True
 def seekable(self):return True
 def tell(self):return self.pos
 def seek(self,offset,whence=0):
  pos=offset if whence==0 else self.pos+offset if whence==1 else self.size+offset
  need(0<=pos<=self.size,"SEEK_BOUNDS");self.pos=pos;return pos
 def fetch(self,start,end):
  need(time.monotonic()<self.deadline and self.requests<40,"DIAGNOSTIC_REQUEST_DEADLINE_OR_CAP")
  expected=end-start+1;need(0<expected<=1024**2 and self.network_bytes+expected<=4*1024**2,"DIAGNOSTIC_NETWORK_CAP")
  request=urllib.request.Request(self.url,headers={"Range":f"bytes={start}-{end}","Accept-Encoding":"identity"})
  self.requests+=1
  try:
   with urllib.request.urlopen(request,timeout=max(.1,min(30,self.deadline-time.monotonic()))) as response:
    need(response.status==206 and response.headers.get("Content-Range")==f"bytes {start}-{end}/{self.size}","EXACT_206_RANGE_REQUIRED")
    data=response.read(expected+1)
    self.network_bytes+=len(data);need(len(data)==expected,"RANGE_LENGTH")
    return data
  except urllib.error.HTTPError as e:raise Refused("RANGE_HTTP_"+str(e.code)) from None
  except (urllib.error.URLError,TimeoutError,OSError):raise Refused("RANGE_CONNECTION_FAILED") from None
 def read(self,n=-1):
  if n<0:n=self.size-self.pos
  n=min(n,self.size-self.pos)
  need(n<=1024**2,"SINGLE_READ_CAP")
  if n==0:return b""
  start=self.pos
  if self.cache_start<=start and start+n<=self.cache_start+len(self.cache):
   data=self.cache[start-self.cache_start:start-self.cache_start+n]
  else:
   end=min(self.size-1,max(start+n-1,start+65535))
   data=self.fetch(start,end);self.cache_start=start;self.cache=data;data=data[:n]
  self.pos+=len(data);return data
def json_api(path):
 result=subprocess.run(["gh","api",path],stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=30)
 need(result.returncode==0 and len(result.stdout)<=1024**2,"GITHUB_METADATA_FAILED")
 return json.loads(result.stdout)
def signed_url(artifact_id):
 result=subprocess.run(["gh","auth","token"],stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=15)
 need(result.returncode==0 and 0<len(result.stdout)<4096,"GITHUB_AUTH_FAILED")
 token=result.stdout.decode().strip()
 request=urllib.request.Request("https://api.github.com/repos/Harsh23Kashyap/Odyssey/actions/artifacts/"+str(artifact_id)+"/zip",headers={"Authorization":"Bearer "+token,"Accept":"application/vnd.github+json","X-GitHub-Api-Version":"2022-11-28"})
 try:
  urllib.request.build_opener(NoRedirect()).open(request,timeout=30)
 except urllib.error.HTTPError as e:
  need(e.code==302,"ARTIFACT_REDIRECT_STATUS_"+str(e.code));url=e.headers.get("Location","")
 except (urllib.error.URLError,TimeoutError,OSError):raise Refused("ARTIFACT_REDIRECT_CONNECTION") from None
 else:raise Refused("ARTIFACT_REDIRECT_REQUIRED")
 need(urllib.parse.urlsplit(url).scheme=="https","REDIRECT_HTTPS_REQUIRED")
 return url
def diagnose(run,scenario,members):
 listing=json_api("repos/Harsh23Kashyap/Odyssey/actions/runs/"+str(run)+"/artifacts")
 artifacts=[a for a in listing["artifacts"] if scenario in a["name"]]
 need(len(artifacts)==1,"EXACT_SCENARIO_ARTIFACT_REQUIRED")
 artifact=artifacts[0];need(artifact.get("expired") is False,"ARTIFACT_EXPIRED")
 reader=RangeZip(signed_url(artifact["id"]),artifact["size_in_bytes"],time.monotonic()+120)
 selected=[]
 with zipfile.ZipFile(reader) as z:
  need(len(z.infolist())<50000,"ZIP_ENTRY_CAP")
  for suffix in members:
   matches=[i for i in z.infolist() if i.filename==suffix]
   if not matches:
    selected.append({"path":suffix,"availability":"ABSENT"});continue
   need(len(matches)==1,"DUPLICATE_EXACT_MEMBER:"+suffix)
   info=matches[0];need(info.file_size<=1024**2 and info.compress_size<=1024**2 and not info.flag_bits&1,"SELECTED_MEMBER_CAP")
   data=z.read(info) # zipfile checks CRC32 after reading the complete selected member.
   selected.append({"path":info.filename,"bytes":len(data),"sha256":hashlib.sha256(data).hexdigest(),"crc32":format(info.CRC,"08x"),"crc_verified":True,"text":data.decode("utf-8",errors="replace")})
 return {"status":"SELECTED_MEMBER_DIAGNOSTIC_ONLY_NOT_FULL_ZIP_VERIFIED","whole_zip_sha256_verified":False,"run_id":run,"artifact_id":artifact["id"],"artifact_name":artifact["name"],"artifact_bytes_from_api":artifact["size_in_bytes"],"artifact_digest_from_api":artifact.get("digest"),"network_bytes":reader.network_bytes,"range_requests":reader.requests,"selected":selected}
def main():
 p=argparse.ArgumentParser();p.add_argument("--run",type=int,required=True);p.add_argument("--scenario",required=True);p.add_argument("--member",action="append",required=True);a=p.parse_args()
 try:print(json.dumps(diagnose(a.run,a.scenario,a.member),indent=2))
 except Exception as e:
  print(json.dumps({"status":"DIAGNOSTIC_REFUSED","reason":str(e) if isinstance(e,Refused) else type(e).__name__}));return 2
 return 0
if __name__=="__main__":raise SystemExit(main())
