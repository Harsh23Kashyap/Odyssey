"""Validate standalone synthetic T witness provenance; never a memory/Lambda claim."""
import json
SOURCE_MANIFEST='a796dff3405a03e1bb96571604716621f306135f97da89aa98d93b5a7c4b1482'
FIXED_WITNESS_REFS={'verified_result': {'path': 'evidence/qualification/local-t-wrapper-vm-v1/verified-result-r1.json', 'sha256': '725785ff43133b8f0f236164f5ee6972f4a4ede8f71ca3104d9bb23921c0fcce'}, 'vm_preparation': {'path': 'evidence/qualification/local-t-wrapper-vm-v1/guest-run-r1/preparation.json', 'sha256': '08fca0c68dbcae7ec9464db58749ee3b6531deed23a1f2f177fb9d2a5bafcc4a'}, 'wrapper_preparation': {'path': 'evidence/qualification/local-t-stream-wrapper-v3/prepared-r1/preparation.json', 'sha256': 'c5a0fb1f1900cb7f2f4dc2fb30e4fb77cf12ce5139a3d5805fc598718c8f791b'}, 'wrapper_build': {'path': 'evidence/qualification/local-t-wrapper-build-v1/build-r1/result.json', 'sha256': '09af9e8b035c1f0f88c14fb42ef908195b0fceeb318f46f681001d26c8513856'}, 'worker_source_freeze': {'path': 'evidence/qualification/output-only-deployment-v2/source-freezes/output-digest-windowed-r1/freeze.json', 'sha256': 'bc925309bb10bd913566c2ad3757680709636c2f346780847173c16cabdeb3f2'}}
BINARY='4afe5b44d4b151a1d35875ada8ad74dc1ee7bdc237b055418552f550d0e55cb3'
def need(ok,code):
 if not ok:raise ValueError(code)
def validate(root,qualification,shared_identity,bound):
 refs=qualification.get('local_t_witness_chain')
 need(isinstance(refs,dict) and set(refs)=={'verified_result','vm_preparation','wrapper_preparation','wrapper_build','worker_source_freeze'},'T_WITNESS_CHAIN_REQUIRED')
 need(refs==FIXED_WITNESS_REFS,'T_EXACT_WITNESS_REFS_CHANGED')
 docs={name:json.loads(bound(root,ref).read_bytes()) for name,ref in refs.items()}
 result=docs['verified_result'];vm=docs['vm_preparation'];prepared=docs['wrapper_preparation'];build=docs['wrapper_build'];freeze=docs['worker_source_freeze']
 need(refs['worker_source_freeze']['sha256']==shared_identity['source_freeze_sha256'] and freeze.get('source_candidate_manifest_sha256')==SOURCE_MANIFEST,'T_WITNESS_WORKER_SOURCE_CHANGED')
 need(result.get('status')=='SYNTHETIC_LOCAL_OPERATOR_CODEPATH_WITNESS_PASSED' and result.get('expected_rows')==257 and result.get('aws_calls')==0 and result.get('bootstrap_helper_memory_qualified') is False and result.get('benchmark_cell_executed') is False and result.get('tpch_scale_factor') is None,'T_WITNESS_SCOPE_INVALID')
 audit=result.get('trace_audit',{});need(audit.get('complete') is True and audit.get('errors')==[] and audit.get('unfinished_spans')==0 and audit.get('events')==445 and audit.get('identity_coverage',{}).get('complete') is True,'T_WITNESS_TRACE_INVALID')
 need(prepared.get('status')=='WRAPPER_PREPARED_NOT_BUILT' and prepared.get('source_manifest_sha256')==SOURCE_MANIFEST and prepared.get('production_source_changed') is False,'T_WRAPPER_SOURCE_CHANGED')
 need(build.get('status')=='BUILD_EXITED' and build.get('returncode')==0 and build.get('binary',{}).get('sha256')==BINARY and build.get('qualification_claim') is False and build.get('aws_calls')==0,'T_WRAPPER_BUILD_INVALID')
 need(vm.get('status')=='PREPARED_NOT_LAUNCHED' and vm.get('scope')=='SYNTHETIC_LOCAL_OPERATOR_CODEPATH_WITNESS' and vm.get('binary_sha256')==BINARY and vm.get('aws_calls')==0 and vm.get('production_bootstrap_helper_qualification') is False,'T_VM_BINARY_SCOPE_INVALID')
 need(vm.get('reference_sha256')==result.get('reference_sha256'),'T_WITNESS_REFERENCE_CHANGED')
 need(qualification.get('scope')=='LOCAL_FUNCTIONAL_W_AND_SYNTHETIC_T01_SHARED_SOURCE_ONLY' and qualification.get('bootstrap_helper_memory_qualified') is False,'T_QUALIFICATION_SCOPE_OVERCLAIM')
 return list(refs.values())
