"""Staged discovery core; caller supplies qualified discovery means, never raw outcomes."""
import copy,hashlib,importlib.util,json,math,sys
from pathlib import Path
HERE=Path(__file__).resolve().parent
if hashlib.sha256((HERE/'foundation.py').read_bytes()).hexdigest()!='fd4292bcd58e347766d6c0d08c3645bb61c375da23a9c18eef90bd5596765229':raise ValueError('FOUNDATION_SOURCE_DRIFT')
spec=importlib.util.spec_from_file_location('staged_weighted_foundation',HERE/'foundation.py');f=importlib.util.module_from_spec(spec);spec.loader.exec_module(f)
ORDER=('A','B','C','C_W','C_R');ALPHAS=(.01,.1,1,10,100);LAMBDAS=(0,.25,.5)
def digest(x):return hashlib.sha256(json.dumps(x,sort_keys=True,separators=(',',':'),allow_nan=False).encode()).hexdigest()
def legacy(root):
 root=Path(root);pins=json.loads((HERE/'adapter-pins.json').read_text())
 for path,sha in pins.items():f.need(hashlib.sha256((root/path).read_bytes()).hexdigest()==sha,'LEGACY_SOURCE_DRIFT')
 sys.path.insert(0,str(root/'python'))
 path=root/'evidence/qualification/model-pipeline-gap-review-v1/candidate/models.py';s=importlib.util.spec_from_file_location('pinned_legacy_science',path);m=importlib.util.module_from_spec(s);s.loader.exec_module(m);return m
class StaticStore:
 """Content-bound catalog; identity check precedes any prediction/target lookup."""
 def __init__(self,cells,expected_sha,source_sha):
  f.need(digest(cells)==expected_sha and isinstance(source_sha,str)and len(source_sha)==64,'STATIC_STORE_HASH');self.cells=copy.deepcopy(cells);self.sha=expected_sha;self.source_sha=source_sha;self.cell_shas={cid:digest(cell)for cid,cell in self.cells.items()}
 def lookup(self,row):
  cid=row['cell_id'];f.need(cid in self.cell_shas and cid in self.cells,'STATIC_CELL_UNKNOWN');cell=self.cells[cid];f.need(digest(cell)==self.cell_shas[cid],'STATIC_STORE_MUTATED');f.need(row['identities']==cell['identities'] and row['plan_sha256']==cell['plan_sha256'],'PREINVOKE_IDENTITY');f.need(row['features']==cell['preinvoke_features'],'PREINVOKE_FEATURE_PARITY');f.need(all(f.count(row[k],True)and row[k]==cell['preinvoke_features'][k]for k in ('memory_mb','target_partitions')),'RESOURCE_ALIAS_PARITY');return cell
 def assert_closure(self):f.need(digest(self.cells)==self.sha,'STATIC_STORE_MUTATED')
 def snapshot(self):
  self.assert_closure();return {'cells':copy.deepcopy(self.cells),'sha256':self.sha,'source_sha256':self.source_sha}
def verified_main_store(root):
 cells=f.load_verified_static(root);path=f.checked_input(Path(root)/'config/preinvoke-catalog.json');raw=path.read_bytes();f.need(hashlib.sha256(raw).hexdigest()==f.CATALOG_SHA,'MAIN_CATALOG_SOURCE');catalog=json.loads(raw)
 for cid,cell in cells.items():cell.pop('graph');cell['preinvoke_features']=catalog['cells'][cid]['features']
 return StaticStore(cells,digest(cells),f.CATALOG_SHA)
def rows_contract(rows):
 f.need(bool(rows)and len({r['cell_id']for r in rows})==len(rows),'DISCOVERY_DISTINCT_CELLS')
 f.need(all(r.get('block')=='discovery' for r in rows),'DISCOVERY_ONLY')
