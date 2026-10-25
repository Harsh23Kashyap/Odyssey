"""Preserve new pinned AL2023 diagnostic inputs with conditional PUT/full GET."""
from pathlib import Path
import hashlib,json,tempfile,importlib.util
R=Path('.').resolve();H=Path(__file__).resolve().parent
PINS={'provided-al2023-linux-amd64-v1':('36074d65f9fc0e374385509d21ec732c3f56fe08aa38de5943e313ba32faf091',120753664),'python312-linux-amd64-v1':('b44a0295aae451e156a579dfe2d695d8294baa0582df8ab81f124be965221b57',531168256)}
def sha(p):
 h=hashlib.sha256()
 with p.open('rb') as f:
  for b in iter(lambda:f.read(1048576),b''):h.update(b)
 return h.hexdigest()
files=[]
for stem,(digest,size) in PINS.items():
 p=H/'images'/(stem+'.tar');rec=H/'images'/(stem+'-recovery.json');d=json.loads(rec.read_text())
 assert sha(p)==digest and p.stat().st_size==size and d['verification']['archive_sha256']==digest and d['status']=='VERIFIED_DAEMONLESS_PINNED_IMAGE_ARCHIVE'
 files.extend([p,rec])
p=R/'evidence/qualification/memory-probe/full-bootstrap-sf1-q9-v2b/archive-v1/archive-q9-v2b-success.py';assert sha(p)=='8efa3d88f4e608eeb7e8b147ffc9e7ffda11778e5eece713baf6b0f7ff4ba578'
s=importlib.util.spec_from_file_location('verified_s3',p);u=importlib.util.module_from_spec(s);s.loader.exec_module(u)
assert (u.OWNER,u.BUCKET,u.REGION,u.PROFILE)==('356764711652','harsh-lambda-full-v1-356764711652','us-west-1','edinburgh-shyam')
assert u.aws(['sts','get-caller-identity'])['Account']==u.OWNER
out=H/'image-archive-remote-verification-v1.json';assert not out.exists()
with tempfile.TemporaryDirectory(prefix='al2023-fullget-') as tmp:
 refs=[]
 for p in files:
  key='campaigns/lambda-granular-v3-capture-r10/qualification/al2023-diagnostic-images/'+sha(p)+'/'+p.name
  refs.append(u.put_get(p,key,sha(p),p.stat().st_size,Path(tmp)))
 with out.open('x') as f:json.dump({'status':'PINNED_IMAGE_INPUTS_FULL_GET_VERIFIED','objects':refs,'runtime_qualified':False,'main_campaign_admitted':False,'scope':'Diagnostic input archive identity only; no runtime or AWS benchmark success'},f,indent=2);f.write('\n')
print(json.dumps({'status':'PINNED_IMAGE_INPUTS_FULL_GET_VERIFIED','objects':len(refs)}))
