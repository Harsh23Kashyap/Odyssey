import copy,importlib.util,json,sys,unittest
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];CASE=ROOT/'Q/output-only-qualification-contract-v1'
sys.path.insert(0,str(ROOT/'python'))
import qualification as original
candidate=original
class OutputOnlyContractTests(unittest.TestCase):
 def setUp(self):
  self.request=json.loads((CASE/'preserved-attempt/request.json').read_bytes())
  self.record=json.loads((CASE/'original-outcome.jsonl').read_bytes())
  self.original_request=copy.deepcopy(self.request)
  self.original_observation=copy.deepcopy(self.record['observation'])
  self.observation=copy.deepcopy(self.record['observation']);self.platform=self.record['platform']
  profile={'output_qualification_contract':candidate.ARCHIVED_OUTPUT_QUALIFICATION_CONTRACT,
           'output_role_manifest':candidate.ARCHIVED_OUTPUT_ROLE_IDENTITIES['output_role_manifest'],
           'output_worker_source':candidate.ARCHIVED_OUTPUT_ROLE_IDENTITIES['output_worker_source']}
  self.request['expected_identities'].update(profile);self.observation['identities'].update(profile)
  self.observation['application_completion']['identities'].update(profile)
 def qualify(self,request=None,observation=None):
  return candidate.qualify(request or self.request,observation or self.observation,self.platform,True)
 def test_prospective_contract_semantics_and_historical_request_remains_excluded(self):
  before=original.qualify(self.original_request,self.original_observation,self.platform,True)
  self.assertEqual(before['qualification_errors'],['MISSING_PLAN_IDENTITY','MISSING_OUTER_STAGE'])
  historical=candidate.qualify(self.original_request,self.original_observation,self.platform,True)
  self.assertFalse(historical['benchmark_eligible']);self.assertEqual(historical['qualification_errors'],before['qualification_errors'])
  after=self.qualify();self.assertTrue(after['benchmark_eligible']);self.assertEqual(after['qualification_errors'],[])
  self.assertFalse(self.record['qualification']['benchmark_eligible'])
 def test_source_fixture_and_scope_tampering_rejected(self):
  mutations=[('measured_digest',lambda o:o['fixture_digest'].__setitem__('rows',1)),
   ('snapshot_sql',lambda o:o['feature_snapshots']['postplan'].__setitem__('sql_sha256','0'*64)),
   ('source',lambda o:o['output_fixture_source'].__setitem__('source_sha256','0'*64)),
   ('scope',lambda o:o.__setitem__('scope','main')),
   ('kind',lambda o:o['cell'].__setitem__('kind','operator')),
   ('plan_status',lambda o:o['feature_snapshots']['postplan'].__setitem__('plan_status','MEASURED')),
   ('sql_execution',lambda o:o['feature_snapshots']['postplan'].__setitem__('sql_execution',True)),
   ('availability',lambda o:o['feature_snapshots']['postplan']['stage_availability'].__setitem__('planning_ns','MEASURED')),
   ('invented_zero',lambda o:o['stages_ns'].__setitem__('planning_ns',0)),
   ('fixture_hash',lambda o:o['feature_snapshots']['postplan']['fixture_identity'].__setitem__('sha256','0'*64)),
   ('sql_nodes',lambda o:o.__setitem__('nodes',[{'operator':'scan'}]))]
  for name,mutate in mutations:
   with self.subTest(name=name):
    changed=copy.deepcopy(self.observation);mutate(changed)
    self.assertFalse(self.qualify(observation=changed)['benchmark_eligible'])
 def test_every_archived_output_timer_is_required(self):
  for timer in candidate.ARCHIVED_OUTPUT_STAGES:
   with self.subTest(timer=timer):
    changed=copy.deepcopy(self.observation);changed['stages_ns'].pop(timer,None)
    self.assertFalse(self.qualify(observation=changed)['benchmark_eligible'])
 def test_operator_request_cannot_use_fixture_to_bypass_plan(self):
  request=copy.deepcopy(self.request);request['auxiliary_cell_id']='T01-sf1-m10240-n1'
  result=self.qualify(request=request)
  self.assertFalse(result['benchmark_eligible']);self.assertIn('ARCHIVED_OUTPUT_ROLE_CONTRACT_INVALID',result['qualification_errors'])
 def test_output_publication_receipt_still_required(self):
  changed=copy.deepcopy(self.observation);changed['output_artifact']['verification_sha256']='0'*64
  self.assertIn('OUTPUT_PUBLICATION_RECEIPT_INVALID',self.qualify(observation=changed)['qualification_errors'])
 def test_original_request_and_record_unchanged(self):
  before=(copy.deepcopy(self.request),copy.deepcopy(self.record));self.qualify()
  self.assertEqual((self.request,self.record),before)
 def test_wrong_marker_identity_cells_and_empty_plan_fields_rejected(self):
  for key in ('build','telemetry','workloads','output_role_manifest','output_worker_source',
              'output_fixture_manifest','output_fixture_catalog','output_fixture_archive_receipt'):
   with self.subTest(key=key):
    req=copy.deepcopy(self.request);obs=copy.deepcopy(self.observation)
    req['expected_identities'][key]='0'*64;obs['identities'][key]='0'*64
    self.assertIn('ARCHIVED_OUTPUT_ROLE_CONTRACT_INVALID',self.qualify(req,obs)['qualification_errors'])
  for cell in ('Worker','Wbad','Wipc-100001-m10240','Wipc-1000-m10240'):
   req=copy.deepcopy(self.request);req['auxiliary_cell_id']=cell
   self.assertFalse(self.qualify(request=req)['benchmark_eligible'])
  req=copy.deepcopy(self.request);req.pop('auxiliary_cell_id')
  self.assertFalse(self.qualify(request=req)['benchmark_eligible'])
  for empty in ('',0,[],{}):
   for location in ('top','postplan'):
    obs=copy.deepcopy(self.observation)
    target=obs if location=='top' else obs['feature_snapshots']['postplan']
    target['physical_plan']=empty
    self.assertFalse(self.qualify(observation=obs)['benchmark_eligible'])
 def test_bad_logical_digest_and_profile_version_fail(self):
  req=copy.deepcopy(self.request);req['output_fixture']['logical_digest_sha256']='0'*64
  obs=copy.deepcopy(self.observation);obs['feature_snapshots']['postplan']['fixture_identity']['logical_digest_sha256']='0'*64
  self.assertFalse(self.qualify(req,obs)['benchmark_eligible'])
  req=copy.deepcopy(self.request);req['expected_identities']['output_qualification_contract']='unknown'
  self.assertFalse(self.qualify(request=req)['benchmark_eligible'])
 def test_profile_echo_is_required_in_response_and_completion(self):
  for location in ('identities','completion'):
   obs=copy.deepcopy(self.observation)
   target=obs['identities'] if location=='identities' else obs['application_completion']['identities']
   target.pop('output_qualification_contract')
   self.assertFalse(self.qualify(observation=obs)['benchmark_eligible'])
 def test_legacy_sql_output_still_requires_plan_and_sql_stages(self):
  sys.path.insert(0,str(ROOT/'tests'))
  from test_output_publication import OutputPublicationTests
  request,observation,platform=OutputPublicationTests().fixture()
  request['output_fixture']={}
  self.assertEqual(candidate.qualify(request,observation,platform,True),original.qualify(request,observation,platform,True))
  for missing in ('plan','fetch_ns','input_verify_ns','registration_ns','planning_ns'):
   obs=copy.deepcopy(observation)
   if missing=='plan':obs['feature_snapshots']['postplan'].pop('physical_plan')
   else:obs['stages_ns'].pop(missing)
   result=candidate.qualify(request,obs,platform,True)
   self.assertFalse(result['benchmark_eligible'])
   self.assertIn('MISSING_PLAN_IDENTITY' if missing=='plan' else 'MISSING_OUTER_STAGE',result['qualification_errors'])
 def test_application_completion_contract_is_mandatory(self):
  for value in (None,False,'','wrong-contract'):
   req=copy.deepcopy(self.request);req['application_timing_contract']=value
   self.assertFalse(self.qualify(request=req)['benchmark_eligible'])
 def test_required_stages_must_belong_to_outer_partition(self):
  obs=copy.deepcopy(self.observation);obs['outer_stage_names']=['invented_ns'];obs['stages_ns']['invented_ns']=obs['stages_ns']['handler_ns']
  self.assertFalse(self.qualify(observation=obs)['benchmark_eligible'])
 def test_fixture_identities_must_have_valid_types(self):
  for field in ('sha256','manifest_sha256','catalog_sha256','archive_receipt_sha256','reference_sha256','sql_sha256','logical_digest_sha256'):
   for value in (None,'malformed',-1):
    req=copy.deepcopy(self.request);obs=copy.deepcopy(self.observation)
    req['output_fixture'][field]=value;obs['feature_snapshots']['postplan']['fixture_identity'][field]=value
    self.assertFalse(self.qualify(request=req,observation=obs)['benchmark_eligible'])
  for value in (None,True,-1,0,64*1024*1024+1):
   req=copy.deepcopy(self.request);req['output_fixture']['bytes']=value
   self.assertFalse(self.qualify(request=req)['benchmark_eligible'])
 def test_artifact_format_must_match_cell(self):
  obs=copy.deepcopy(self.observation);obs['artifact']['format']='parquet'
  self.assertFalse(self.qualify(observation=obs)['benchmark_eligible'])
 def test_roundtrip_result_and_logical_schema_required(self):
  obs=copy.deepcopy(self.observation);obs['correctness']['status']='UNKNOWN'
  self.assertFalse(self.qualify(observation=obs)['benchmark_eligible'])
  for field,value in [('rows','not-a-count'),('algorithm','made-up'),('ordered_sha256','bad')]:
   req=copy.deepcopy(self.request);obs=copy.deepcopy(self.observation)
   req['output_fixture']['logical_digest'][field]=value
   self.assertFalse(self.qualify(request=req,observation=obs)['benchmark_eligible'])
if __name__=='__main__':unittest.main(verbosity=2)
