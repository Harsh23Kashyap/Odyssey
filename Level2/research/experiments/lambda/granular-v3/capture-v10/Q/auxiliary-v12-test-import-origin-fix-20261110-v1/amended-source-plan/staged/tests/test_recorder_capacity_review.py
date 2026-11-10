"""No-cloud recovery checks; fixture bytes are source-frozen, not live data."""
import base64,copy,hashlib,json,sys,tempfile,unittest
from pathlib import Path
from contextlib import ExitStack
from types import SimpleNamespace
from unittest.mock import patch,Mock
CAP=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(CAP/'python'));sys.path.insert(0,str(CAP/'tests'))
import controller as m
import test_recorder_fail_stop as failstop
assess=m._recorder_review_assess;digest=m._recorder_review_digest;strict_json=m._recorder_review_strict_json
_fixture_bytes=(Path(__file__).parent/'fixtures/recorder-capacity-loss-v1.json').read_bytes()
assert hashlib.sha256(_fixture_bytes).hexdigest()=="e3382b25e46fca7979a36b62f5832a0784b9bff40045657baa994f0fc71ea9b3"
_fixture=json.loads(_fixture_bytes);RAW={k:base64.b64decode(v,validate=True) for k,v in _fixture['raw_b64'].items()}
assert all(hashlib.sha256(v).hexdigest()==_fixture['raw_sha256'][k] for k,v in RAW.items())
DOC={k:strict_json(v) for k,v in RAW.items()}
AID="2f495869-014d-4cc3-a224-35f142190820"

