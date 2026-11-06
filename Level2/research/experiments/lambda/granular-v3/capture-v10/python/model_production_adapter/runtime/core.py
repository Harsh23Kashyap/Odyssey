"""Staged discovery core; caller supplies qualified discovery means, never raw outcomes."""
import copy,hashlib,importlib.util,json,math,sys
from pathlib import Path
HERE=Path(__file__).resolve().parent
if hashlib.sha256((HERE/'foundation.py').read_bytes()).hexdigest()!='fd4292bcd58e347766d6c0d08c3645bb61c375da23a9c18eef90bd5596765229':raise ValueError('FOUNDATION_SOURCE_DRIFT')
spec=importlib.util.spec_from_file_location('staged_weighted_foundation',HERE/'foundation.py');f=importlib.util.module_from_spec(spec);spec.loader.exec_module(f)
ORDER=('A','B','C','C_W','C_R');ALPHAS=(.01,.1,1,10,100);LAMBDAS=(0,.25,.5)
T_DESCRIPTOR_SHA='4eab2fe7849137759ac49e1d033f7357dc6df9d8f8efe993ddea6cd247f70c4a';T_CATALOG_SHA='9d354cbd1cbb665194192941d2a8cb7a1d3da000354d19425c6c76d1dae774a3'
def digest(x):return hashlib.sha256(json.dumps(x,sort_keys=True,separators=(',',':'),allow_nan=False).encode()).hexdigest()
def legacy(root):
 root=Path(root);pins=json.loads((HERE/'adapter-pins.json').read_text())
 for path,sha in pins.items():f.need(hashlib.sha256((root/path).read_bytes()).hexdigest()==sha,'LEGACY_SOURCE_DRIFT')
 sys.path.insert(0,str(root/'python'))
 path=root/'evidence/qualification/model-pipeline-gap-review-v1/candidate/models.py';s=importlib.util.spec_from_file_location('pinned_legacy_science',path);m=importlib.util.module_from_spec(s);s.loader.exec_module(m);return m
class StaticStore:
 """Content-bound catalog; identity check precedes any prediction/target lookup."""
 def __init__(self,cells,expected_sha,source_sha,source_registry=None):
  f.need(digest(cells)==expected_sha and isinstance(source_sha,str)and len(source_sha)==64,'STATIC_STORE_HASH');self.cells=copy.deepcopy(cells);self.sha=expected_sha;self.source_sha=source_sha;self.source_registry=copy.deepcopy(source_registry or {});self.registry_sha=digest(self.source_registry);self.cell_shas={cid:digest(cell)for cid,cell in self.cells.items()}
 def lookup(self,row):
  cid=row['cell_id'];f.need(cid in self.cell_shas and cid in self.cells,'STATIC_CELL_UNKNOWN');cell=self.cells[cid];f.need(digest(cell)==self.cell_shas[cid],'STATIC_STORE_MUTATED');f.need(row['identities']==cell['identities'] and row['plan_sha256']==cell['plan_sha256'],'PREINVOKE_IDENTITY');f.need(row['features']==cell['preinvoke_features'],'PREINVOKE_FEATURE_PARITY');f.need(all(f.count(row[k],True)and row[k]==cell['preinvoke_features'][k]for k in ('memory_mb','target_partitions')),'RESOURCE_ALIAS_PARITY');return cell
 def assert_closure(self):f.need(digest(self.cells)==self.sha,'STATIC_STORE_MUTATED');f.need(digest(self.source_registry)==self.registry_sha,'STATIC_REGISTRY_MUTATED')
 def snapshot(self):
  self.assert_closure();f.need(digest(self.source_registry)==self.registry_sha,'STATIC_REGISTRY_MUTATED');return {'cells':copy.deepcopy(self.cells),'sha256':self.sha,'source_sha256':self.source_sha,'source_registry':copy.deepcopy(self.source_registry),'source_registry_sha256':self.registry_sha}
