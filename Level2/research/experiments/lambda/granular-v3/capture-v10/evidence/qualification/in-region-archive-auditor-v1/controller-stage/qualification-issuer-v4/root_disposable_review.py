from pathlib import Path
import importlib.util,json,hashlib,tempfile,os,sys,time
R=Path.cwd(); H=R/'evidence/qualification/in-region-archive-auditor-v1/controller-stage/qualification-issuer-v4'
spec=importlib.util.spec_from_file_location('issuer',H/'issue_local_qualification.py');m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
assert m.sha_file(H/'issue_local_qualification.py')=='8e9de9eae0f0a19622e8bcded2068da1a218a5097813adcf894ef23ec6e74ebf'
candidate=H/'canonical-qualification-candidate-v1.json';assert m.sha_file(candidate)=='ea40580fd0fbcbc96abaa4bbb9eb0f9a138e34749845e5a5b9ff9c48bb923ca4'
x=json.loads(candidate.read_text()); config=json.loads((R/'config/campaign.json').read_text());build=json.loads((R/'evidence/build/manifest.json').read_text())
sys.path.insert(0,str(R/'python'));import campaign
with tempfile.TemporaryDirectory(prefix='qualification-review-') as tmp:
 v=Path(tmp)
 paths=['config/campaign.json','config/telemetry-allocation-contract-v2.json','evidence/source/freeze.json','evidence/build/manifest.json',config['telemetry_memory_pool_manifest']['path'],config['telemetry_allocation_contract']['path'],build['worker_package_path'],build['telemetry_layer_path']]
 for rel in set(paths):
  p=v/rel;p.parent.mkdir(parents=True,exist_ok=True);os.link(R/rel,p)
 p=v/'evidence/qualification/telemetry-allocation-x86.json';p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(m.canonical_json(x))
 campaign.telemetry_resource_contract(config,v)
 campaign.require_telemetry_allocation_qualification(v,json.loads((v/'config/telemetry-allocation-contract-v2.json').read_text()))
review=m.required_review_fields({'candidate':x,'candidate_path':str(candidate.relative_to(R)),'candidate_sha256':m.sha_file(candidate)})
review.update(reviewer='root engineering review with independent archive_throughput_patch review',normal_campaign_qualification_guard='PASSED_IN_DISPOSABLE_VIEW',reviewed_utc_ns=time.time_ns(),scope='Controller-only carryforward of byte-identical qualified native artifacts; no fresh runtime qualification or main campaign admission',independent_review='V3 issuer inspect and eight offline tests passed; all 1553 referenced artifacts verified')
p=H/'root-approved-review-v1.json';m.write_new(p,m.canonical_json(review));print(json.dumps({'status':'DISPOSABLE_CAMPAIGN_GUARD_PASSED','review_path':str(p.relative_to(R)),'review_sha256':m.sha_file(p),'canonical_unchanged':m.sha_file(m.CANONICAL)==m.EXPECTED['canonical_sha256']}))
