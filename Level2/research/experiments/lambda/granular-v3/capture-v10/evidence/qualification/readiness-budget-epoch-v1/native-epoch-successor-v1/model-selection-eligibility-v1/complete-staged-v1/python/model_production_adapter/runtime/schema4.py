"""Staged schema4 transport. No campaign or network calls. Schema3 delegates unchanged."""
import copy,datetime,hashlib,importlib.util,json,math,os,tempfile,time,types
from pathlib import Path
H=Path(__file__).resolve().parent
s=importlib.util.spec_from_file_location('schema4_core',H/'core.py');c=importlib.util.module_from_spec(s);s.loader.exec_module(c);f=c.f
PROTOCOL='4fd3ea6ca9594630be6773f9d62681de0de6aecb80e37fd873927825421bb272'
def source_pins():return {n:hashlib.sha256((H/n).read_bytes()).hexdigest()for n in ('schema4.py','core.py','foundation.py','adapter-pins.json')}
def checked_path(path,exists=True,allow_confirmation=False):
 p=Path(path);f.need(not any(x in str(p).lower()for x in (('reserve','sealed')if allow_confirmation else ('reserve','sealed','confirmation'))),'PROTECTED_PATH');q=p.resolve(strict=exists);f.need(not any(x in str(q).lower()for x in (('reserve','sealed')if allow_confirmation else ('reserve','sealed','confirmation'))),'PROTECTED_ALIAS');return q
def signed(value,key):
 value=copy.deepcopy(value);value[key]=c.digest(value);return value
def verify(value,key):f.need(isinstance(value,dict)and value.get(key)==c.digest({k:v for k,v in value.items()if k!=key}),'HASH_'+key)
def finite_tree(value):
 if isinstance(value,float):f.need(math.isfinite(value),'NONFINITE_BUNDLE')
 elif isinstance(value,dict):
  for v in value.values():finite_tree(v)
 elif isinstance(value,list):
  for v in value:finite_tree(v)
def allowed_auxiliary(scope,auxiliary,held):
 f.need(scope is not None,'MISSING_AUXILIARY_SCOPE');tuples={(scope['main'][cid]['scale_factor'],scope['main'][cid]['memory_mb'],scope['main'][cid]['target_partitions'])for cid in held};return [cid for cid in auxiliary if (scope['auxiliary'][cid]['scale_factor'],scope['auxiliary'][cid]['memory_mb'],scope['auxiliary'][cid]['target_partitions'])not in tuples]
def audit_folds(folds,parent,expected=None,legacy_keys=False,legacy_components=False,require_components=False,scope=None,auxiliary=(),component_boundary=False):
 f.need(isinstance(folds,list)and len(folds)==5,'FIVE_FOLDS_REQUIRED');held_all=[]
 for fold in folds:
  f.need(not('train_cells'in fold and 'training_cells'in fold),'AMBIGUOUS_LEGACY_AUDIT_KEYS');f.need(('train_cells'in fold and 'training_cells'not in fold)if legacy_keys else ('training_cells'in fold and 'train_cells'not in fold),'PINNED_AUDIT_KEY_SCOPE');tr=fold.get('train_cells'if legacy_keys else 'training_cells',[]);he=fold.get('held_cells',[]);f.need(tr and he and len(tr)==len(set(tr))and len(he)==len(set(he))and not set(tr)&set(he)and set(tr)|set(he)==set(parent),'GROUPED_AUDIT_PARTITION');held_all+=he
  if require_components:
   f.need(isinstance(fold.get('operator_crossfit'),list)and len(fold['operator_crossfit'])==5,'REQUIRED_COMPONENT_CROSSFIT');safe=allowed_auxiliary(scope,auxiliary,he);audit_folds(fold['operator_crossfit'],tr,legacy_keys=legacy_components,scope=scope,auxiliary=safe,component_boundary=True)
  if scope is not None and (component_boundary or legacy_keys):
   ids=fold.get('auxiliary_training_cells');wanted=allowed_auxiliary(scope,auxiliary,he);f.need(isinstance(ids,list)and len(ids)==len(set(ids))and set(ids)==set(wanted),'AUXILIARY_HELD_EXCLUSION')
 f.need(sorted(held_all)==sorted(parent),'GROUPED_AUDIT_COVERAGE')
def legacy_ridge(stage,names,old):
 f.need(isinstance(stage,dict)and old._valid_ridge(stage,set(names))and set(stage['features'])==set(names),'LEGACY_RIDGE_STATE');f.need(f.number(stage.get('alpha'))and stage.get('alpha')in c.ALPHAS,'RIDGE_ALPHA')