def verified_main_store(root):
 cells=f.load_verified_static(root);path=f.checked_input(Path(root)/'config/preinvoke-catalog.json');raw=path.read_bytes();f.need(hashlib.sha256(raw).hexdigest()==f.CATALOG_SHA,'MAIN_CATALOG_SOURCE');catalog=json.loads(raw)
 for cid,cell in cells.items():cell.pop('graph');cell['preinvoke_features']=catalog['cells'][cid]['features']
 return StaticStore(cells,digest(cells),f.CATALOG_SHA)
def verified_t_store(root):
 """Build a distinct, content-bound T store from the pinned static descriptor output."""
 root=Path(root);dp=f.checked_input(root/'evidence/qualification/operator-auxiliary-static-descriptors-v1/descriptors.root-r1.json');cp=f.checked_input(root/'config/auxiliary-preinvoke-catalog.json');dr,cr=dp.read_bytes(),cp.read_bytes()
 f.need(hashlib.sha256(dr).hexdigest()==T_DESCRIPTOR_SHA,'T_DESCRIPTOR_OUTPUT_SHA');f.need(hashlib.sha256(cr).hexdigest()==T_CATALOG_SHA,'T_STATIC_SOURCE_SHA');d,c=json.loads(dr),json.loads(cr)
 f.need(d.get('artifact')=='operator-auxiliary-static-descriptors-v1' and d.get('parser_sha256')=='bfadd3664082a3838dd5f666006c41c5dda6200c975fe06fd0fbe47fc03f915e','T_DESCRIPTOR_PARSER_IDENTITY');f.need(d.get('source',{}).get('path')=='config/auxiliary-preinvoke-catalog.json' and d.get('source',{}).get('sha256')==T_CATALOG_SHA and d.get('selection',{}).get('selection_code_sha256')=='1cd3e91c96cca1349af57f7b115c21a0dc6824b4c9ed83beb68559f5bc8cd626','T_STATIC_PROVENANCE');ids=d.get('selection',{}).get('selected_cell_ids',[]);f.need(len(ids)==112 and len(set(ids))==112 and all(x.startswith('T') for x in ids),'T_STATIC_ID_SET');f.need(d.get('selection',{}).get('excluded_w_cell_count')==12 and len(d['selection'].get('excluded_cell_ids',[]))==12 and all(x.startswith('W')for x in d['selection']['excluded_cell_ids']),'W_STATIC_EXCLUSION')
 desc={x['cell_id']:x for x in d['cells']};f.need(set(desc)==set(ids) and set(ids).issubset(c['cells']),'T_STATIC_CATALOG_JOIN');cells={}
 for cid in sorted(ids):
  cell=f.join_cell(cid,c['cells'][cid],desc[cid]);cell.pop('graph');cell['preinvoke_features']=copy.deepcopy(c['cells'][cid]['features']);cells[cid]=cell
 return StaticStore(cells,digest(cells),hashlib.sha256(cr).hexdigest(),{'T':{'role':'auxiliary_t','target_qualified':False,'descriptor_sha256':hashlib.sha256(dr).hexdigest(),'target_admission_sha256':None,'role_sha256':None,'catalog_sha256':hashlib.sha256(cr).hexdigest(),'evidence_mode':'STATIC_ONLY'}})
def combine_static_stores(main_store,t_store,registry):
 """Join distinct main/T catalogs into the author-facing combined store shape."""
 main_store.assert_closure();t_store.assert_closure();f.need(not(set(main_store.cells)&set(t_store.cells)),'STATIC_STORE_ID_COLLISION');cells={**copy.deepcopy(main_store.cells),**copy.deepcopy(t_store.cells)};return StaticStore(cells,digest(cells),main_store.source_sha,registry)
