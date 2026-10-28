from pathlib import Path
import copy,importlib.util,json,socket,subprocess,sys,tempfile,unittest,shutil
from unittest.mock import patch
HERE=Path(__file__).resolve().parent;PACKAGE=HERE.parent;CAPTURE=next(p for p in HERE.parents if (p/'python/controller.py').is_file())
S=importlib.util.spec_from_file_location('analysis_generation_tested',PACKAGE/'analysis_driver.py');d=importlib.util.module_from_spec(S);S.loader.exec_module(d)
def row(model,i):
 features={name:float(i+j+1) for j,name in enumerate(model.BASE)};features.update(memory_mb=1769,target_partitions=1,input_bytes=1000+i*100,input_rows=100+i,object_count=2)
 nodes=[]
 for j in range(1+i%3):nodes.append({'node_id':j,'name':'ScanExec','family':'scan','model_supported':True,'target_status':'VALIDATED','feature_availability':'PREINVOKE','static_feature_availability':'CATALOG','partition_count':1,'static_features':{name:float(i+j+1) for name in model.NODE_FEATURES},'targets_ns':{'operator_work_ns':float(1000+i*40+j*10)}})
 return {'cell_id':'main-'+str(i),'query':'Q'+str(i%5),'scale_factor':i+1,'memory_mb':1769,'target_partitions':1,'related_query_ids':['Q'+str(i%5)],'nodes':nodes,'features':features,'outer_stage_names':['fetch_ns','query_collect_ns','other_ns'],'targets':{'fetch_ns':1000.+i*10,'query_collect_ns':2000.+i*20,'other_ns':100.+i,'handler_ns':3100.+i*31},'target_boundary':'LEGACY_PREFIX_TIMING'}
