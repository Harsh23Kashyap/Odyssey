"""Fresh CLI end-to-end on synthetic exported-schema records; no campaign data."""
from pathlib import Path
import copy,hashlib,importlib.util,json,os,shutil,subprocess,sys,tempfile,unittest
HERE=Path(__file__).resolve().parent;PACKAGE=HERE.parent;CAPTURE=next(p for p in HERE.parents if (p/'python/controller.py').is_file())
sys.path.insert(0,str(CAPTURE/'python'))
spec=importlib.util.spec_from_file_location('analysis_v2_cli_source',PACKAGE/'analysis_driver.py');driver=importlib.util.module_from_spec(spec);spec.loader.exec_module(driver)
def raw(value):return (json.dumps(value,sort_keys=True,separators=(',',':'))+'\n').encode()
def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def write(root,rel,value):
 p=root/rel;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(raw(value));return p

def capture_fixture(root,package):
 # Copy static runtime/contracts only; no original campaign observation or ledger.
 files={}
 def static(rel):
  p=root/rel;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes((CAPTURE/rel).read_bytes())
 for name in driver.MODULES:static('python/'+name+'.py')
 static('python/controller.py');static('config/model-protocol.json');static('config/historical-v2-transfer.json')
 h=json.loads((root/'config/historical-v2-transfer.json').read_bytes())
 for rel in {h['model_path'],*(x['path']for x in h['sources'])}:static(rel)
 static('evidence/sources/pricing/regional-price-index.json');pricing=json.loads((root/'evidence/sources/pricing/regional-price-index.json').read_bytes());static(pricing['prices']['AWSLambda']['path'])
 from application_timing import CONTRACT
 cfg={'campaign_id':'synthetic-cli','application_timing_contract':CONTRACT,'aws':{'region':'us-west-1'},'controls':{'tmp_mb':10240}};write(root,'config/campaign.json',cfg);write(root,'evidence/source/freeze.json',{'schema_version':1,'status':'SYNTHETIC_SOURCE_TEST_ONLY'});build={'source_freeze_sha256':sha(root/'evidence/source/freeze.json'),'package_sha256':'b'*64};write(root,'evidence/build/manifest.json',build)
 with driver.source_modules(package/'source') as m:
  from plan_diff import compare_plan_snapshots,parity_evidence
  def record(i,rep,aux=False):
   feature={name:float(i+1) for name in m.BASE};feature.update(memory_mb=1769 if i%2==0 else 3072,target_partitions=1,input_rows=100+i,input_bytes=10000+i*10,object_count=1,projected_column_fraction=.5);node={'node_id':0,'name':'DataSourceExec','family':'scan','parent_ids':[],'partition_count':1,'static_feature_availability':'CATALOG','properties':'PlanProperties { partitioning: UnknownPartitioning(1) }','schema':'Schema { fields: [], metadata: {} }'};text='DataSourceExec synthetic';snapshot={'available_at':'PREINVOKE','availability':'PREINVOKE','values':feature,'nodes':[node],'canonical_physical_plan':text,'plan_fingerprint':{'version':m.PLAN_CANONICALIZATION,'sha256':m.digest(text.encode())}};comp=compare_plan_snapshots(snapshot,copy.deepcopy(snapshot));need=comp['status']=='MATCH'
   if not need:raise AssertionError(comp)
   stages={'fetch_ns':1000+i*10,'query_collect_ns':2000+i*20,'other_ns':100+i,'handler_ns':3100+i*31};obs={'schema_version':3,'campaign_id':'synthetic-cli','block':'auxiliary'if aux else'discovery','cell_id':('T01-cell-'if aux else'cell-')+str(i),'attempt_id':('aux-'if aux else'main-')+str(i)+'-'+str(rep),'cohort':'RETAINED','spec':{'query':'T01'if aux else('Q1','Q3','Q6')[i%3],'scale_factor':i%3+1,'memory_mb':feature['memory_mb'],'target_partitions':1},'query_success':True,'correctness_success':True,'trace_complete':True,'archive_complete':True,'benchmark_eligible':True,'identities':{'build':'b'*64,'config':sha(root/'config/campaign.json'),'data':'d'*64},'feature_snapshots':{'preinvoke':snapshot},'plan_parity_status':'MATCH','plan_comparison':{'status':comp['status'],'parity_evidence':parity_evidence(comp)},'nodes':[{**node,'metrics':[{'variant':'Time','native_name':'time_elapsed_scanning_total','unit':'ns','availability':'MEASURED','partition_id':0,'labels':[],'value':str(1000+i*30)}]}],'application_timing_contract':CONTRACT,'model_target_boundary':CONTRACT,'model_stages_ns':stages,'model_outer_stage_names':['fetch_ns','query_collect_ns','other_ns']}
   if aux:obs['model_stages_ns']={'query_stream_with_sink_ns':2000};obs['model_outer_stage_names']=['query_stream_with_sink_ns']
   return obs
  populations={'discovery':[record(i,j)for i in range(15)for j in range(10)],'auxiliary':[record(100,j,True)for j in range(3)]}
  mapping={'status':'VALIDATED_NATIVE_EXTRACTION','build_sha256':'b'*64,'supported_operators':{'DataSourceExec':{'variant':'Time','native_name':'time_elapsed_scanning_total','family':'scan'}}};mapping['mapping_sha256']=m.digest(mapping);write(root,driver.INPUTS['mapping'],mapping)
  for block,records in populations.items():
   ledger=root/('evidence/raw/'+block+'.jsonl');ledger.parent.mkdir(parents=True,exist_ok=True);ledger.write_bytes(b''.join(raw({'record_type':'OUTCOME','attempt_id':r['attempt_id'],'observation':r})for r in records));identity=sha(ledger)
   for r in records:r['source_sha256']=identity
   data=root/driver.INPUTS[block];data.parent.mkdir(parents=True,exist_ok=True);data.write_bytes(b''.join(raw(r)for r in records));write(root,driver.INPUTS[block+'_cells'],{'block':block,'source_sha256':identity});write(root,'evidence/orders/'+block+'.json',[{'cell_id':r['cell_id']}for r in records[::10 if block=='discovery'else 3]])
   write(root,driver.INPUTS[block+'_provenance'],{'operation':'export_block','schema_version':3,'block':block,'inputs':[{'path':str(ledger.relative_to(root)),'sha256':identity}],'outputs':[{'path':driver.INPUTS[block],'sha256':sha(data)}],'transform_sources':[{'path':'python/controller.py','sha256':sha(root/'python/controller.py')}],'configuration':{'path':'config/campaign.json','sha256':sha(root/'config/campaign.json')},'source_freeze':{'path':'evidence/source/freeze.json','sha256':sha(root/'evidence/source/freeze.json')}})
 for n,name in enumerate(driver.GATES):
  rel='evidence/actions/'+format(n+1,'032x')+'/terminal.json';receipt={'status':'SUCCEEDED','inputs':[],'outputs':[]};gate={'name':name,'receipt_path':rel,'config_sha256':sha(root/'config/campaign.json')}
  if name.startswith('platform-'):
   block=name.removeprefix('platform-');binding={'block':block,'ledger_path':'evidence/raw/'+block+'.jsonl','ledger_sha256':sha(root/('evidence/raw/'+block+'.jsonl')),'order_path':'evidence/orders/'+block+'.json','order_sha256':sha(root/('evidence/orders/'+block+'.json')),'terminal_full_block':True};gate['ledger_binding']=binding;receipt['result']={'ledger_binding':binding}
  write(root,rel,receipt);gate['receipt_sha256']=sha(root/rel);write(root,'evidence/gates/'+name+'.json',gate)
 files={str(p.relative_to(root)):sha(p) for p in root.rglob('*')if p.is_file()};admission=json.loads((package/'admission.pending.json').read_bytes());admission.update(status='ROOT_REVIEWED_DISCOVERY_ANALYSIS',reviewer='SYNTHETIC_FIXTURE_ONLY',campaign_id='synthetic-cli',capture_root=str(root),capture_files=files,generation_id='synthetic-cli',created_utc='2000-01-01T00:00:00+00:00',analysis_driver_sha256=sha(package/'analysis_driver.py'),source_closure_sha256=sha(package/'source-closure.json'),weight_policy_sha256=sha(package/'weight-policy.json'));path=package/'admission.synthetic.json';path.write_bytes(raw(admission));return path

