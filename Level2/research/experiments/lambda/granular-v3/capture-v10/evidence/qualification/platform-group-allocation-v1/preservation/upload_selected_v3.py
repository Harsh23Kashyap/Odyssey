"""Preserve reviewed selected qualification bytes with conditional S3 PUT/full GET."""
from pathlib import Path,PurePosixPath
import hashlib,json,tarfile,tempfile,importlib.util
R=Path('.').resolve();H=Path(__file__).resolve().parent;P=H/'selected-components-v3'
PK='58fd71d81e658f52c4e72ed4ebece0bf12765aa242ddf91cb022bf2df31eb4e5';IX='a604c5d4bf7a16789bde05c5d57089d7e79f5dc44bcce7d1cde5db677d074965'
def sha(p):
 h=hashlib.sha256()
 with p.open('rb') as f:
  for b in iter(lambda:f.read(1024*1024),b''):h.update(b)
 return h.hexdigest()
archive=P/'selected-component-readiness-evidence.tar.gz';index=P/'selection-index.json'
assert sha(archive)==PK and archive.stat().st_size==118489927 and sha(index)==IX
assert not (P/'upload-receipt.json').exists() and not (P/'upload-verification.json').exists()
m=json.loads(index.read_text());assert m['main_campaign_admitted'] is False and m['full_campaign_closure_claimed'] is False
rows={r['path']:r for r in m['files']};seen=set()
with tarfile.open(archive) as t:
 for x in t:
  p=PurePosixPath(x.name);assert x.isfile() and not p.is_absolute() and '..' not in p.parts and x.name in rows and x.name not in seen
  h=hashlib.sha256();count=0
  with t.extractfile(x) as f:
   for b in iter(lambda:f.read(1024*1024),b''):h.update(b);count+=len(b)
  assert count==rows[x.name]['bytes'] and h.hexdigest()==rows[x.name]['sha256'];seen.add(x.name)
assert seen==set(rows) and len(seen)==113
utility=R/'evidence/qualification/memory-probe/full-bootstrap-sf1-q9-v2b/archive-v1/archive-q9-v2b-success.py';assert sha(utility)=='8efa3d88f4e608eeb7e8b147ffc9e7ffda11778e5eece713baf6b0f7ff4ba578'
spec=importlib.util.spec_from_file_location('reviewed_s3_put_get',utility);u=importlib.util.module_from_spec(spec);spec.loader.exec_module(u)
assert (u.OWNER,u.BUCKET,u.REGION,u.PROFILE)==('356764711652','harsh-lambda-full-v1-356764711652','us-west-1','edinburgh-shyam')
assert u.aws(['sts','get-caller-identity'])['Account']==u.OWNER
prefix='campaigns/lambda-granular-v3-capture-r10/qualification/current-runtime-8b178c97/selected-components-v3/'+PK
with tempfile.TemporaryDirectory(prefix='qualified-selected-fullget-') as temp:
 refs=[]
 for p,key in [(archive,'packet.tar.gz'),(index,'selection-index.json'),(P/'preservation-verification.json','local-verification.json')]:
  refs.append(u.put_get(p,prefix+'/'+key,sha(p),p.stat().st_size,Path(temp)))
 receipt={'status':'SELECTED_COMPONENT_PACKET_FULL_GET_VERIFIED','scope':'Selected local qualification evidence, not full source/campaign closure, main admission, or AWS benchmark success','members_verified':113,'canonical_local_readiness_sha256':'2b2261bb94cb8476c89b5c1a1f9f8b2cdaa0adac77c8fa25b5154845bbd1c1e9','objects':refs,'full_campaign_closure_claimed':False,'main_campaign_admitted':False}
 p=P/'upload-receipt.json'
 with p.open('x') as f:json.dump(receipt,f,indent=2,sort_keys=True);f.write('\n')
 verification=u.put_get(p,prefix+'/upload-receipt.json',sha(p),p.stat().st_size,Path(temp))
 with (P/'upload-verification.json').open('x') as f:json.dump({'status':'PACKET_AND_RECEIPT_FULL_GET_VERIFIED','receipt':verification},f,indent=2);f.write('\n')
print(json.dumps({'status':'PACKET_AND_RECEIPT_FULL_GET_VERIFIED','packet_sha256':PK,'expanded_members':113,'bucket':u.BUCKET,'prefix':prefix}))