def weighted_ridge(stage,names):
 f.need(stage['preprocessor']['features']==list(names)and f.number(stage.get('alpha'))and stage.get('alpha')in c.ALPHAS and stage.get('regression_parameter_count')==len(names)+1,'WEIGHTED_FEATURE_SCHEMA');p=stage['preprocessor'];f.need(set(p['log1p'])=={n for n in names if n in f.LOG_FEATURES or n.endswith('_work_ns')}and set(p['nullable'])==({n for n in names if n in f.NULLABLE or n=='predicted_path_work_ns'}),'WEIGHTED_TRANSFORM_POLICY');dummy={n:None if n in p['nullable']else 0 for n in names};f.transform(p,dummy);f.need(len(stage['coefficients'])==len(names)and all(f.number(x)for x in stage['coefficients'])and f.number(stage['intercept'])and f.number(p['weight_sum'])and p['weight_sum']>0,'WEIGHTED_RIDGE_STATE');f.need(isinstance(p.get('all_missing'),list)and len(p['all_missing'])==len(names)and all(type(v)is bool for v in p['all_missing']),'WEIGHTED_MISSING_STATE')
def validate_model(model,variant,objective,store,old,stage_catalog,scope):
 f.need(model['candidate']==variant and model['selection_objective']==objective and f.number(model['alpha'])and model['alpha']in c.ALPHAS,'MODEL_IDENTITY');stages=model['stages'];training=model['training_cell_ids'];f.need(len(training)==len(set(training))and training,'TRAINING_IDENTITY')
 if variant=='A':spec={'fetch_ns':old.FETCH,'query_collect_ns':old.BASE,'other_ns':old.OTHER}
 else:
  f.need(set(stages)==(set(stage_catalog)-({'query_collect_ns'}if variant in ('C_W','C_R')else set())),'FROZEN_OUTER_STAGE_CATALOG');f.need('handler_ns'not in stages and all(old._valid_stage_name(n)for n in stages),'OUTER_STAGE_SCHEMA');spec={n:old.BASE for n in stages}
  if variant in ('B','C'):f.need('query_collect_ns'in stages,'QUERY_STAGE_REQUIRED')
  else:f.need('query_collect_ns'not in stages,'WEIGHTED_QUERY_DUPLICATE')
 f.need(set(stages)==set(spec),'STAGE_SCHEMA')
 for name,stage in stages.items():
  legacy_ridge(stage,old.QUERY_SUMMARY_FEATURES if variant=='C'and name=='query_collect_ns'else spec[name],old);f.need(stage.get('target')==name and stage.get('alpha')==model['alpha']and stage.get('training_cell_ids')==training,'LEGACY_STAGE_TARGET_OR_TRAINING')
 if variant=='C':f.need(old._valid_operator_model(model['operators']),'LEGACY_OPERATORS');legacy_ridge(model['operators']['pooled'],old.NODE_FEATURES,old)
 if variant in ('C_W','C_R'):
  f.need(f.number(model['lambda_aux'])and model['lambda_aux']in c.LAMBDAS and (variant!='C_R'or model['lambda_aux']==0 or c.rich_auxiliary_ready(store)),'AUX_GRID');f.need(model['static_sha256']==store.sha and model['static_source_sha256']==store.source_sha and model['static_registry_sha256']==store.registry_sha,'MODEL_STATIC_SOURCE');ops=model['operators'];names=f.NODE_FEATURES if variant=='C_R'else old.NODE_FEATURES
  f.need(set(ops['families'])<=set(f.FAMILIES)and ops['supported_operator_names']and len(ops['supported_operator_names'])==len(set(ops['supported_operator_names'])),'OPERATOR_SCHEMA')
  for fitted in [ops['pooled'],*ops['families'].values()]:
   weighted_ridge(fitted['model'],names);receipt=fitted['weight_receipt'];f.need(math.isclose(receipt['total_weight'],fitted['model']['preprocessor']['weight_sum'])and receipt['total_weight']==receipt['main_cells']and math.isclose(sum(receipt['cell_weight_totals'].values()),receipt['main_cells']),'WEIGHT_MASS_RECEIPT')
  summary_names=tuple(c.summary(ops,{'cell_id':training[0],**store.cells[training[0]],'features':store.cells[training[0]]['preinvoke_features'],'memory_mb':store.cells[training[0]]['preinvoke_features']['memory_mb'],'target_partitions':store.cells[training[0]]['preinvoke_features']['target_partitions']},store,variant,old))
  weighted_ridge(model['weighted_query_wall'],summary_names);audit_folds(model['operator_crossfit'],training,scope=scope,auxiliary=list(scope['auxiliary'])if model['lambda_aux']else [],component_boundary=True)
 # Validate all legacy families, not only pooled.
 if variant=='C':
  for stage in model['operators']['families'].values():legacy_ridge(stage,old.NODE_FEATURES,old)
  audit_folds(model['operator_crossfit'],training,legacy_keys=True,scope=scope,auxiliary=list(scope['auxiliary']))
