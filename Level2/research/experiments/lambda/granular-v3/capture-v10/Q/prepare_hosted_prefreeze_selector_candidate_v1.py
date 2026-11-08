"""Select the current exact root-reviewed prefreeze plan without changing native verification."""
import hashlib,json
from pathlib import Path
r=Path(__file__).resolve().parents[1];out=r/'Q/runtime99-cohort-observer-transition-v1/hosted-prefreeze-candidate-v1';assert not out.exists()
rel='python/hosted_native_adoption/hosted_native_adoption_candidate.py';raw=(r/rel).read_bytes();before=hashlib.sha256(raw).hexdigest();assert before=='79fbc345761a4c658ecf8eb2fc4ae6e0776960ccc50318cd692200c7e2159808'
a=b'controller-runtime99-bridge-candidate-v1/prefreeze-source-root-review-v1.json';z=b'controller-runtime99-cohort-observer-v1/prefreeze-source-root-review-v1.json';assert raw.count(a)==1;new=raw.replace(a,z);sha=hashlib.sha256(new).hexdigest()
c=(r/'python/campaign.py').read_bytes();assert c.count(before.encode())==1;newc=c.replace(before.encode(),sha.encode());rows=[]
for path,old,body in ((rel,raw,new),('python/campaign.py',c,newc)):
 p=out/'staged'/path;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(body);compile(body,str(p),'exec');rows.append({'path':path,'before':{'bytes':len(old),'sha256':hashlib.sha256(old).hexdigest()},'after':{'bytes':len(body),'sha256':hashlib.sha256(body).hexdigest()},'candidate_path':str(p.relative_to(r))})
v={'status':'EXACT_CURRENT_PREFREEZE_SELECTOR_CANDIDATE_NOT_INSTALLED','changes':rows,'native_validation_function_bodies_unchanged':True,'historical_review_modified':False,'canonical_changed':False,'campaign_admission':False,'deployment_authorized':False};(out/'manifest.json').write_text(json.dumps(v,sort_keys=True,indent=2)+'\n');print(json.dumps(v))