class CapacityReviewTests(unittest.TestCase):
 @classmethod
 def setUpClass(cls):
  cls.args=[copy.deepcopy(DOC[k]) for k in ['dispatch','outcome','request','artifact_index','helper','auditor','preservation']]
  cls.args[6]['test_fixture_only']=True;cls.bind(cls.args)
 @staticmethod
 def bind(args):
  encode=lambda obj:(json.dumps(obj,sort_keys=True,indent=2)+'\n').encode()
  args[1]['observation']['helper_capture']['evidence']['sha256']=hashlib.sha256(encode(args[4])).hexdigest()
  args[3]['trace_auditor_receipt']['sha256']=hashlib.sha256(encode(args[5])).hexdigest()
  args[6]['artifact_index_sha256']=hashlib.sha256(encode(args[3])).hexdigest()
  return {key:encode(obj) for key,obj in zip(['dispatch','outcome','request','artifact_index','helper','auditor','preservation'],args)}
 def test_valid_incomplete_shape_is_only_review_eligible(self):
  args=copy.deepcopy(self.args);old=digest(args[1]);r=assess(*args,self.bind(args));self.assertEqual(r['status'],'ELIGIBLE_FOR_EXPLICIT_REVIEW_ONLY');self.assertFalse(r['dispatch_authorized']);self.assertFalse(r['benchmark_eligible']);self.assertFalse(r['trace_complete']);self.assertEqual(old,digest(args[1]));self.assertEqual(args[1]['cohort'],'excluded')
 def test_negative_mutations_fail_closed(self):
  cases=[(1,['observation','query_success'],False),(1,['observation','query_correct'],False),(1,['observation','correctness_success'],False),(1,['observation','identity_complete'],False),(1,['observation','platform_join_complete'],False),(1,['observation','collector_s3_capture_complete'],False),(1,['observation','qualification_errors'],['TRACE_ARCHIVE_AUDIT_INCOMPLETE','OTHER']),(1,['observation','cleanup_errors'],['IO_ERROR']),(1,['observation','trace_index','configured_producer_wait_ms'],1000),(1,['observation','trace_index','rejected_events'],True),(1,['observation','trace_index','rejected_events'],0),(1,['observation','trace_index','attempted_events'],1),(1,['observation','trace_index','failure_reasons'],['UNKNOWN']),(1,['platform','join_complete'],False),(1,['platform','request_id'],'wrong'),(4,['resources_complete'],False),(4,['retention_integrity_audit','complete'],False),(4,['retention_integrity_audit','chunk_count'],0),(4,['final_workspace_cleanup'],True),(5,['trace_integrity_status'],'FAILED'),(6,['trace_complete'],True),(2,['attempt_id'],'wrong'),(0,['deployment_identity','package_sha256'],'wrong')]
  for num,path,value in cases:
   with self.subTest(path=path,value=value):
    args=copy.deepcopy(self.args);obj=args[num]
    for key in path[:-1]:obj=obj[key]
    obj[path[-1]]=value
    with self.assertRaises(ValueError):assess(*args,self.bind(args))
 def test_missing_extra_duplicate_or_corrupt_object_proof(self):
  for mode in ['missing','extra','duplicate','hash','size','bucket','verification']:
   with self.subTest(mode=mode):
    args=copy.deepcopy(self.args);objects=args[6]['objects']
    if mode=='missing':objects.pop()
    elif mode=='extra':x=copy.deepcopy(objects[0]);x['key']+='-extra';objects.append(x)
    elif mode=='duplicate':objects.append(copy.deepcopy(objects[0]))
    elif mode=='hash':objects[0]['sha256']='0'*64
    elif mode=='size':objects[0]['bytes']+=1
    elif mode=='bucket':objects[0]['bucket']='wrong'
    else:objects[0]['verification']='HEAD_ONLY'
    with self.assertRaises(ValueError):assess(*args,self.bind(args))
 def test_duplicate_json_keys_are_rejected(self):
  with self.assertRaisesRegex(ValueError,'DUPLICATE_JSON_KEY'):strict_json(b'{"same":1,"same":2}')
 def test_raw_and_canonical_hashes_have_distinct_names(self):
  args=copy.deepcopy(self.args);raw=self.bind(args);r=assess(*args,raw)
  self.assertEqual(r['raw_evidence_sha256']['artifact_index'],hashlib.sha256(raw['artifact_index']).hexdigest())
  self.assertNotEqual(r['raw_evidence_sha256']['artifact_index'],digest(args[3]))
 def test_duplicate_declaration_and_unsafe_chunk_paths(self):
  for mode in ['duplicate','unsafe','hash']:
   with self.subTest(mode=mode):
    args=copy.deepcopy(self.args)
    if mode=='duplicate':args[3]['artifacts'].append(copy.deepcopy(args[3]['artifacts'][0]))
    elif mode=='unsafe':args[1]['observation']['trace_index']['chunks'][0]['filename']='../chunk-00000000.gtrace'
    else:args[1]['observation']['trace_index']['chunks'][0]['sha256']='invalid'
    with self.assertRaises(ValueError):assess(*args,self.bind(args))
 def test_boolean_numeric_raw_alias_is_rejected(self):
  args=copy.deepcopy(self.args);raw=self.bind(args);encoded=json.loads(raw['outcome']);encoded['observation']['query_success']=1;raw['outcome']=json.dumps(encoded).encode()
  with self.assertRaisesRegex(ValueError,'RAW_BINDING:outcome'):assess(*args,raw)
 def test_numeric_integer_raw_alias_is_rejected(self):
  args=copy.deepcopy(self.args);raw=self.bind(args);encoded=json.loads(raw['outcome']);encoded['observation']['trace_index']['configured_producer_wait_ms']=100.0;raw['outcome']=json.dumps(encoded).encode()
  with self.assertRaisesRegex(ValueError,'RAW_BINDING:outcome'):assess(*args,raw)
 def test_invalid_prefixes_and_nonexcluded_cohort(self):
  for prefix in [None,1,'../bad','/absolute','campaigns//bad','campaigns/wrong']:
   args=copy.deepcopy(self.args);args[2]['artifact_prefix']=prefix
   with self.assertRaises(ValueError):assess(*args,self.bind(args))
  args=copy.deepcopy(self.args);args[1]['cohort']='retained'
  with self.assertRaises(ValueError):assess(*args,self.bind(args))

