"""Unmocked successor/predecessor charge validation on copied readiness-only bytes."""
import hashlib,json,tempfile,unittest
from pathlib import Path
from types import SimpleNamespace
import readiness_budget_epoch_admission as a
from readiness_budget_epoch_policy import create_validated_ledger_state
ROOT=next(p for p in Path(__file__).resolve().parents if(p/'python/record_command.py').is_file())
OLD='evidence/reviews/deployment-generation-restarts/readiness.json'
def sha(b):return hashlib.sha256(b).hexdigest()
class NativeRestartPredecessorTests(unittest.TestCase):
 def exercise(self,variant):
  original=(ROOT/OLD).read_bytes();self.assertEqual(sha(original),'438bbaceaa09c94171fd5680e476ab54e44c6d8b0bedc6b85aae7786871e2445');old=json.loads(original)
  # Only already-authorized readiness ledger bytes copied; reserve never accessed.
  ledgerraw=(ROOT/'evidence/raw/readiness.jsonl').read_bytes();contract=json.loads((ROOT/a.CONTRACT_REL).read_bytes())
  with tempfile.TemporaryDirectory() as temp:
   root=Path(temp)
   def put(rel,raw):p=root/rel;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(raw);return p
   predecessor=put(OLD,original);ledger=put('evidence/raw/readiness.jsonl',ledgerraw)
   state=create_validated_ledger_state(ledger,contract)
   g=SimpleNamespace(directory=root/'evidence/deployment/synthetic-unmocked',source_freeze_sha256='a'*64,build_manifest_sha256='b'*64,worker_package_sha256='c'*64,telemetry_layer_sha256='d'*64,function_prefix='synthetic-unmocked')
   dep={'function_name':'synthetic-unmocked-m10240','version':'1','package_sha256':'c'*64};index={'functions':[dict(dep,memory_mb=10240)]};idx=put(str((g.directory/'index.json').relative_to(root)),json.dumps(index).encode())
   hashes={};dispatch={};outcomes={}
   for line in ledgerraw.splitlines(keepends=True):
    row=json.loads(line);kind=row.get('record_type');attempt=row.get('attempt_id')
    if kind=='DISPATCH':dispatch[attempt]=row
    if kind in ('OUTCOME','RESOLUTION'):outcomes[attempt]=row
    if kind in ('DISPATCH','OUTCOME','RESOLUTION'):hashes[kind,attempt]=sha(line)
   self.assertEqual(set(dispatch),set(outcomes))
   reviewed=[{'attempt_id':attempt,'dispatch_line_sha256':hashes['DISPATCH',attempt],'outcome_line_sha256':hashes[row['record_type'],attempt],'record_type':row['record_type'],'prior_deployment_identity':dispatch[attempt]['deployment_identity']}for attempt,row in outcomes.items()]
   review={'schema_version':1,'status':'ENGINEERING_REVIEWED_RESTART_APPROVED','decision':'CONTINUE_WITH_CURRENT_DEPLOYMENT_GENERATION','block':'readiness','current_generation':a._generation_dict(g),'deployment_index_sha256':sha(idx.read_bytes()),'reviewed_by':'offline synthetic test','reviewed_utc':'2026-11-06T00:00:00Z','rationale':'Unmocked predecessor/full-prefix charge verification; no actual approval','baseline_ledger_prefix_bytes':len(ledgerraw),'baseline_ledger_prefix_sha256':sha(ledgerraw),'predecessor_restart_review_ref':{'path':OLD,'bytes':len(original),'sha256':sha(original)},'predecessor_ledger_prefix_bytes':old['baseline_ledger_prefix_bytes'],'predecessor_ledger_prefix_sha256':old['baseline_ledger_prefix_sha256'],'reviewed_historical_attempts':reviewed}
   raw=(json.dumps(review,sort_keys=True)+'\n').encode()
   if variant=='missing':predecessor.unlink()
   if variant=='changed':predecessor.write_bytes(original+b' ')
   if variant=='ok':
    rel,digest,ids,deployments=a._reviewed_native_epoch_postbaseline_charges(root,{},g,index,dep,state,raw)
    expected=set(state.dispatches)-set(state.baseline_dispatches);self.assertEqual(set(ids),expected);self.assertEqual(set(deployments),expected);self.assertEqual(rel,a.NATIVE_EPOCH_RESTART_REVIEW_REL);self.assertEqual(digest,sha(raw));self.assertEqual(predecessor.read_bytes(),original)
   else:
    with self.assertRaisesRegex(ValueError,'INPUT_MISSING|PREDECESSOR_REVIEW_NOT_PRESERVED'):a._reviewed_native_epoch_postbaseline_charges(root,{},g,index,dep,state,raw)
 def test_valid_immutable_predecessor_and_successor_full_prefix(self):self.exercise('ok')
 def test_missing_predecessor_refused(self):self.exercise('missing')
 def test_changed_predecessor_refused(self):self.exercise('changed')
if __name__=='__main__':unittest.main()
