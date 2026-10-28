from pathlib import Path
import copy,hashlib,importlib.util,json,sys,tempfile,unittest,uuid
HERE=Path(__file__).resolve().parent;ROOT=HERE.parents[2];sys.path.insert(0,str(ROOT/'python'));sys.path.insert(0,str(HERE));sys.path.insert(0,str(HERE.with_name('measurement-fault-context-v1')))
import qualification,controller,archive_auditor_session as client,fault_contract
import fault_case_protocol as protocol
class Protocol(unittest.TestCase):
 def fixture(self,root,case,identity=True,query=None):
  cell={'query':'Q6','scale_factor':1,'memory_mb':10240,'target_partitions':1,'cell_id':'FAULT-'+case+'-n1','fault_case':case};aid=str(uuid.uuid4());sid=str(uuid.uuid4());req={'campaign_id':'fixture','block':'faults','attempt_id':aid,'cell_id':cell['cell_id'],'fault_case':case,'spec':{k:cell[k]for k in ('query','scale_factor','memory_mb','target_partitions')},'expected_identities':{'build':'a'*64,'reference':'b'*64},'artifact_prefix':'fixture/faults/'+aid,'artifact_bucket':'bucket','mode':'capture_only','trace_enabled':True};success=(case in protocol.PARTIAL or case=='incorrect_reference') if query is None else query
  stages={k:1 for k in ('fetch_ns','input_verify_ns','table_register_ns','planning_ns','query_collect_ns','result_validate_ns','cleanup_ns')};stages['handler_ns']=7;coverage={'complete':identity,'errors':[] if identity else ['PAGE_METADATA_MISSING_OR_DUPLICATED']};obs={k:copy.deepcopy(req[k])for k in ('campaign_id','block','attempt_id','cell_id','fault_case','spec')};obs.update(schema_version=3,identities=copy.deepcopy(req['expected_identities']),original_identities=copy.deepcopy(req['expected_identities']),request_id='worker',query_success=success,correctness_success=success and case!='incorrect_reference',trace_complete=case not in protocol.PARTIAL,cleanup_success=True,stages_ns=stages,outer_stage_names=[k for k in stages if k!='handler_ns'],boundary={'handler':'application_handler_prefix_v3'},feature_snapshots={'postplan':{'plan_sha256':'c'*64,'physical_plan':'fixture'}},trace_identity_coverage=coverage)
  if case=='reference_hash_mismatch':obs['identities']['reference']='0'*64
  stage={'checksum_mismatch':'input_verify','input_corruption':'input_verify','storage_guard':'setup','missing_object':'s3_transfer','reference_hash_mismatch':'reference_load'}
  if case in stage:obs['failure']={'stage':stage[case],'message':'checksum storage reference hash mismatch'}
  if case in protocol.PARTIAL:obs['trace_index']={'failure_reasons':['TRACE_CAP' if case=='trace_cap' else 'SINK_FAILED']}
  platform={'request_id':'worker','join_complete':True,'memory_mb':10240};q=qualification.qualify(req,obs,platform,archive_complete=True)
  if success and not identity:q['qualification_errors'].append('TRACE_IDENTITY_COVERAGE_INVALID')
  q['benchmark_eligible']=False;out={'record_type':'OUTCOME','block':'faults','attempt_id':aid,'cell_id':cell['cell_id'],'observation':obs,'qualification':q,'platform':platform,'fault_validation':controller.validate_fault_outcome(case,obs)}
  binding={'code_sha256':'code','source_sha256':'source','trace_reader_sha256':'reader','function_arn':'arn:fixture','version':'1'};ref={'bucket':'bucket','key':req['artifact_prefix']+'/observation.json','sha256':hashlib.sha256(b'X').hexdigest(),'bytes':1};manifest={k:req[k] for k in ('campaign_id','block','cell_id','attempt_id','artifact_prefix')};manifest.update(bucket='bucket',expected_request_id='worker',expected_source_identities=obs['identities'],audit_mode='ANALYSIS',observation=ref,chunks=[]);mh=client.sha256_bytes(client.canonical_bytes(manifest));partial=case in protocol.PARTIAL
  result={'schema_version':1,'session_id':sid,'job_number':0,'mode':'ANALYSIS','status':'VERIFIED_BYTES_TRACE_INCOMPLETE'if partial else'VERIFIED','original_query_request_id':'worker','audit_request_id':'auditor','audit':{'attempt':{k:manifest[k]for k in ('campaign_id','block','cell_id','attempt_id')},'artifact_prefix':req['artifact_prefix'],'manifest_sha256':mh,'auditor_code_sha256':'code','auditor_source_sha256':'source','trace_reader_sha256':'reader','trace_integrity_status':'INCOMPLETE'if partial else'COMPLETE','trace_audit':{'complete':not partial,'identity_coverage':coverage},'byte_verification_complete':True,'objects':[{**ref,'verification':'DOWNLOADED_FULL_OBJECT_SHA256'}],'object_count':1,'expected_object_count':1,'expected_total_bytes':1,'total_bytes_full_get_verified':1}}
  objects=[]
  for role,value in (('job0',{'schema_version':1,'session_id':sid,'job_number':0,'mode':'ANALYSIS','manifest':manifest}),('result0',result)):
   p=root/(role+'.json');p.write_bytes((json.dumps(value,sort_keys=True,separators=(',',':'))+'\n').encode());objects.append({'session_id':sid,'role':role,'path':p.name,'sha256':hashlib.sha256(p.read_bytes()).hexdigest(),'bytes':p.stat().st_size,'verification':'DOWNLOADED_FULL_OBJECT_SHA256'})
  report={'status':'FAULT_AVAILABLE_EVIDENCE_FULLGET_VERIFIED','query_ids':[aid],'objects':objects};return cell,req,out,report,binding
 def classify(self,root,args):
  cell,req,out,report,binding=args;return protocol.classify(cell['fault_case'],cell,req,out,controller.validate_fault_outcome,qualification.qualify,fault_contract.classify,report,root,binding,client)
 def test_all_eight_cases_recompute_native_qualification_and_predicate(self):
  for case in protocol.CASES:
   with self.subTest(case=case),tempfile.TemporaryDirectory() as d:
    root=Path(d);args=self.fixture(root,case);verdict=self.classify(root,args);self.assertEqual(verdict['selected_exact_errors'],['PROVENANCE_REFERENCE']if case=='reference_hash_mismatch'else[]);self.assertFalse(verdict['benchmark_sample'])
 def test_partial_selector_truth_table_from_independent_proof_not_error_membership(self):
  for case in protocol.PARTIAL:
   for query,identity in ((True,True),(True,False),(False,True),(False,False)):
    with self.subTest(case=case,query=query,identity=identity),tempfile.TemporaryDirectory() as d:
     root=Path(d);args=self.fixture(root,case,identity,query);verdict=self.classify(root,args);self.assertEqual(verdict['selected_exact_errors'],['TRACE_IDENTITY_COVERAGE_INVALID']if query and not identity else[])
 def test_unknown_extra_errors_or_provenance_failure_do_not_become_allowed(self):
  for mutation in ('extra','identity','predicate'):
   with tempfile.TemporaryDirectory() as d:
    root=Path(d);args=self.fixture(root,'trace_cap',False)
    if mutation=='extra':args[2]['qualification']['qualification_errors'].append('HELPER_RAW_RETENTION_INVALID')
    elif mutation=='identity':args[2]['observation']['original_identities']={'build':'foreign'}
    else:args[2]['fault_validation']['passed']=False
    with self.assertRaises((ValueError,fault_contract.FaultGuardError)):self.classify(root,args)
 def test_notrun_missing_identity_and_mutated_proof_are_rejected(self):
  obs={'query_success':True,'trace_identity_coverage':{'complete':False}}
  for proof in (None,{}, {'byte_verification_complete':True,'trace_integrity_status':'NOT_RUN'}, {'byte_verification_complete':True,'trace_integrity_status':'INCOMPLETE','trace_audit':{'complete':False}}):
   with self.assertRaises(ValueError):protocol.errors_for('trace_cap',obs,proof)
  with tempfile.TemporaryDirectory() as d:
   root=Path(d);args=self.fixture(root,'collector_sink_failure');(root/'result0.json').write_bytes(b'changed')
   with self.assertRaisesRegex(ValueError,'FULL_GET_PROOF_BYTES_CHANGED'):self.classify(root,args)
 def test_candidate_moves_selection_after_proof_and_policy_is_exact_eight(self):
  source=(HERE/'candidate/fault_supervisor.py').read_text();self.assertLess(source.index('proof=audit('),source.index('verdict=protocol_classify('));self.assertIn("value.get('allowed_qualification_errors')==POLICY",source);self.assertEqual(set(protocol.POLICY),set(controller.FAULT_CASES))
 def test_candidate_baseline_requires_exact_source_policy_no_broader_allowlist(self):
  spec=importlib.util.spec_from_file_location('fault_protocol_candidate',HERE/'candidate/fault_supervisor.py');candidate=importlib.util.module_from_spec(spec);spec.loader.exec_module(candidate)
  value=json.loads((HERE.with_name('measurement-fault-context-v1')/'baseline.pending.json').read_bytes());value.update(status='ROOT_REVIEWED_FAULT_BASELINE',reviewer='synthetic',pins={'fixture':'f'},counters={k:0 for k in ('global_dispatches','shared_fault_dispatches','fault_dispatches','fault_outcomes','analysis_dispatches','analysis_outcomes')},required_gates=sorted(candidate.REQUIRED_GATES),allowed_qualification_errors=copy.deepcopy(protocol.POLICY));candidate.baseline(value)
  for mutated in ([],['TRACE_IDENTITY_COVERAGE_INVALID'],{'selector':'FROM_OBSERVED_ERROR_LIST'}):
   bad=copy.deepcopy(value);bad['allowed_qualification_errors']['trace_cap']=mutated
   with self.assertRaisesRegex(Exception,'SOURCE_PROTOCOL_PENDING'):candidate.baseline(bad)
if __name__=='__main__':unittest.main()