class ReceiptLoaderTests(unittest.TestCase):
 def fixture(self,root):
  rows={'DISPATCH':copy.deepcopy(DOC['dispatch']),'OUTCOME':copy.deepcopy(DOC['outcome'])};raws={'DISPATCH':RAW['dispatch'],'OUTCOME':RAW['outcome']}
  outcome=rows['OUTCOME'];base=Path(outcome['artifact_index_path']).parent
  for key,name in [('request','request.json'),('artifact_index','artifact-index.json'),('helper','helper-capture-join.json'),('auditor','trace-auditor-receipt.json')]:
   target=root/base/name;target.parent.mkdir(parents=True,exist_ok=True);target.write_bytes(RAW[key])
  (root/'config').mkdir();(root/'config/campaign.json').write_bytes(RAW['config']);config=copy.deepcopy(DOC['config']);(root/'evidence/source').mkdir(parents=True);(root/'evidence/source/freeze.json').write_text('{"fixture":true}\n')
  ledger=m.ledger_path(root,'overhead');ledger.parent.mkdir(parents=True,exist_ok=True);ledger.write_bytes(raws['DISPATCH']+b'\n'+raws['OUTCOME']+b'\n')
  proof_path='evidence/reviews/partial-proof.json';dest=root/proof_path;dest.parent.mkdir(parents=True,exist_ok=True);dest.write_bytes(RAW['preservation'])
  paths={'request':str(base/'request.json'),'artifact_index':str(base/'artifact-index.json'),'helper':str(base/'helper-capture-join.json'),'auditor':str(base/'trace-auditor-receipt.json'),'preservation':proof_path}
  refs={k:{'path':v,'bytes':(root/v).stat().st_size,'sha256':m.digest(root/v)} for k,v in paths.items()};assessment={'raw_evidence_sha256':{k:hashlib.sha256(RAW[k]).hexdigest() for k in ['dispatch','outcome','request','artifact_index','helper','auditor','preservation']}};r={'schema_version':1,'status':'ENGINEERING_REVIEWED_SETTLED_CAPTURE_LOSS','decision':'ALLOW_ONLY_ORDINARY_BUDGETED_NEW_ATTEMPTS','attempt_id':AID,'block':'overhead','cell_id':outcome['cell_id'],'campaign_id':config['campaign_id'],'reviewed_by':['fixture engineer','fixture independent reviewer'],'reviewed_utc':'2026-11-09T16:00:00+00:00','rationale':'Fixture verifies exact settled incomplete capture; no dispatch authorization claimed.','config_sha256':m.digest(root/'config/campaign.json'),'source_freeze_sha256':m.digest(root/'evidence/source/freeze.json'),'controller_sha256':m.digest(Path(m.__file__)),'evidence_refs':refs,'raw_evidence_sha256':assessment['raw_evidence_sha256']}
  for key in ['trace_promoted','budget_refunded','caps_changed','cell_declared_infeasible','automatic_future_recovery']:r[key]=False
  path=root/f'evidence/reviews/recorder-capacity-loss/{AID}.json';path.parent.mkdir(parents=True);path.write_text(json.dumps(r));return config,outcome,r,path,ledger
 def test_exact_receipt_acknowledges_but_does_not_mutate(self):
  with tempfile.TemporaryDirectory() as tmp:
   root=Path(tmp);config,o,r,p,ledger=self.fixture(root);before=ledger.read_bytes();self.assertTrue(m.reviewed_recorder_capacity_loss(root,config,'overhead',o,[]));self.assertEqual(before,ledger.read_bytes());self.assertFalse(o['qualification']['benchmark_eligible']);self.assertEqual(o['cohort'],'excluded')
 def test_no_receipt_is_not_acknowledged(self):
  with tempfile.TemporaryDirectory() as tmp:
   root=Path(tmp);config,o,r,p,ledger=self.fixture(root);p.unlink();self.assertFalse(m.reviewed_recorder_capacity_loss(root,config,'overhead',o,[]))
 def test_invalid_review_fields_fail_closed(self):
  for key,value in [('schema_version',True),('reviewed_utc','not-a-timestamp'),('status','APPROVED'),('source_freeze_sha256','0'*64),('config_sha256','0'*64),('controller_sha256','0'*64),('reviewed_by',['single']),('trace_promoted',True),('caps_changed',True),('attempt_id','other'),('cell_id','other')]:
   with self.subTest(key=key),tempfile.TemporaryDirectory() as tmp:
    root=Path(tmp);config,o,r,p,ledger=self.fixture(root);r[key]=value;p.write_text(json.dumps(r))
    with self.assertRaises(ValueError):m.reviewed_recorder_capacity_loss(root,config,'overhead',o,[])
 def test_duplicate_settlement_is_rejected(self):
  with tempfile.TemporaryDirectory() as tmp:
   root=Path(tmp);config,o,r,p,ledger=self.fixture(root)
   with ledger.open('ab') as f:f.write(ledger.read_bytes().splitlines()[1]+b'\n')
   with self.assertRaisesRegex(ValueError,'UNIQUE_SETTLED_PAIR'):m.reviewed_recorder_capacity_loss(root,config,'overhead',o,[])
 def test_changed_proof_or_missing_artifact_is_rejected(self):
  for mode in ['proof','missing','symlink']:
   with self.subTest(mode=mode),tempfile.TemporaryDirectory() as tmp:
    root=Path(tmp);config,o,r,p,ledger=self.fixture(root);target=root/r['evidence_refs']['preservation']['path']
    if mode=='proof':target.write_text('{}')
    elif mode=='missing':target.unlink()
    else:other=root/'copied-proof.json';other.write_bytes(target.read_bytes());target.unlink();target.symlink_to(other)
    with self.assertRaises(ValueError):m.reviewed_recorder_capacity_loss(root,config,'overhead',o,[])
 def test_reserve_receipt_is_never_read(self):
  with tempfile.TemporaryDirectory() as tmp:self.assertFalse(m.reviewed_recorder_capacity_loss(Path(tmp),{},'reserve',{},[]))
 def test_dispatch_request_path_and_hash_are_bound(self):
  for mode in ['path','hash']:
   with self.subTest(mode=mode),tempfile.TemporaryDirectory() as tmp:
    root=Path(tmp);config,o,r,p,ledger=self.fixture(root);lines=ledger.read_bytes().splitlines();d=json.loads(lines[0]);d['request_path' if mode=='path' else 'request_sha256']='wrong';lines[0]=json.dumps(d).encode();ledger.write_bytes(b'\n'.join(lines)+b'\n');r['raw_evidence_sha256']['dispatch']=hashlib.sha256(lines[0]).hexdigest();p.write_text(json.dumps(r))
    with self.assertRaisesRegex(ValueError,'DISPATCH_REQUEST_BINDING'):m.reviewed_recorder_capacity_loss(root,config,'overhead',o,[])
 def test_settlement_order_is_bound(self):
  with tempfile.TemporaryDirectory() as tmp:
   root=Path(tmp);config,o,r,p,ledger=self.fixture(root);lines=ledger.read_bytes().splitlines();ledger.write_bytes(lines[1]+b'\n'+lines[0]+b'\n')
   with self.assertRaisesRegex(ValueError,'SETTLEMENT_ORDER'):m.reviewed_recorder_capacity_loss(root,config,'overhead',o,[])
 def test_preservation_summaries_must_match_inventory(self):
  for key in ['total_bytes','trace_chunks']:
   with self.subTest(key=key),tempfile.TemporaryDirectory() as tmp:
    root=Path(tmp);config,o,r,p,ledger=self.fixture(root);target=root/r['evidence_refs']['preservation']['path'];proof=json.loads(target.read_text());proof[key]+=1;target.write_text(json.dumps(proof));r['evidence_refs']['preservation'].update(bytes=target.stat().st_size,sha256=m.digest(target));r['raw_evidence_sha256']['preservation']=m.digest(target);p.write_text(json.dumps(r))
    with self.assertRaisesRegex(ValueError,'PROOF_'):m.reviewed_recorder_capacity_loss(root,config,'overhead',o,[])
 def test_run_block_uses_real_receipt_then_charges_new_attempt(self):
  with tempfile.TemporaryDirectory() as tmp:
   root=Path(tmp);config,old,review,receipt,ledger=self.fixture(root);dispatch=json.loads(ledger.read_bytes().splitlines()[0]);cell={'cell_id':old['cell_id'],'query':'Q1','scale_factor':5,'memory_mb':10240,'target_partitions':1,'treatment':'on'};guards={'allowance_bytes':{},'default_bytes':64*1024**2,'semantics':'fixture'};orders=root/'evidence/orders';orders.mkdir(parents=True);(orders/'overhead.json').write_text(json.dumps([cell]));(orders/'overhead-storage-guard.json').write_text(json.dumps(guards));generation=SimpleNamespace(function_prefix='fixture');row={'memory_mb':10240,'function_name':dispatch['deployment_identity']['function_name'],'version':'1','package_sha256':dispatch['deployment_identity']['package_sha256'],'telemetry_layer_arn':None,'telemetry_layer_sha256':None};new=failstop.RecorderFailStopTests().outcome(block='overhead',failed=False);new.update(attempt_id='next-budgeted',cell_id=cell['cell_id'],cohort='conditioning');new['qualification']['benchmark_eligible']=True;new['observation'].update(process_uuid='warm-fixture',lifecycle='warm')
   def settle(root,config,block,cell,state,*args,**kwargs):
    d=copy.deepcopy(dispatch);d['attempt_id']=new['attempt_id']
    for record in [d,new]:m.append_jsonl(m.ledger_path(root,block),record);state.consume(record)
    return new
   original=ledger.read_bytes()
   with ExitStack() as stack:
    for name,value in [('verify_sources',None),('build_artifact_path',root/'fixture-worker.zip'),('resolve_operation_generation',(generation,None)),('select_current_generation_auditor_mode',None),('deployment_generation_cohort',None),('session_clients',(None,Mock(),None,None)),('validate_function',None),('function_config',{}),('storage_guard_catalog',guards),('create_archive_auditor_client',None),('shared_dispatch_count',1),('assert_dispatch_budget',{'total_dispatches':1}),('stop_requested',None)]:stack.enter_context(patch('controller.'+name,return_value=value))
    stack.enter_context(patch('deployment_generation.load_generation_index',return_value={'functions':[row]}));stack.enter_context(patch('remote_archive.enabled',return_value=False));loader=stack.enter_context(patch('controller.reviewed_recorder_capacity_loss',wraps=m.reviewed_recorder_capacity_loss));execute=stack.enter_context(patch('controller.execute_attempt',side_effect=settle));result=m.run_block(root,config,'overhead',limit=1)
    self.assertEqual(loader.call_count,1);self.assertEqual(execute.call_count,1)
   self.assertEqual(result['new_attempts'],1);self.assertTrue(ledger.read_bytes().startswith(original));state=m.CellState(config['blocks']['overhead'],m.read_records(ledger));self.assertEqual(len(state.dispatches),2);self.assertEqual(state.conditioned,1);self.assertEqual(state.retained,0)

