import importlib.util,json,sys,tempfile,unittest
from pathlib import Path
HERE=Path(__file__).resolve().parent;sys.path.insert(0,str(HERE));import issuer as a,automatic as m
ROOT=HERE.parents[2]
class Tests(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.r=Path(self.tmp.name).resolve();self.reader=a.Reader(self.r)
  spec=importlib.util.spec_from_file_location('originalresolver',ROOT/m.GEN);self.g=importlib.util.module_from_spec(spec);spec.loader.exec_module(self.g)
 def put(self,p,v,raw=False):
  q=self.r/p;q.parent.mkdir(parents=True,exist_ok=True);q.write_bytes(v if raw else a.encoded(v));return self.reader.ref(p)
 def fixture(self):
  ident=self.put('evidence/qualification/identity.json',{});inventory=self.put('evidence/qualification/identities.json',{'artifacts':[{'role':role,'ref':ident}for role in ('build','config','sql','data','reference')]});ledger=[];predictions={}
  for aid in ('a','b'):
   request={'campaign_id':'fixture','block':'confirmation','cell_id':'cell','attempt_id':aid,'expected_identities':{role:ident['sha256']for role in ('build','config','sql','data','reference')}};rr=self.put('evidence/attempts/confirmation/'+aid+'/request.json',request);pr=self.put('evidence/attempts/confirmation/'+aid+'/prediction.json',{});predictions[aid]=pr;ledger.extend([dict(request,record_type='DISPATCH',request_path=rr['path'],request_sha256=rr['sha256']),dict(request,record_type='OUTCOME',qualification={'benchmark_eligible':False})])
  lr=self.put('evidence/raw/confirmation.jsonl',b''.join(a.encoded(x)for x in ledger),True);analysis=self.put('evidence/raw/analysis.jsonl',b'',True);policy=self.put('evidence/qualification/policy.json',{'session_ledger_path':analysis['path'],'binding':{}});objects=self.put('evidence/qualification/objects.json',{'objects':[]});f=self.put('evidence/qualification/freeze.json',{});context={'campaign_id':'fixture','evidence_mode':'SYNTHETIC_ONLY','predictions':predictions,'artifacts':{'ledger':lr,'mapping':f,'source_freeze':f,'protocol':f,'model':f}};resolver={'identity_inventory_ref':inventory,'original_object_inventory_ref':objects,'analysis_ledger_ref':analysis,'auditor_policy_ref':policy,'repetitions':10,'target_boundary':'fixture','report_path':'evidence/reports/confirmation.json'};return context,resolver,f
 def test_auto_all_attempt_bindings_no_manual_rows(self):
  c,r,f=self.fixture();v=m.bind(self.reader,c,r,f,{'records':f,'feasibility':f},self.g);self.assertEqual(set(v['closure_spec']['attempt_inputs']),{'a','b'});self.assertEqual(v['attempt_count'],2);self.assertEqual(v['closure_spec']['evidence_mode'],'SYNTHETIC_ONLY')
 def test_objects_missing_and_conflicting_original(self):
  proof={'sha256':'a'*64,'bytes':4};objects=m.Objects(self.reader,{'objects':[]});ref,error=objects.resolve('bucket','key',proof,'a','job');self.assertIsNone(ref);self.assertEqual(error['reason'],'ORIGINAL_OBJECT_NOT_IN_DECLARED_INVENTORY');self.assertEqual((error['bucket'],error['key'],error['sha256'],error['bytes']),('bucket','key','a'*64,4))
  with self.assertRaisesRegex(ValueError,'AMBIGUOUS'):m.Objects(self.reader,{'objects':[{'bucket':'b','key':'k','version_id':None,'sha256':'a','bytes':1,'local_ref':{}},{'bucket':'b','key':'k','version_id':None,'sha256':'x','bytes':1,'local_ref':{}}]})
 def test_prediction_locator_tamper_and_pending_refuse(self):
  c,r,f=self.fixture();c['predictions']['a']=f
  with self.assertRaisesRegex(ValueError,'PREDICTION_LOCATOR'):m.bind(self.reader,c,r,f,{},self.g)
 def test_original_object_reserve_ref_denied(self):
  row={'bucket':'b','key':'k','version_id':None,'sha256':'a'*64,'bytes':1,'local_ref':{'path':'evidence/raw/reserve.jsonl','bytes':1,'sha256':'a'*64}};objects=m.Objects(self.reader,{'objects':[row]})
  with self.assertRaises(ValueError):objects.resolve('b','k',row,'a','job')
if __name__=='__main__':unittest.main()