def rich_registry(store):
 registry=getattr(store,'source_registry',{});entry=registry.get('T')if isinstance(registry,dict)else None
 f.need(isinstance(entry,dict)and entry.get('role')=='auxiliary_t'and entry.get('target_qualified')is True,'RICH_AUXILIARY_NOT_QUALIFIED')
 for key in ('descriptor_sha256','target_admission_sha256','role_sha256','catalog_sha256'):f.need(isinstance(entry.get(key),str)and len(entry[key])==64 and all(ch in '0123456789abcdef'for ch in entry[key]),'RICH_AUXILIARY_REGISTRY_PIN')
 mode=entry.get('evidence_mode');f.need(mode in ('NATIVE_CAPTURE','SYNTHETIC_ONLY'),'RICH_AUXILIARY_EVIDENCE_MODE')
 if mode=='NATIVE_CAPTURE':f.need(entry['descriptor_sha256']==T_DESCRIPTOR_SHA and entry['catalog_sha256']==T_CATALOG_SHA,'RICH_AUXILIARY_STATIC_SOURCE_PIN')
 else:f.need(entry.get('synthetic_fixture')is True,'RICH_SYNTHETIC_REGISTRY_MARKER')
 return entry
def rich_auxiliary_ready(store):
 try:rich_registry(store);return True
 except (ValueError,TypeError,KeyError):return False
def rich_static_identity(store,aux_store,aux):
 if aux_store is not None:return aux_store.sha,aux_store.source_sha
 ids={r['cell_id']for r in aux};cells={cid:store.cells[cid]for cid in sorted(ids)if cid in store.cells};f.need(set(cells)==ids and all(cid.startswith('T')for cid in ids),'RICH_AUXILIARY_STATIC_STORE_REQUIRED');entry=rich_registry(store);return digest(cells),entry['catalog_sha256']
def make_audit_scope(rows,aux=()):
 main={};other={}
 for group,target in ((rows,main),(aux,other)):
  for row in group:
   cid=row.get('cell_id');f.need(isinstance(cid,str)and cid not in target,'AUDIT_SCOPE_CELL_ID');dims={k:row.get(k)for k in ('query','scale_factor','memory_mb','target_partitions')};f.need(isinstance(dims['query'],str)and all(dims[k]is not None for k in ('scale_factor','memory_mb','target_partitions')),'AUDIT_SCOPE_DIMENSIONS');target[cid]=dims
 f.need(not(set(main)&set(other)),'AUDIT_SCOPE_ROLE_COLLISION');return {'main':dict(sorted(main.items())),'auxiliary':dict(sorted(other.items()))}
def rows_contract(rows):
 f.need(bool(rows)and len({r['cell_id']for r in rows})==len(rows),'DISCOVERY_DISTINCT_CELLS')
 f.need(all(r.get('block')=='discovery' for r in rows),'DISCOVERY_ONLY')
def component_data(rows,store,variant,kind):
 out=[]
 for row in rows:
  f.need(row.get('block')==('discovery'if kind=='main'else 'auxiliary'),'COMPONENT_BLOCK_SCOPE')
  if kind=='auxiliary' and variant=='C_R':f.need(isinstance(row.get('cell_id'),str)and row['cell_id'].startswith('T'),'RICH_AUXILIARY_T_ONLY')
  static=store.lookup(row);observed={n['node_id']:n for n in row['nodes']}
  f.need(len(observed)==len(row['nodes'])and set(observed)=={n['node_id']for n in static['nodes']},'TARGET_NODE_IDENTITY')
  for n in static['nodes']:
   if variant=='C_R':validate_rich_static_features(n['features'])
   target=observed[n['node_id']]
   f.need(target['name']==n['name']and target['family']==n['family'],'TARGET_NODE_NAME')
   if target.get('model_supported')is False:continue
   f.need(target.get('target_status')=='VALIDATED'and target.get('feature_availability')in ('PREINVOKE','PRE_INVOCATION','CATALOG'),'TARGET_NOT_VALIDATED')
   value=target['targets_ns']['operator_work_ns'];f.need(f.number(value)and value>0,'POSITIVE_COMPONENT_TARGET')
   features=n['features']if variant=='C_R'else {k:n['features'][k]for k in ('input_rows','input_bytes','partition_count','memory_mb','target_partitions')}
   out.append(dict(cell_id=row['cell_id'],node_id=n['node_id'],source_kind=kind,family=n['family'],eligible=True,features=features,target_ns=value,name=n['name']))
 return out
