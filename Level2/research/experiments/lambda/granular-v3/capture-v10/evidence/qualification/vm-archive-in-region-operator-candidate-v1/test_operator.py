"""Tiny source/accounting/SDK seams. Never root validators, AWS or campaign lock."""
import ast,base64,contextlib,copy,hashlib,importlib.util,io,json,os,tempfile,types,unittest,uuid
from pathlib import Path
from unittest.mock import patch
HERE=Path(__file__).resolve().parent;ROOT=HERE.parents[2]
def load(name,path):
 s=importlib.util.spec_from_file_location(name,path);m=importlib.util.module_from_spec(s);s.loader.exec_module(m);return m
m=load('finite_operator_tests',HERE/'operator.py');a=load('finite_accounting_tests',HERE/'accounting.py')
class Config(unittest.TestCase):
 def fixture(self):
  package=hashlib.sha256(b'fixturezip').hexdigest();cfg={'schema_version':1,'test':'tiny'};name='harsh-lambda-granular-v3-r10-preserve-'+package[:12];subject={'function_name':name,'function_arn':'arn:aws:lambda:us-west-1:356764711652:function:'+name+':1','version':'1','package_sha256':package,'function_config':m.expected_config(package,cfg)};actual={**subject['function_config'],'FunctionName':name,'FunctionArn':subject['function_arn'],'Version':'1','CodeSha256':base64.b64encode(bytes.fromhex(package)).decode(),'State':'Active','LastUpdateStatus':'Successful','ResponseMetadata':{'HTTPStatusCode':200,'RequestId':'synthetic-request','RetryAttempts':0}};return subject,actual
 def test_config_exact_and_every_resource_identity_mutation(self):
  s,v=self.fixture();m.verify_config(v,s)
  for key in ('Runtime','Role','Handler','Architectures','MemorySize','Timeout','EphemeralStorage','Environment','FunctionArn','Version','CodeSha256','State'):
   bad=copy.deepcopy(v);bad[key]=None
   with self.subTest(key=key),self.assertRaises(ValueError):m.verify_config(bad,s)
 def test_bundle_matches_real_handler_builder_no_execution(self):
  h=load('actual_frozen_builder',ROOT/m.HANDLER_PACKET/'builder.py');source=(ROOT/m.HANDLER_PACKET/'verifier.py').read_bytes();self.assertEqual(m.bundle(source),h.bundle_bytes());self.assertEqual(m.bundle(source),m.bundle(source))
 def test_four_prefix_ledger_transition_rejects_foreign_suffix(self):
  with tempfile.TemporaryDirectory()as t:
   p=Path(t)/'ledger';p.write_bytes(b'{"old":1}\n');before=a.prefix(p);row={'new':2};a.append(p,row);a.transition(p,before,[row]);a.append(p,{'foreign':3})
   with self.assertRaisesRegex(ValueError,'FOREIGN_SUFFIX'):a.transition(p,before,[row])
 def test_no_protected_identity_false_claim_and_no_iam_or_query_call(self):
  src=(HERE/'operator.py').read_text();self.assertIn("'original_112_protected_unchanged_claimed':False",src);self.assertEqual(src.count('response=lam.invoke('),1);self.assertNotIn('update_function_',src);self.assertNotIn('create_role(',src);self.assertNotIn('put_object(',src);self.assertIn("'PARTIAL'",src);self.assertIn('ACTUAL_SMALL_PROOF_INSPECTION_REQUIRED',src)
