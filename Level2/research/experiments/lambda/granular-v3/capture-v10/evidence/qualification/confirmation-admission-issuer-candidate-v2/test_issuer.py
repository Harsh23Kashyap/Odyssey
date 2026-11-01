import copy,importlib.util,json,tempfile,unittest
from pathlib import Path
s=importlib.util.spec_from_file_location('issuer',Path(__file__).with_name('issuer.py'));i=importlib.util.module_from_spec(s);s.loader.exec_module(i)
class FixtureNative:
 mode='SYNTHETIC_ONLY'
 def __init__(self,source,index):self.source=source;self.index=index;self.calls=[]
 def verify_sources(self,r):return self.source
 def require_gate(self,r,n):self.calls.append(n)
 def validate_model(self,m):i.need(m.get('valid_fixture')is True,'INVALID_MODEL')
 def validate_mapping(self,r,m,b,s):i.need(m.get('status')=='VALIDATED_NATIVE_EXTRACTION','MAPPING')
 def replay(self,m,p):i.need(p.get('fixture_numeric_replay')is True,'REPLAY')
 def runtime(self,reader,config,order,records,dispatch):
  reader.read(self.index);identity={'worker_package_sha256':'worker'};return {'identity':identity},{'terminal_full_block':True,'deployment_cohort':identity},identity,{'validated_generation_index_ref':self.index}
 def validate_terminal(self,r,t,d):i.need(t.get('qualification',{}).get('benchmark_eligible')in (True,False),'ELIGIBILITY')