def validate_rich_static_features(features):
 f.need(isinstance(features,dict) and set(features)==set(f.NODE_FEATURES),'RICH_STATIC_FEATURE_SCHEMA')
 for k in f.NODE_FEATURES:
  value=features[k];f.need(value is None and k in f.NULLABLE or f.number(value),'RICH_STATIC_FEATURE_VALUE')
  if value is not None:f.need(value>=0,'RICH_STATIC_FEATURE_NEGATIVE')
 for prefix in ('rows','bytes'):
  a,i,u=(features[prefix+'_available'],features[prefix+'_inexact'],features[prefix+'_unsupported']);value=features['node_est_output_'+('rows' if prefix=='rows' else 'bytes')]
  f.need(all(type(x)is int and x in (0,1)for x in (a,i,u)) and a==int(value is not None) and i<=a and u+a<=1,'RICH_STATIC_FEATURE_MASK')
 for key in ('partition_count','node_depth','node_child_count','node_parent_count','memory_mb','target_partitions','rows_available','rows_inexact','rows_unsupported','bytes_available','bytes_inexact','bytes_unsupported'):
  f.need(f.count(features[key],key in ('partition_count','memory_mb','target_partitions')),'RICH_STATIC_FEATURE_COUNT')
 return True
def fit_ops(rows,aux,store,variant,alpha,lam,aux_store=None):
 if aux_store is not None:aux_store.assert_closure()
 if variant=='C_R' and lam!=0:
  if aux_store is None:
   f.need(all(r.get('cell_id')in store.cells for r in aux),'RICH_AUXILIARY_STATIC_STORE_REQUIRED');aux_store=store
  rich_registry(aux_store)
 data=component_data(rows,store,variant,'main')
 if lam:data+=component_data(aux,aux_store or store,variant,'auxiliary')
 names=f.NODE_FEATURES if variant=='C_R'else ('input_rows','input_bytes','partition_count','memory_mb','target_partitions')
 def fit(family=None):
  weighted,receipt=f.component_weights(data,lam,family);f.need(receipt['family_eligible'],'FAMILY_REQUIRES_FIVE_MAIN_CELLS');model=f.fit_ridge([r['features']for r,w in weighted],[r['target_ns']for r,w in weighted],[w for r,w in weighted],names,alpha,set(names)&f.LOG_FEATURES,set(names)&f.NULLABLE);return {'model':model,'weight_receipt':receipt}
 model={'pooled':fit(),'families':{},'supported_operator_names':sorted({r['name']for r in data if r['source_kind']=='main'})}
 for family in f.FAMILIES:
  if len({r['cell_id']for r in data if r['source_kind']=='main'and r['family']==family})>=5:model['families'][family]=fit(family)
 return model
def summary(operators,row,store,variant,old):
 static=store.lookup(row);pred={}
 for node in static['nodes']:
  if node['name']in operators['supported_operator_names']:
   model=operators['families'].get(node['family'],operators['pooled'])['model'];pred[node['node_id']]=f.predict(model,node['features'])
 result=f.query_summaries(static['nodes'],pred,set(operators['supported_operator_names']),memory_mb=row['memory_mb'],target_partitions=row['target_partitions'])
 return result if variant=='C_R'else {k:result[k]for k in old.QUERY_SUMMARY_FEATURES}
