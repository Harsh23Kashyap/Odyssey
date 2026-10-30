import copy,hashlib,importlib.util,json,tempfile,time,unittest
from pathlib import Path
H=Path(__file__).resolve().parent;R=H.parents[2]
def module(name,path):
 s=importlib.util.spec_from_file_location(name,path);m=importlib.util.module_from_spec(s);s.loader.exec_module(m);return m
p=module('staged_production_pipeline',H/'pipeline.py');fixtures=module('production_synthetic_fixtures',H.parent/'operator-aware-model-integration-v2/test_core.py')
def put(root,path,value,raw=False):
 b=value if raw else (json.dumps(value,indent=2,sort_keys=True,allow_nan=False)+'\n').encode();q=root/path;q.parent.mkdir(parents=True,exist_ok=True);q.write_bytes(b);return {'path':path,'sha256':hashlib.sha256(b).hexdigest(),'bytes':len(b)}
def prepare(root,old,auxiliary=False):
 rows,original=fixtures.fixture()
 if auxiliary:
  renamed={}
  for i,row in enumerate(rows):
   oldid=row['cell_id'];query='T'+str(i%14+1).zfill(2);sf=1 if i<14 else 2;cid=query+'-sf'+str(sf)+'-m1769-n1';row.update(cell_id=cid,query=query,scale_factor=sf);cell=copy.deepcopy(original.cells[oldid]);cell['cell_id']=cid;renamed[cid]=cell
  original.cells=renamed
 prefix='T-'if auxiliary else ''
 identity_refs={k:put(root,prefix+'identities/'+k,(prefix+k+'-synthetic').encode(),True)for k in ('build','config','sql','data','reference')};execution={k:v['sha256']for k,v in identity_refs.items()};execution['telemetry']=None;cells=copy.deepcopy(original.cells);catalog={}
 for cell in cells.values():
  for node in cell['nodes']:
   node['features'].update(node_depth=0,node_child_count=0,node_parent_count=0,rows_available=0,rows_inexact=0,rows_unsupported=0,bytes_available=0,bytes_inexact=0,bytes_unsupported=0)
 for row in rows:
  cid=row['cell_id'];cells[cid]['identities']={'catalog_binary':'c'*64,'sql':execution['sql'],'data':execution['data']};raw_node={'node_id':0,'name':'SyntheticScan','family':'scan','partition_count':1,'parent_ids':[],'static_features':{k:cells[cid]['nodes'][0]['features'][k]for k in old.NODE_FEATURES}};catalog[cid]={'request_spec':{k:row[k]for k in ('query','scale_factor','memory_mb','target_partitions')},'identities':cells[cid]['identities'],'features':row['features'],'nodes':[raw_node],'plan_sha256':cells[cid]['plan_sha256'],'plan_fingerprint':{'version':old.PLAN_CANONICALIZATION,'sha256':cells[cid]['plan_sha256']}}
 catalog_path='config/auxiliary-preinvoke-catalog.json'if auxiliary else 'config/preinvoke-catalog.json'
 catref=put(root,catalog_path,{'cells':catalog});store=p.c.StaticStore(cells,p.c.digest(cells),catref['sha256']);native=put(root,prefix+'source/native.rs',b'synthetic source',True);source=put(root,prefix+'source/freeze.json',{'artifacts':[{'path':prefix+'source/native.rs',**native}]});admission=put(root,prefix+'proof/admission.json',{'status':'ADMITTED','campaign_id':'synthetic-campaign','source_freeze_sha256':source['sha256']})
 def block(name,subset,receipt=None,dispatch=None):
  records=[];attempts={};requests={}
  plan=__import__('plan_diff')
  for i,row in enumerate(subset):
   cid=row['cell_id'];attempt=name+'-'+str(i);snapshot={'available_at':'PREINVOKE','values':row['features'],'nodes':copy.deepcopy(catalog[cid]['nodes']),'plan_sha256':cells[cid]['plan_sha256'],'plan_fingerprint':catalog[cid]['plan_fingerprint'],'catalog_source':{'path':catalog_path,'sha256':catref['sha256'],'cell_id':cid}};request={'schema_version':3,'campaign_id':'synthetic-campaign','block':name,'cell_id':cid,'attempt_id':attempt,'expected_identities':execution,'preinvoke_snapshot':snapshot,'spec':{k:row[k]for k in ('query','scale_factor','memory_mb','target_partitions')}};reqref=put(root,'attempts/'+name+'/'+attempt+'/request.json',request);
   if auxiliary:request.update(mode='auxiliary',auxiliary_cell_id=cid);reqref=put(root,'attempts/'+name+'/'+attempt+'/request.json',request)
   requests[attempt]=request
   native_node=copy.deepcopy(catalog[cid]['nodes'][0]);native_node['metrics']=[{'variant':'Time','native_name':'time_elapsed_scanning_total','partition_id':0,'unit':'ns','availability':'MEASURED','value':str(i+2),'labels':[]}]
   canonical={'values':row['features'],'nodes':[{'node_id':0,'name':'SyntheticScan','parent_ids':[],'schema':'Schema { fields: [], metadata: {} }','properties':'PlanProperties { partitioning: UnknownPartitioning(1) }'}],'canonical_physical_plan':'SyntheticPlan','plan_fingerprint':{'version':old.PLAN_CANONICALIZATION,'sha256':old.digest(b'SyntheticPlan')}};report=plan.compare_plan_snapshots(canonical,copy.deepcopy(canonical));comparison={'status':report['status'],'parity_evidence':plan.parity_evidence(report)}
   record={'schema_version':3,'campaign_id':'synthetic-campaign','block':name,'cell_id':cid,'attempt_id':attempt,'cohort':'RETAINED','spec':request['spec'],'identities':execution,'feature_snapshots':{'preinvoke':snapshot},'nodes':[native_node],'plan_parity_status':'MATCH','plan_comparison':comparison,'outer_stage_names':['fetch_ns','query_stream_with_sink_ns'if auxiliary else 'query_collect_ns','other_ns'],'stages_ns':{('query_stream_with_sink_ns'if auxiliary and k=='query_collect_ns'else k):v for k,v in row['targets'].items()if k!='other_ns'},**{k:True for k in ('query_success','correctness_success','trace_complete','archive_complete','benchmark_eligible')}}
   if auxiliary:
    stages={'fetch_ns':2,'input_verify_ns':1,'registration_ns':1,'planning_ns':1,'query_stream_with_sink_ns':int(row['targets']['query_collect_ns']),'sink_sort_finalize_ns':1,'cleanup_ns':1};names=list(stages);stages['handler_ns']=sum(stages.values());record.update(stages_ns=stages,outer_stage_names=names,request_id='synthetic-query-'+attempt,boundary={'handler':'application_handler_prefix_v3'},cleanup_success=True);record['feature_snapshots']['postplan']={'plan_sha256':cells[cid]['plan_sha256'],'physical_plan':'SyntheticTPlan'};platform={'request_id':record['request_id'],'join_complete':True,'memory_mb':row['memory_mb']};native_qualification=__import__('qualification').qualify(request,record,platform,True)
    if native_qualification['benchmark_eligible']is not True:raise AssertionError(native_qualification)
    record.update(native_qualification)
   if receipt:record.update(prediction_receipt_sha256=receipt['receipt_sha256'],dispatch_started_utc_ns=dispatch,request_sha256=reqref['sha256'])
   index=put(root,'proof/'+attempt+'-index.json',{'status':'COMPLETE','attempt_id':attempt});qual=put(root,'proof/'+attempt+'-qualification.json',{'record_sha256':p.c.digest(record),'request_sha256':reqref['sha256'],'source_freeze_sha256':source['sha256'],'target_boundary':'LEGACY_PREFIX_TIMING','archive_index_sha256':index['sha256'],'native_issuer':{'schema':'SYNTHETIC_TEST_FIXTURE_NO_NATIVE_QUALIFICATION'},'flags':{k:record[k]for k in ('query_success','correctness_success','trace_complete','archive_complete','benchmark_eligible')}});attempts[attempt]={'record_sha256':p.c.digest(record),'request':reqref,'archive_index':index,'qualification':qual,'identity_artifacts':identity_refs};records.append(record)
  mapping=old.validate_operator_mapping(records,[{'path':prefix+'source/native.rs','sha256':native['sha256']}]);mapref=put(root,'proof/'+name+'-mapping.json',mapping);raw=b''.join((json.dumps(r,sort_keys=True)+'\n').encode()for r in records);recordref=put(root,'derived/'+name+'.jsonl',raw,True);ledger=[]
  for record in records:
   proof=attempts[record['attempt_id']];ledger.extend([{'record_type':'DISPATCH','block':name,'cell_id':record['cell_id'],'attempt_id':record['attempt_id'],'request_path':proof['request']['path'],'request_sha256':proof['request']['sha256']},{'record_type':'OUTCOME','block':name,'cell_id':record['cell_id'],'attempt_id':record['attempt_id'],'qualification':{'benchmark_eligible':True},'observation':record}])
  ledger_ref=put(root,'raw/'+name+'.jsonl',b''.join((json.dumps(r,sort_keys=True)+'\n').encode()for r in ledger),True);manifest=p.m.signed({'schema':'STAGED_MODEL_INPUT_CLOSURE_V1','evidence_mode':'SYNTHETIC_ONLY','campaign_id':'synthetic-campaign','block':name,'catalog_sha256':catref['sha256'],'target_boundary':'LEGACY_PREFIX_TIMING','repetitions':1,'artifacts':{'feasibility':put(root,'derived/'+name+'.cells.json',{'source_sha256':ledger_ref['sha256'],'cells':{r['cell_id']:{'feasibility_status':'FEASIBLE_COMPLETE','terminal_status':'COMPLETE','spec':r['spec']}for r in records}}),'ledger':ledger_ref,'records':recordref,'mapping':mapref,'source_freeze':source,'admission':admission,'protocol':put(root,'analysis/model-protocol.json',(H/'analysis/model-protocol.json').read_bytes(),True)},'attempts':attempts},'manifest_sha256');return manifest,requests,records
 return rows,store,catalog,block
