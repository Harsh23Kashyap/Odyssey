import ast,base64,hashlib,importlib.util,json,sys,tempfile,types,unittest
from pathlib import Path
from unittest.mock import patch
H=Path(__file__).resolve().parent;R=H.parents[2];sys.path[:0]=[str(H/'candidate/python'),str(R/'python')]
def load(name,path):
 s=importlib.util.spec_from_file_location(name,path);m=importlib.util.module_from_spec(s);sys.modules[name]=m;s.loader.exec_module(m);return m
helper=load('auditor_operation_static',H/'candidate/python/auditor_operation_static.py');sys.modules['auditor_operation_static']=helper
native=load('native_auditor_session_fixture',R/'python/archive_auditor_session.py');dep=load('deployment_generation',R/'python/deployment_generation.py');sys.modules['deployment_generation']=dep
fixtures=load('native_auditor_binding_fixture',R/'tests/test_archive_auditor_session.py')
class FixtureAuthority:
 def __init__(self,root):self.root=root;self.static={};self.immutable={};self.closed=False;self.entry=True
 def assert_operation(self,root,block):
  if self.closed or root!=self.root or block!='calibration':raise ValueError('FOREIGN_OR_CLOSED_AUTHORITY')
 def assert_capsule_entry(self,module,entry):
  if not self.entry:raise ValueError('PRODUCTION_CAPSULE_EXECUTION_NOT_YET_INTEGRATED')
 def read_immutable(self,ref):
  raw=self.immutable[ref['path']]
  if 'sha256'in ref and helper.sha(raw)!=ref['sha256']:raise ValueError('IMMUTABLE_CONFLICT')
  if 'bytes'in ref and len(raw)!=ref['bytes']:raise ValueError('IMMUTABLE_CONFLICT')
  return raw
 def read_dynamic(self,name):return(self.root/name).read_bytes()
 def store_static(self,raw):key=object();self.static[key]=raw;return key
 def load_static(self,key):return self.static[key]
