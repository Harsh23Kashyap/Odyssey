from pathlib import Path
import hashlib,json,time
r=Path(__file__).resolve().parents[1];out=r/'Q/storage-preparation-root-review-v1';out.mkdir()
pins={'Q/historical-target-compression-plan-v1/plan-v1.json':'329526f18bb8a113735552755543a0c46548659d11af2e0030aa85e82bf16655','Q/historical-target-compression-plan-v1/apply_generated_cache_only_v1.py':'f4a9d5f1bd88822d0c3afb17928cecd72a12955dbab3beca3d114a639b41bcbb','Q/historical-v2-hardlink-compression-plan-v1/plan.json':'1c8dfb66102dc0e53a24f78d19c793b2e13c63e662d720fa1eceb978254e4f2f','Q/historical-v2-hardlink-compression-plan-v1/apply_groups_v1.py':'38b6ef46b631c3717c6e9df80020ec3356ddb68cd95cd9f6ae870867d9e1be2e'}
refs=[]
for rel,sha in pins.items():
 raw=(r/rel).read_bytes();assert hashlib.sha256(raw).hexdigest()==sha;refs.append({'path':rel,'bytes':len(raw),'sha256':sha})
x={'schema':'storage-preparation-root-review-v1','reviewed_utc_ns':time.time_ns(),'status':'SOURCE_REVIEWED_RUNTIME_PREFLIGHT_REQUIRED_NOT_APPLIED','inputs':refs,'review_coverage':'Both executor source files read in full; exact pinned plans and scope reviewed. Syntax checks reported separately by preparer.','decision':'Eligible for locked preflight after active campaign releases its lock; execute only if actual hash, metadata, link, open-handle and free-space guards pass.','checks':['29 generated single-link compiler-cache paths only; hardlinked historical native ELF pair excluded','Four exact historical V2 raw aliases form two groups; current sealed reserve excluded','Temporary and COW recovery bodies fully hashed before replacements','Two-alias replacement records partial progress and verifies final shared inode/nlink2','Source bytes, metadata, original names and logical evidence preserved','No dispatch-floor change, query, cloud resource, admission or attempt-budget authority'],'compression_executed':False,'campaign_admission':False,'query_invoked':False,'reserve_access':False}
p=out/'review.json'
with p.open('x') as f:json.dump(x,f,indent=2);f.write('\n')
print('Storage preparation source review recorded; runtime preflight remains required')