def validate_grid(grid,parent,variant,expected_lambdas=None,scope=None,auxiliary=(),rich_allowed=False):
 f.need(isinstance(grid,list)and grid,'EMPTY_TUNING_GRID');pairs=[]
 for choice in grid:
  f.need(f.number(choice.get('alpha'))and choice.get('alpha')in c.ALPHAS and f.number(choice.get('lambda_aux'))and choice.get('lambda_aux')in c.LAMBDAS and f.number(choice.get('mape_percent'))and choice['mape_percent']>=0,'TUNING_CHOICE');pairs.append((choice['alpha'],choice['lambda_aux']));audit_folds(choice['folds'],parent,legacy_components=variant=='C',require_components=variant in ('C','C_W','C_R'),scope=scope,auxiliary=auxiliary if variant=='C'or choice['lambda_aux']else [])
 lambdas=sorted({lam for alpha,lam in pairs});f.need(lambdas in ([0],[0,.25,.5])and (variant=='C_W'or (variant=='C_R'and rich_allowed)or lambdas==[0]),'TUNING_LAMBDA_SCOPE')
 if expected_lambdas is not None:f.need(lambdas==expected_lambdas,'FROZEN_LAMBDA_GRID')
 f.need(len(pairs)==len(set(pairs))and set(pairs)=={(alpha,lam)for alpha in c.ALPHAS for lam in lambdas},'COMPLETE_UNIQUE_TUNING_GRID');return min(grid,key=lambda x:(x['mape_percent'],-x['alpha'],x['lambda_aux']))
def freeze(rows,store,old,aux=(),variants=c.ORDER,billing_contract=None,historical_contract=None):
 output=c.discover(rows,store,old,aux,variants);catalog=rows[0]['outer_stage_names'];f.need(isinstance(catalog,list)and catalog and len(catalog)==len(set(catalog))and 'query_collect_ns'in catalog and all(r['outer_stage_names']==catalog for r in rows),'FROZEN_STAGE_CATALOG');boundaries={r.get('target_boundary','LEGACY_PREFIX_TIMING')for r in rows};f.need(len(boundaries)==1,'MIXED_TARGET_BOUNDARY');b={'schema_version':4,'status':'STAGED_FROZEN_FROM_DISCOVERY','scientific_source_closure_sha256':getattr(old,'_scientific_source_closure_sha256',None),'protocol_sha256':PROTOCOL,'source_sha256':source_pins(),'discovery_sha256':c.digest(rows),'auxiliary_sha256':c.digest(aux),'target_boundary':next(iter(boundaries)),'outer_stage_catalog':list(catalog),'billing_contract':copy.deepcopy(billing_contract),'historical_v2_reference':copy.deepcopy(historical_contract),**output};return signed(b,'model_sha256')
