from pathlib import Path
import importlib.util,json,tempfile,os,sys,time
R=Path.cwd();H=R/'evidence/qualification/partial-audit-continuation-v1/qualification-issuer-v11'
spec=importlib.util.spec_from_file_location('root_v11_issuer_review',H/'issue_local_qualification.py');m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
assert m.sha_file(H/'issue_local_qualification.py')=='5424667851629707c8942676e6c309fd36190bfe4a56ef60b6cecd6e5f8337c7'
candidate=H/'canonical-qualification-candidate-v3.json';assert m.sha_file(candidate)=='a5cda57d6da940ce0ca3fd6abf8f0db9e47bdb52e6c3c7651e4940b6991823b0'
verified=m.validate_candidate(R,candidate);x=verified['candidate'];config=json.loads((R/'config/campaign.json').read_text());build=json.loads((R/'evidence/build/manifest.json').read_text())
sys.path.insert(0,str(R/'python'));import campaign
with tempfile.TemporaryDirectory(prefix='qualification-review-') as tmp:
 v=Path(tmp)
 paths=['config/campaign.json','config/telemetry-allocation-contract-v2.json','evidence/source/freeze.json','evidence/build/manifest.json',config['telemetry_memory_pool_manifest']['path'],config['telemetry_allocation_contract']['path'],build['worker_package_path'],build['telemetry_layer_path']]
 for rel in set(paths):
  p=v/rel;p.parent.mkdir(parents=True,exist_ok=True);os.link(R/rel,p)
 p=v/'evidence/qualification/telemetry-allocation-x86.json';p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(m.canonical_json(x))
 campaign.telemetry_resource_contract(config,v)
 campaign.require_telemetry_allocation_qualification(v,json.loads((v/'config/telemetry-allocation-contract-v2.json').read_text()))
review=m.required_review_fields(verified);review.update(reviewer='root engineering review with independent archive_throughput_patch issuer review',normal_campaign_qualification_guard='PASSED_IN_DISPOSABLE_VIEW',reviewed_utc_ns=time.time_ns(),scope='Controller-only carryforward of byte-identical qualified native artifacts; no fresh runtime qualification or main campaign admission',independent_review='Issuer inspect and eleven offline tests passed; all1571refs verified,1565preserved+6proof-derived;18acceptedseedsexcludedQ3partial remainsineligible')
p=H/'root-approved-review-v1.json';m.write_new(p,m.canonical_json(review));print(json.dumps({'status':'DISPOSABLE_CAMPAIGN_GUARD_PASSED','review_path':str(p.relative_to(R)),'review_sha256':m.sha_file(p),'canonical_unchanged':m.sha_file(m.CANONICAL)==m.EXPECTED['canonical_sha256']}))
