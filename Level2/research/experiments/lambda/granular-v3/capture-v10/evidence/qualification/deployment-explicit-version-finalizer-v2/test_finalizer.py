import ast,base64,copy,importlib.util,json,tempfile,types,unittest
from pathlib import Path
from unittest.mock import Mock,patch
H=Path(__file__).resolve().parent;ROOT=H.parents[2];s=importlib.util.spec_from_file_location('finalizer',H/'finalize_receipts.py');m=importlib.util.module_from_spec(s);s.loader.exec_module(m)
class Finalizer(unittest.TestCase):
 @classmethod
 def setUpClass(cls):
  cls.plan=json.loads((H/'plan.json').read_bytes());cls.item=cls.plan['functions'][0];cls.intent=json.loads(m.read(ROOT,cls.item['create_intent_ref']));cls.expected=cls.intent['expected'];cls.tags=cls.intent['tags']
  p=ROOT/'python/controller.py';tree=ast.parse(p.read_bytes());nodes=[n for n in tree.body if isinstance(n,ast.FunctionDef)and n.name=='validate_function'];ns={'base64':base64};exec(compile(ast.Module(body=nodes,type_ignores=[]),'actual-native-validator','exec'),ns);cls.native=staticmethod(ns['validate_function'])
  cls.layer=json.loads((ROOT/'evidence/deployment/generations'/cls.plan['source_freeze_sha256']/cls.plan['build_manifest_sha256']/'telemetry-layer.json').read_bytes());cls.config=json.loads((ROOT/'config/campaign.json').read_bytes())
 def client(self):
  client=Mock();base=f"arn:aws:lambda:{self.config['aws']['region']}:{self.config['aws']['account']}:function:{self.expected['FunctionName']}";actual=dict(copy.deepcopy(self.expected),Layers=[{'Arn':self.layer['arn']}],CodeSha256=base64.b64encode(bytes.fromhex(self.plan['worker_package_sha256'])).decode(),State='Active',LastUpdateStatus='Successful',FunctionArn=base,Version='$LATEST')
  qualified=dict(copy.deepcopy(actual),FunctionArn=base+':1',Version='1');client.get_function_configuration.side_effect=[actual,qualified];client.list_tags.return_value={'Tags':self.tags};client.get_layer_version.return_value=dict(LayerVersionArn=self.layer['arn'],Version=self.layer['version'],Description=self.layer['description'],CompatibleArchitectures=['x86_64'],CompatibleRuntimes=['provided.al2023'],Content={'CodeSha256':base64.b64encode(bytes.fromhex(self.layer['package_sha256'])).decode(),'Location':'signed-url-must-not-persist'})
  return client,actual,qualified
 def readback(self,client):return m.live_readback(client,self.expected,'1',self.plan['worker_package_sha256'],self.tags,self.config,self.layer,self.native)
 def test_all_four_actual_create_evidence_and_action_stdout_bindings(self):
  for item in self.plan['functions']:
   intent=json.loads(m.read(ROOT,item['create_intent_ref']));version,proof=m.check_create_evidence(ROOT,self.plan,item,intent['expected'],intent['tags']);self.assertEqual(version,'1');self.assertFalse(proof['list_versions_performed']);self.assertFalse(proof['version_uniqueness_claimed'])
 def test_tampered_action_stdout_or_nonimmutable_version_refused(self):
  original=m.read
  def bad(root,ref):
   raw=original(root,ref)
   if ref==self.item['create_action_stdout_ref']:
    d=json.loads(raw);d['version']='2';return json.dumps(d).encode()
   return raw
  with patch.object(m,'read',side_effect=bad):
   with self.assertRaisesRegex(ValueError,'STDOUT_RESULT'):m.check_create_evidence(ROOT,self.plan,self.item,self.expected,self.tags)
 def test_live_explicit_qualified_config_no_listing_and_no_signed_url(self):
  client,_,_=self.client();q,proof=self.readback(client);self.assertEqual(q['Version'],'1');self.assertNotIn('signed-url',json.dumps(proof));client.list_versions_by_function.assert_not_called();client.create_function.assert_not_called();client.invoke.assert_not_called()
 def test_wrong_live_qualified_version_arn_or_code_refused(self):
  for field,value in [('Version','2'),('FunctionArn','arn:aws:lambda:us-west-1:999999999999:function:foreign:1'),('CodeSha256','wrong')]:
   client,latest,qualified=self.client();qualified[field]=value;client.get_function_configuration.side_effect=[latest,qualified]
   with self.assertRaises(ValueError):self.readback(client)
 def test_foreign_owner_or_layer_refused(self):
  client,_,_=self.client();client.list_tags.return_value={'Tags':{'campaign':'foreign'}}
  with self.assertRaisesRegex(ValueError,'OWNER_TAGS'):self.readback(client)
  client,_,_=self.client();client.get_layer_version.return_value['Content']['CodeSha256']='wrong'
  with self.assertRaisesRegex(ValueError,'LAYER_MISMATCH'):self.readback(client)
 def test_native_consumer_accepts_extra_provenance_row(self):
  client,_,_=self.client();actual,live=self.readback(client);generation=types.SimpleNamespace(source_freeze_sha256=self.plan['source_freeze_sha256'],build_manifest_sha256=self.plan['build_manifest_sha256'],worker_package_sha256=self.plan['worker_package_sha256']);row=m.native_row(1769,generation,self.layer,actual,'1',{'list_versions_performed':False});self.native(row['configuration'],self.expected,self.plan['worker_package_sha256']);self.assertEqual(row['version'],'1')
 def test_publish_writes_only_function_rows_after_intent_and_preserves_resume(self):
  with tempfile.TemporaryDirectory()as d:
   base=Path(d).resolve();g=types.SimpleNamespace(directory=base/'generation');g.directory.mkdir();audit=base/'audit';writes=[]
   row={'memory_mb':1769,'configuration':{'Version':'1','ResponseMetadata':{'RequestId':'old'}},'explicit_create_version_receipt_provenance':{'selection':'actual','live_readback':{'request':'old'}}}
   def write(path,value):
    path.parent.mkdir(parents=True,exist_ok=True)
    with path.open('x')as f:json.dump(value,f)
    writes.append(path)
   args=dict(review_ref={'sha256':'review'},plan_ref={'sha256':'plan'},tool_ref={'sha256':'tool'},atomic_create_json=write)
   result=m.publish_rows([row],g,audit,**args);self.assertEqual(writes[0],audit/'intent.json');self.assertFalse((g.directory/'index.json').exists());self.assertFalse(result['gate_written']);self.assertTrue((g.directory/'1769.json').exists())
   changed=copy.deepcopy(row);changed['configuration']['ResponseMetadata']['RequestId']='fresh';changed['explicit_create_version_receipt_provenance']['live_readback']['request']='fresh';m.publish_rows([changed],g,audit,**args)
   self.assertEqual(json.loads((g.directory/'1769.json').read_text())['configuration']['ResponseMetadata']['RequestId'],'old')
 def test_existing_foreign_row_not_overwritten(self):
  with tempfile.TemporaryDirectory()as d:
   base=Path(d).resolve();g=types.SimpleNamespace(directory=base/'generation');g.directory.mkdir();p=g.directory/'1769.json';p.write_text('{"foreign":true}')
   def write(path,value):
    path.parent.mkdir(parents=True,exist_ok=True)
    with path.open('x')as f:json.dump(value,f)
   with self.assertRaisesRegex(ValueError,'ALREADY_EXISTS_DIFFERENT'):m.publish_rows([{'memory_mb':1769}],g,base/'audit',review_ref={},plan_ref={},tool_ref={},atomic_create_json=write)
   self.assertEqual(p.read_text(),'{"foreign":true}')

