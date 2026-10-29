"""Root review of actual local Linux fixture evidence; no AWS or admission."""
from pathlib import Path
import hashlib,json,time
R=Path.cwd(); E=R/'evidence/qualification/output-linux-renewal-safeids-v1/guest-output-r1';D=E/'result'
def sha(p):
 h=hashlib.sha256()
 with p.open('rb') as f:
  for b in iter(lambda:f.read(1048576),b''):h.update(b)
 return h.hexdigest()
def require(v,m):
 if not v:raise ValueError(m)
s=json.loads((D/'summary.json').read_bytes());b=json.loads((D/'run-plan-binding.json').read_bytes())
require(s['status']=='SUCCESS' and s['positive_cases']==6 and s['negative_cases']==5 and s['invocations']==11,'CASE_SUMMARY')
require(s['same_worker_process'] and s['same_helper_process'] and s['telemetry_event_count']==22,'PROCESS_OR_TELEMETRY')
require(not s['lambda_memory_qualification'] and not s['performance_claim'] and s['deployed_execution']=='NOT_EXERCISED','SCOPE')
require((E/'guest-exit-code.txt').read_text().strip()=='0','GUEST_FAILED')
seen=set()
for line in (E/'artifact-hashes.tsv').read_text().splitlines():
 digest,rel=line.split('  ',1);rel=rel.removeprefix('./');p=E/rel
 require(not Path(rel).is_absolute() and '..' not in Path(rel).parts and rel not in seen,'UNSAFE_OR_DUPLICATE_ARTIFACT')
 for x in [p,*list(p.parents)[:len(Path(rel).parts)-1]]:require(not x.is_symlink(),'SYMLINK')
 require(p.is_file() and sha(p)==digest,'ARTIFACT_HASH:'+rel);seen.add(rel)
require({'result/summary.json','result/run-plan-binding.json'}<=seen,'MISSING_CORE_PROOF')
pos=list(D.glob('linux-fixture-request-*.response.json'));neg=list(D.glob('linux-negative-*.response.json'))
require(len(pos)==6 and len(neg)==5,'RESPONSE_COUNTS')
for p in pos:
 v=json.loads(p.read_bytes());require(v['query_success'] and v['correctness_success'] and v['trace_complete'],'POSITIVE:'+p.name)
for p in neg:
 v=json.loads(p.read_bytes())
 if p.name=='linux-negative-corrupt-full-get.response.json':require(v['query_success'] is False and v['correctness_success'] is False,'CHECKSUM_NEGATIVE')
 else:
  expected={'bad-rows':'OUTPUT_FIXTURE_CELL_OR_BUCKET_MISMATCH','bad-schema':'OUTPUT_FIXTURE_DESCRIPTOR_MISMATCH:schema','bad-bytes':'OUTPUT_FIXTURE_DESCRIPTOR_MISMATCH:bytes','bad-digest':'OUTPUT_FIXTURE_DESCRIPTOR_MISMATCH:logical_digest'}
  key=p.name.removeprefix('linux-negative-').removesuffix('.response.json');require(v.get('errorMessage')==expected[key],'DESCRIPTOR_NEGATIVE:'+key)
review={'status':'OUTPUT_ROLE_LOCAL_LINUX_REVIEW_PASSED','reviewed_unix_ns':time.time_ns(),'summary_sha256':sha(D/'summary.json'),'run_plan_binding_sha256':sha(D/'run-plan-binding.json'),'source_freeze_sha256':'bc925309bb10bd913566c2ad3757680709636c2f346780847173c16cabdeb3f2','package_sha256':'5ac139394f1b9bca82da89759e46d72b2395c49f6a2fc0088ae05e6dacc67e8b','worker_elf_sha256':'77c88b976c0a032bb0cc7386863eb18ac4a33b9ca18f08bb80f94b9791f65564','deployed_execution':'NOT_EXERCISED','artifact_hash_list_sha256':sha(E/'artifact-hashes.tsv'),'verified_artifact_count':len(seen),'positive_responses':6,'negative_responses':5,'main_campaign_admitted':False,'lambda_invocations':0,'review_script_sha256':sha(Path(__file__))}
p=R/'evidence/qualification/output-linux-renewal-safeids-v1/root-linux-result-review.json'
with p.open('x') as f:json.dump(review,f,sort_keys=True,indent=2);f.write('\n')
print(json.dumps(review,sort_keys=True))
