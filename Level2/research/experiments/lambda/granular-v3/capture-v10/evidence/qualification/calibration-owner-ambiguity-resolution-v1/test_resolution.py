import sys
sys.dont_write_bytecode=True
import ast,copy,hashlib,importlib.util,json,tempfile,unittest
from pathlib import Path
from contextlib import ExitStack
from unittest.mock import patch
H=Path(__file__).resolve().parent;R=H.parents[2]
s=importlib.util.spec_from_file_location('one_owner_ambiguity_resolution',H/'resolve.py');m=importlib.util.module_from_spec(s);s.loader.exec_module(m)
def put(r,rel,v,raw=False):
 p=r/rel;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(v if raw else m.canonical(v)+b'\n');return m.digest(p.read_bytes())
def putrows(r,rel,rows):return put(r,rel,b''.join(m.canonical(v)+b'\n' for v in rows),True)
class Tests(unittest.TestCase):
 def fixture(self,r):
  stack=ExitStack();pkg=r/'evidence/qualification/protocol';pkg.mkdir(parents=True);stack.enter_context(patch.object(m,'HERE',pkg));stack.enter_context(patch.object(m,'ROOT',r))
  cfg={'campaign_id':m.CAMPAIGN,'blocks':{'calibration':{'cap':8,'conditioning':2,'retained':3},'readiness':{},'reserve':{}},'related_campaign_roots':[]};cfgsha=put(r,'config/campaign.json',cfg);dummysha=put(r,'evidence/gates/readiness.json',{'static':'qualified fixture only'});baseline={'status':'ROOT_REVIEWED_MEASUREMENT_BASELINE','block':'calibration','global_ceiling':15584,'shared_block_allocation':634,'required_file_pins':{'config/campaign.json':cfgsha,'evidence/gates/readiness.json':dummysha}};stack.enter_context(patch.object(m,'BASELINE_SHA',put(r,m.BASELINE_REL,baseline)))
  owner=json.loads((R/m.OWNER_REL).read_bytes());stack.enter_context(patch.object(m,'OWNER_SHA',put(r,m.OWNER_REL,owner)));pending='evidence/qualification/calibration-r4-recovery-v1/owner-decision.pending.json';put(r,pending,(R/pending).read_bytes(),True)
  realrows=[json.loads(x) for x in (R/m.LEDGER_REL).read_bytes().splitlines()];ledgerhash=putrows(r,m.LEDGER_REL,realrows);snapshot=json.loads((R/m.SNAPSHOT_REL).read_bytes())
  for f in snapshot['files']:put(r,f['path'],(R/f['path']).read_bytes(),True)
  snapshot['calibration_ledger_sha256']=ledgerhash;stack.enter_context(patch.object(m,'SNAPSHOT_SHA',put(r,m.SNAPSHOT_REL,snapshot)))
  # Keep the actual original analysis dispatch shape; construct clearly synthetic verified-byte evidence.
  orig=[json.loads(x) for x in (R/m.ANALYSIS_REL).read_bytes().splitlines()];dispatch=next(v for v in orig if v.get('record_type')=='DISPATCH' and v.get('attempt_id')==m.SESSION)
  objects=[]
  for n in range(8):
   rel='evidence/qualification/synthetic-session/object-'+str(n)+'.json';sha=put(r,rel,{'object':n});objects.append({'verification':'DOWNLOADED_FULL_OBJECT_SHA256','path':rel,'sha256':sha,'bytes':(r/rel).stat().st_size})
  evidence={'schema_version':1,'session_id':m.SESSION,'terminal_status':'PARTIAL','session_end_status':'EXPIRED_INSUFFICIENT_JOB_HEADROOM','session_end_closed':False,'job_integrity_status':'ALL_THREE_ORIGINAL_JOBS_VERIFIED_COMPLETE','jobs_succeeded':3,'jobs_failed':0,'job_refs':[{'attempt_id':a,'manifest_sha256':h} for a,h in m.JOBS],'objects':objects};erel='evidence/qualification/synthetic-session/terminal.json';esha=put(r,erel,evidence);term={'record_type':'OUTCOME','attempt_id':m.SESSION,'terminal_status':'PARTIAL','dispatch_sha256':m.digest(m.canonical(dispatch)+b'\n'),'evidence_path':erel,'evidence_sha256':esha};putrows(r,m.ANALYSIS_REL,[dispatch,term]);putrows(r,m.REGISTRY_REL,[{'fixture':'unchanged jobs'}]);putrows(r,m.BUDGET_REL,[{'fixture':'unchanged budget'}]);(r/'evidence/raw/reserve.jsonl').write_text('DO NOT READ');(r/'evidence/locks').mkdir();(r/'evidence/locks/campaign.lock').touch();(r/'evidence/locks/shared-dispatch-budget.lock').touch()
  return stack,pkg
 def review(self,r,plan):
  p=r/'evidence/qualification/root-review.json';put(r,str(p.relative_to(r)),{'status':'ROOT_REVIEWED_OWNER_AMBIGUITY_RESOLUTION','source_sha256':m.digest(Path(m.__file__).read_bytes()),'plan':plan});return p
 def test_exact_plan_and_one_append_no_refund_no_cap_edit(self):
  with tempfile.TemporaryDirectory() as t:
   r=Path(t).resolve();stack,pkg=self.fixture(r)
   with stack:
    before=m.bytes_at(r,m.LEDGER_REL);cfg=m.bytes_at(r,'config/campaign.json');analysis=m.bytes_at(r,m.ANALYSIS_REL);plan=m.build_plan(r);review_path=self.review(r,plan);out=m.apply(r,review_path);after=m.bytes_at(r,m.LEDGER_REL);self.assertTrue(after.startswith(before));extra=after[len(before):].splitlines();self.assertEqual(len(extra),1);row=json.loads(extra[0]);self.assertEqual(row['outcome'],'OWNER_ACCEPTED_TRANSPORT_AMBIGUITY');self.assertFalse(row['qualification']['benchmark_eligible']);self.assertFalse(row['attempt_cap_refunded']);self.assertIsNone(row['timing_values']);self.assertIsNone(row['observation']['request_id']);self.assertEqual(m.bytes_at(r,'config/campaign.json'),cfg);self.assertEqual(m.bytes_at(r,m.ANALYSIS_REL),analysis);self.assertEqual(out['worker_invocations'],0)
    with self.assertRaises(ValueError):m.apply(r,review_path)
 def test_owner_source_archive_error_and_other_pending_tamper_rejected(self):
  for variant in ('owner','gate','archive','error','other-pending','audit-not-terminal','duplicate-terminal','request'):
   with self.subTest(variant=variant),tempfile.TemporaryDirectory() as t:
    r=Path(t).resolve();stack,pkg=self.fixture(r)
    if variant=='owner':put(r,m.OWNER_REL,{'status':'APPROVED'})
    elif variant=='gate':put(r,'evidence/gates/readiness.json',{})
    elif variant=='archive':put(r,'evidence/qualification/synthetic-session/object-0.json',{})
    elif variant in ('error','request'):
     snap=json.loads((r/m.SNAPSHOT_REL).read_bytes());ref=snap['files'][1 if variant=='error' else 0];put(r,ref['path'],{})
    elif variant=='other-pending':putrows(r,'evidence/raw/readiness.jsonl',[{'record_type':'DISPATCH','attempt_id':'foreign'}])
    elif variant=='audit-not-terminal':putrows(r,m.ANALYSIS_REL,m.rows_at(r,m.ANALYSIS_REL)[:1])
    elif variant=='duplicate-terminal':putrows(r,m.ANALYSIS_REL,m.rows_at(r,m.ANALYSIS_REL)+[m.rows_at(r,m.ANALYSIS_REL)[-1]])
    with stack,self.assertRaises(ValueError):m.build_plan(r)
 def test_native_cellstate_conditioning_resets_and_charge_remains(self):
  tree=ast.parse((R/'python/controller.py').read_text());node=next(x for x in tree.body if isinstance(x,ast.ClassDef) and x.name=='CellState');env={};exec(compile(ast.Module(body=[node],type_ignores=[]),'actual-native-CellState','exec'),env);cls=env['CellState'];definition={'conditioning':2,'retained':3,'cap':8};d=lambda aid:{'record_type':'DISPATCH','attempt_id':aid,'cell_id':m.CELL};ok=lambda aid:{'record_type':'OUTCOME','attempt_id':aid,'cohort':'conditioning','observation':{'process_uuid':'p','lifecycle':{'classification':'warm'}},'qualification':{'benchmark_eligible':True}};records=[d('prior1'),ok('prior1'),d('prior2'),ok('prior2'),d(m.ATTEMPT)];state=cls(definition,records,cell_id=m.CELL);self.assertEqual(state.conditioned,2);state.consume(m.resolution_row({},'evidence','hash'));self.assertEqual(state.conditioned,0);self.assertEqual(state.retained,0);self.assertEqual(len(state.dispatches),3);self.assertEqual(state.pending,[])
 def test_held_lock_and_review_change_refuse_before_append(self):
  with tempfile.TemporaryDirectory() as t:
   r=Path(t).resolve();stack,pkg=self.fixture(r)
   with stack:
    plan=m.build_plan(r);review=self.review(r,plan);before=m.bytes_at(r,m.LEDGER_REL)
    with m.locks(r),self.assertRaises(ValueError):m.apply(r,review)
    v=json.loads(review.read_bytes());v['plan']['timing_values']=0;review.write_bytes(m.canonical(v))
    with self.assertRaises(ValueError):m.apply(r,review)
    self.assertEqual(m.bytes_at(r,m.LEDGER_REL),before)
 def test_source_no_network_invoke_or_capmutation_and_no_zero_timing(self):
  tree=ast.parse(Path(m.__file__).read_text());imports=[n.names[0].name for n in ast.walk(tree) if isinstance(n,ast.Import)];self.assertFalse(set(imports)&{'boto3','requests','subprocess','socket'});row=m.resolution_row({},'e','h');self.assertEqual(row['observation']['stages_ns'],{});self.assertIsNone(row['observation']['model_stages_ns']);self.assertIsNone(row['controller_round_trip_ns']);self.assertFalse(row['execution_proven']);self.assertFalse(row['nonexecution_proven'])
if __name__=='__main__':unittest.main()