class Accounting(unittest.TestCase):
 def native_controller(self,root,paths,ceiling=15584):
  tree=ast.parse((ROOT/'python/controller.py').read_text());names={'_auditor_session_dispatch_count','_auditor_job_assignment_rows','assert_combined_dispatch_budget','admit_archive_auditor_session_dispatch'};env={'Path':Path,'json':json,'uuid':uuid,'ARCHIVE_AUDITOR_SESSION_CEILING':1536,'ARCHIVE_AUDITOR_JOB_CEILING':46752}
  exec(compile(ast.fix_missing_locations(ast.Module(body=[x for x in tree.body if isinstance(x,ast.FunctionDef)and x.name in names],type_ignores=[])),'<actual-native-controller-functions-test-only>','exec'),env)
  @contextlib.contextmanager
  def lock(*args):
   import fcntl
   p=root/'real-shared-test.lock'
   with p.open('a+b')as f:fcntl.flock(f.fileno(),fcntl.LOCK_EX|fcntl.LOCK_NB);yield
  def summary(*args):
   n=env['_auditor_session_dispatch_count'](paths['session_ledger_path']);return {'total_dispatches':100+n,'query_dispatches':100,'auditor_session_dispatches':n,'auditor_job_assignments':len(env['_auditor_job_assignment_rows'](paths['job_ledger_path'],paths['job_registry_path'])),'attempt_ceiling':ceiling}
  env.update(shared_budget_lock=lock,shared_budget_summary=summary);return types.SimpleNamespace(**{k:env[k]for k in names},ARCHIVE_AUDITOR_JOB_CEILING=46752)
 def fixture(self,root):
  paths={k:root/(k+'.jsonl')for k in m.LEDGER_KEYS};return paths,self.native_controller(root,paths)
 def test_genuine_native_analysis_count_one_job_and_real_terminal(self):
  with tempfile.TemporaryDirectory()as t:
   root=Path(t).resolve();paths,c=self.fixture(root);before={k:a.prefix(p)for k,p in paths.items()};sid,aid=str(uuid.uuid4()),str(uuid.uuid4());charge=a.charge(root,{'campaign_id':'synthetic'},c,paths,sid,aid,'a'*64,'b'*64,'arn:aws:lambda:us-west-1:356764711652:function:fixture:1','1','c'*64);self.assertEqual(c._auditor_session_dispatch_count(paths['session_ledger_path']),1);self.assertEqual(len(c._auditor_job_assignment_rows(paths['job_ledger_path'],paths['job_registry_path'])),1)
   status=a.job_status(paths,charge['job_assignment'],True);self.assertEqual(status['trace_integrity_status'],'NOT_APPLICABLE_STANDALONE_ARCHIVE_QUALIFICATION')
   admission=load('actual_native_terminal_fixture',ROOT/'evidence/qualification/in-region-archive-auditor-v1/deploy-stage-v1/admission.py');proof=root/'terminal.bin';proof.write_bytes(m.enc({'schema_version':1,'session_id':sid,'terminal_status':'COMPLETED','standalone_not_trace':True}))
   with patch.object(admission,'ROOT',root),patch.object(admission,'LEDGER',paths['session_ledger_path']),patch.object(admission,'_shared_lock_path',return_value=root/'native-terminal-test.lock'):terminal=admission._record_terminal(sid,'OUTCOME','COMPLETED',proof)
   self.assertEqual(terminal['record']['terminal_status'],'COMPLETED');self.assertEqual(c._auditor_session_dispatch_count(paths['session_ledger_path']),1);a.transition(paths['session_ledger_path'],before['session_ledger_path'],[charge['session_dispatch'],terminal['record']]);self.assertEqual(len(c._auditor_job_assignment_rows(paths['job_ledger_path'],paths['job_registry_path'])),1)
 def test_native_global_cap_refuses_before_any_append(self):
  with tempfile.TemporaryDirectory()as t:
   root=Path(t).resolve();paths,c=self.fixture(root);c=self.native_controller(root,paths,ceiling=100)
   with self.assertRaisesRegex(RuntimeError,'GLOBAL_ATTEMPT_CAP'):a.charge(root,{'campaign_id':'tiny'},c,paths,str(uuid.uuid4()),str(uuid.uuid4()),'a'*64,'b'*64,'qualified:1','1','c'*64)
   self.assertFalse(any(p.exists()for p in paths.values()))
 def test_replay_and_job_registry_disagreement_refuse(self):
  with tempfile.TemporaryDirectory()as t:
   root=Path(t).resolve();paths,c=self.fixture(root);sid,aid=str(uuid.uuid4()),str(uuid.uuid4());a.charge(root,{'campaign_id':'tiny'},c,paths,sid,aid,'a'*64,'b'*64,'qualified:1','1','c'*64)
   with self.assertRaises(ValueError):a.charge(root,{'campaign_id':'tiny'},c,paths,sid,aid,'a'*64,'b'*64,'qualified:1','1','c'*64)
   paths['job_registry_path'].write_bytes(b'')
   with self.assertRaises(ValueError):c._auditor_job_assignment_rows(paths['job_ledger_path'],paths['job_registry_path'])
