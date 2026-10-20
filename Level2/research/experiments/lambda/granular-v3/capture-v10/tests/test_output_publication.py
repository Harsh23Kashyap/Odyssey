import copy
import json
from pathlib import Path
import sys
import unittest
sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'python'))
from qualification import qualify, output_publication_errors, OUTPUT_PUBLICATION_CONTRACT, OUTPUT_PUBLICATION_TIMERS
from controller import output_capture_contract

class OutputPublicationTests(unittest.TestCase):
    def fixture(self):
        request={'campaign_id':'test','block':'auxiliary','cell_id':'Wipc-1000-m1769','attempt_id':'a',
            'mode':'auxiliary','auxiliary_cell_id':'Wipc-1000-m1769','spec':{'memory_mb':1769},
            'artifact_bucket':'bucket','artifact_prefix':'prefix','expected_identities':{},
            'output_capture_contract':OUTPUT_PUBLICATION_CONTRACT}
        names=('fetch_ns','input_verify_ns','registration_ns','planning_ns','cleanup_ns',
            'fixture_prepare_collect_ns','encode_in_memory_ns','local_create_write_ns','local_fsync_close_ns',
            'output_hash_ns','roundtrip_decode_validate_ns',*OUTPUT_PUBLICATION_TIMERS)
        stages={name:1 for name in names};stages['handler_ns']=len(names)
        sha='a'*64
        observation={k:request[k] for k in ('campaign_id','block','cell_id','attempt_id','spec')}
        observation.update(schema_version=3,query_success=True,correctness_success=True,trace_complete=True,
            cleanup_success=True,request_id='request',identities={},cell={'kind':'output'},stages_ns=stages,
            outer_stage_names=list(names),boundary={'handler':'application_handler_prefix_v3'},
            feature_snapshots={'postplan':{'plan_sha256':'plan','physical_plan':'plan'}},
            output_capture_contract=OUTPUT_PUBLICATION_CONTRACT,output_success=True,
            output_publication={'status':'VERIFIED','stage_availability':{k:'MEASURED' for k in OUTPUT_PUBLICATION_TIMERS}},
            artifact={'format':'ipc','sha256':sha,'bytes':10},
            output_artifact={'bucket':'bucket','key':'prefix/output/fixture.arrow','sha256':sha,'bytes':10,
                'verification_sha256':sha,'verification_bytes':10,'outcome':'VERIFIED','verification':'FULL_DOWNLOAD_SHA256_MATCH'})
        platform={'request_id':'request','join_complete':True,'memory_mb':1769}
        return request,observation,platform

    def test_success_requires_exact_contract_and_verified_output(self):
        request,observation,platform=self.fixture()
        self.assertEqual(output_publication_errors(request,observation),[])
        self.assertTrue(qualify(request,observation,platform,True)['benchmark_eligible'])
        for side,key in [('request','output_capture_contract'),('observation','output_capture_contract'),
                         ('observation','output_success'),('observation','output_publication'),('observation','output_artifact')]:
            r,o=copy.deepcopy(request),copy.deepcopy(observation)
            (r if side=='request' else o).pop(key)
            self.assertFalse(qualify(r,o,platform,True)['benchmark_eligible'],(side,key))

    def test_publication_failure_does_not_relabel_correct_query(self):
        request,observation,platform=self.fixture()
        observation['output_success']=False;observation['output_publication']['status']='FAILED'
        result=qualify(request,observation,platform,True)
        self.assertFalse(result['benchmark_eligible']);self.assertTrue(result['query_correct'])
        self.assertTrue(observation['query_success']);self.assertTrue(observation['correctness_success'])
        self.assertIn('OUTPUT_PUBLICATION_NOT_SUCCESSFUL',result['qualification_errors'])

    def test_receipt_identity_and_verification_are_mandatory(self):
        request,observation,platform=self.fixture()
        for field in ('bucket','key','sha256','bytes','verification_sha256','verification_bytes','outcome','verification'):
            changed=copy.deepcopy(observation);changed['output_artifact'][field]=None
            self.assertIn('OUTPUT_PUBLICATION_RECEIPT_INVALID',output_publication_errors(request,changed),field)
        for field in ('sha256','bytes','format'):
            changed=copy.deepcopy(observation);changed['artifact'][field]=None
            self.assertFalse(qualify(request,changed,platform,True)['benchmark_eligible'])
        changed=copy.deepcopy(observation);changed['output_artifact']['bytes']=True
        self.assertFalse(qualify(request,changed,platform,True)['benchmark_eligible'])

    def test_missing_or_noninteger_timers_cannot_be_success(self):
        request,observation,_=self.fixture()
        for name in OUTPUT_PUBLICATION_TIMERS:
            for replacement in (None,True,1.5,-1):
                changed=copy.deepcopy(observation);changed['stages_ns'][name]=replacement
                self.assertIn('OUTPUT_PUBLICATION_TIMERS_MISSING',output_publication_errors(request,changed))
            changed=copy.deepcopy(observation);changed['output_publication']['stage_availability'][name]='NOT_STARTED'
            self.assertIn('OUTPUT_PUBLICATION_TIMERS_MISSING',output_publication_errors(request,changed))

    def test_observed_cell_kind_cannot_bypass_frozen_output_request(self):
        request,observation,platform=self.fixture();observation['cell']['kind']='operator'
        observation.pop('output_success')
        self.assertFalse(qualify(request,observation,platform,True)['benchmark_eligible'])

    def test_request_contract_fails_closed_without_configured_new_contract(self):
        config={'instrumentation_revision':{'output_failure_retention_contract':OUTPUT_PUBLICATION_CONTRACT}}
        self.assertEqual(output_capture_contract(config,{'auxiliary_kind':'output'}),OUTPUT_PUBLICATION_CONTRACT)
        self.assertIsNone(output_capture_contract(config,{'auxiliary_kind':'operator'}))
        self.assertIsNone(output_capture_contract(config,{}))
        for missing in ({},{'instrumentation_revision':{}},{'instrumentation_revision':{'output_failure_retention_contract':'legacy'}}):
            with self.assertRaisesRegex(ValueError,'OUTPUT_PUBLICATION_CONTRACT'):
                output_capture_contract(missing,{'auxiliary_kind':'output'})

    def test_operator_and_main_requests_do_not_require_output_publication(self):
        request,observation,_=self.fixture()
        request['auxiliary_cell_id']='T01-sf1-m1769-n1';request['output_capture_contract']=None
        self.assertEqual(output_publication_errors(request,{}),[])
        request['mode']='capture_only';self.assertEqual(output_publication_errors(request,{}),[])
        request['output_capture_contract']=OUTPUT_PUBLICATION_CONTRACT
        self.assertEqual(output_publication_errors(request,{}),['UNEXPECTED_OUTPUT_PUBLICATION_CONTRACT'])

if __name__=='__main__':unittest.main()