def fit(rows,variant,alpha,lam,store,old,aux=(),aux_store=None):
 rows_contract(rows);store.assert_closure();f.need(isinstance(variant,str)and variant in ORDER and type(alpha)in (int,float)and not isinstance(alpha,bool)and alpha in ALPHAS and type(lam)in (int,float)and not isinstance(lam,bool)and lam in LAMBDAS,'CANDIDATE_GRID')
 if lam and aux_store is not None:aux_store.assert_closure()
 if variant in ('A','B','C'):
  f.need(lam==0,'LEGACY_LAMBDA');model=old.fit_candidate(rows,variant,alpha,aux);store.assert_closure();return model
 base=old.fit_candidate(rows,'B',alpha);cross=[];audit=[]
 for train,held in old.folds(rows):
  safe=old.filter_auxiliary(aux,held)if lam else [];ops=fit_ops(train,safe,store,variant,alpha,lam,aux_store)
  for row in held:cross.append(dict(cell_id=row['cell_id'],source_kind='main',features=summary(ops,row,store,variant,old),target_ns=row['targets']['query_collect_ns']))
  audit.append({'training_cells':sorted(r['cell_id']for r in train),'held_cells':sorted(r['cell_id']for r in held),'auxiliary_training_cells':sorted(r['cell_id']for r in safe)})
 names=tuple(cross[0]['features']);wall=f.fit_main_wall(cross,names,alpha);scope=make_audit_scope(rows,aux if lam else []);base.update(candidate=variant,lambda_aux=lam,operators=fit_ops(rows,aux if lam else [],store,variant,alpha,lam,aux_store),operator_crossfit=audit,weighted_query_wall=wall,static_sha256=store.sha,static_source_sha256=store.source_sha,static_registry_sha256=store.registry_sha,audit_scope=scope,audit_scope_sha256=digest(scope));del base['stages']['query_collect_ns']
 if variant=='C_R' and lam:
  if aux_store is None:
   f.need(all(r.get('cell_id')in store.cells for r in aux),'RICH_AUXILIARY_STATIC_STORE_REQUIRED');aux_store=store
  entry=rich_registry(aux_store);aux_store.assert_closure();t_sha,t_source=rich_static_identity(store,aux_store if aux_store is not store else None,aux);base.update(auxiliary_static_sha256=t_sha,auxiliary_source_sha256=t_source,auxiliary_role='T_ONLY_STATIC_DESCRIPTORS',auxiliary_evidence_mode=entry['evidence_mode'],auxiliary_registry=copy.deepcopy(entry))
 elif lam and aux_store is not None:
  aux_store.assert_closure();base.update(auxiliary_static_sha256=aux_store.sha,auxiliary_source_sha256=aux_store.source_sha,auxiliary_static_registry_sha256=aux_store.registry_sha,auxiliary_static_registry=copy.deepcopy(aux_store.source_registry))
 store.assert_closure();return base
def predict(model,row,store,old):
 store.lookup(row)
 if model['candidate']in ('A','B','C'):
  result=old.predict_candidate(model,row);f.need(all(f.number(x)and x>=0 for x in result.values()),'NONFINITE_STAGE_PREDICTION');return result
 f.need(model['static_sha256']==store.sha and model['static_source_sha256']==store.source_sha and model.get('static_registry_sha256')==store.registry_sha,'MODEL_STATIC_IDENTITY')
 result={name:old.ridge_predict(stage,row['features'])for name,stage in model['stages'].items()};result['query_collect_ns']=f.predict(model['weighted_query_wall'],summary(model['operators'],row,store,model['candidate'],old));result['handler_ns']=sum(result.values());f.need(all(f.number(x)and x>=0 for x in result.values()),'NONFINITE_STAGE_PREDICTION');return result
def score(actual,pred):
 f.need(bool(actual)and len(actual)==len(pred)and all(f.number(a)and a>0 for a in actual)and all(f.number(p)and p>=0 for p in pred),'MAPE_POPULATION');return sum(abs(a-p)/a for a,p in zip(actual,pred))*100/len(actual)
def eligible_auxiliary(aux):
 return any(r.get('block')=='auxiliary'and any(n.get('model_supported')is not False and n.get('target_status')=='VALIDATED'for n in r.get('nodes',[]))for r in aux)
def eligible_rich_auxiliary(aux,store):
 if not rich_auxiliary_ready(store):return False
 return any(r.get('block')=='auxiliary'and isinstance(r.get('cell_id'),str)and r['cell_id'].startswith('T')and any(n.get('model_supported')is not False and n.get('target_status')=='VALIDATED'for n in r.get('nodes',[]))for r in aux)