class LoopBudgetTests(unittest.TestCase):
 def test_acknowledged_failure_does_not_refund_exhausted_cell(self):
  h=failstop.RecorderFailStopTests();
  with tempfile.TemporaryDirectory() as tmp:
   root=Path(tmp);config,cell,guards=h.fixture(root,cap=1);old=h.outcome();h.append_settled(root,'readiness',old);before=m.ledger_path(root,'readiness').read_bytes()
   with patch('controller.reviewed_recorder_capacity_loss',return_value=True):result,calls=h.run_mocked(root,config,'readiness',guards,lambda *a:None)
   self.assertEqual(calls,0);self.assertEqual(result['new_attempts'],0);self.assertEqual(before,m.ledger_path(root,'readiness').read_bytes())
 def test_reviewed_history_does_not_auto_acknowledge_new_loss(self):
  h=failstop.RecorderFailStopTests()
  with tempfile.TemporaryDirectory() as tmp:
   root=Path(tmp);config,cell,guards=h.fixture(root,cap=3);old=h.outcome();h.append_settled(root,'readiness',old);new=copy.deepcopy(old);new['attempt_id']='new-loss'
   def settle(root,config,block,cell,state,*args):return h.append_settled(root,block,new,state)
   with patch('controller.reviewed_recorder_capacity_loss',return_value=True) as reviewed:result,calls=h.run_mocked(root,config,'readiness',guards,settle)
   self.assertEqual(calls,1);self.assertEqual(reviewed.call_count,1);self.assertEqual(result['state'],'PAUSED_RECORDER_FAILURE');self.assertEqual(result['recorder_failure']['attempt_id'],'new-loss');self.assertEqual(len(m.CellState(config['blocks']['readiness'],m.read_records(m.ledger_path(root,'readiness'))).dispatches),2)
 def test_review_allows_only_next_normally_charged_success(self):
  h=failstop.RecorderFailStopTests()
  with tempfile.TemporaryDirectory() as tmp:
   root=Path(tmp);config,cell,guards=h.fixture(root,cap=2);old=h.outcome();h.append_settled(root,'readiness',old);new=h.outcome(failed=False);new['attempt_id']='new-success';new['cohort']='retained';new['qualification']['benchmark_eligible']=True;new['observation']['process_uuid']='fixture-warm';new['observation']['lifecycle']='warm'
   def settle(root,config,block,cell,state,*args):return h.append_settled(root,block,new,state)
   with patch('controller.reviewed_recorder_capacity_loss',return_value=True):result,calls=h.run_mocked(root,config,'readiness',guards,settle,limit=1)
   rows=m.read_records(m.ledger_path(root,'readiness'));state=m.CellState(config['blocks']['readiness'],rows);self.assertEqual(calls,1);self.assertEqual(len(state.dispatches),2);self.assertEqual(state.retained,1);self.assertEqual(rows[1],old)
 def test_ordinary_budget_rejection_still_prevents_dispatch(self):
  h=failstop.RecorderFailStopTests()
  with tempfile.TemporaryDirectory() as tmp:
   root=Path(tmp);config,cell,guards=h.fixture(root,cap=3);h.append_settled(root,'readiness',h.outcome())
   with patch('controller.reviewed_recorder_capacity_loss',return_value=True),patch('controller.verify_sources'),patch('controller.session_clients',return_value=(None,Mock(),None,None)),patch('controller.validate_function'),patch('controller.function_config',return_value={}),patch('controller.storage_guard_catalog',return_value=guards),patch('controller.stop_requested',return_value=None),patch('controller.shared_dispatch_count',return_value=0),patch('controller.assert_dispatch_budget',side_effect=RuntimeError('GLOBAL_BUDGET_BLOCKED')) as budget,patch('controller.execute_attempt') as execute:
    with self.assertRaisesRegex(RuntimeError,'GLOBAL_BUDGET_BLOCKED'):m.run_block(root,config,'readiness')
    budget.assert_called_once();execute.assert_not_called()
 def test_unresolved_dispatch_blocks_before_review_or_cloud(self):
  h=failstop.RecorderFailStopTests()
  with tempfile.TemporaryDirectory() as tmp:
   root=Path(tmp);config,cell,guards=h.fixture(root,cap=3);h.append_settled(root,'readiness',h.outcome());ledger=m.ledger_path(root,'readiness');dispatch=json.loads(ledger.read_bytes().splitlines()[0]);dispatch['attempt_id']='unsettled'
   with ledger.open('a') as f:f.write(json.dumps(dispatch)+'\n')
   with patch('controller.reviewed_recorder_capacity_loss') as reviewed,patch('controller.session_clients') as clients:
    with self.assertRaises(RuntimeError):m.run_block(root,config,'readiness')
    reviewed.assert_not_called();clients.assert_not_called()

if __name__=='__main__':unittest.main(verbosity=2)