def validate(bundle,old):
 if hasattr(old,'_private_loader'):old._private_loader.verify()
 if bundle.get('schema_version')==3:old.validate_bundle(bundle);return None
 verify(bundle,'model_sha256');finite_tree(bundle);f.need(bundle.get('scientific_source_closure_sha256')==getattr(old,'_scientific_source_closure_sha256',None),'SCIENTIFIC_CLOSURE_BINDING');f.need(bundle.get('schema_version')==4 and bundle.get('status')=='STAGED_FROZEN_FROM_DISCOVERY'and bundle.get('not_deployable')is True,'STAGED_SCHEMA4_ONLY');f.need(bundle['protocol_sha256']==PROTOCOL and bundle['source_sha256']==source_pins(),'PROTOCOL_OR_SOURCE_DRIFT');st=bundle['static_identity'];store=c.StaticStore(st['cells'],st['sha256'],st['source_sha256'],st.get('source_registry'));f.need(store.registry_sha==st.get('source_registry_sha256'),'STATIC_SOURCE_REGISTRY');scope=bundle.get('audit_scope');f.need(isinstance(scope,dict)and set(scope)=={'main','auxiliary'}and c.digest(scope)==bundle.get('audit_scope_sha256'),'AUDIT_SCOPE_PROVENANCE');catalog=bundle.get('outer_stage_catalog');f.need(isinstance(catalog,list)and catalog and len(catalog)==len(set(catalog))and 'query_collect_ns'in catalog and all(old._valid_stage_name(n)for n in catalog),'FROZEN_STAGE_CATALOG');ids=bundle['discovery_cell_ids'];f.need(ids and len(ids)==len(set(ids)),'DISCOVERY_IDS');f.need(set(scope['main'])==set(ids)and not set(scope['main'])&set(scope['auxiliary']),'AUDIT_SCOPE_POPULATION')
 for objective,report in bundle['objectives'].items():
  f.need(objective in ('handler_ns','query_collect_ns')and set(report['models'])==set(report['results'])and report['selected']in report['models'],'OBJECTIVE_SCHEMA')
  for variant,model in report['models'].items():
   f.need(variant in c.ORDER and model['training_cell_ids']==ids,'CANDIDATE_TRAINING_SCOPE');validate_model(model,variant,objective,store,old,bundle['outer_stage_catalog'],scope);result=report['results'][variant];f.need(result['evaluation_cell_ids']==ids and result['complexity']==c.complexity(model,old),'COMPLEXITY_OR_POPULATION');folds=result['outer_folds'];audit_folds(folds,ids)
   for fold in folds:
    winner=validate_grid(fold['inner_grid'],fold['training_cells'],variant,rich_allowed=c.rich_auxiliary_ready(store),scope=scope,auxiliary=allowed_auxiliary(scope,list(scope['auxiliary']),fold['held_cells']));f.need(f.number(fold.get('selected_alpha'))and f.number(fold.get('selected_lambda'))and fold['selected_alpha']==winner['alpha']and fold['selected_lambda']==winner['lambda_aux'],'FOLD_TUNING_WINNER')
   winner=validate_grid(model['grid_validation'],ids,variant,rich_allowed=c.rich_auxiliary_ready(store),scope=scope,auxiliary=list(scope['auxiliary']));f.need(model['alpha']==winner['alpha']and model.get('lambda_aux',0)==winner['lambda_aux'],'FINAL_TUNING_WINNER')
  f.need(report['selected']==c.choose(report['results'],objective=='query_collect_ns'),'SELECTION_CHANGED')
 f.need(set(bundle['objectives'])=={'handler_ns','query_collect_ns'},'MISSING_OBJECTIVE');validate_dimension_holdouts(bundle,store,old);return store

def safe_legacy_ridge(stage,features,old):
 import numpy as np
 with np.errstate(over='ignore',invalid='ignore',divide='ignore'):
  z=(np.asarray(old.transform(features,stage['features']))-stage['mean'])/stage['std'];score=stage['intercept']+float(z@np.asarray(stage['coefficients']))
 f.need(np.isfinite(z).all()and f.number(score),'NONFINITE_LEGACY_PREDICTION');return max(0,math.expm1(min(700,max(-20,score))))
def safe_model_prediction(model,row,store,old):
 cell=store.lookup(row);variant=model['candidate'];row=dict(row,nodes=[{'node_id':n['node_id'],'name':n['name'],'family':n['family'],'partition_count':n['features']['partition_count'],'static_features':{k:n['features'][k]for k in old.NODE_FEATURES}}for n in cell['nodes']])
 if variant=='C':
  namespace=dict(old.operator_summary.__globals__);namespace['ridge_predict']=lambda stage,features:safe_legacy_ridge(stage,features,old);summary=types.FunctionType(old.operator_summary.__code__,namespace)(model['operators'],row)
 elif variant in ('C_W','C_R'):summary=c.summary(model['operators'],row,store,variant,old)
 result={name:safe_legacy_ridge(stage,summary if variant=='C'and name=='query_collect_ns'else row['features'],old)for name,stage in model['stages'].items()}
 if variant in ('C_W','C_R'):result['query_collect_ns']=f.predict(model['weighted_query_wall'],summary)
 result['handler_ns']=sum(result.values());f.need(all(f.number(x)and x>=0 for x in result.values()),'NONFINITE_FINAL_PREDICTION');return result
def predict(bundle,row,old):
 store=validate(bundle,old);f.need(store is not None,'USE_LEGACY_SCHEMA3_RECEIPT_ROUTE');out={}
 for objective,report in bundle['objectives'].items():out[objective]=safe_model_prediction(report['models'][report['selected']],row,store,old)
 return out