def tune(rows,variant,store,old,aux=(),objective='handler_ns',aux_store=None):
 rows_contract(rows);f.need(objective in ('handler_ns','query_collect_ns'),'OBJECTIVE');results=[]
 for alpha in ALPHAS:
  grid=LAMBDAS if variant=='C_R'and eligible_rich_auxiliary(aux,aux_store or store)else ((0,)if variant in ('A','B','C','C_R')or not eligible_auxiliary(aux)else LAMBDAS)
  for lam in grid:
   actual=[];pred=[];audit=[]
   for train,held in old.folds(rows):
    safe=old.filter_auxiliary(aux,held)if lam or variant=='C'else [];model=fit(train,variant,alpha,lam,store,old,safe,aux_store)
    pred.extend(predict(model,r,store,old)[objective]for r in held);actual.extend(r['targets'][objective]for r in held);audit.append({'training_cells':sorted(r['cell_id']for r in train),'held_cells':sorted(r['cell_id']for r in held),'operator_crossfit':model.get('operator_crossfit',[])})
   results.append({'alpha':alpha,'lambda_aux':lam,'mape_percent':score(actual,pred),'folds':audit})
 chosen=min(results,key=lambda x:(x['mape_percent'],-x['alpha'],x['lambda_aux']));model=fit(rows,variant,chosen['alpha'],chosen['lambda_aux'],store,old,aux,aux_store);model.update(selection_objective=objective,grid_validation=results);return model
def complexity(model,old):
 if model['candidate']in ('A','B','C'):return old.model_complexity(model)
 return sum(len(s['coefficients'])+1 for s in model['stages'].values())+model['weighted_query_wall']['regression_parameter_count']+sum(x['model']['regression_parameter_count']for x in [model['operators']['pooled'],*model['operators']['families'].values()])
def choose(results,secondary=False):
 # Unweighted legacy C remains reported but cannot select an operational predictor.
 results={name:result for name,result in results.items()if name in ('A','B','C_W','C_R')}
 f.need(bool(results),'NO_EQUAL_CELL_ELIGIBLE_CANDIDATE')
 best=min(r['mape_percent']for r in results.values());eligible=list(results)if secondary else [c for c,r in results.items()if r['mape_percent']<=best+1]
 return min(eligible,key=lambda c:((results[c]['mape_percent'],results[c]['complexity'],ORDER.index(c))if secondary else (results[c]['complexity'],ORDER.index(c))))
def discover(rows,store,old,aux=(),variants=ORDER,aux_store=None):
 rows_contract(rows);f.need(len(rows)>=10,'NESTED_DISCOVERY_CELL_COUNT');f.need(len(set(variants))==len(variants)and set(variants)<=set(ORDER),'VARIANTS');out={}
 for objective in ('handler_ns','query_collect_ns'):
  results={};models={}
  for variant in variants:
   actual=[];pred=[];audit=[]
   for train,held in old.folds(rows):
    model=tune(train,variant,store,old,old.filter_auxiliary(aux,held),objective,aux_store);pred.extend(predict(model,r,store,old)[objective]for r in held);actual.extend(r['targets'][objective]for r in held);audit.append({'training_cells':sorted(r['cell_id']for r in train),'held_cells':sorted(r['cell_id']for r in held),'selected_alpha':model['alpha'],'selected_lambda':model.get('lambda_aux',0),'inner_grid':model['grid_validation']})
   final=tune(rows,variant,store,old,aux,objective,aux_store);models[variant]=final;results[variant]={'mape_percent':score(actual,pred),'complexity':complexity(final,old),'outer_folds':audit,'evaluation_cell_ids':sorted(r['cell_id']for r in rows)}
  out[objective]={'selected':choose(results,objective=='query_collect_ns'),'results':results,'models':models}
 scope=make_audit_scope(rows,aux);diagnostics=dimension_holdouts(rows,store,old,{name:report['selected']for name,report in out.items()},aux,aux_store);return {'dimension_holdout_diagnostics':diagnostics,'schema':'STAGED_EXECUTABLE_DISCOVERY_CORE_V1','not_deployable':True,'static_identity':store.snapshot(),'static_registry_sha256':store.registry_sha,'audit_scope':scope,'audit_scope_sha256':digest(scope),'objectives':out,'discovery_cell_ids':sorted(r['cell_id']for r in rows)}


