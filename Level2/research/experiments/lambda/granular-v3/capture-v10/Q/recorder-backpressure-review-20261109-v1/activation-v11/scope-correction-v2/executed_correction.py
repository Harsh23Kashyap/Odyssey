from pathlib import Path
import hashlib,json,datetime,re,os
r=Path('/Users/harshkashyap/Projects/Research/University of Edinburgh/Level2/research/experiments/lambda/granular-v3/capture-v10/Q/recorder-backpressure-review-20261109-v1');out=r/'activation-v11/scope-correction-v2';out.mkdir(exist_ok=False)
now=lambda:datetime.datetime.now(datetime.timezone.utc).isoformat()
(out/'STARTED.json').write_text(json.dumps({'started_utc':now(),'purpose':'Correct impossible staged unique-path cardinality; preserve original draft; no installed changes'},indent=2)+'\n')
p=r/'staged/python/current_native_qualification_transition.py';old=p.read_bytes();(out/'gate-before.py').write_bytes(old)
s=old.decode();assert s.count('len(set(paths)) == 31')==1;s=s.replace('len(set(paths)) == 31','len(set(paths)) == 33')
n,count=re.subn(r'(?m)^RUNTIME99_SOURCE_AUTHORITY_SHA256=(?:None|"[0-9a-f]{64}")$','RUNTIME99_SOURCE_AUTHORITY_SHA256=None',s);assert count==1
h=hashlib.sha256(n.encode()).hexdigest();s=re.sub(r'(?m)^RUNTIME99_SOURCE_AUTHORITY_SHA256=(?:None|"[0-9a-f]{64}")$','RUNTIME99_SOURCE_AUTHORITY_SHA256="'+h+'"',s)
p.write_text(s);compile(s,str(p),'exec')
assert 'len(paths) == 33 and len(set(paths)) == 33' in s
(out/'result.json').write_text(json.dumps({'status':'STAGED_FINAL_CONTRACT_CARDINALITY_CORRECTED_NOT_INSTALLED','finished_utc':now(),'before_sha256':hashlib.sha256(old).hexdigest(),'after_sha256':hashlib.sha256(p.read_bytes()).hexdigest(),'normalized_authority_sha256':h,'allowed_paths':33,'expected_unique_paths':33,'installed_source_changed':False,'query_invoked':False,'supersedes_staged_gate_only':True},indent=2)+'\n')
print((out/'result.json').read_text())