class Proof(unittest.TestCase):
 def fixture(self):
  config={'archive':{'bucket':'b','bytes':11,'sha256':'a'*64},'proof_prefix':'prefix/job','restore_manifest_ref':{'sha256':'r'*64}};identity={'package_sha256':'p'*64,'qualified_function_arn':'qualified:1','function_version':'1'};decode={'decoded_original_count':3,'exact_index_members_modes_sizes_sha':True,'gzip_fully_drained_eof':True,'filesystem_extraction':False};rest={'count':3,'manifest_sha256':'r'*64,'plans':[{'recreated_file_written':False}for _ in range(3)]};proof={'schema_version':1,'status':'REMOTE_IN_REGION_FULL_GET_SHA_AND_TAR_RESTORE_PROOF_NOT_UNLINK','job_id':'job','config_sha256':'c'*64,'identity':identity,'decode':decode,'full_get':{'bytes':11,'sha256':'a'*64,'single_full_get':True,'all_bytes_drained':True,'automatic_retries':0},'virtual_restoration':rest,'restore_manifest_ref':config['restore_manifest_ref'],'query_invocations':0,'unlink_authorized':False};raw=m.enc(proof);result={k:proof[k]for k in ('schema_version','status','job_id','config_sha256','identity','decode','virtual_restoration','unlink_authorized')};result['proof_ref']={'bucket':'b','key':'prefix/job/proof.json','bytes':len(raw),'sha256':m.sha(raw),'version_id':None,'etag':'"tag"'};subject={'config':config,'job_id':'job','config_sha256':'c'*64,'package_sha256':'p'*64,'qualified_function_arn':'qualified:1','qualified_version':'1'}
  class Client:
   def get_object(self,**kwargs):return {'Body':io.BytesIO(raw),'ContentLength':len(raw),'ETag':'"tag"','ResponseMetadata':{'HTTPStatusCode':200,'RetryAttempts':0}}
  return subject,result,proof,Client()
 def test_small_fullproof_and_tamper_refuse(self):
  s,r,p,c=self.fixture();m.get_small_proof(c,s,r)
  for key in ('config_sha256','identity','decode','virtual_restoration'):
   bad=copy.deepcopy(r);bad[key]={}
   with self.subTest(key=key),self.assertRaises(ValueError):m.get_small_proof(c,s,bad)
if __name__=='__main__':unittest.main()