def write_immutable(path,value,allow_confirmation=False):
 p=Path(path);checked_path(p,False,allow_confirmation);f.need(not p.exists()and not p.is_symlink(),'ARTIFACT_EXISTS');p.parent.mkdir(parents=True,exist_ok=True);raw=json.dumps(value,sort_keys=True,separators=(',',':'),allow_nan=False).encode()+b'\n';fd,tmp=tempfile.mkstemp(prefix='.staged-',dir=p.parent)
 try:
  with os.fdopen(fd,'wb')as stream:stream.write(raw);stream.flush();os.fsync(stream.fileno())
  os.link(tmp,p)
  dfd=os.open(p.parent,os.O_RDONLY)
  try:os.fsync(dfd)
  finally:os.close(dfd)
 finally:os.unlink(tmp)
 return hashlib.sha256(raw).hexdigest()
def semantic_request(request):
 result=copy.deepcopy(request);result['attempt_id']='<ATTEMPT>';result['block']='<BLOCK>'
 if 'artifact_prefix'in result:
  suffix='/'+request['block']+'/'+request['cell_id']+'/'+request['attempt_id'];f.need(result['artifact_prefix'].endswith(suffix),'ARTIFACT_PREFIX_CONTEXT');result['artifact_prefix']=result['artifact_prefix'][:-len(suffix)]+'/<BLOCK>/'+request['cell_id']+'/<ATTEMPT>'
 return result
def original_payload_binding(bundle,snapshot,request):
 f.need(bundle.get('request_template_by_cell',{}).get(snapshot['cell_id'])==semantic_request(request),'ORIGINAL_FROZEN_REQUEST_PAYLOAD');f.need(snapshot.get('spec')==request['spec']and request['spec']['memory_mb']==snapshot['row']['memory_mb']and request['spec']['target_partitions']==snapshot['row']['target_partitions'],'ORIGINAL_REQUEST_SPEC_BINDING')
def static_snapshot(snapshot):
 allowed={'campaign_id','block','cell_id','attempt_id','row','execution_identities','catalog_source','spec'};f.need(set(snapshot)<=allowed and {'campaign_id','block','cell_id','attempt_id','row'}<=set(snapshot),'STATIC_SNAPSHOT_ALLOWLIST')
 row=snapshot['row'];f.need(set(row)=={'cell_id','features','identities','plan_sha256','memory_mb','target_partitions','nodes'}and row['nodes']==[],'STATIC_ROW_ALLOWLIST')
 return copy.deepcopy(snapshot)
def historical_prediction(bundle,snapshot,old):
 if hasattr(old,'_private_loader'):historical_predict=old._private_loader.load('historical_transfer').predict
 else:
  from historical_transfer import predict as historical_predict
 store=validate(bundle,old);cell=store.lookup(snapshot['row']);return historical_predict(bundle.get('historical_v2_reference'),snapshot['row']['features'],cell['nodes'],snapshot.get('execution_identities',snapshot['row']['identities']))
def issue(bundle,snapshot,request,path,old,allow_confirmation=False):
 f.need(snapshot.get('block')in ('discovery','confirmation_current','confirmation'),'PREDICTION_BLOCK');f.need(snapshot['cell_id']==snapshot['row']['cell_id']and request.get('campaign_id')==snapshot['campaign_id']and request.get('block')==snapshot['block']and request.get('expected_identities',request.get('identities'))==snapshot.get('execution_identities',snapshot['row']['identities']),'REQUEST_CONTEXT');f.need('targets'not in snapshot['row']and all('targets_ns'not in n for n in snapshot['row'].get('nodes',[])),'POSTEXECUTION_SNAPSHOT_FORBIDDEN');f.need(request.get('attempt_id')==snapshot['attempt_id']and request.get('cell_id')==snapshot['cell_id'],'REQUEST_IDENTITY');snapshot=static_snapshot(snapshot);original_payload_binding(bundle,snapshot,request);pred=predict(bundle,snapshot['row'],old);result=signed({'schema_version':4,'record_type':'PREDICTION_BEFORE_INVOKE','campaign_id':snapshot['campaign_id'],'block':snapshot['block'],'cell_id':snapshot['cell_id'],'attempt_id':snapshot['attempt_id'],'model_sha256':bundle['model_sha256'],'target_boundary':bundle['target_boundary'],'identities':snapshot.get('execution_identities',snapshot['row']['identities']),'preinvoke_identities':snapshot['row']['identities'],'feature_sha256':c.digest(snapshot['row']['features']),'original_snapshot':copy.deepcopy(snapshot),'request_sha256':hashlib.sha256((json.dumps(request,indent=2,sort_keys=True,allow_nan=False)+'\n').encode()).hexdigest(),'request_canonical_sha256':c.digest(request),'request':copy.deepcopy(request),'predictions_ns':pred['handler_ns'],'secondary_predictions_ns':pred['query_collect_ns'],'issued_utc_ns':time.time_ns(),'requires_plan_parity':True,'historical_v2_prediction':historical_prediction(bundle,snapshot,old)},'receipt_sha256');write_immutable(path,result,allow_confirmation);return result