def component_data(rows,store,variant,kind):
 out=[]
 for row in rows:
  f.need(row.get('block')==('discovery'if kind=='main'else 'auxiliary'),'COMPONENT_BLOCK_SCOPE')
  static=store.lookup(row);observed={n['node_id']:n for n in row['nodes']}
  f.need(len(observed)==len(row['nodes'])and set(observed)=={n['node_id']for n in static['nodes']},'TARGET_NODE_IDENTITY')
  for n in static['nodes']:
   target=observed[n['node_id']]
   f.need(target['name']==n['name']and target['family']==n['family'],'TARGET_NODE_NAME')
   if target.get('model_supported')is False:continue
   f.need(target.get('target_status')=='VALIDATED'and target.get('feature_availability')in ('PREINVOKE','PRE_INVOCATION','CATALOG'),'TARGET_NOT_VALIDATED')
   value=target['targets_ns']['operator_work_ns'];f.need(f.number(value)and value>0,'POSITIVE_COMPONENT_TARGET')
   features=n['features']if variant=='C_R'else {k:n['features'][k]for k in ('input_rows','input_bytes','partition_count','memory_mb','target_partitions')}
   out.append(dict(cell_id=row['cell_id'],node_id=n['node_id'],source_kind=kind,family=n['family'],eligible=True,features=features,target_ns=value,name=n['name']))
 return out
def fit_ops(rows,aux,store,variant,alpha,lam):
 f.need(not(variant=='C_R'and lam!=0),'RICH_AUXILIARY_DESCRIPTOR_NOT_ADMITTED')
 data=component_data(rows,store,variant,'main')
 if lam:data+=component_data(aux,store,variant,'auxiliary')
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
def fit(rows,variant,alpha,lam,store,old,aux=()):
 rows_contract(rows);store.assert_closure();f.need(variant in ORDER and alpha in ALPHAS and lam in LAMBDAS,'CANDIDATE_GRID')
 if variant in ('A','B','C'):
  f.need(lam==0,'LEGACY_LAMBDA');model=old.fit_candidate(rows,variant,alpha,aux);store.assert_closure();return model
 base=old.fit_candidate(rows,'B',alpha);cross=[];audit=[]
 for train,held in old.folds(rows):
  safe=old.filter_auxiliary(aux,held)if lam else [];ops=fit_ops(train,safe,store,variant,alpha,lam)
  for row in held:cross.append(dict(cell_id=row['cell_id'],source_kind='main',features=summary(ops,row,store,variant,old),target_ns=row['targets']['query_collect_ns']))
  audit.append({'training_cells':sorted(r['cell_id']for r in train),'held_cells':sorted(r['cell_id']for r in held),'auxiliary_training_cells':sorted(r['cell_id']for r in safe)})
 names=tuple(cross[0]['features']);wall=f.fit_main_wall(cross,names,alpha);base.update(candidate=variant,lambda_aux=lam,operators=fit_ops(rows,aux if lam else [],store,variant,alpha,lam),operator_crossfit=audit,weighted_query_wall=wall,static_sha256=store.sha,static_source_sha256=store.source_sha);del base['stages']['query_collect_ns'];store.assert_closure();return base
def predict(model,row,store,old):
 store.lookup(row)
 if model['candidate']in ('A','B','C'):
  result=old.predict_candidate(model,row);f.need(all(f.number(x)and x>=0 for x in result.values()),'NONFINITE_STAGE_PREDICTION');return result
 f.need(model['static_sha256']==store.sha and model['static_source_sha256']==store.source_sha,'MODEL_STATIC_IDENTITY')
 result={name:old.ridge_predict(stage,row['features'])for name,stage in model['stages'].items()};result['query_collect_ns']=f.predict(model['weighted_query_wall'],summary(model['operators'],row,store,model['candidate'],old));result['handler_ns']=sum(result.values());f.need(all(f.number(x)and x>=0 for x in result.values()),'NONFINITE_STAGE_PREDICTION');return result