class BatchProducer(unittest.TestCase):
 @classmethod
 def setUpClass(cls):Finalizer.setUpClass.__func__(cls)
 def batch_context(self):
  tree=ast.parse((ROOT/'python/controller.py').read_bytes());names={'function_config','platform_capture_mode','validate_function'}
  nodes=[n for n in tree.body if isinstance(n,ast.FunctionDef)and n.name in names];ns={'base64':base64};exec(compile(ast.Module(body=nodes,type_ignores=[]),'actual-native-batch-functions','exec'),ns)
  cfg=copy.deepcopy(self.config);cfg['_config_sha256']=self.expected['Environment']['Variables']['CONFIG_ID'];cfg['_data_sha256']=self.expected['Environment']['Variables']['DATA_ID']
  generation=types.SimpleNamespace(source_freeze_sha256=self.plan['source_freeze_sha256'],build_manifest_sha256=self.plan['build_manifest_sha256'],worker_package_sha256=self.plan['worker_package_sha256'],telemetry_layer_sha256=self.plan['telemetry_layer_sha256'],function_prefix=self.expected['FunctionName'].rsplit('-m',1)[0],directory=ROOT/'evidence/deployment/generations'/self.plan['source_freeze_sha256']/self.plan['build_manifest_sha256'])
  # The genuine helper preflight is mocked locally; all native per-memory configs,
  # actual saved create chains and actual native consumer validator remain real.
  class Package:
   def stat(self):return types.SimpleNamespace(st_size=self.intent['s3_full_get']['bytes'])
   def __str__(self):return '/test/exact-compiled-worker.zip'
  package=Package();package.intent=self.intent
  expected=ns['function_config'](cfg,1769,self.plan['worker_package_sha256'],self.layer['arn'],self.layer['package_sha256'],generation.function_prefix)
  values=(cfg,generation,self.layer,expected,self.tags,package,self.plan['worker_package_sha256'])
  helper=types.SimpleNamespace(prepare_native=Mock(return_value=values));controller=types.SimpleNamespace(**{k:ns[k]for k in names})
  return helper,controller,cfg,values
 def run_batch(self,helper,controller,cfg,publication):
  def genuine_readback(client,expected,version,package_sha,tags,config,layer,validate):
   base=f"arn:aws:lambda:{config['aws']['region']}:{config['aws']['account']}:function:{expected['FunctionName']}"
   actual=dict(copy.deepcopy(expected),Layers=[{'Arn':layer['arn']}],CodeSha256=base64.b64encode(bytes.fromhex(package_sha)).decode(),State='Active',LastUpdateStatus='Successful',FunctionArn=base+':'+version,Version=version)
   validate(actual,expected,package_sha)
   return actual,{'qualified_configuration':actual,'list_versions_performed':False}
  with patch.object(m,'live_readback',side_effect=genuine_readback) as readback:
   result=m.validated_batch(ROOT,self.plan,helper,None,controller,client_factory=lambda c:(Mock(),{'Account':cfg['aws']['account']}),plan_ref={'sha256':'plan'},tool_ref={'sha256':'tool'},review_ref={'sha256':'review'},publication=publication)
   self.assertEqual(readback.call_count,4)
   return result
 def test_real_batch_path_two_global_preflights_and_native_consumer_all_four(self):
  helper,controller,cfg,values=self.batch_context();calls=[]
  def publish(rows,generation):
   path=ROOT/'python/deployment_generation.py';tree=ast.parse(path.read_bytes());nodes=[n for n in tree.body if isinstance(n,ast.FunctionDef)and n.name=='validate_generation_index'];ns={'base64':base64};exec(compile(ast.Module(body=nodes,type_ignores=[]),'actual-native-index-consumer','exec'),ns)
   index={'schema_version':1,'account':cfg['aws']['account'],'generation':{k:getattr(generation,k)for k in ('source_freeze_sha256','build_manifest_sha256','worker_package_sha256','telemetry_layer_sha256','function_prefix')},'functions':rows,'telemetry_layer':self.layer}
   ns['validate_generation_index'](index,generation,cfg);calls.append(rows);return {'status':'TEST_CALLBACK_NO_REAL_ROWS'}
  r=self.run_batch(helper,controller,cfg,publish);self.assertEqual(helper.prepare_native.call_count,2);self.assertEqual([c.args[1]for c in helper.prepare_native.call_args_list],[1769,1769]);self.assertEqual(len(calls),1);self.assertEqual([r['memory_mb']for r in calls[0]],[1769,3072,6144,10240]);self.assertEqual(r['global_native_preflight_calls'],2)
 def test_nonfirst_memory_postvalidation_drift_refuses_before_any_row(self):
  helper,controller,cfg,values=self.batch_context();original=controller.function_config;counts={};publication=Mock()
  def changed(config,memory,*args):
   counts[memory]=counts.get(memory,0)+1;v=original(config,memory,*args)
   if memory==6144 and counts[memory]==2:v['Timeout']+=1
   return v
  controller.function_config=changed
  with self.assertRaisesRegex(ValueError,'DURABLE_CREATE_INTENT|BATCH_CONTEXT_CHANGED'):
   self.run_batch(helper,controller,cfg,publication)
  self.assertEqual(helper.prepare_native.call_count,2);publication.assert_not_called()

if __name__=='__main__':unittest.main()