def replay(bundle,receipt,old):
 verify(receipt,'receipt_sha256');finite_tree(receipt);snapshot=receipt['original_snapshot'];f.need(receipt.get('record_type')=='PREDICTION_BEFORE_INVOKE'and receipt.get('schema_version')==4 and type(receipt.get('issued_utc_ns'))is int and receipt['issued_utc_ns']>0 and receipt.get('requires_plan_parity')is True,'RECEIPT_SCHEMA');f.need(all(receipt[k]==snapshot[k]==receipt['request'][k]for k in ('campaign_id','block','cell_id','attempt_id'))and receipt['preinvoke_identities']==snapshot['row']['identities']and receipt['identities']==snapshot.get('execution_identities',snapshot['row']['identities'])==receipt['request'].get('expected_identities',receipt['request'].get('identities'))and receipt['feature_sha256']==c.digest(snapshot['row']['features'])and receipt['target_boundary']==bundle['target_boundary'],'RECEIPT_ORIGINAL_CONTEXT');f.need(receipt['model_sha256']==bundle['model_sha256']and receipt['request_canonical_sha256']==c.digest(receipt['request'])and receipt['request_sha256']==hashlib.sha256((json.dumps(receipt['request'],indent=2,sort_keys=True,allow_nan=False)+'\n').encode()).hexdigest(),'REPLAY_IDENTITY');snapshot=static_snapshot(receipt['original_snapshot']);original_payload_binding(bundle,snapshot,receipt['request']);pred=predict(bundle,snapshot['row'],old);f.need(receipt.get('historical_v2_prediction')==historical_prediction(bundle,snapshot,old),'REPLAY_HISTORICAL_PREDICTION');f.need(pred['handler_ns']==receipt['predictions_ns']and pred['query_collect_ns']==receipt['secondary_predictions_ns'],'REPLAY_NUMERIC_MISMATCH');return {'status':'REPLAYED_ORIGINAL_PREDICTION','receipt_sha256':receipt['receipt_sha256'],'original_issued_utc_ns':receipt['issued_utc_ns'],'predictions':pred}

def rich_ridge_arithmetic(ridge,features):
 """Explain the frozen weighted wall ridge; never fit or change preprocessing."""
 p=ridge['preprocessor'];z=f.transform(p,features);names=p['features'];terms=(z*ridge['coefficients']).tolist();score=ridge['intercept']+float(z@f.np.asarray(ridge['coefficients'],dtype=float));f.need(f.number(score),'NONFINITE_PREDICTION_SCORE');clipped=min(700,max(-20,score));inverse=math.expm1(clipped);details=[]
 for i,name in enumerate(names):
  raw=features[name];transformed=f._value(raw,name,set(p['log1p']),set(p['nullable']));imputed=transformed is None
  details.append({'name':name,'raw':raw,'transform':'log1p'if name in p['log1p']else 'identity','transformed_before_imputation':transformed,'imputed':imputed,'training_imputation':p['imputation'][i],'transformed':p['imputation'][i]if imputed else transformed,'training_mean':p['mean'][i],'training_std':p['std'][i],'standardized':float(z[i]),'coefficient':ridge['coefficients'][i],'weighted_term':terms[i]})
 prediction=f.predict(ridge,features)
 return {'features':details,'intercept':ridge['intercept'],'log_duration_score':score,'score_clip_bounds':[-20,700],'clipped_score':clipped,'score_clip_applied':clipped!=score,'inverse_before_nonnegative_clamp_ns':inverse,'nonnegative_clamp_applied':inverse<0,'predicted_ns':prediction,'output_unit':'ns','target_transform':'log1p_ns','inverse':'max(0,expm1(clip(score,-20,700)))'}