def score(actual,pred):
 f.need(bool(actual)and len(actual)==len(pred)and all(f.number(a)and a>0 for a in actual)and all(f.number(p)and p>=0 for p in pred),'MAPE_POPULATION');return sum(abs(a-p)/a for a,p in zip(actual,pred))*100/len(actual)
def eligible_auxiliary(aux):
 return any(r.get('block')=='auxiliary'and any(n.get('model_supported')is not False and n.get('target_status')=='VALIDATED'for n in r.get('nodes',[]))for r in aux)
def tune(rows,variant,store,old,aux=(),objective='handler_ns'):
 rows_contract(rows);f.need(objective in ('handler_ns','query_collect_ns'),'OBJECTIVE');results=[]
 for alpha in ALPHAS:
  for lam in ((0,)if variant in ('A','B','C','C_R')or not eligible_auxiliary(aux)else LAMBDAS):
   actual=[];pred=[];audit=[]
   for train,held in old.folds(rows):
    safe=old.filter_auxiliary(aux,held)if lam or variant=='C'else [];model=fit(train,variant,alpha,lam,store,old,safe)
    pred.extend(predict(model,r,store,old)[objective]for r in held);actual.extend(r['targets'][objective]for r in held);audit.append({'training_cells':sorted(r['cell_id']for r in train),'held_cells':sorted(r['cell_id']for r in held),'operator_crossfit':model.get('operator_crossfit',[])})
   results.append({'alpha':alpha,'lambda_aux':lam,'mape_percent':score(actual,pred),'folds':audit})
 chosen=min(results,key=lambda x:(x['mape_percent'],-x['alpha'],x['lambda_aux']));model=fit(rows,variant,chosen['alpha'],chosen['lambda_aux'],store,old,aux);model.update(selection_objective=objective,grid_validation=results);return model
def complexity(model,old):
 if model['candidate']in ('A','B','C'):return old.model_complexity(model)
 return sum(len(s['coefficients'])+1 for s in model['stages'].values())+model['weighted_query_wall']['regression_parameter_count']+sum(x['model']['regression_parameter_count']for x in [model['operators']['pooled'],*model['operators']['families'].values()])
def choose(results,secondary=False):
 best=min(r['mape_percent']for r in results.values());eligible=list(results)if secondary else [c for c,r in results.items()if r['mape_percent']<=best+1]
 return min(eligible,key=lambda c:((results[c]['mape_percent'],results[c]['complexity'],ORDER.index(c))if secondary else (results[c]['complexity'],ORDER.index(c))))
def discover(rows,store,old,aux=(),variants=ORDER):
 rows_contract(rows);f.need(len(rows)>=10,'NESTED_DISCOVERY_CELL_COUNT');f.need(len(set(variants))==len(variants)and set(variants)<=set(ORDER),'VARIANTS');out={}
 for objective in ('handler_ns','query_collect_ns'):
  results={};models={}
  for variant in variants:
   actual=[];pred=[];audit=[]
   for train,held in old.folds(rows):
    model=tune(train,variant,store,old,old.filter_auxiliary(aux,held),objective);pred.extend(predict(model,r,store,old)[objective]for r in held);actual.extend(r['targets'][objective]for r in held);audit.append({'training_cells':sorted(r['cell_id']for r in train),'held_cells':sorted(r['cell_id']for r in held),'selected_alpha':model['alpha'],'selected_lambda':model.get('lambda_aux',0),'inner_grid':model['grid_validation']})
   final=tune(rows,variant,store,old,aux,objective);models[variant]=final;results[variant]={'mape_percent':score(actual,pred),'complexity':complexity(final,old),'outer_folds':audit,'evaluation_cell_ids':sorted(r['cell_id']for r in rows)}
  out[objective]={'selected':choose(results,objective=='query_collect_ns'),'results':results,'models':models}
 return {'schema':'STAGED_EXECUTABLE_DISCOVERY_CORE_V1','not_deployable':True,'static_identity':store.snapshot(),'objectives':out,'discovery_cell_ids':sorted(r['cell_id']for r in rows)}