def dimension_holdouts(rows, store, old, selections, aux=(), aux_store=None,
                       dimensions=('query', 'scale_factor', 'memory_mb')):
 """Discovery diagnostics only; never feed these scores into candidate selection."""
 rows_contract(rows);store.assert_closure()
 f.need(set(selections)=={'handler_ns','query_collect_ns'} and all(v in ORDER for v in selections.values()),'HOLDOUT_SELECTIONS')
 f.need(set(dimensions)<= {'query','scale_factor','memory_mb'} and len(set(dimensions))==len(dimensions),'HOLDOUT_DIMENSIONS')
 source_scope=make_audit_scope(rows,aux);output={}
 for objective,variant in selections.items():
  output[objective]={}
  for dimension in dimensions:
   groups=[]
   for value in sorted({r[dimension] for r in rows}):
    held=[r for r in rows if r[dimension]==value];train=[r for r in rows if r[dimension]!=value]
    safe=old.filter_auxiliary(aux,held,dimension)
    item={'held_out':value,'candidate':variant,'objective':objective,
          'training_cell_ids':sorted(r['cell_id']for r in train),
          'held_cell_ids':sorted(r['cell_id']for r in held),
          'auxiliary_training_cell_ids':sorted(r['cell_id']for r in safe)}
    # Ten training cells is the declared minimum for this diagnostic route;
    # nested five-fold tuning/component fitting is never replaced by in-sample fit.
    if len(train)<10:
     item.update(status='UNAVAILABLE',reason='INSUFFICIENT_TRAINING_CELLS_FOR_NESTED_FIVE_FOLD',minimum_training_cells=10)
    else:
     try:
      model=tune(train,variant,store,old,safe,objective,aux_store)
      predictions=[predict(model,row,store,old)[objective]for row in held]
      actual=[row['targets'][objective]for row in held]
      positive=[(a,p)for a,p in zip(actual,predictions)if a>0]
      item.update(status='EVALUATED',selected_alpha=model['alpha'],selected_lambda=model.get('lambda_aux',0),
                  fitted_model_sha256=digest(model),training_targets_sha256=digest([{k:r[k]for k in ('cell_id','targets')}for r in sorted(train,key=lambda r:r['cell_id'])]),
                  tuning_audit=model['grid_validation'],operator_crossfit=model.get('operator_crossfit',[]),
                  predictions=[{'cell_id':row['cell_id'],'predicted_ns':pred,'actual_ns':target}for row,pred,target in zip(held,predictions,actual)],
                  mape_percent=score([a for a,p in positive],[p for a,p in positive])if positive else None,percentage_denominator=len(positive),zero_actual_count=len(actual)-len(positive))
     except old.Unavailable as error:
      item.update(status='UNAVAILABLE',reason=str(error))
     except ValueError as error:
      if str(error)not in ('NO_SUPPORTED_PREDICTIONS','NO_MAIN_COMPONENT_CELLS'):raise
      item.update(status='UNAVAILABLE',reason=str(error))
    groups.append(item)
   output[objective][dimension]={'status':'DISCOVERY_DIMENSION_HOLDOUT_NOT_CONFIRMATION_OR_SELECTION','folds':groups}
 return {'schema_version':1,'status':'DISCOVERY_ONLY_DIAGNOSTICS_NOT_SELECTION','source_scope_sha256':digest(source_scope),'selected_candidates':dict(selections),'auxiliary_related_query_ids':{r['cell_id']:r.get('related_query_ids')for r in aux},'objectives':output}
