import copy
import json
from pathlib import Path
import sys
import tempfile
import unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'python'))
from actions import digest
from qualification import audit_collector_s3_journal,qualify

class CollectorJournalTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name).resolve();(self.root/'config').mkdir()
        self.config={'campaign_id':'lambda-granular-v3-capture-r3','platform_capture':{'mode':'telemetry_api_internal'}}
        self.config_path=self.root/'config/campaign.json';self.config_path.write_text(json.dumps(self.config))
        self.request={'artifact_bucket':'bucket','artifact_prefix':'campaigns/c/readiness/cell/attempt',
                      'expected_identities':{'config':digest(self.config_path)}}
    def record(self):
        events=[];offset=0
        for op,attempt,status,success in [('PUT',1,503,False),('PUT',2,412,False),('HEAD',1,200,True)]:
            start=offset
            for phase in ('before_attempt','before_transmit','response_headers','after_attempt'):
                events.append({'operation':op,'phase':phase,'attempt':attempt,'offset_ns':offset,
                    'attempt_elapsed_ns':offset-start if phase=='after_attempt' else None,
                    'status':status if phase in ('response_headers','after_attempt') else None,
                    'success':success if phase=='after_attempt' else None,
                    'endpoint':'s3.example' if phase=='before_transmit' else '',
                    'request_id':'request' if phase in ('response_headers','after_attempt') else '',
                    'extended_request_id':''})
                offset+=10
        return {'schema_version':3,'chunk':'chunk0.gtrace','chunk_sha256':'a'*64,'logical_success':True,
                'logical_elapsed_ns':offset,'put_attempts':2,'head_attempts':1,'events':events,
                'capture_complete':True,'events_not_retained':0,'metadata_overflow':False}
    def evidence(self,rows=None,uploads=None):
        rows=[self.record()] if rows is None else rows
        path=self.root/'collector.jsonl';path.write_bytes(b''.join((json.dumps(row)+'\n').encode() for row in rows))
        artifact={'bucket':'bucket','key':self.request['artifact_prefix']+'/trace/collector-s3.jsonl','sha256':digest(path),'bytes':path.stat().st_size}
        observation={'trace_index':{'chunks':[{'ordinal':0,'filename':'chunk0.gtrace','sha256':'a'*64}],
            'sink_uploads':[{'ordinal':0,'outcome':'ACKNOWLEDGED_AND_DELETED'}] if uploads is None else uploads},
            'collector_s3_journal':{'artifact':artifact,'status':{'availability':'MEASURED','complete':True,
                'records':len(rows),'put_attempts':sum(r['put_attempts'] for r in rows),'head_attempts':sum(r['head_attempts'] for r in rows),'bytes':path.stat().st_size}}}
        mirrored=[{'path':'collector.jsonl','sha256':artifact['sha256'],'bytes':artifact['bytes'],'source':artifact}]
        return observation,mirrored
    def audit(self,obs,mirrored):return audit_collector_s3_journal(self.root,self.config,self.request,obs,mirrored)
    def test_distinct_put_retry_and_head_reconciliation_are_verified(self):
        obs,mirrored=self.evidence();report=self.audit(obs,mirrored)
        self.assertTrue(report['complete']);self.assertEqual(report['put_attempts'],2);self.assertEqual(report['head_attempts'],1)
    def test_bootstrap_artifact_ref_shape_is_verified(self):
        obs,mirrored=self.evidence()
        obs['collector_s3_journal']['artifact_ref']=obs['collector_s3_journal'].pop('artifact')
        report=self.audit(obs,mirrored)
        self.assertTrue(report['complete']);self.assertEqual(report['bytes'],mirrored[0]['bytes'])
    def test_equal_artifact_aliases_are_accepted_but_conflicts_rejected(self):
        obs,mirrored=self.evidence()
        artifact=copy.deepcopy(obs['collector_s3_journal']['artifact'])
        obs['collector_s3_journal']['artifact_ref']=copy.deepcopy(artifact)
        self.assertTrue(self.audit(obs,mirrored)['complete'])
        obs['collector_s3_journal']['artifact_ref']['sha256']='0'*64
        report=self.audit(obs,mirrored)
        self.assertFalse(report['complete'])
        self.assertIn('COLLECTOR_JOURNAL_ARTIFACT_ALIAS_CONFLICT',report['errors'])
    def test_native_loss_or_metadata_overflow_never_qualifies(self):
        for change in ({'events_not_retained':1},{'metadata_overflow':True},{'capture_complete':False}):
            row=self.record();row.update(change);obs,mirrored=self.evidence([row]);report=self.audit(obs,mirrored)
            self.assertFalse(report['complete']);self.assertIn('COLLECTOR_CAPTURE_LOSS_OR_OVERFLOW',report['errors'])
    def test_missing_journal_never_becomes_zero_attempts(self):
        obs,mirrored=self.evidence();obs.pop('collector_s3_journal');report=self.audit(obs,mirrored)
        self.assertFalse(report['complete']);self.assertIsNone(report['put_attempts'])
    def test_zero_uploads_require_explicit_not_applicable_status(self):
        obs={'trace_index':{'sink_uploads':[]},'collector_s3_journal':{'artifact':None,
             'status':{'availability':'NOT_APPLICABLE','complete':True,'records':0,'put_attempts':0,'head_attempts':0,'bytes':0}}}
        self.assertTrue(self.audit(obs,[])['complete'])
        obs['collector_s3_journal']['status'].pop('head_attempts');self.assertFalse(self.audit(obs,[])['complete'])
    def test_legacy_profile_absence_is_labelled_and_exact_config_bound(self):
        self.config={'platform_capture':{'mode':'cloudwatch_only'}};self.config_path.write_text(json.dumps(self.config))
        self.request['expected_identities']['config']=digest(self.config_path)
        report=self.audit({},[]);self.assertTrue(report['complete']);self.assertFalse(report['required'])
        self.assertEqual(report['status'],'LEGACY_NOT_INSTRUMENTED');self.assertIsNone(report['records'])
        self.request['expected_identities']['config']='f'*64
        with self.assertRaisesRegex(ValueError,'CONFIGURATION_IDENTITY_MISMATCH'):self.audit({},[])
    def test_chunk_identity_order_and_count_must_match_uploader(self):
        row=self.record();row['chunk_sha256']='b'*64;obs,mirrored=self.evidence([row]);self.assertFalse(self.audit(obs,mirrored)['complete'])
        obs,mirrored=self.evidence(uploads=[]);self.assertFalse(self.audit(obs,mirrored)['complete'])
    def test_sdk_attempt_sequence_and_elapsed_values_are_checked(self):
        for change in ('ordinal','elapsed','phase','time'):
            row=self.record()
            if change=='ordinal':row['events'][4]['attempt']=3
            elif change=='elapsed':row['events'][3]['attempt_elapsed_ns']=999
            elif change=='phase':row['events'][1]['phase']='after_attempt'
            else:row['events'][3]['offset_ns']=0
            obs,mirrored=self.evidence([row]);self.assertFalse(self.audit(obs,mirrored)['complete'],change)
    def test_injected_failure_can_have_no_sdk_attempts_without_faking_success(self):
        row=self.record();row.update(events=[],put_attempts=0,head_attempts=0,logical_success=False)
        obs,mirrored=self.evidence([row],uploads=[{'ordinal':0,'outcome':'SINK_FAILED'}])
        self.assertTrue(self.audit(obs,mirrored)['complete'])
        row['logical_success']=True;obs,mirrored=self.evidence([row]);self.assertFalse(self.audit(obs,mirrored)['complete'])
    def test_hash_torn_line_and_foreign_prefix_are_rejected(self):
        obs,mirrored=self.evidence();(self.root/'collector.jsonl').write_text('tampered')
        self.assertIn('COLLECTOR_JOURNAL_IDENTITY_MISMATCH',self.audit(obs,mirrored)['errors'])
        obs,mirrored=self.evidence();path=self.root/'collector.jsonl';path.write_bytes(path.read_bytes().rstrip(b'\n'))
        sha=digest(path);size=path.stat().st_size
        obs['collector_s3_journal']['artifact'].update(sha256=sha,bytes=size)
        mirrored[0].update(sha256=sha,bytes=size)
        self.assertIn('COLLECTOR_INVALID_OR_TORN_LINE',self.audit(obs,mirrored)['errors'])
        obs,mirrored=self.evidence();obs['collector_s3_journal']['artifact']['key']='campaigns/other/trace/collector-s3.jsonl'
        self.assertIn('COLLECTOR_JOURNAL_OUTSIDE_ATTEMPT',self.audit(obs,mirrored)['errors'])
    def test_declared_totals_cannot_hide_missing_attempts(self):
        obs,mirrored=self.evidence();obs['collector_s3_journal']['status']['put_attempts']=1
        self.assertIn('COLLECTOR_DECLARED_STATUS_MISMATCH',self.audit(obs,mirrored)['errors'])
    def test_endpoint_metadata_must_be_bounded_authority_only(self):
        row=self.record();row['events'][1]['endpoint']='https://host/key?signature=secret'
        obs,mirrored=self.evidence([row]);self.assertIn('COLLECTOR_ENDPOINT_NOT_AUTHORITY_ONLY',self.audit(obs,mirrored)['errors'])
    def test_independent_capture_failure_revokes_archive_eligibility(self):
        request={'campaign_id':'c','block':'b','cell_id':'cell','attempt_id':'a','spec':{},'expected_identities':{},'mode':'fetch_only'}
        obs={'schema_version':3,'ids':{k:request[k] for k in ('campaign_id','block','cell_id','attempt_id')},
             'spec':{},'query_success':False,'collector_s3_audit':{'required':True,'complete':False}}
        self.assertFalse(qualify(request,obs,{},True)['archive_complete'])
        obs['collector_s3_audit']['complete']=True;self.assertTrue(qualify(request,obs,{},True)['archive_complete'])

if __name__=='__main__':unittest.main()