class Pipeline(unittest.TestCase):
 @classmethod
 def setUpClass(cls):cls.old=p.c.legacy(R)
 def test_actual_request_shape_only_and_projection_negatives(self):
  request=json.loads((R/p.REQUEST_PATH).read_bytes());self.assertEqual(p.file_sha(R/p.REQUEST_PATH),p.REQUEST_SHA);store=p.c.verified_main_store(R);catalog=json.loads((R/'config/preinvoke-catalog.json').read_bytes())['cells'];project=p.project_request(request,store,store.source_sha,catalog);self.assertNotEqual(project['execution_identities'],project['row']['identities']);self.assertEqual(project['execution_identities']['sql'],project['row']['identities']['sql'])
  for field in ('sql','data'):
   bad=copy.deepcopy(request);bad['expected_identities'][field]='f'*64
   with self.assertRaisesRegex(ValueError,'SQL_DATA_PROJECTION'):p.project_request(bad,store,store.source_sha,catalog)
 def test_temp_campaign_ingest_freeze_dispatch_evaluate_report_replay(self):
  closed=p.scientific_legacy(R)
  with tempfile.TemporaryDirectory()as tmp:
   root=Path(tmp);rows,store,catalog,block=prepare(root,closed);manifest,_,_=block('discovery',rows);training,excluded=p.ingest_discovery(root,manifest,store,catalog,closed);self.assertEqual(len(training),15);self.assertEqual(excluded,[]);self.assertNotEqual(training[0]['identities'],training[0]['execution_identities']);bundle=p.freeze_discovery(root,manifest,store,catalog,closed,variants=('C_R',));p.m.validate(bundle,closed)
   # Prepare original confirmation request with same exact controller JSON bytes.
   provisional,requests,_=block('confirmation_current',rows[:1]);request=next(iter(requests.values()));base=root/'attempts/confirmation_current'/request['attempt_id'];original=p.persist_prediction(root,base,bundle,request,store,catalog,closed);dispatch=time.time_ns();self.assertTrue((base/'prediction.json').is_file());self.assertLessEqual(original['issued_utc_ns'],dispatch);self.assertEqual(original['identities'],request['expected_identities']);self.assertEqual(original['preinvoke_identities'],store.cells[request['cell_id']]['identities']);bad=copy.deepcopy(request);bad['expected_identities']['build']='f'*64;wrongbase=root/'attempts/wrong-execution';put(root,'attempts/wrong-execution/request.json',bad)
   with self.assertRaisesRegex(ValueError,'FROZEN_(EXECUTION_IDENTITY|FULL_REQUEST_TEMPLATE)'):p.persist_prediction(root,wrongbase,bundle,bad,store,catalog,closed)
   confirmation,_,_=block('confirmation_current',rows[:1],original,dispatch);inputref=put(root,'authority/current-input.json',confirmation);receiptrel=str((base/'prediction.json').relative_to(root));receiptref={'path':receiptrel,'sha256':p.file_sha(base/'prediction.json'),'bytes':(base/'prediction.json').stat().st_size};feas=confirmation['artifacts']['feasibility'];authority=p.evaluation_manifest(bundle,'synthetic-campaign',inputref,[receiptref],feas,report_path='results/report.json');reportpath=root/'results/report.json';result=p.evaluate_once(root,authority,bundle,store,catalog,closed,reportpath);self.assertIn('EVALUATED_ORIGINAL_RECEIPTS',result['status'])
   with self.assertRaises(ValueError):p.evaluate_once(root,authority,bundle,store,catalog,closed,reportpath)
   reportref={'path':'results/report.json','sha256':p.file_sha(reportpath),'bytes':reportpath.stat().st_size};replayed=p.replay_archive(root,authority,bundle,store,catalog,closed,reportref,root/'results/replay.json');self.assertEqual(replayed['status'],'STAGED_ARCHIVE_NUMERIC_AND_REPORT_REPLAYED')
 def test_cli_freeze_and_diff_only_promotion(self):
  cli=module('staged_production_cli',H/'cli.py');promotion=module('staged_production_promotion',H/'promotion.py')
  with tempfile.TemporaryDirectory()as tmp:
   root=Path(tmp);rows,store,catalog,block=prepare(root,self.old);manifest,_,_=block('discovery',rows);put(root,'authority/discovery.json',manifest);before=(R/'python/controller.py').read_bytes();result=cli.main(['freeze4','--root',str(root),'--manifest','authority/discovery.json','--output',str(root/'results/model.json')],synthetic_context=(self.old,store,catalog));self.assertEqual(result['schema_version'],4);self.assertEqual(set(result['objectives']['handler_ns']['models']),set(p.c.ORDER));preview=promotion.prepare(R,root/'promotion');self.assertEqual(preview['status'],'DIFF_ONLY_NOT_INSTALLED');self.assertEqual((R/'python/controller.py').read_bytes(),before)
 def test_native_config_reuse_not_silently_exempted(self):
  import ast
  tree=ast.parse((R/'python/campaign.py').read_text());node=next(n for n in tree.body if isinstance(n,ast.FunctionDef)and n.name=='requires_worker_rebuild');namespace={'Path':Path};exec(compile(ast.Module(body=[node],type_ignores=[]),'read-only-native-rule','exec'),namespace);self.assertTrue(namespace['requires_worker_rebuild'](R,R/'config/operator-model-protocol-v4.json'));self.assertFalse(namespace['requires_worker_rebuild'](R,R/'python/model_production_adapter/pipeline.py'))
 def test_static_only_request_and_boolean_nested_audit_guards(self):
  with tempfile.TemporaryDirectory()as tmp:
   root=Path(tmp);rows,store,catalog,block=prepare(root,self.old);manifest,requests,_=block('discovery',rows);bundle=p.freeze_discovery(root,manifest,store,catalog,self.old,variants=('C_R',));request=next(iter(requests.values()));snapshot=p.project_request(request,store,store.source_sha,catalog);snapshot.pop('request_template')
   for where,key in [('row','targets_ns'),('row','stages_ns'),('row','operator_metrics'),('snapshot','result_ns')]:
    bad=copy.deepcopy(snapshot);(bad['row']if where=='row'else bad)[key]={}
    with self.assertRaisesRegex(ValueError,'STATIC_'):p.m.issue(bundle,bad,request,root/'forbidden.json',self.old)
   bad=copy.deepcopy(snapshot);bad['row']['nodes']=[{'node_id':0,'timing_ns':1}]
   with self.assertRaisesRegex(ValueError,'STATIC_ROW_ALLOWLIST'):p.m.issue(bundle,bad,request,root/'forbidden.json',self.old)
   for key,value in [('query','OTHER'),('scale_factor',999),('memory_mb',999),('target_partitions',999)]:
    bad=copy.deepcopy(request);bad['spec'][key]=value
    with self.assertRaises(ValueError):p.m.issue(bundle,snapshot,bad,root/'forbidden.json',self.old)
   for kind in ('model_alpha','stage_alpha','lambda','grid_alpha','grid_lambda','missing_nested','missing_aux','held_aux'):
    bad=copy.deepcopy(bundle);model=bad['objectives']['handler_ns']['models']['C_R'];fold=bad['objectives']['handler_ns']['results']['C_R']['outer_folds'][0];inner=fold['inner_grid'][0]['folds'][0]
    if kind=='model_alpha':model['alpha']=True
    if kind=='stage_alpha':model['stages']['fetch_ns']['alpha']=True
    if kind=='lambda':model['lambda_aux']=False
    if kind=='grid_alpha':fold['inner_grid'][0]['alpha']=True
    if kind=='grid_lambda':fold['inner_grid'][0]['lambda_aux']=False
    if kind=='missing_nested':inner.pop('operator_crossfit')
    if kind=='missing_aux':inner['operator_crossfit'][0].pop('auxiliary_training_cells')
    if kind=='held_aux':inner['operator_crossfit'][0]['auxiliary_training_cells']=['foreign']
    bad=p.m.signed({k:v for k,v in bad.items()if k!='model_sha256'},'model_sha256')
    with self.assertRaises(ValueError,msg=kind):p.m.validate(bad,self.old)
 def test_qualified_T_positive_rich_nested_freeze_predict_replay(self):
  aux_module=module('qualified_T_fixture_adapter',H/'auxiliary.py')
  with tempfile.TemporaryDirectory()as tmp:
   root=Path(tmp);main_rows,main_store,main_catalog,main_block=prepare(root,self.old);main_manifest,_,_=main_block('discovery',main_rows);t_rows,t_store,t_catalog,t_block=prepare(root,self.old,auxiliary=True);selected=[copy.deepcopy(row)for row in t_rows[:3]for _ in range(3)];aux,_,_=t_block('auxiliary',selected);main_attempt=next(iter(main_manifest['attempts'].values()));main_build=main_attempt['identity_artifacts']['build']['sha256'];parent={'worker_package_sha256':main_build,'source_freeze_sha256':main_manifest['artifacts']['source_freeze']['sha256'],'build_manifest_sha256':'b'*64,'telemetry_layer_sha256':None,'telemetry_layer_arn':None};shared={'package_sha256':next(iter(aux['attempts'].values()))['identity_artifacts']['build']['sha256'],'source_freeze_sha256':aux['artifacts']['source_freeze']['sha256'],'build_manifest_sha256':'c'*64,'telemetry_layer_sha256':None};role={'schema_version':1,'status':'QUALIFIED_AUXILIARY_T_ROLE','main_identity':parent,'output_role_manifest_sha256':'d'*64,'shared_worker_identity':shared,'scope':{'kind':'exact_operator_cells','cells':sorted(t_store.cells)}};role_ref=put(root,'roles/T.json',role);parent_ref=put(root,'roles/T-parent.json',{'status':'STRICT_T_ROLE_PARENT_AND_DEPLOYMENT_VERIFIED','role_sha256':role_ref['sha256'],'main_identity':parent,'output_role_manifest_sha256':role['output_role_manifest_sha256'],'shared_worker_identity':shared,'evidence_mode':'SYNTHETIC_ONLY','aws_t_tested':False,'main_catalog_sha256':main_store.source_sha});descriptor_ref=put(root,'analysis/T-descriptors.json',{'schema':'SYNTHETIC_HASH_BOUND_T_DESCRIPTORS','cells':t_store.cells,'catalog_sha256':t_store.source_sha});catref={'path':'config/auxiliary-preinvoke-catalog.json','sha256':t_store.source_sha,'bytes':(root/'config/auxiliary-preinvoke-catalog.json').stat().st_size};aux.update(scope='T_OPERATOR_TARGETS_ONLY',parent_main_identity=parent,related_query_ids={r['query']:['SYNTHETIC']for r in t_rows});aux['artifacts'].update(T_role=role_ref,T_parent_validation=parent_ref,T_catalog=catref,T_descriptors=descriptor_ref)
   for proof in aux['attempts'].values():
    qualification=p.document(root,proof['qualification']);qualification['native_issuer']['deployment_identity']={'role':'auxiliary_t','role_manifest_sha256':role_ref['sha256'],'package_sha256':shared['package_sha256']};proof['qualification']=put(root,proof['qualification']['path'],qualification)
   aux=p.m.signed({k:v for k,v in aux.items()if k!='manifest_sha256'},'manifest_sha256');admission=p.document(root,main_manifest['artifacts']['admission']);admission['main_identity']=parent;main_manifest['artifacts']['admission']=put(root,main_manifest['artifacts']['admission']['path'],admission);main_manifest=p.m.signed({k:v for k,v in main_manifest.items()if k!='manifest_sha256'},'manifest_sha256');targets,excluded,combined,admitted=aux_module.ingest(root,aux,main_store,self.old);self.assertEqual(len(targets),3);self.assertEqual(admitted['W_operator_rows'],0);self.assertTrue(p.c.rich_auxiliary_ready(combined));self.assertTrue(all('query_collect_ns'not in r['targets']for r in targets));self.assertEqual(self.old.filter_auxiliary(targets,main_rows[:1],dimension='query'),[])
   bundle=p.freeze_discovery(root,main_manifest,main_store,main_catalog,self.old,variants=('C_R',),auxiliary_manifest=aux);p.m.validate(bundle,self.old)
   for objective in ('handler_ns','query_collect_ns'):
    grid=bundle['objectives'][objective]['models']['C_R']['grid_validation'];self.assertEqual(len(grid),15);self.assertEqual({x['lambda_aux']for x in grid},{0,.25,.5})
   positive=p.c.fit(p.ingest_discovery(root,main_manifest,main_store,main_catalog,self.old)[0],'C_R',1,.5,combined,self.old,targets);self.assertGreater(positive['operators']['pooled']['weight_receipt']['effective_auxiliary_mass'],0)
   provisional,requests,_=main_block('confirmation_current',main_rows[:1]);request=next(iter(requests.values()));base=root/'attempts/confirmation_current'/request['attempt_id'];receipt=p.persist_prediction(root,base,bundle,request,combined,main_catalog,self.old);self.assertEqual(p.m.replay(bundle,receipt,self.old)['receipt_sha256'],receipt['receipt_sha256'])
   bad=copy.deepcopy(aux);bad['scope']='W_OUTPUT_TARGETS';bad=p.m.signed({k:v for k,v in bad.items()if k!='manifest_sha256'},'manifest_sha256')
   with self.assertRaisesRegex(ValueError,'T_INPUT_SCOPE'):aux_module.ingest(root,bad,main_store,self.old)
 def test_typed_excluded_failures_and_exact_transport_resolution(self):
  excluded=module('typed_excluded_fixture',H/'excluded.py')
  with tempfile.TemporaryDirectory()as tmp:
   root=Path(tmp);rows,store,catalog,block=prepare(root,self.old);manifest,requests,records=block('discovery',rows);original_request=next(iter(requests.values()));source=manifest['artifacts']['source_freeze'];cases=[]
   for index,category in enumerate(('OOM','CORRECTNESS_FAILURE','INCOMPLETE_ARCHIVE','TRANSPORT_AMBIGUITY')):
    request=copy.deepcopy(original_request);aid='failed-'+str(index);request['attempt_id']=aid;request_ref=put(root,'failed/'+aid+'/request.json',request);flags={'benchmark_eligible':False,'query_correct':False,'trace_complete':False,'archive_complete':False};obs={'query_success':False,'correctness_success':False,'failure':{'category':category},'stages_ns':{},'model_stages_ns':None}
    if category=='CORRECTNESS_FAILURE':obs.update(query_success=True,identities=request['expected_identities'],spec=request['spec'],stages_ns={'handler_ns':50,'fetch_ns':10,'query_collect_ns':20})
    if category=='INCOMPLETE_ARCHIVE':obs.update(query_success=True,correctness_success=True,identities=request['expected_identities'],spec=request['spec'],stages_ns={'handler_ns':50,'fetch_ns':10,'query_collect_ns':20});flags['query_correct']=True
    owner=None;terminal={'record_type':'OUTCOME','block':'discovery','cell_id':request['cell_id'],'attempt_id':aid,'cohort':'excluded','observation':obs,'qualification':flags}
    if category=='TRANSPORT_AMBIGUITY':
     owner=put(root,'policy/owner.json',{'policy_scope':'EXACT_SYNTHETIC_ATTEMPT_ONLY','status':'OWNER_APPROVED_TRANSPORT_AMBIGUITY_CONTINUATION','approved_by':'human_owner','attempt_id':aid,'cell_id':request['cell_id']});terminal.update(record_type='RESOLUTION',outcome='OWNER_ACCEPTED_TRANSPORT_AMBIGUITY',owner_decision_sha256=owner['sha256'],attempt_cap_refunded=False,original_attempt_retried=False,execution_proven=False,nonexecution_proven=False,conditioning_reset=True,timing_values=None)
    record={'schema_version':3,'campaign_id':request['campaign_id'],'block':'discovery','cell_id':request['cell_id'],'attempt_id':aid,'cohort':'excluded','query_success':obs.get('query_success'),'correctness_success':obs.get('correctness_success'),'spec':obs.get('spec',{}),'identities':obs.get('identities'),'stages_ns':obs['stages_ns'],'model_stages_ns':None,**flags};dispatch={'record_type':'DISPATCH','block':'discovery','cell_id':record['cell_id'],'attempt_id':aid,'request_path':request_ref['path'],'request_sha256':request_ref['sha256']};ledger_ref=put(root,'failed/'+aid+'/ledger.jsonl',b''.join((json.dumps(x)+'\n').encode()for x in (dispatch,terminal)),True);error=put(root,'failed/'+aid+'/response.json',{'errorType':'Runtime.OutOfMemory'});proofs={'invoke_response':error if category=='OOM'else None,'platform':None,'archive_index':None};sidecar=excluded.issue(root,ledger_ref,aid,record,source,proofs,owner,evidence_mode='SYNTHETIC_ONLY');p.validate_native_sidecar(root,record,sidecar,'SYNTHETIC_ONLY');self.assertFalse(sidecar['flags']['benchmark_eligible']);self.assertIsNone(sidecar['native_issuer']['valid_model_timing_values']);self.assertTrue(sidecar['native_issuer']['attempt_charged']);self.assertEqual(sidecar['native_issuer']['evidence']['platform']['availability'],'NOT_AVAILABLE')
    if category=='TRANSPORT_AMBIGUITY':
     with self.assertRaisesRegex(ValueError,'OWNER_WAIVER_EXACT_ORIGINAL_ONLY'):excluded.issue(root,ledger_ref,aid,record,source,proofs,owner,evidence_mode='NATIVE_CAPTURE')
     bad=copy.deepcopy(record);bad['stages_ns']={'handler_ns':0}
     with self.assertRaises(ValueError):excluded.issue(root,ledger_ref,aid,bad,source,proofs,owner,evidence_mode='SYNTHETIC_ONLY')
    cases.append((record,dispatch,terminal,request_ref,sidecar,ledger_ref))
   # A complete model input retains all excluded records and the final roster;
   # none enters the native cell-mean target population.
   combined_records=records+[x[0]for x in cases];ledger=[json.loads(line)for line in p.read_bound(root,manifest['artifacts']['ledger']).splitlines()]
   for record,dispatch,terminal,request_ref,sidecar,private_ledger in cases:ledger.extend((dispatch,terminal));proof=copy.deepcopy(next(iter(manifest['attempts'].values())));proof.update(record_sha256=p.c.digest(record),request=request_ref,archive_index=None,qualification=put(root,'failed/'+record['attempt_id']+'/qualification.json',sidecar));manifest['attempts'][record['attempt_id']]=proof
   manifest['artifacts']['ledger']=put(root,'raw/all-discovery.jsonl',b''.join((json.dumps(x)+'\n').encode()for x in ledger),True);manifest['artifacts']['records']=put(root,'derived/all-discovery.jsonl',b''.join((json.dumps(x)+'\n').encode()for x in combined_records),True);manifest['artifacts']['feasibility']=put(root,'derived/all-discovery.cells.json',{'source_sha256':manifest['artifacts']['ledger']['sha256'],'cells':{r['cell_id']:{'feasibility_status':'FEASIBLE_COMPLETE','spec':catalog[r['cell_id']]['request_spec']}for r in combined_records}});manifest=p.m.signed({k:v for k,v in manifest.items()if k!='manifest_sha256'},'manifest_sha256');training,rejected=p.ingest_discovery(root,manifest,store,catalog,self.old);self.assertEqual(len(training),15);self.assertEqual(len([r for r in rejected if 'attempt_id'in r]),4)
   bad=copy.deepcopy(manifest);bad['attempts'].pop('failed-0');bad=p.m.signed({k:v for k,v in bad.items()if k!='manifest_sha256'},'manifest_sha256')
   with self.assertRaises(ValueError):p.ingest_discovery(root,bad,store,catalog,self.old)
 def test_real_T_static_bytes_do_not_admit_targets(self):
  auxiliary=module('real_T_static_only_validation',H/'auxiliary.py')
  def ref(path):
   q=R/path;return {'path':path,'sha256':p.file_sha(q),'bytes':q.stat().st_size}
  cells,catalog=auxiliary.static_cells(R,ref('config/auxiliary-preinvoke-catalog.json'),ref('evidence/qualification/operator-auxiliary-static-descriptors-v1/descriptors.root-r1.json'),'NATIVE_CAPTURE');self.assertEqual(len(cells),112);self.assertEqual(sum(len(cell['nodes'])for cell in cells.values()),376);self.assertTrue(all(cid.startswith('T')for cid in cells));store=p.c.StaticStore(cells,p.c.digest(cells),auxiliary.T_CATALOG,{'T':{'role':'auxiliary_t','target_qualified':False,'descriptor_sha256':auxiliary.T_DESCRIPTOR}});self.assertFalse(p.c.rich_auxiliary_ready(store))
 def test_qualified_W_evidence_never_operator_targets(self):
  record={'attempt_id':'W-evidence','block':'auxiliary','cell_id':'W01-sf1-m1769-n1','spec':{'query':'W01'},'query_success':True,'correctness_success':True,'benchmark_eligible':True,'nodes':[{'name':'MustNotBeReadAsOperator','targets_ns':{'operator_work_ns':999}}]};rows,excluded=self.old.auxiliary_cells([record],mapping=None);self.assertEqual(rows,[]);self.assertEqual(excluded,[{'attempt_id':'W-evidence','reason':'OUTPUT_FIXTURE_NOT_OPERATOR_TRAINING'}])
 def test_auxiliary_held_tuple_rule(self):
  ids=['c'+str(i)for i in range(10)];scope={'main':{cid:{'query':'Q','scale_factor':i,'memory_mb':1769,'target_partitions':1}for i,cid in enumerate(ids)},'auxiliary':{'aux':{'query':'T','scale_factor':0,'memory_mb':1769,'target_partitions':1}}};folds=[]
  for i in range(5):
   held=ids[i*2:i*2+2];folds.append({'training_cells':[cid for cid in ids if cid not in held],'held_cells':held,'auxiliary_training_cells':p.m.allowed_auxiliary(scope,['aux'],held)})
  p.m.audit_folds(folds,ids,scope=scope,auxiliary=['aux'],component_boundary=True);folds[0]['auxiliary_training_cells']=['aux']
  with self.assertRaisesRegex(ValueError,'AUXILIARY_HELD_EXCLUSION'):p.m.audit_folds(folds,ids,scope=scope,auxiliary=['aux'],component_boundary=True)
 def test_native_readiness_issuer_no_training(self):
  issuer=module('staged_native_issuer',H/'native_issuer.py');aid=issuer.AUTHORIZED_READINESS_ATTEMPT;dispatch,outcome,ledger=issuer.selected_pair(R,'evidence/raw/readiness.jsonl',aid,'readiness');obs=outcome['observation'];record={k:copy.deepcopy(obs.get(k))for k in ('feature_snapshots','stages_ns','nodes','spec','identities','outer_stage_names','model_stages_ns','model_outer_stage_names','model_target_boundary','application_completion','application_timing_audit','application_completion_provenance','plan_comparison','plan_parity_status','query_success','correctness_success','dispatch_started_utc_ns','prediction_receipt_sha256','request_id')};record.update(attempt_id=aid,cell_id=outcome['cell_id'],block='readiness',cohort=outcome['cohort'],source_ledger=ledger['path'],source_sha256=ledger['sha256'],platform=outcome['platform'],**outcome['qualification'])
  def ref(path):
   q=R/path;return {'path':path,'sha256':p.file_sha(q),'bytes':q.stat().st_size}
  base='evidence/qualification/readiness-native-proof-rehydration-v1/objects-r1/';terminal='evidence/qualification/stop-resume-current-auditor-v9/readiness-sweep-v1/failed-session-metadata-v1/terminal-evidence.json';receipt=issuer.issue(R,'evidence/raw/readiness.jsonl',aid,'readiness',record,ref('evidence/source/freeze.json'),ref(base+'job-00000000.json'),ref(base+'result-00000000.json'),ref(terminal));self.assertTrue(receipt['native_issuer']['original_qualification_recomputed']);self.assertEqual(receipt['native_issuer']['job_trace_status'],'COMPLETE');self.assertEqual(receipt['native_issuer']['session_terminal_status'],'PARTIAL');self.assertFalse(receipt['native_issuer']['readiness_training_allowed']);p.validate_native_sidecar(R,record,receipt,'NATIVE_CAPTURE')
  bad=copy.deepcopy(record);bad['identities']['sql']='f'*64
  with self.assertRaisesRegex(ValueError,'NATIVE_EXPORT_FIELD_identities'):issuer.issue(R,'evidence/raw/readiness.jsonl',aid,'readiness',bad,ref('evidence/source/freeze.json'),ref(base+'job-00000000.json'),ref(base+'result-00000000.json'),ref(terminal))
 def test_merged_aux_controller_and_pin_renewal_diff_only(self):
  combined=module('combined_source_proposal',H/'combined_promotion.py')
  with tempfile.TemporaryDirectory()as tmp:
   out=Path(tmp)/'merged';before=(R/'python/controller.py').read_bytes();proposal=combined.prepare(R,out);self.assertEqual(proposal['status'],'COMBINED_PROPOSAL_NOT_INSTALLED_OR_ADMITTED');self.assertFalse(proposal['protocol_active_config_added']);self.assertFalse(proposal['native_input_signature_changed_by_model_delta']);candidate=out/'candidate';controller=(candidate/'python/controller.py').read_text();self.assertIn('prepare_prediction',controller);self.assertIn('auxiliary_t',controller);campaign=(candidate/'python/campaign.py').read_text();self.assertIn('model-freeze4',campaign);self.assertIn('--aux-model-input-manifest',campaign);pins=json.loads((candidate/'python/model_production_adapter/runtime/adapter-pins.json').read_bytes());self.assertEqual(pins['python/controller.py'],p.file_sha(candidate/'python/controller.py'));self.assertEqual(pins['python/archive_auditor_session.py'],p.file_sha(candidate/'python/archive_auditor_session.py'));self.assertEqual((R/'python/controller.py').read_bytes(),before);self.assertNotIn('python/model_production_adapter/runtime/adapter-pins.json',pins)
 def test_operations_gates_precede_any_model_read(self):
  operations=module('staged_model_operations',H/'operations_hook.py');from types import SimpleNamespace
  args=SimpleNamespace(command='model-freeze4',manifest=Path('fake.json'));calls=[]
  def deny(root,gate):calls.append(gate);raise ValueError('UNADMITTED_GATE')
  with tempfile.TemporaryDirectory()as tmp:
   with self.assertRaisesRegex(ValueError,'UNADMITTED_GATE'):operations.execute(args,Path(tmp),{},Path(tmp),deny,lambda *x:None)
  self.assertEqual(calls,['freeze-source'])
 def test_self_contained_scientific_bytes_and_transitive_imports(self):
  closed=p.scientific_legacy(R);rows,store=fixtures.fixture()
  for variant in ('A','B','C'):
   before=self.old.fit_candidate(rows,variant,1);after=closed.fit_candidate(rows,variant,1);self.assertEqual(before,after);self.assertEqual(self.old.predict_candidate(before,rows[0]),closed.predict_candidate(after,rows[0]))
  self.assertTrue(str(closed.__file__).startswith(str(H/'runtime/legacy')));self.assertTrue(str(closed._private_loader.load('reporting').__file__).startswith(str(H/'runtime/legacy')))
  loader=module('isolated_closed_science_test',H/'scientific_loader.py')
  with tempfile.TemporaryDirectory()as tmp:
   import shutil
   shutil.copytree(H/'runtime/legacy',Path(tmp)/'runtime/legacy');loader.H=Path(tmp);science=loader.load();(Path(tmp)/'runtime/legacy/reporting.py').write_text('changed')
   with self.assertRaisesRegex(ValueError,'SCIENTIFIC_SOURCE_BYTES_CHANGED'):science._private_loader.verify()
 def test_discovery_only_scopes_and_manifest_tamper(self):
  with tempfile.TemporaryDirectory()as tmp:
   root=Path(tmp);rows,store,catalog,block=prepare(root,self.old);manifest,_,_=block('discovery',rows);bad=copy.deepcopy(manifest);bad['block']='confirmation_current';bad=p.m.signed({k:v for k,v in bad.items()if k!='manifest_sha256'},'manifest_sha256')
   with self.assertRaisesRegex(ValueError,'FIT_DISCOVERY_ONLY'):p.ingest_discovery(root,bad,store,catalog,self.old)
   request_ref=next(iter(manifest['attempts'].values()))['request'];path=root/request_ref['path'];saved=path.read_bytes();path.write_bytes(saved+b' ')
   with self.assertRaisesRegex(ValueError,'ARTIFACT_CONTENT_IDENTITY'):p.ingest_discovery(root,manifest,store,catalog,self.old)
   path.write_bytes(saved)
   bad=copy.deepcopy(manifest);bad['artifacts']['records']['path']='sealed-reserve/data.jsonl';bad=p.m.signed({k:v for k,v in bad.items()if k!='manifest_sha256'},'manifest_sha256')
   with self.assertRaisesRegex(ValueError,'PROTECTED_ARTIFACT'):p.ingest_discovery(root,bad,store,catalog,self.old)
if __name__=='__main__':unittest.main()