def explanation(bundle,row,old):
 store=validate(bundle,old);pred=predict(bundle,row,old);out={}
 for objective,report in bundle['objectives'].items():
  model=report['models'][report['selected']]
  if model['candidate']in ('A','B','C'):
   cell=store.lookup(row);original=dict(row,nodes=[{'node_id':n['node_id'],'name':n['name'],'family':n['family'],'partition_count':n['features']['partition_count'],'static_features':{k:n['features'][k]for k in old.NODE_FEATURES}}for n in cell['nodes']]);out[objective]=old.explain_prediction(model,original);continue
  features=c.summary(model['operators'],row,store,model['candidate'],old);ridge=model['weighted_query_wall'];z=f.transform(ridge['preprocessor'],features);wall=rich_ridge_arithmetic(ridge,features)
  outer=old.explain_prediction(dict(model,candidate='B'),row)['stages'];stages={}
  for name,arithmetic in outer.items():
   arithmetic=dict(arithmetic);inverse=math.expm1(arithmetic['clipped_score']);arithmetic.update(output_unit='ns',score_clip_bounds=[-20,700],score_clip_applied=arithmetic['clipped_score']!=arithmetic['log_duration_score'],inverse_before_nonnegative_clamp_ns=inverse,nonnegative_clamp_applied=inverse<0);stages[name]=arithmetic
  f.need('query_collect_ns'not in stages,'RICH_OUTER_QUERY_STAGE_DUPLICATED');stages['query_collect_ns']=wall;handler=sum(stage['predicted_ns']for stage in stages.values())
  f.need(handler==pred[objective]['handler_ns']and wall['predicted_ns']==pred[objective]['query_collect_ns']and all(stage['predicted_ns']==pred[objective][name]for name,stage in stages.items()),'WORKED_PREDICTION_NUMERIC_MISMATCH')
  out[objective]={'query_features':features,'standardized':z.tolist(),'coefficients':ridge['coefficients'],'intercept':ridge['intercept'],'weighted_terms':(z*ridge['coefficients']).tolist(),'query_prediction_ns':pred[objective]['query_collect_ns'],'candidate':model['candidate'],'objective':objective,'output_unit':'ns','stages':stages,'handler_sum_terms_ns':{name:stage['predicted_ns']for name,stage in stages.items()},'predicted_handler_ns':handler,'objective_prediction_ns':pred[objective][objective],'note':'Only predicted disjoint outer stages plus query wall are added for handler time. Predicted overlapping operator work summarizes query inputs; it is not added as measured wall.'}
 return out

def load(path,old):
 value=json.loads(checked_path(path).read_bytes());validate(value,old);return value

def evaluate(bundle,records,receipts,old,repetitions=10,feasibility=None):
 if bundle.get('schema_version')==3:return old.evaluate(bundle,records,receipts,repetitions,feasibility)
 store=validate(bundle,old)
 by_attempt={}
 for receipt in receipts:
  replay(bundle,receipt,old);f.need(receipt['attempt_id']not in by_attempt,'DUPLICATE_ORIGINAL_RECEIPT');by_attempt[receipt['attempt_id']]=receipt
 for record in records:
  original=by_attempt.get(record['attempt_id'])
  if original is not None:f.need(record.get('request_sha256')==original['request_sha256'],'OBSERVATION_REQUEST_ANCHOR')
 # Preserve native qualification, parity, identity, prior-dispatch anchor, coverage,
 # historical transfer, billing and common-population accounting unchanged.
 proxy=copy.deepcopy(bundle);primary=bundle['objectives']['handler_ns'];secondary=bundle['objectives']['query_collect_ns'];proxy.update(selected_candidate=primary['selected'],secondary_query_candidate=secondary['selected'],candidates=primary['models'],secondary_candidates=secondary['models'],protocol={'primary_target_boundary':bundle['target_boundary']})
 namespace=dict(old.evaluate.__globals__)
 namespace['validate_bundle']=lambda _:validate(bundle,old)
 def explain(model,row):
  cell=store.cells[row['cell_id']];row=dict(row,execution_identities=row['identities'],identities=cell['identities'],plan_sha256=cell['plan_sha256']);return {**explanation(bundle,row,old),'identity_provenance':{'execution_identities':row['execution_identities'],'preinvoke_identities':row['identities'],'projection':'VERIFIED_ORIGINAL_REQUEST_SQL_DATA_CATALOG_NO_BUILD_EQUIVALENCE'}}
 namespace['explain_prediction']=explain
 adapted=types.FunctionType(old.evaluate.__code__,namespace,old.evaluate.__name__,old.evaluate.__defaults__);result=adapted(proxy,records,receipts,repetitions,feasibility);result.update(schema_version=4,status='STAGED_'+result['status']);return result

def issue_schema3(bundle,snapshot,path,old):
 """Exact legacy numerical/receipt route; adds durable file publication only."""
 f.need(bundle.get('schema_version')==3,'SCHEMA3_ROUTE_ONLY');old.validate_bundle(bundle);result=old.receipt(bundle,snapshot);write_immutable(path,result);return result


