import sys
sys.dont_write_bytecode=True
import ast,copy,hashlib,importlib.util,json,tempfile,types,unittest
from pathlib import Path
from unittest.mock import patch
HERE=Path(__file__).resolve().parent;ROOT=HERE.parents[2]
sys.path.insert(0,str(HERE))
import cap_policy as p,measurement_supervisor as m,postresponse_scope as scope
# Execute only unchanged production CellState class, no controller initialization.
tree=ast.parse((ROOT/'python/controller.py').read_text());node=next(n for n in tree.body if isinstance(n,ast.ClassDef) and n.name=='CellState');env={};exec(compile(ast.Module(body=[node],type_ignores=[]),'pinned-production-CellState','exec'),env);CellState=env['CellState']
class Tests(unittest.TestCase):
 def excluded(self,cell,n):
  return [r for i in range(n) for r in ({'record_type':'DISPATCH','cell_id':cell,'attempt_id':str(i)},{'record_type':'RESOLUTION','cell_id':cell,'attempt_id':str(i),'qualification':{'benchmark_eligible':False}})]
 def test_exact_actual_owner_policy_and_48_plus_320_caps(self):
  p.validate(ROOT);cfg={'attempt_ceiling':15584,'blocks':{'calibration':dict(p.BASE),'overhead':dict(m.BLOCKS['overhead'])}};before=copy.deepcopy(cfg);normalized=p.normalized(cfg);self.assertEqual(cfg,before)
  for cell in [p.CELL,*['other'+str(i) for i in range(47)]]:
   st=CellState(normalized['blocks']['calibration'],self.excluded(cell,8),cell_id=cell);self.assertEqual(st.definition['cap'],9 if cell==p.CELL else 8);self.assertEqual(st.can_dispatch(),cell==p.CELL)
  for i in range(320):self.assertEqual(CellState(normalized['blocks']['overhead'],cell_id='o'+str(i)).definition['cap'],8)
  st=CellState(normalized['blocks']['calibration'],self.excluded(p.CELL,9),cell_id=p.CELL);self.assertFalse(st.can_dispatch());self.assertEqual(st.retained,0)
 def test_false_owner_or_wrong_cell_refuses_before_install(self):
  v=p.validate(ROOT)
  for field,value in (('approved_by','engineering_agent'),('selected_option','strict'),('cell_id','other')):
   with tempfile.TemporaryDirectory() as td:
    root=Path(td);dest=root/p.POLICY_PATH;dest.parent.mkdir(parents=True);bad=copy.deepcopy(v);bad[field]=value;raw=json.dumps(bad).encode();dest.write_bytes(raw)
    with patch.object(p,'POLICY_SHA',hashlib.sha256(raw).hexdigest()):
     with self.assertRaises(ValueError):p.validate(root)
 def test_policy_context_normalization_restoration_and_dispatch_provenance(self):
  cfg={'attempt_ceiling':15584,'blocks':{'calibration':dict(p.BASE)}};writes=[];events=[];campaign=types.SimpleNamespace(configuration=lambda root:copy.deepcopy(cfg));controller=types.SimpleNamespace(append_jsonl=lambda path,row:writes.append((path,row)));old=(campaign.configuration,controller.append_jsonl)
  with p._installed_policy_original(ROOT,campaign,controller,events.append):
   self.assertEqual(campaign.configuration(ROOT)['blocks']['calibration']['approved_cell_caps'],p.OVERRIDES)
   row={'record_type':'DISPATCH','block':'calibration','cell_id':p.CELL,'attempt_id':'NEW-UNIQUE'};controller.append_jsonl('synthetic-ledger',row);self.assertEqual(next(e for e in events if e['event']=='CALIBRATION_CELL_CAP_POLICY_DISPATCH')['policy'],p.reference());self.assertEqual(next(e for e in events if e['event']=='CALIBRATION_CELL_CAP_POLICY_DISPATCH')['effective_cap'],9);self.assertNotIn('policy',writes[0][1]);self.assertEqual(next(e for e in events if e['event']=='SOURCE_VERIFICATION_ADAPTER_DISPATCH')['adapter'],p.source_hook.reference())
  self.assertIs(campaign.configuration,old[0]);self.assertIs(controller.append_jsonl,old[1])
 def test_original_unknown_must_be_settled_and_ineligible(self):
  rows=[{'record_type':'DISPATCH','attempt_id':p.ATTEMPT,'cell_id':p.CELL,'request_sha256':p.REQUEST_SHA}]
  with self.assertRaisesRegex(ValueError,'NOT_SETTLED'):p.validate_resolution(rows)
  rows.append(json.loads((HERE/'resolution-row.expected.json').read_bytes()));p.validate_resolution(rows)
  rows[-1]['qualification']['benchmark_eligible']=True
  with self.assertRaisesRegex(ValueError,'CANONICAL_CHANGED'):p.validate_resolution(rows)
 def test_transport_only_measurement32_and_refuse_faults_reserve_or33(self):
  for block in ('calibration','overhead'):
   self.assertEqual(scope.selection(['--root',str(ROOT),block,'--limit','32'],ROOT),(block,32))
  for block,limit in (('calibration',33),('calibration',64),('faults',1),('reserve',1),('confirmation',1)):
   with self.assertRaises(Exception):scope.selection(['--root',str(ROOT),block,'--limit',str(limit)],ROOT)
 def test_real_cellstate_ordered_32_delta_no_cell_cap_or_pending_bypass(self):
  order=[{'cell_id':p.CELL},*({'cell_id':'c'+str(i)} for i in range(47))];new=[]
  for cell,n in ((p.CELL,9),('c0',8),('c1',8),('c2',7)):
   for row in self.excluded(cell,n):row['attempt_id']=cell+'-'+row['attempt_id'];new.append(row)
  states,ds,ts=m.consume_batch(types.SimpleNamespace(CellState=CellState),m.BLOCKS['calibration'],order,[],new,None,32);self.assertEqual(len(ds),32);self.assertEqual(set(ds),set(ts));self.assertEqual(len(states[p.CELL].dispatches),9)
  with self.assertRaises(Exception):m.consume_batch(types.SimpleNamespace(CellState=CellState),m.BLOCKS['calibration'],order,[],new,None,31)
  with self.assertRaisesRegex(Exception,'PENDING'):m.consume_batch(types.SimpleNamespace(CellState=CellState),m.BLOCKS['calibration'],order,[],[new[0],dict(new[0],attempt_id='second')],None,32)
 def test_conservative_32_session_and_64_global_headroom(self):
  live={'blocks':{'calibration':{'remaining':100}},'remaining_global':64}
  self.assertEqual(m.batch_allowance(100,live,'calibration',1504),32)
  live['remaining_global']=63;self.assertEqual(m.batch_allowance(100,live,'calibration',1504),31)
  live['remaining_global']=1000;self.assertEqual(m.batch_allowance(100,live,'calibration',1535),1)
  self.assertEqual(m.batch_allowance(100,live,'calibration',1536),0)
  live['blocks']['calibration']['remaining']=2;self.assertEqual(m.batch_allowance(100,live,'calibration',0),2)
 def test_pending_and_wrong_policy_baseline_refusal(self):
  v=json.loads((HERE/'calibration.pending.json').read_bytes())
  with self.assertRaisesRegex(Exception,'PENDING'):m.baseline(v)
  v.update(status='ROOT_REVIEWED_MEASUREMENT_BASELINE',reviewer='synthetic-only',expected_counters={k:0 for k in ('global_dispatches','shared_block_dispatches','block_dispatches','block_terminals','analysis_dispatches','analysis_terminals')},required_file_pins={'synthetic':'a'*64})
  self.assertEqual(m.baseline(v)['max_query_attempts'],32)
  v['max_query_attempts']=64
  with self.assertRaises(Exception):m.baseline(v)
  v['max_query_attempts']=32;v['cell_cap_policy']['sha256']='forged'
  with self.assertRaisesRegex(Exception,'CAP_POLICY'):m.baseline(v)
 def test_runpy_main_namespace_uses_actual_configuration_definition(self):
  import runpy
  original_source=(ROOT/'python/campaign.py').read_text();function=next(n for n in ast.parse(original_source).body if isinstance(n,ast.FunctionDef) and n.name=='configuration');configuration_source=ast.get_source_segment(original_source,function)
  with tempfile.TemporaryDirectory() as td:
   root=Path(td).resolve();(root/'python').mkdir();(root/'config').mkdir();raw=json.loads((ROOT/'config/campaign.json').read_bytes());(root/'config/campaign.json').write_text(json.dumps(raw));(root/'config/dataset-manifest.json').write_text('{}')
   script="from pathlib import Path\nimport json,hashlib\ndef digest(path):return hashlib.sha256(Path(path).read_bytes()).hexdigest()\ndef telemetry_resource_contract(value,root):pass\n"+configuration_source+"\ndef main():\n global captured\n captured=configuration(Path(__file__).parents[1])\nif __name__=='__main__':main()\n"
   target=root/'python/campaign.py';target.write_text(script);before=target.read_bytes();campaign=types.SimpleNamespace(configuration=lambda r:copy.deepcopy(raw));controller=types.SimpleNamespace(append_jsonl=lambda *a:None);events=[];original_run=runpy.run_path
   # Only telemetry contract and pre-existing readiness amendment fixtures are
   # stubbed: configuration itself is exact active-source function text.
   budget=types.SimpleNamespace(approved_cell_caps=lambda *a:{})
   with patch.object(p,'validate',return_value={}),patch.object(p,'CAMPAIGN_SHA',hashlib.sha256(before).hexdigest()),patch.dict(sys.modules,{'budget_policy':budget}):
    with patch.object(p.source_hook,'assert_namespace'),p._installed_policy_original(root,campaign,controller,events.append):
     result=runpy.run_path(str(target),run_name='__main__')
   self.assertIs(runpy.run_path,original_run);self.assertEqual(target.read_bytes(),before);self.assertEqual(result['captured']['blocks']['calibration']['approved_cell_caps'],p.OVERRIDES);self.assertEqual(result['captured']['_config_sha256'],hashlib.sha256((root/'config/campaign.json').read_bytes()).hexdigest());self.assertEqual(events[0]['event'],'CAP_POLICY_MAIN_NAMESPACE')
 def test_fresh_actual_campaign_main_namespace(self):
  import subprocess
  result=subprocess.run([sys.executable,'-I',str(HERE/'namespace_probe.py')],capture_output=True,text=True,check=True);value=json.loads(result.stdout.splitlines()[-1]);self.assertEqual(value['status'],'FRESH_EXACT_CAMPAIGN_MAIN_NAMESPACE_PASS');self.assertEqual(value['main_executions'],1);self.assertEqual(value['sdk_imports'],0)
  result=subprocess.run([sys.executable,'-I',str(HERE/'namespace_probe.py'),'--fail-main'],capture_output=True,text=True,check=True);value=json.loads(result.stdout.splitlines()[-1]);self.assertTrue(value['exception_case']);self.assertTrue(value['configuration_hook_restored'])
 def test_runtime_dependency_index_and_builder_pins_match_actual_bytes(self):
  index=json.loads((HERE/'context-index.json').read_bytes())
  for name,row in index['files'].items():self.assertEqual(hashlib.sha256((HERE/name).read_bytes()).hexdigest(),row['sha256'])
  def assignments(path):
   return {n.targets[0].id:ast.literal_eval(n.value) for n in ast.parse(path.read_text()).body if isinstance(n,ast.Assign) and len(n.targets)==1 and isinstance(n.targets[0],ast.Name) and isinstance(n.value,(ast.Constant,ast.Dict))}
  transport=assignments(HERE/'transport_entrypoint.py')
  for name,h in transport['TRANSPORT_DEPENDENCIES'].items():self.assertEqual(hashlib.sha256((HERE/name).read_bytes()).hexdigest(),h)
  helper=assignments(HERE/'measurement_adapter.py');self.assertEqual(helper['DNS_ADAPTER_SHA256'],hashlib.sha256((HERE/'transport_entrypoint.py').read_bytes()).hexdigest())
  builder=assignments(HERE/'prepare_measurement_baseline.py');self.assertEqual(builder['INDEX_SHA'],hashlib.sha256((HERE/'context-index.json').read_bytes()).hexdigest())
  pins=json.loads((HERE/'source-reuse-pins.json').read_bytes());self.assertEqual(pins['adapter_sha256'],hashlib.sha256((HERE/'measurement_adapter.py').read_bytes()).hexdigest());self.assertEqual(pins['phase_auditor_sha256'],hashlib.sha256((HERE/'audit_measurement_sessions.py').read_bytes()).hexdigest())
 def test_no_silent_budget_or_byte_cap_widening(self):
  import audit_measurement_sessions as a
  self.assertEqual(a.MAX_JOBS_PER_SESSION,64);self.assertEqual(a.MAX_TOTAL_BYTES,8*1024**3);self.assertEqual(a.MAX_SESSIONS_PER_BATCH,32)
  self.assertEqual(m.ALLOCATIONS,{'calibration':634,'overhead':2291});self.assertEqual(m.BLOCKS['calibration']['cap'],8)
if __name__=='__main__':unittest.main()
