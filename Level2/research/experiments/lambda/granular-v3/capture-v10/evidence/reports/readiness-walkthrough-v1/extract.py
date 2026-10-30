"""Extract one accepted original-generation readiness example; never fit or invoke."""
import hashlib,json
from pathlib import Path
ATTEMPT='ca3e2071-96fa-4d68-9bf5-aaad24b52b2e'
def sha(b):return hashlib.sha256(b).hexdigest()
def main():
 root=Path.cwd(); side=json.loads((root/'python/archive_auditor_binding.json').read_bytes());ref=side['compatibility'];p=root/ref['receipt_path'];data=p.read_bytes();assert sha(data)==ref['receipt_sha256'];receipt=json.loads(data);assert ATTEMPT in receipt['accepted_readiness_attempt_ids']
 ledger=root/'evidence/raw/readiness.jsonl';matches=[]
 for raw in ledger.open('rb'):
  row=json.loads(raw)
  if row.get('record_type')=='OUTCOME' and row.get('attempt_id')==ATTEMPT:matches.append((raw,row))
 assert len(matches)==1;raw,row=matches[0];o=row['observation'];assert row['qualification']['benchmark_eligible'] and o['query_success'] and o['correctness_success'];assert row['cell_id']=='Q9-sf10-m10240-n2'
 stages=o['model_stages_ns'];assert sum(v for k,v in stages.items() if k!='handler_ns')==stages['handler_ns'];assert stages['handler_ns']==o['stages_ns']['handler_ns']+stages['finalization_suffix_ns']
 node=next(n for n in o['operator_metrics'] if n['node_id']==13);assert node['name']=='HashJoinExec'
 metrics=[m for m in node['metrics'] if m.get('native_name') in ('build_time','build_input_rows','build_mem_used')]
 value={'scope':'ONE_ACCEPTED_READINESS_INVOCATION_NOT_DISCOVERY_OR_MODEL_OUTPUT','attempt_id':ATTEMPT,'cell_id':row['cell_id'],'request_id':o['request_id'],'record_sha256':sha(raw),'ledger':'evidence/raw/readiness.jsonl','original_compatibility_receipt':{'path':ref['receipt_path'],'sha256':sha(data)},'timing_contract':o['application_timing_contract'],'model_target_boundary':o['model_target_boundary'],'broad_stages_ns':stages,'pre_finalization_handler_ns':o['stages_ns']['handler_ns'],'join_node':{'node_id':13,'name':node['name'],'metrics':metrics},'semantics':'Outer model stages partition this one application future. Native join partition work may overlap and is not added to query wall time. Actual times are outcomes, not pre-execution predictors. No coefficient or causal generalization is inferred.'}
 out=root/'evidence/reports/readiness-walkthrough-v1/example.json'
 with out.open('x') as f:json.dump(value,f,indent=2,sort_keys=True);f.write('\n')
 print(json.dumps({'status':'EXTRACTED_AND_BOUND','output':str(out.relative_to(root)),'sha256':sha(out.read_bytes()),'aws_calls':0,'query_invocations':0}))
if __name__=='__main__':main()