class Tests(unittest.TestCase):
 def put(self,path,obj,raw=False):
  p=self.root/path;p.parent.mkdir(parents=True,exist_ok=True);b=obj if raw else i.encoded(obj);p.write_bytes(b);return {'path':path,'bytes':len(b),'sha256':i.sha(b)}
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.root=Path(self.tmp.name).resolve();a={};a['config']=self.put('config/campaign.json',{'campaign_id':'fixture'});a['protocol']=self.put('python/model_production_adapter/analysis/model-protocol.json',{});a['catalog']=self.put('config/preinvoke-catalog.json',{});source_rows=[]
  for x in list(a.values()):
   archive='evidence/source/objects/'+x['sha256'];self.put(archive,(self.root/x['path']).read_bytes(),True);source_rows.append(dict(x,archived_path=archive))
  a['source_freeze']=self.put('evidence/source/freeze.json',{'artifacts':source_rows});a['build']=self.put('evidence/build/manifest.json',{'source_freeze_sha256':a['source_freeze']['sha256'],'package_sha256':'worker'});a['mapping']=self.put('evidence/validation/operator-mapping.json',{'status':'VALIDATED_NATIVE_EXTRACTION','build_sha256':'worker'});a['model']=self.put('evidence/models/frozen.json',{'valid_fixture':True,'model_sha256':'model','campaign_id':'fixture','protocol_sha256':a['protocol']['sha256'],'static_identity':{'source_sha256':a['catalog']['sha256']}});a['order']=self.put('evidence/orders/confirmation.json',{})
  request={'campaign_id':'fixture','block':'confirmation','cell_id':'cell','attempt_id':'attempt'};rr=self.put('evidence/attempts/confirmation/attempt/request.json',request);self.ledger=[dict(request,record_type='DISPATCH',request_path=rr['path'],request_sha256=rr['sha256'],dispatch_started_utc_ns=20,deployment_identity={'package_sha256':'worker'}),dict(request,record_type='OUTCOME',qualification={'benchmark_eligible':True})];a['ledger']=self.put('evidence/raw/confirmation.jsonl',b''.join(i.encoded(x)for x in self.ledger),True);pred=self.put('evidence/attempts/confirmation/attempt/prediction.json',dict(request,request_sha256=rr['sha256'],model_sha256='model',issued_utc_ns=10,fixture_numeric_replay=True));index=self.put('evidence/deployment/fixture/index.json',{});self.native=FixtureNative(a['source_freeze']['sha256'],index);self.context={'schema':'CONFIRMATION_ADMISSION_CONTEXT_V1','block':'confirmation_current','evidence_mode':'SYNTHETIC_ONLY','campaign_id':'fixture','artifacts':a,'predictions':{'attempt':pred}}
  self.receipts={}
  for name in i.GATES:
   result={};outputs=[]
   for gate,key in [('freeze-source','source_freeze'),('build','build'),('freeze','model'),('operator-mapping','mapping')]:
    if name==gate:outputs=[a[key]]
   if name=='deploy':outputs=[index]
   if name=='qualification':result={'status':'QUALIFIED_INSTRUMENTED_TIMINGS'}
   if name=='confirmation':result={'state':'CAPTURE_COMPLETE'}
   if name=='platform-confirmation':result={'platform_gate_eligible':True,'ledger_binding':{'terminal_full_block':True,'deployment_cohort':{'worker_package_sha256':'worker'}}}
   receipt={'status':'SUCCEEDED','result':result,'outputs':outputs,'inputs':[]};ref=self.put('evidence/actions/'+name+'/terminal.json',receipt);self.put('evidence/gates/'+name+'.json',{'receipt_path':ref['path'],'receipt_sha256':ref['sha256']});self.receipts[name]=receipt
 def derive(self):return i.derive(self.root,self.context,self.native)
 def change_gate(self,name,**changes):
  d=self.receipts[name];d.update(changes);ref=self.put('evidence/actions/'+name+'/terminal.json',d);self.put('evidence/gates/'+name+'.json',{'receipt_path':ref['path'],'receipt_sha256':ref['sha256']})
 def test_positive_genuine_function_gate_graph_fixture(self):
  d=self.derive();self.assertEqual(d['status'],'ADMITTED');self.assertEqual(d['block'],'confirmation_current');self.assertEqual(d['native_qualification_status'],'QUALIFIED_INSTRUMENTED_TIMINGS');self.assertEqual(d['permissions_granted'],[]);self.assertEqual(len(self.native.calls),len(i.GATES)*2)
 def test_missing_or_failed_platform(self):
  self.change_gate('platform-confirmation',result={'platform_gate_eligible':False})
  with self.assertRaisesRegex(ValueError,'COMPLETED_CONFIRMATION'):self.derive()
 def test_stale_source_or_invalid_model(self):
  self.native.source='foreign'
  with self.assertRaisesRegex(ValueError,'CURRENT_SOURCE'):self.derive()
  self.native.source=self.context['artifacts']['source_freeze']['sha256'];self.context['artifacts']['model']=self.put('evidence/models/frozen.json',{'valid_fixture':False})
  with self.assertRaisesRegex(ValueError,'INVALID_MODEL'):self.derive()
 def test_native_qualification_not_relabelled(self):
  self.change_gate('qualification',result={'status':'ADMITTED'})
  with self.assertRaisesRegex(ValueError,'NATIVE_QUALIFICATION'):self.derive()
 def test_pending_duplicate_or_orphan(self):
  for rows in [self.ledger[:-1],self.ledger+[self.ledger[0]],list(reversed(self.ledger))]:
   self.context['artifacts']['ledger']=self.put('evidence/raw/confirmation.jsonl',b''.join(i.encoded(x)for x in rows),True)
   with self.assertRaises(ValueError):self.derive()
 def test_late_prediction_missing_and_wrongworker(self):
  ref=self.context['predictions']['attempt'];pred=json.loads((self.root/ref['path']).read_bytes());pred['issued_utc_ns']=20;self.context['predictions']['attempt']=self.put(ref['path'],pred)
  with self.assertRaisesRegex(ValueError,'PREDISPATCH'):self.derive()
  self.context['predictions']={}
  with self.assertRaisesRegex(ValueError,'COMPLETE_SETTLED'):self.derive()
 def test_reserve_sealed_symlink_escape(self):
  for p in ['evidence/raw/reserve.jsonl','evidence/attempts/reserve/a/x','evidence/any-sealed/x','../x']:
   with self.subTest(p=p),self.assertRaises(ValueError):i.Reader(self.root).path(p)
  p=self.root/'link';p.symlink_to(self.root/'config/campaign.json')
  with self.assertRaisesRegex(ValueError,'SYMLINK'):i.Reader(self.root).ref('link')
 def test_freeze_gate_must_output_actual_model(self):
  self.change_gate('freeze',outputs=[])
  with self.assertRaisesRegex(ValueError,'CANONICAL_GATE_OUTPUT'):self.derive()
if __name__=='__main__':unittest.main()