class Auditors(unittest.TestCase):
 def setUp(self):
  self.temp=tempfile.TemporaryDirectory();self.root=Path(self.temp.name).resolve();self.a=FixtureAuthority(self.root);self.calls={'source':0,'generation':0,'cohort':0,'lambda':0,'session_dispatch':0};self.bind=fixtures.binding();self.config={'aws':{'account':'123456789012','region':'us-east-1','bucket':'trace-bucket'},'matrix':{'memory_mb':[10240]},'platform_capture':{'mode':'cloudwatch_only'}}
  self.policy={'schema_version':1,'status':'REVIEWED_ENABLED','limits':{'combined_dispatch_ceiling':15584,'session_invocation_ceiling':1536,'job_assignment_ceiling':46752,'jobs_per_session':64},'session_ledger_path':'evidence/sessions.jsonl','job_ledger_path':'evidence/jobs.jsonl','job_registry_path':'evidence/registry.jsonl','job_status_path':'evidence/jobstatus.jsonl','binding':self.bind,'reserve_integrity_only_enabled':True,'compatibility':{'receipt_path':'evidence/compat.json','receipt_sha256':''}}
  self.write('config/campaign.json',self.config);self.write('python/archive_auditor_binding.json',self.policy);self.write('evidence/orders/readiness.json',[{'cell_id':'ready'}]);self.write('evidence/raw/readiness.jsonl',{'record_type':'OUTCOME','attempt_id':'ready','qualification':{'benchmark_eligible':True}})
  receipt=self.write('evidence/compat.json',{'accepted_readiness_attempt_ids':['ready']});self.policy['compatibility']['receipt_sha256']=helper.sha(receipt);self.write('python/archive_auditor_binding.json',self.policy)
  self.gen=dep.DeploymentGeneration('a'*64,'b'*64,'c'*64,None,'fixture',self.root/'evidence/deployment/generations'/('a'*64)/('b'*64));self.index={'schema_version':1,'generation':{k:getattr(self.gen,k)for k in ['source_freeze_sha256','build_manifest_sha256','worker_package_sha256','telemetry_layer_sha256','function_prefix']},'account':'123456789012','telemetry_layer':None,'functions':[{'memory_mb':10240,'source_freeze_sha256':'a'*64,'build_manifest_sha256':'b'*64,'package_sha256':'c'*64,'telemetry_layer_sha256':None,'telemetry_layer_arn':None,'function_name':'fixture-m10240','version':'1','configuration':{'FunctionName':'fixture-m10240','CodeSha256':base64.b64encode(bytes.fromhex('c'*64)).decode(),'Layers':[]}}]};self.write(str(dep.generation_index_path(self.gen).relative_to(self.root)),self.index)
  c=types.ModuleType('controller');c.__dict__.update(Path=Path,json=json,digest=lambda p:helper.sha(p.read_bytes()),ARCHIVE_AUDITOR_POLICY_PATH='python/archive_auditor_binding.json',GLOBAL_DISPATCH_CEILING=15584,ARCHIVE_AUDITOR_SESSION_CEILING=1536,ARCHIVE_AUDITOR_JOB_CEILING=46752,ARCHIVE_AUDITOR_SESSION_LEDGER='evidence/sessions.jsonl',ARCHIVE_AUDITOR_JOB_LEDGER='evidence/jobs.jsonl',ARCHIVE_AUDITOR_JOB_REGISTRY='evidence/registry.jsonl',ARCHIVE_AUDITOR_JOB_STATUS='evidence/jobstatus.jsonl')
  def generation(*args):self.calls['generation']+=1;return self.gen,{'compatibility_validation':{'current_generation_sha256':'d'*64}}
  def cohort(*args,**kw):self.calls['cohort']+=1;return{'current_attempt_ids':['ready'],'identity':{'fixture':'readiness'}}
  c.resolve_controller_generation=generation;c.deployment_generation_cohort=cohort;c.read_records=lambda p:[json.loads(x)for x in p.read_bytes().splitlines()if x];c.ledger_path=lambda root,block:root/'evidence/raw'/(block+'.jsonl');c.build_artifact_path=lambda root,*args:root/'worker.zip';c.platform_capture_mode=lambda config:'cloudwatch_only';c.archive_auditor_block_enabled=lambda policy,block:block!='reserve'or policy['reserve_integrity_only_enabled'];c.contained=lambda root,name:root/name;c.shared_governance_root=lambda root,config:root
  def admit(root,config,row,append):
   count=int((root/'counter').read_text());self.calls['session_dispatch']+=1
   if count>=2:raise RuntimeError('SYNTHETIC_FRESH_SESSION_CAP')
   append(row)
  c.admit_archive_auditor_session_dispatch=admit
  tree=ast.parse((H/'candidate/python/controller.py').read_text());functions=[n for n in tree.body if isinstance(n,ast.FunctionDef)and n.name in('load_archive_auditor_policy','create_archive_auditor_client')];exec(compile(ast.Module(body=functions,type_ignores=[]),'actual_staged_controller_functions','exec'),c.__dict__);self.c=c
  self.write('evidence/admission.py',None,raw=b'ROOT=None\nLEDGER=None\ndef _record_terminal(*args):return args\n');self.policy['session_ledger_path']='evidence/analysis-ledger.jsonl';c.ARCHIVE_AUDITOR_SESSION_LEDGER='evidence/analysis-ledger.jsonl';self.write('python/archive_auditor_binding.json',self.policy);(self.root/'counter').write_text('0')
  for name in ['config/campaign.json','python/archive_auditor_binding.json','evidence/compat.json','evidence/orders/readiness.json']:self.a.immutable[name]=(self.root/name).read_bytes()
  self.authority_module=types.ModuleType('frozen_operation_authority');self.authority_module.require_activation=lambda a:a if a is self.a else(_ for _ in()).throw(ValueError('OPAQUE_REQUIRED'))
  archive=types.ModuleType('archive')
  def verify(root):self.calls['source']+=1;return'fixture_full_static_proof'
  archive.verify_sources=verify
  self.mods={'controller':c,'frozen_operation_authority':self.authority_module,'archive':archive}
 def write(self,name,value,raw=None):
  p=self.root/name;p.parent.mkdir(parents=True,exist_ok=True);b=raw if raw is not None else helper.encoded(value);p.write_bytes(b);return b
 def tearDown(self):self.temp.cleanup()
 def prepare(self):
  with patch.dict(sys.modules,self.mods):return helper.prepare_auditor_static(self.root,self.config,self.a)
 def test_prepare_once_load_fresh_dynamic_without_repeated_staticproof(self):
  handle=self.prepare();self.assertEqual(self.calls['source'],1)
  with patch.dict(sys.modules,self.mods):
   one=helper.load_auditor_static(self.root,self.config,self.a,handle);two=helper.load_auditor_static(self.root,self.config,self.a,handle)
  self.assertEqual(one,two);self.assertEqual(self.calls['source'],1);self.assertEqual(self.calls['generation'],1);self.assertEqual(self.calls['cohort'],1);self.assertNotIn('session_dispatches',one)
 def test_config_readiness_order_ledger_and_index_drift_refuse(self):
  for name in ['config/campaign.json','evidence/orders/readiness.json','evidence/raw/readiness.jsonl',str(dep.generation_index_path(self.gen).relative_to(self.root))]:
   with self.subTest(name=name):
    handle=self.prepare();p=self.root/name;raw=p.read_bytes();p.write_bytes(raw+b' ')
    with patch.dict(sys.modules,self.mods),self.assertRaises(ValueError):helper.load_auditor_static(self.root,self.config,self.a,handle)
    p.write_bytes(raw)
 def test_foreign_closed_capsule_unintegrated_and_handle_refuse(self):
  self.a.entry=False
  with patch.dict(sys.modules,self.mods),self.assertRaisesRegex(ValueError,'NOT_YET_INTEGRATED'):helper.prepare_auditor_static(self.root,self.config,self.a)
  self.a.entry=True;handle=self.prepare();self.a.closed=True
  with patch.dict(sys.modules,self.mods),self.assertRaisesRegex(ValueError,'CLOSED'):helper.load_auditor_static(self.root,self.config,self.a,handle)
 def test_client_keeps_fresh_published_readback_session_and_budget_callbacks(self):
  handle=self.prepare();sessioncfg=json.dumps({'bucket':self.bind['bucket'],'campaign_id':self.bind['campaign_id'],'session_prefix':self.bind['session_prefix'],'region':self.bind['region'],'session_source_sha256':self.bind['session_runtime_source_sha256'],'auditor_source_sha256':self.bind['source_sha256'],'auditor_code_sha256':self.bind['code_sha256']},sort_keys=True,separators=(',',':'));actual={'FunctionArn':self.bind['function_arn'],'Version':self.bind['version'],'Runtime':self.bind['runtime'],'Handler':self.bind['handler'],'Role':self.bind['role_arn'],'MemorySize':self.bind['memory_mb'],'Timeout':self.bind['timeout_seconds'],'CodeSha256':base64.b64encode(bytes.fromhex(self.bind['code_sha256'])).decode(),'Environment':{'Variables':{'AUDITOR_CODE_SHA256':self.bind['code_sha256'],'AUDITOR_SESSION_CONFIG':sessioncfg}}}
  owner=self
  class Lambda:
   def get_function_configuration(self,**kwargs):owner.calls['lambda']+=1;return dict(actual)
  class Session:
   def client(self,kind,**kwargs):return Lambda()if kind=='lambda'else object()
  fakeconfig=types.ModuleType('botocore.config');fakeconfig.Config=lambda **kwargs:kwargs
  # Actual native binding/live-config validator and actual SessionClient constructor;
  # terminal callback adapter uses fixture admission module scope set by loader seam.
  def callback(root,module,expected_ledger_path):return lambda *args:args
  original=native.existing_admission_terminal_callback
  with patch.dict(sys.modules,{**self.mods,'archive_auditor_session':native,'botocore.config':fakeconfig}),patch.object(native,'existing_admission_terminal_callback',callback):
   first=self.c.create_archive_auditor_client(self.root,self.config,Session(),'calibration',operation_authority=self.a,auditor_static_handle=handle);second=self.c.create_archive_auditor_client(self.root,self.config,Session(),'calibration',operation_authority=self.a,auditor_static_handle=handle)
   self.assertIsInstance(first,native.SessionClient);self.assertIsNot(first,second);self.assertEqual(self.calls['lambda'],2);self.assertEqual(self.calls['source'],1);self.assertEqual(first._next_job,0);self.assertEqual(second._next_job,0)
   seen=[];first.dispatch_admission({'session_id':'one'},seen.append);(self.root/'counter').write_text('2')
   with self.assertRaisesRegex(RuntimeError,'FRESH_SESSION_CAP'):second.dispatch_admission({'session_id':'two'},seen.append)
   self.assertEqual(len(seen),1)
   actual['Version']='999'
   with self.assertRaises(native.SessionAuditError):self.c.create_archive_auditor_client(self.root,self.config,Session(),'calibration',operation_authority=self.a,auditor_static_handle=handle)
 def test_legacy_disabled_policy_retains_no_client_and_no_authority(self):
  with patch.object(self.c,'load_archive_auditor_policy',return_value=None):self.assertIsNone(self.c.create_archive_auditor_client(self.root,self.config,object(),'calibration'))
 def test_legacy_none_unchanged_and_mixed_or_reserve_optin_refuses(self):
  with self.assertRaisesRegex(ValueError,'TOGETHER'):self.c.create_archive_auditor_client(self.root,self.config,object(),'calibration',operation_authority=self.a)
  with self.assertRaisesRegex(ValueError,'BLOCK_SCOPE'):self.c.create_archive_auditor_client(self.root,self.config,object(),'reserve',operation_authority=self.a,auditor_static_handle=object())
if __name__=='__main__':unittest.main()
