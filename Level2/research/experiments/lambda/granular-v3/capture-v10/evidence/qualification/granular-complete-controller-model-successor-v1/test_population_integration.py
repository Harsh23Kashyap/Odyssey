"""Actual verifier and ingest, SYNTHETIC_ONLY fixture; no native evidence claim."""
import copy,hashlib,importlib.util,json,sys,tempfile,unittest
from pathlib import Path
HERE=Path(__file__).resolve().parent;ROOT=HERE.parents[2]
sys.path.insert(0,str(ROOT/'python'));sys.path.insert(0,str(HERE/'candidate/python'))
from model_production_adapter import pipeline as p,auxiliary as aux
# auxiliary_project dynamically loads a standalone module; bind its documented
# fallback import to the exact staged pipeline rather than active source.
sys.modules['pipeline']=p
spec=importlib.util.spec_from_file_location('existing_synthetic_population_fixture',ROOT/'evidence/qualification/model-production-adapter-v3/test_pipeline.py');fixture=importlib.util.module_from_spec(spec);spec.loader.exec_module(fixture)
put=fixture.put
class Integration(unittest.TestCase):
 @classmethod
 def setUpClass(cls):cls.old=p.scientific_legacy(ROOT)
 def build(self,root):
  mr,main,mc,mb=fixture.prepare(root,self.old);mm,_,_=mb('discovery',mr)
  tr,ts,tc,tb=fixture.prepare(root,self.old,auxiliary=True);manifest,requests,records=tb('auxiliary',[copy.deepcopy(r) for r in tr[:3] for _ in range(3)])
  # Add W to the COMPLETE same parent ledger, with a different package.
  catalog=p.document(root,{'path':'config/auxiliary-preinvoke-catalog.json','sha256':ts.source_sha,'bytes':(root/'config/auxiliary-preinvoke-catalog.json').stat().st_size})
  wc='W01-sf1-m1769-n1';catalog['cells'][wc]=copy.deepcopy(next(iter(tc.values())));catalog['cells'][wc]['request_spec']={'query':'W01','scale_factor':1,'memory_mb':1769,'target_partitions':1}
  catref=put(root,'config/auxiliary-preinvoke-catalog.json',catalog)
  wp=put(root,'W-package.bin',b'INDEPENDENT_SYNTHETIC_W_PACKAGE',True)
  first=records[0];wr=copy.deepcopy(first);wr.update(attempt_id='auxiliary-W',cell_id=wc);wr['spec']=catalog['cells'][wc]['request_spec'];wr['identities']=dict(wr['identities'],build=wp['sha256'])
  wq=copy.deepcopy(next(iter(requests.values())));wq.update(attempt_id=wr['attempt_id'],cell_id=wc,auxiliary_cell_id=wc,spec=wr['spec'],expected_identities=wr['identities']);wq['preinvoke_snapshot']['catalog_source']['cell_id']=wc;records.append(wr);requests[wr['attempt_id']]=wq
  firstproof=copy.deepcopy(next(iter(manifest['attempts'].values())));firstproof['identity_artifacts']=dict(firstproof['identity_artifacts'],build=wp);manifest['attempts'][wr['attempt_id']]=firstproof
  mainbuild=next(iter(mm['attempts'].values()))['identity_artifacts']['build']['sha256'];parent={'worker_package_sha256':mainbuild,'source_freeze_sha256':mm['artifacts']['source_freeze']['sha256'],'build_manifest_sha256':'b'*64,'telemetry_layer_sha256':None,'telemetry_layer_arn':None}
  shared={'package_sha256':next(iter(manifest['attempts'].values()))['identity_artifacts']['build']['sha256'],'source_freeze_sha256':manifest['artifacts']['source_freeze']['sha256'],'build_manifest_sha256':'c'*64,'telemetry_layer_sha256':None}
  wrole=put(root,'roles/W.json',{'status':'QUALIFIED_OUTPUT_ONLY','role':'output','package_sha256':wp['sha256']})
  role={'schema_version':1,'status':'QUALIFIED_AUXILIARY_T_ROLE','main_identity':parent,'output_role_manifest_sha256':wrole['sha256'],'shared_worker_identity':shared,'scope':{'kind':'exact_operator_cells','cells':sorted(ts.cells)}};role_ref=put(root,'roles/T.json',role)
  pr=put(root,'roles/T-parent.json',{'status':'STRICT_T_ROLE_PARENT_AND_DEPLOYMENT_VERIFIED','role_sha256':role_ref['sha256'],'main_identity':parent,'output_role_manifest_sha256':wrole['sha256'],'shared_worker_identity':shared,'evidence_mode':'SYNTHETIC_ONLY','aws_t_tested':False,'main_catalog_sha256':main.source_sha})
  desc=put(root,'analysis/T-descriptors.json',{'schema':'SYNTHETIC_HASH_BOUND_T_DESCRIPTORS','cells':ts.cells,'catalog_sha256':catref['sha256']})
  manifest.update(scope='T_OPERATOR_TARGETS_ONLY',parent_main_identity=parent,related_query_ids={r['query']:['SYNTHETIC'] for r in tr},catalog_sha256=catref['sha256']);manifest['artifacts'].update(T_role=role_ref,T_parent_validation=pr,T_catalog=catref,T_descriptors=desc,W_role=wrole)
  ledger=[]
  for r in records:
   aid=r['attempt_id'];q=requests[aid];q['preinvoke_snapshot']['catalog_source']['sha256']=catref['sha256'];r['feature_snapshots']['preinvoke']=copy.deepcopy(q['preinvoke_snapshot']);proof=manifest['attempts'][aid];proof['request']=put(root,'attempts/'+aid+'/request.json',q)
   proof['record_sha256']=p.c.digest(r)
   index=put(root,'proof/'+aid+'-index.json',{'synthetic':True});proof['archive_index']=index
   side={'record_sha256':p.c.digest(r),'request_sha256':proof['request']['sha256'],'source_freeze_sha256':manifest['artifacts']['source_freeze']['sha256'],'target_boundary':'LEGACY_PREFIX_TIMING','archive_index_sha256':index['sha256'],'native_issuer':{'schema':'SYNTHETIC_TEST_FIXTURE_NO_NATIVE_QUALIFICATION','deployment_identity':{'role':'output' if aid=='auxiliary-W' else 'auxiliary_t','role_manifest_sha256':wrole['sha256'] if aid=='auxiliary-W' else role_ref['sha256'],'package_sha256':wp['sha256'] if aid=='auxiliary-W' else shared['package_sha256']}},'flags':{k:r[k] for k in ('query_success','correctness_success','trace_complete','archive_complete','benchmark_eligible')}}
   proof['qualification']=put(root,'proof/'+aid+'-qualification.json',side)
   ledger.extend([{'record_type':'DISPATCH','attempt_id':aid,'cell_id':r['cell_id'],'block':'auxiliary','request_path':proof['request']['path'],'request_sha256':proof['request']['sha256']},{'record_type':'OUTCOME','attempt_id':aid,'cell_id':r['cell_id'],'block':'auxiliary','qualification':{'benchmark_eligible':True},'observation':r}])
  manifest['artifacts']['ledger']=put(root,'raw/auxiliary.jsonl',b''.join((json.dumps(x)+'\n').encode() for x in ledger),True)
  manifest['artifacts']['records']=put(root,'derived/auxiliary.jsonl',b''.join((json.dumps(x)+'\n').encode() for x in records),True)
  manifest['artifacts']['feasibility']=put(root,'derived/auxiliary.cells.json',{'source_sha256':manifest['artifacts']['ledger']['sha256'],'cells':{r['cell_id']:{'spec':r['spec'],'terminal_status':'COMPLETE','feasibility_status':'FEASIBLE_COMPLETE'} for r in records}})
  return self.sign(manifest),main,records
 def sign(self,m):return p.m.signed({k:v for k,v in m.items() if k!='manifest_sha256'},'manifest_sha256')
 def test_actual_mixed_verifier_and_ingestion(self):
  with tempfile.TemporaryDirectory() as tmp:
   root=Path(tmp).resolve();m,main,records=self.build(root);targets,excluded,combined,status=aux.ingest(root,m,main,self.old)
   self.assertEqual(len(m['attempts']),10);self.assertEqual(len(records),10);self.assertEqual(len(targets),3);self.assertEqual(status['W_operator_rows'],0);self.assertTrue(all(r['query'].startswith('T') for r in targets));self.assertTrue(any(r['attempt_id']=='auxiliary-W' for r in excluded))
 def test_missing_w_cannot_be_omitted(self):
  with tempfile.TemporaryDirectory() as tmp:
   root=Path(tmp).resolve();m,main,records=self.build(root);records=[r for r in records if r['attempt_id']!='auxiliary-W'];m['artifacts']['records']=put(root,'derived/auxiliary.jsonl',b''.join((json.dumps(r)+'\n').encode() for r in records),True);del m['attempts']['auxiliary-W'];m=self.sign(m)
   with self.assertRaisesRegex(ValueError,'EVERY_NATIVE_ATTEMPT_RETAINED'):aux.ingest(root,m,main,self.old)
 def test_wrong_role_packages_hashes_request_and_catalog_rejected(self):
  for mode in ('W-package','T-package','W-rolehash','T-rolehash','request','catalog'):
   with self.subTest(mode=mode),tempfile.TemporaryDirectory() as tmp:
    root=Path(tmp).resolve();m,main,records=self.build(root);aid='auxiliary-W' if mode.startswith('W') else 'auxiliary-0';proof=m['attempts'][aid]
    if mode in ('W-package','T-package','W-rolehash','T-rolehash'):
     q=p.document(root,proof['qualification']);q['native_issuer']['deployment_identity']['package_sha256' if mode.endswith('package') else 'role_manifest_sha256']='0'*64;proof['qualification']=put(root,proof['qualification']['path'],q)
    elif mode=='request':
     q=p.document(root,proof['request']);q['expected_identities']['build']='0'*64;proof['request']=put(root,proof['request']['path'],q)
    else:m['artifacts']['T_catalog']=put(root,'wrong-catalog.json',{'cells':{}})
    with self.assertRaises((ValueError,KeyError)):aux.ingest(root,self.sign(m),main,self.old)
if __name__=='__main__':unittest.main()