class InvokeRoute(unittest.TestCase):
 def _route(self,fail=False):
  import sys
  sys.path.insert(0,str(ROOT/'python'));import actions
  with tempfile.TemporaryDirectory()as t:
   root=Path(t).resolve();paths,c=Accounting().fixture(root);c.read_records=lambda path:[];c.ledger_path=lambda root,block:root/'evidence/raw'/(block+'.jsonl');cfg={'campaign_id':'lambda-granular-v3-capture-r10'};sid,aid,job=str(uuid.uuid4()),str(uuid.uuid4()),str(uuid.uuid4());before={k:a.prefix(p)for k,p in paths.items()};package='a'*64;name='harsh-lambda-granular-v3-r10-preserve-'+package[:12];arn=f'arn:aws:lambda:us-west-1:356764711652:function:{name}:1';subject={'job_id':job,'session_id':sid,'attempt_id':aid,'package_sha256':package,'function_name':name,'function_config':m.expected_config(package,{}),'config_sha256':'c'*64,'handler_inventory_ref':{'sha256':'b'*64},'accounting_before':before}
   def put(name,value):p=root/name;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(m.enc(value));return m.ref(root,p)
   sr=put('fixture/subject.json',subject);dr=put('fixture/deploy.json',{'subject_ref':sr,'package_sha256':package,'function_arn':arn,'version':'1'});q=put('fixture/config.json',{});rr=put('fixture/readback.json',{'status':'ACTUAL_QUALIFIED_CONFIG_AND_INDEX_GET_VERIFIED_NOT_INVOKED','subject_ref':sr,'deployment_ref':dr,'qualified_config_ref':q,'index_local_ref':q});reviewref=put('fixture/review.json',{'synthetic':True});approval={'deployment_ref':dr,'readback_ref':rr,'global_attempt_ceiling':15584,'analysis_session_ceiling':1536,'analysis_jobs_charged':1};actual={**subject['function_config'],'FunctionName':name,'FunctionArn':arn,'Version':'1','CodeSha256':base64.b64encode(bytes.fromhex(package)).decode(),'State':'Active','LastUpdateStatus':'Successful','ResponseMetadata':{'HTTPStatusCode':200,'RequestId':'synthetic-request','RetryAttempts':0}}
   class Client:
    calls=0
    def get_function_configuration(self,**kwargs):return actual
    def invoke(self,**kwargs):
     self.calls+=1
     if fail:raise TimeoutError('synthetic ambiguous transport after charge')
     assert c._auditor_session_dispatch_count(paths['session_ledger_path'])==1;assert len(c._auditor_job_assignment_rows(paths['job_ledger_path'],paths['job_registry_path']))==1
     return {'StatusCode':200,'ExecutedVersion':'1','Payload':io.BytesIO(b'{"synthetic":true,"proof_ref":{"bucket":"fixture"}}')}
   client=Client();campaign=types.SimpleNamespace(configuration=lambda root:cfg,campaign_lock=actions.campaign_lock);guard=types.SimpleNamespace(reserve_guards=lambda cfg:contextlib.nullcontext());admission=load('real_terminal_route_fixture',ROOT/'evidence/qualification/in-region-archive-auditor-v1/deploy-stage-v1/admission.py')
   def check_context(root,subject,appended=None):
    for key,path in paths.items():a.transition(path,before[key],(appended or {}).get(key,[]))
    return campaign,c,guard,admission,paths,cfg,{}, {'four_prefixes_verified_in_fixture':True}
   with patch.object(m,'validate_subject',return_value=subject),patch.object(m,'review',return_value=approval),patch.object(m,'native',return_value=(campaign,c,guard,admission,paths)),patch.object(m,'prepared_guard',side_effect=check_context),patch.object(m,'sdk',return_value=(client,object())),patch.object(m,'get_small_proof',return_value=(b'{"synthetic_proof_only":true}',{})),patch.object(admission,'ROOT',root),patch.object(admission,'LEDGER',paths['session_ledger_path']),patch.object(admission,'_shared_lock_path',return_value=root/'native-terminal.lock'):
    if fail:
     with self.assertRaises(TimeoutError):m.invoke(root,sr,dr,rr,reviewref,'evidence/qualification/vm-archive-operator-executions-v1/tiny')
     self.assertEqual(client.calls,1);self.assertEqual(c._auditor_session_dispatch_count(paths['session_ledger_path']),1);self.assertFalse(paths['job_status_path'].exists());self.assertEqual(len(paths['session_ledger_path'].read_bytes().splitlines()),1)
     with self.assertRaises(ValueError):m.invoke(root,sr,dr,rr,reviewref,'evidence/qualification/vm-archive-operator-executions-v1/second')
     self.assertEqual(client.calls,1)
    else:
     result=m.invoke(root,sr,dr,rr,reviewref,'evidence/qualification/vm-archive-operator-executions-v1/tiny');receipt=json.loads(m.checked(root,result));self.assertEqual(client.calls,1);self.assertEqual(receipt['analysis_dispatch_charged'],1);self.assertEqual(receipt['analysis_job_charged'],1);self.assertEqual(receipt['terminal_result']['record']['terminal_status'],'COMPLETED');self.assertEqual(c._auditor_session_dispatch_count(paths['session_ledger_path']),1);self.assertFalse(receipt['query_admission'])
 def test_actual_invoke_route_charge_before_once_and_real_terminal_four_prefixes(self):self._route()
 def test_ambiguous_transport_leaves_charge_pending_no_terminal_or_retry(self):self._route(True)
