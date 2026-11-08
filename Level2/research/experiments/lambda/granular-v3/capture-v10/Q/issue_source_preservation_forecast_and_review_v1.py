"""Review the exact five-object, bounded source-only preservation operation."""
import hashlib,importlib.util,json,sys,uuid
from pathlib import Path
r=Path(__file__).resolve().parents[1];sys.path.insert(0,str(r/'python'))
from actions import atomic_create_json,campaign_lock
b=r/'Q/runtime99-cohort-observer-transition-v1/source-package-v1';p=b/'preserve_runtime99_source_package_v9_candidate.py';spec=importlib.util.spec_from_file_location('reviewed_v9_preservation',p);m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
local=m.verify_local_package(r);assert local['archive_ref']['sha256']=='fc16050b41bc298be91636ca61dcdba38094d8b90e1c3394a0f553855030e8cb' and local['member_count']==99
rows=[]
for rel,cap in ((m.ARCHIVE_REL,m.MAX_ARCHIVE),(m.MANIFEST_REL,m.MAX_JSON),(m.AUDIT_REL,m.MAX_JSON),(m.DESCRIPTOR_REL,m.MAX_JSON),(m.UPLOADER_REL,m.MAX_UPLOADER)):
 ref,raw=m.ref(r,rel,cap);rows.append({**ref,'object_name':Path(rel).name})
total=sum(x['bytes'] for x in rows);assert total<=m.MAX_TOTAL_BYTES
pricing={'schema':'configured-s3-pricing-assumptions-v1','version':'root-configured-conservative-2026-11-08-v1','currency':'USD','basis':'configured-estimate-not-live-quote','storage_period_days':30,'put_usd_per_1000':0.005,'get_usd_per_1000':0.0004,'storage_usd_per_gib_month':0.023,'egress_usd_per_gib_assumption':0.09,'egress_free_allowance_assumed_bytes':0}
est=(5*pricing['put_usd_per_1000']+5*pricing['get_usd_per_1000'])/1000+(total/(1024**3))*(pricing['storage_period_days']/30)*pricing['storage_usd_per_gib_month'];egress=(total/(1024**3))*pricing['egress_usd_per_gib_assumption']
cost={'schema':'runtime99-source-package-v9-preservation-cost-forecast-v1','schema_version':1,'campaign_id':m.CAMPAIGN,'status':'BOUNDED_FIVE_OBJECT_PRESERVATION_COST_FORECAST','currency':'USD','object_count':5,'max_archive_bytes':m.MAX_ARCHIVE,'max_total_object_bytes':m.MAX_TOTAL_BYTES,'max_estimated_cost_usd':0.1,'pricing_assumptions':pricing,'planned_objects':rows,'total_object_bytes':total,'request_counts':{'conditional_put_attempts':5,'full_get_attempts':5},'caller_identity_requests':1,'estimated_cost_usd':est,'estimated_cost_scope':'S3 PUT/GET requests and first30days storage under configured assumptions, excluding egress subtotal below','estimated_egress_cost_usd_assuming_no_free_allowance':egress,'estimated_total_including_egress_usd':est+egress,'excluded_costs':['taxes','actual free-tier and account discount adjustments','local compute and internet provider charges','storage after first30days'],'source_freeze_sha256':local['source_freeze_sha256'],'build_manifest_sha256':local['build_manifest_sha256'],'cloud_calls_performed':False}
review={'schema':'runtime99-source-package-v9-s3-preservation-review-v1','status':'ROOT_APPROVED_RUNTIME99_V9_SOURCE_PACKAGE_S3_PRESERVATION_ONLY','campaign_id':m.CAMPAIGN,'reviewed_by':'root','profile':m.PROFILE,'region':m.REGION,'bucket':m.BUCKET,'account':m.ACCOUNT,'principal_arn':m.ARN,'package_input_manifest_ref':local['input_manifest_ref'],'descriptor_ref':local['descriptor_ref'],'uploader_ref':rows[-1].copy(),'max_objects':5,'max_script_seconds':3600,'max_archive_bytes':m.MAX_ARCHIVE,'max_total_bytes':m.MAX_TOTAL_BYTES,'max_raw_bytes':m.MAX_RAW_BYTES,'max_member_count':99,'max_member_bytes':m.MAX_MEMBER_BYTES,'key_prefix':f"{m.KEY_ROOT}/{local['archive_ref']['sha256']}/",'key_suffix_uuid':str(uuid.uuid4()),'approved_object_refs':rows}
review['uploader_ref'].pop('object_name')
for flag in m.FALSE_FLAGS:review[flag]=False
review['reserve_opened']=False
with campaign_lock(r):
 cp=b/'cost-forecast-v1.json';atomic_create_json(cp,cost);review['cost_forecast_ref']=m.ref(r,str(cp.relative_to(r)),m.MAX_JSON)[0];rp=r/m.REVIEW_REL;atomic_create_json(rp,review)
 expected=m.sha(rp.read_bytes());checked,_,planned=m.review_plan(r,local,expected);assert len(planned)==5
 print(json.dumps({'status':review['status'],'review_sha256':expected,'total_object_bytes':total,'estimated_requests_and30day_storage_usd':est,'estimated_total_with_conservative_egress_usd':est+egress,'actual_cloud_calls':0}))