class CLI(unittest.TestCase):
 def invoke(self,package,capture,manifest,command):
  env={k:v for k,v in os.environ.items()if k!='PYTHONPATH'};env['PYTHONDONTWRITEBYTECODE']='1';return subprocess.run([sys.executable,str(package/'analysis_driver.py'),command,'--capture-root',str(capture),'--admission',str(manifest),'--admission-sha',sha(manifest)],cwd=capture,env=env,capture_output=True,text=True,timeout=120)
 def test_fresh_cli_pending_refuses_and_real_fit_offline_replay_lineage(self):
  with tempfile.TemporaryDirectory() as d:
   temp=Path(d).resolve();package=temp/'package';shutil.copytree(PACKAGE,package,ignore=shutil.ignore_patterns('__pycache__','*.pyc'));capture=temp/'capture';capture.mkdir();pending=self.invoke(package,capture,package/'admission.pending.json','preflight');self.assertNotEqual(pending.returncode,0);self.assertIn('ANALYSIS_ADMISSION_PENDING_ROOT_REVIEW',pending.stderr);self.assertFalse((capture/'evidence').exists())
   manifest=capture_fixture(capture,package)
   bad=json.loads(manifest.read_bytes());bad['capture_files'].pop('config/historical-v2-transfer.json');badpath=package/'admission.bad.json';badpath.write_bytes(raw(bad));refused=self.invoke(package,capture,badpath,'preflight');self.assertNotEqual(refused.returncode,0);self.assertIn('ANALYSIS_REQUIRED_IDENTITIES_MISSING',refused.stderr);self.assertFalse((capture/'evidence/analysis-generations').exists())
   for command in ('preflight','fit','replay'):
    if command=='replay':
     (capture/'python/models.py').write_text('raise AssertionError("live runtime must not be imported")');(capture/'evidence/derived/discovery.jsonl').write_text('live dataset changed before first replay')
    result=self.invoke(package,capture,manifest,command);self.assertEqual(result.returncode,0,result.stderr);value=json.loads(result.stdout)
    if command=='fit':self.assertEqual(value['record_blocks'],['discovery','auxiliary'])
    if command=='replay':self.assertEqual(value['status'],'OFFLINE_DISCOVERY_MODEL_REPRODUCED')
   output=capture/'evidence/analysis-generations/synthetic-cli';lineage=json.loads((output/'fit-lineage.json').read_bytes());bundle=json.loads((output/'model/frozen.json').read_bytes());self.assertEqual(lineage['model_sha256'],bundle['model_sha256']);self.assertEqual(lineage['contract'],'nested-fit-lineage-v2');self.assertEqual(bundle['implementation']['source_sha256']['python/models.py'],sha(output/'source/python/models.py'));self.assertEqual(bundle['analysis_generation']['capture_prediction_runtime_sha256'],sha(output/'capture-inputs/python/models.py'));self.assertEqual(set(bundle['candidates']),{'A','B','C'});self.assertEqual(set(bundle['secondary_candidates']),{'A','B','C'});self.assertTrue(any(e['kind']=='diagnostic_outer'for e in lineage['events']));index=json.loads((output/'generation-manifest.json').read_bytes());self.assertEqual(index['files']['fit-lineage.json'],sha(output/'fit-lineage.json'))
   # Mutable capture inputs no longer affect archived replay; fresh process loads
   # copied archived runtime and original lineage, not a cached module object.
   (capture/'python/models.py').write_text('raise AssertionError("must not import mutable runtime")');(capture/'evidence/derived/discovery.jsonl').write_text('changed');second=self.invoke(package,capture,manifest,'replay');self.assertNotEqual(second.returncode,0);self.assertIn('REPLAY_WORK_ALREADY_EXISTS',second.stderr)
 def test_source_modules_ignore_foreign_cached_runtime_and_restore_it(self):
  import types
  foreign=types.SimpleNamespace(__file__='/foreign/models.py',sentinel=True)
  previous=sys.modules.get('models');sys.modules['models']=foreign
  try:
   with driver.source_modules(PACKAGE/'source') as trainer:self.assertEqual(Path(trainer.__file__).resolve(),(PACKAGE/'source/python/models.py').resolve());self.assertFalse(hasattr(trainer,'sentinel'))
   self.assertIs(sys.modules['models'],foreign)
  finally:
   sys.modules.pop('models',None)
   if previous is not None:sys.modules['models']=previous
if __name__=='__main__':unittest.main()