def validate_dimension_holdouts(bundle,store,old):
 diagnostics=bundle.get('dimension_holdout_diagnostics');scope=bundle['audit_scope']
 f.need(isinstance(diagnostics,dict) and diagnostics.get('schema_version')==1 and diagnostics.get('status')=='DISCOVERY_ONLY_DIAGNOSTICS_NOT_SELECTION','DIMENSION_DIAGNOSTICS_REQUIRED')
 f.need(diagnostics.get('source_scope_sha256')==c.digest(scope),'DIMENSION_SCOPE_CHANGED')
 selected={name:report['selected']for name,report in bundle['objectives'].items()}
 f.need(diagnostics.get('selected_candidates')==selected and set(diagnostics.get('objectives',{}))==set(selected),'DIMENSION_SELECTION_CHANGED')
 related=diagnostics.get('auxiliary_related_query_ids');f.need(isinstance(related,dict)and set(related)==set(scope['auxiliary']),'DIMENSION_AUXILIARY_PROVENANCE')
 for values in related.values():f.need(values is None or isinstance(values,list)and all(isinstance(q,str)for q in values),'DIMENSION_AUXILIARY_QUERIES')
 for objective,dimensions in diagnostics['objectives'].items():
  f.need(set(dimensions)=={'query','scale_factor','memory_mb'},'DIMENSION_SET')
  for dimension,report in dimensions.items():
   f.need(report.get('status')=='DISCOVERY_DIMENSION_HOLDOUT_NOT_CONFIRMATION_OR_SELECTION','DIMENSION_ROLE')
   groups=report['folds'];values=sorted({r[dimension]for r in scope['main'].values()})
   f.need([g.get('held_out')for g in groups]==values,'DIMENSION_GROUP_POPULATION')
   for group in groups:
    value=group['held_out'];held=sorted(cid for cid,r in scope['main'].items()if r[dimension]==value);train=sorted(set(scope['main'])-set(held))
    if dimension=='query':safe=sorted(cid for cid in scope['auxiliary']if related[cid]is not None and value not in related[cid])
    else:safe=sorted(cid for cid,r in scope['auxiliary'].items()if r[dimension]!=value)
    f.need(group.get('candidate')==selected[objective]and group.get('objective')==objective and group.get('training_cell_ids')==train and group.get('held_cell_ids')==held and group.get('auxiliary_training_cell_ids')==safe,'DIMENSION_TRAIN_HELD_AUXILIARY_PARTITION')
    if len(train)<10:f.need(group.get('status')=='UNAVAILABLE'and group.get('reason')=='INSUFFICIENT_TRAINING_CELLS_FOR_NESTED_FIVE_FOLD'and group.get('minimum_training_cells')==10,'DIMENSION_INSUFFICIENT_SUPPORT');continue
    f.need(group.get('status')in ('EVALUATED','UNAVAILABLE'),'DIMENSION_STATUS')
    if group['status']=='UNAVAILABLE':f.need(isinstance(group.get('reason'),str)and bool(group['reason']),'DIMENSION_UNAVAILABLE_REASON');continue
    choice=validate_grid(group['tuning_audit'],train,selected[objective],rich_allowed=c.rich_auxiliary_ready(store),scope=scope,auxiliary=safe)
    f.need(group.get('selected_alpha')==choice['alpha']and group.get('selected_lambda')==choice['lambda_aux'],'DIMENSION_TUNING_WINNER')
    predictions=group['predictions'];f.need(sorted(p['cell_id']for p in predictions)==held and len(predictions)==len(held),'DIMENSION_PREDICTION_POPULATION')
    f.need(all(f.number(p['actual_ns'])and p['actual_ns']>=0 and f.number(p['predicted_ns'])and p['predicted_ns']>=0 for p in predictions),'DIMENSION_PREDICTION_FINITE')
    positive=[p for p in predictions if p['actual_ns']>0];expected_mape=c.score([p['actual_ns']for p in positive],[p['predicted_ns']for p in positive])if positive else None
    f.need(group.get('mape_percent')==expected_mape and group.get('percentage_denominator')==len(positive)and group.get('zero_actual_count')==len(predictions)-len(positive),'DIMENSION_METRIC_CHANGED')
    variant=selected[objective]
    if variant=='C':audit_folds(group['operator_crossfit'],train,legacy_keys=True,scope=scope,auxiliary=safe)
    elif variant in ('C_W','C_R'):audit_folds(group['operator_crossfit'],train,scope=scope,auxiliary=safe if group['selected_lambda']else [],component_boundary=True)
    else:f.need(group['operator_crossfit']==[],'DIMENSION_UNEXPECTED_COMPONENTS')
    for key in ('fitted_model_sha256','training_targets_sha256'):f.need(isinstance(group.get(key),str)and len(group[key])==64 and all(ch in '0123456789abcdef'for ch in group[key]),'DIMENSION_FIT_PROVENANCE')
