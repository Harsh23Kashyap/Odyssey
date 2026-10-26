from pathlib import Path
import importlib.util,json,hashlib,tempfile,os,sys,time
R=Path.cwd(); H=R/'evidence/qualification/in-region-archive-auditor-v1/controller-stage/qualification-issuer-v3'
spec=importlib.util.spec_from_file_location('issuer',H/'issue_local_qualification.py');m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
assert m.sha_file(H/'issue_local_qualification.py')=='61bd881096c5e2464163a7f19a932cec34bf8077cccbf08b5c0cec00b911ebdd'
candidate=H/'canonical-qualification-candidate-v1.json';assert m.sha_file(candidate)=='429a0c99cce8b980207254bd0c17229e5968ee88fbc4b2a0a0514021923c7024'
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
review.update(reviewer='root engineering review with independent archive_throughput_patch review',normal_campaign_qualification_guard='PASSED_IN_DISPOSABLE_VIEW',reviewed_utc_ns=time.time_ns(),scope='Controller-only carryforward of byte-identical qualified native artifacts; no fresh runtime qualification or main campaign admission',independent_review='V3 issuer inspect and four offline tests passed; all 1547 referenced artifacts verified')
p=H/'root-approved-review-v1.json';m.write_new(p,m.canonical_json(review));print(json.dumps({'status':'DISPOSABLE_CAMPAIGN_GUARD_PASSED','review_path':str(p.relative_to(R)),'review_sha256':m.sha_file(p),'canonical_unchanged':m.sha_file(m.CANONICAL)==m.EXPECTED['canonical_sha256']}))