class AnalysisTests(unittest.TestCase):
 def test_pending_manifest_refuses_before_sources_or_data(self):
  p=PACKAGE/'admission.pending.json'
  with patch.object(d,'validate_sources',side_effect=AssertionError('no source load')),patch.object(d,'source_modules',side_effect=AssertionError('no trainer import')),self.assertRaisesRegex(d.AnalysisGuardError,'PENDING_ROOT_REVIEW'):d.AnalysisGeneration('/nonexistent-capture-root',p,d.sha(p))
 def test_stale_named_gate_stops_before_dataset_read(self):
  with tempfile.TemporaryDirectory() as temp:
   root=Path(temp);cfg=root/'config/campaign.json';cfg.parent.mkdir();cfg.write_text('{}')
   receipt=root/'evidence/actions'/('a'*32)/'terminal.json';receipt.parent.mkdir(parents=True);receipt.write_text(json.dumps({'status':'SUCCEEDED','inputs':[],'outputs':[]}))
   gate=root/'evidence/gates/freeze-source.json';gate.parent.mkdir(parents=True);gate.write_text(json.dumps({'name':'freeze-source','receipt_path':str(receipt.relative_to(root)),'receipt_sha256':d.sha(receipt),'config_sha256':'0'*64}))
   data=root/'evidence/derived/discovery.jsonl';data.parent.mkdir();data.write_text('sensitive synthetic population')
   job=object.__new__(d.AnalysisGeneration);job.capture_root=root;job.value={'capture_files':{str(p.relative_to(root)):d.sha(p) for p in (cfg,receipt,gate,data)}}
   original=Path.read_bytes;opened=[]
   def guarded(path,*args,**kwargs):
    if Path(path)==data:opened.append(path);raise AssertionError('dataset must not open before stale gate rejection')
    return original(path,*args,**kwargs)
   with patch.object(Path,'read_bytes',guarded),self.assertRaisesRegex(d.AnalysisGuardError,'GATE_CONFIG_STALE'):job.preflight()
   self.assertEqual(opened,[])
 def test_source_root_explicitly_differs_from_capture_root(self):
  with self.assertRaisesRegex(d.AnalysisGuardError,'SOURCE_ROOT_NOT_CAPTURE_ROOT'):d.validate_sources(PACKAGE/'source',{'files':{}},capture_root=PACKAGE/'source')
 def test_scope_refuses_confirmation_reserve_paths(self):
  for path in ('evidence/raw/confirmation.jsonl','evidence/sealed-reserve/x','../discovery.jsonl','/tmp/discovery.jsonl'):
   with self.subTest(path=path),self.assertRaises(d.AnalysisGuardError):d.safe_relative(path)
 def test_offline_boundary_network_process_and_file_allowlist(self):
  with tempfile.TemporaryDirectory() as temp:
   root=Path(temp);allowed=root/'allowed.json';allowed.write_text('{}');outside=root/'outside.json';outside.write_text('{}');protected=root/'confirmation.jsonl';protected.write_text('{}');output=root/'output';output.mkdir()
   with d.offline_boundary([allowed,protected],output):
    self.assertEqual(allowed.read_text(),'{}')
    for operation in (lambda:outside.read_bytes(),lambda:protected.read_bytes(),lambda:socket.getaddrinfo('example.com',443),lambda:socket.socket(),lambda:subprocess.run(['true']),lambda:outside.write_text('changed')):
     with self.assertRaises(d.AnalysisGuardError):operation()
    (output/'replay.json').write_text('{}')
   self.assertEqual(outside.read_text(),'{}')
 def test_generation_wrapper_archived_capture_replay_without_live_inputs(self):
  with tempfile.TemporaryDirectory() as temp:
   capture=Path(temp).resolve();files={}
   for name in d.MODULES:
    target=capture/'python'/(name+'.py');target.parent.mkdir(exist_ok=True);target.write_bytes((CAPTURE/'python'/(name+'.py')).read_bytes());files[str(target.relative_to(capture))]=d.sha(target)
   for rel in d.INPUTS.values():
    target=capture/rel;target.parent.mkdir(parents=True,exist_ok=True);target.write_text('{}\n');files[rel]=d.sha(target)
   manifest=capture/'synthetic-admission.json';manifest.write_text('{}')
   job=object.__new__(d.AnalysisGeneration);job.capture_root=capture;job.manifest=manifest;job.manifest_sha=d.sha(manifest);job.source_root=PACKAGE/'source';job.closure=json.loads((PACKAGE/'source-closure.json').read_text());job.value={'generation_id':'synthetic-replay','capture_files':files,'source_closure_sha256':d.sha(PACKAGE/'source-closure.json'),'weight_policy_sha256':d.sha(PACKAGE/'weight-policy.json'),'analysis_driver_sha256':d.sha(PACKAGE/'analysis_driver.py')};job.output=capture/'evidence/analysis-generations/synthetic-replay';job.preflight=lambda:{'status':'SYNTHETIC_GATE_FIXTURE'}
   def synthetic_fit(source_root,input_root,contract_root):
    self.assertEqual(contract_root,job.output/'capture-inputs');self.assertNotEqual(contract_root,capture)
    with d.source_modules(source_root) as trainer:
     data=[row(trainer,i) for i in range(15)]
     with patch.object(trainer,'stress_diagnostics',return_value={'status':'SYNTHETIC_ONLY'}):bundle=trainer.freeze(data,analysis_source_root=source_root,created_utc='2000-01-01T00:00:00+00:00')
     bundle=d.finish_bundle(trainer,bundle,data,[],{'generation_id':'synthetic-replay'})
     job._latest_fit_lineage={'status':'SYNTHETIC_TEST_FITTER_SEAM','model_sha256':bundle['model_sha256']}
     return bundle,data
   job._fit=synthetic_fit
   original_copy=d.shutil.copyfile
   def tampered_copy(source,destination,*args,**kwargs):
    result=original_copy(source,destination,*args,**kwargs)
    if Path(destination)==job.output/'capture-inputs/python/models.py':Path(destination).write_text('copy-time tamper')
    return result
   with patch.object(d.shutil,'copyfile',tampered_copy),patch.object(job,'_fit') as fitter,self.assertRaisesRegex(d.AnalysisGuardError,'ARCHIVED_CAPTURE_CHANGED'):job.run()
   fitter.assert_not_called();shutil.rmtree(job.output)
   result=job.run();self.assertEqual(result['record_blocks'],['discovery','auxiliary'])
   # The replay uses archived finite inputs and archived runtime bytes, not mutable capture files.
   (capture/d.INPUTS['discovery']).write_text('changed live input')
   (capture/'python/models.py').write_text('changed live runtime')
   with patch.object(d,'check_gate') as gate:
    replay=job.replay();self.assertEqual(replay['status'],'OFFLINE_DISCOVERY_MODEL_REPRODUCED');self.assertEqual([c.args[1] for c in gate.call_args_list],list(d.GATES))
   self.assertFalse(replay['confirmation_access']);self.assertFalse(replay['reserve_access'])
   admission_copy=job.output/'analysis-admission.json';original_admission=admission_copy.read_bytes();admission_copy.unlink();outside=capture/'confirmation-secret.json';outside.write_text('must not read');admission_copy.symlink_to(outside)
   original_reader=Path.read_bytes;protected_reads=[]
   def deny_protected(path,*args,**kwargs):
    if Path(path)==outside:protected_reads.append(path);raise AssertionError('protected target read')
    return original_reader(path,*args,**kwargs)
   with patch.object(Path,'read_bytes',deny_protected),self.assertRaisesRegex(d.AnalysisGuardError,'SYMLINK_REFUSED'):job.replay()
   self.assertEqual(protected_reads,[]);admission_copy.unlink();admission_copy.write_bytes(original_admission)
   source=job.output/'source';kept=job.output/'source-preserved';source.rename(kept);target=capture/'confirmation-source';(target/'python').mkdir(parents=True);(target/'python/models.py').write_text('must not read');source.symlink_to(target,target_is_directory=True);source_reads=[]
   def deny_source(path,*args,**kwargs):
    if Path(path).is_relative_to(target):source_reads.append(path);raise AssertionError('symlink source target read')
    return original_reader(path,*args,**kwargs)
   with patch.object(Path,'read_bytes',deny_source),self.assertRaisesRegex(d.AnalysisGuardError,'SOURCE_ROOT_SYMLINK_REFUSED'):job.replay()
   self.assertEqual(source_reads,[]);source.unlink();kept.rename(source)
   changed=job.output/'source/python/models.py';changed.write_bytes(changed.read_bytes()+b'\n# synthetic tamper\n');mp=job.output/'generation-manifest.json';index=json.loads(mp.read_bytes());index['files']['source/python/models.py']=d.sha(changed);mp.write_bytes(d.canonical(index))
   with self.assertRaisesRegex(d.AnalysisGuardError,'ANALYSIS_SOURCE_CHANGED'):job.replay()
 def test_explicit_source_root_freeze_and_active_runtime_weighted_C_compatibility(self):
  closure=json.loads((PACKAGE/'source-closure.json').read_text());d.validate_sources(PACKAGE/'source',closure,capture_root=CAPTURE)
  with d.source_modules(PACKAGE/'source') as trainer:
   rows=[row(trainer,i) for i in range(15)];aux=[{**row(trainer,100),'cell_id':'aux-100'}]
   # Fit real weighted C pipeline on synthetic cells; freeze all A/B/C candidates.
   with patch.object(trainer,'stress_diagnostics',return_value={'status':'SYNTHETIC_TEST_ONLY'}):bundle=trainer.freeze(rows,aux,analysis_source_root=PACKAGE/'source',created_utc='2000-01-01T00:00:00+00:00')
   bundle=d.finish_bundle(trainer,bundle,rows,aux,{'generation_id':'synthetic-only','analysis_fit_source_sha256':d.sha(PACKAGE/'source-closure.json'),'capture_prediction_runtime_sha256':d.sha(CAPTURE/'python/models.py')})
   self.assertIn('C',bundle['candidates']);self.assertIn('sample_weighting',bundle['candidates']['C']['operators']['pooled'])
   self.assertEqual(bundle['created_utc'],'2000-01-01T00:00:00+00:00');self.assertEqual(bundle['implementation']['source_sha256']['python/models.py'],d.sha(PACKAGE/'source/python/models.py'))
   bundle['selected_candidate']='C';bundle['secondary_query_candidate']='C';bundle['model_sha256']=trainer.digest({k:v for k,v in bundle.items() if k!='model_sha256'})
   static_nodes=[{k:copy.deepcopy(v) for k,v in node.items() if k not in ('targets_ns','target_status')} for node in rows[0]['nodes']]
   snapshot={'campaign_id':'synthetic','block':'discovery','cell_id':'main-0','attempt_id':'synthetic-only','feature_snapshots':{'preinvoke':{'availability':'PREINVOKE','available_at':'PREINVOKE','values':rows[0]['features'],'nodes':static_nodes}}}
  with d.source_modules(CAPTURE) as runtime:
   runtime.validate_bundle(bundle);first=runtime.receipt(bundle,snapshot)
   mutated=copy.deepcopy(snapshot);mutated['realized_duration_ns']=999999999;mutated['feature_snapshots']['postplan']={'targets_ns':{'handler_ns':999999999}}
   second=runtime.receipt(bundle,mutated)
   self.assertEqual(first['predictions_ns'],second['predictions_ns']);self.assertEqual(first['secondary_predictions_ns'],second['secondary_predictions_ns'])
   predictions=d.catalog_predictions(runtime,bundle,rows);altered=copy.deepcopy(rows)
   for item in altered:
    item['targets']={k:999999999 for k in item['targets']}
    for node in item['nodes']:node['targets_ns']={'operator_work_ns':999999999}
   self.assertEqual(predictions,d.catalog_predictions(runtime,bundle,altered))
   self.assertTrue(all(p['controller_receipt'] is False and p['record_type']=='ANALYSIS_ONLY_PREINVOKE_CATALOG' for p in predictions))
if __name__=='__main__':unittest.main()
