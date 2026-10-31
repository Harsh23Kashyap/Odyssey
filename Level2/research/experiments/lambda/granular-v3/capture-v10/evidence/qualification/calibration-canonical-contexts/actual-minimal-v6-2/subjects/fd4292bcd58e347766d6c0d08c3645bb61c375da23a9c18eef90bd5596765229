"""Staged static descriptors and weighted ridge foundation; no campaign I/O or fitting."""
from pathlib import Path
import hashlib,json,math
import numpy as np
FAMILIES=('scan','filter','projection','aggregate','join','sort','repartition','other')
NODE_FEATURES=('input_rows','input_bytes','partition_count','memory_mb','target_partitions','node_est_output_rows','node_est_output_bytes','node_depth','node_child_count','node_parent_count','rows_available','rows_inexact','rows_unsupported','bytes_available','bytes_inexact','bytes_unsupported')
LOG_FEATURES=frozenset(('input_rows','input_bytes','node_est_output_rows','node_est_output_bytes'))
NULLABLE=frozenset(('node_est_output_rows','node_est_output_bytes'))
DESCRIPTOR_SHA='fce29fed01482816a0d6fc56a474093bd690d59db6c541fa894c1357f7441c77'
CATALOG_SHA='447ee53f35f3a9ce2c23cbdb1b26691c2000703fc5cb1d399b1466378d882ffd'
PARSER_SHA='bfadd3664082a3838dd5f666006c41c5dda6200c975fe06fd0fbe47fc03f915e'
def need(ok,code):
 if not ok:raise ValueError(code)
def number(value):return not isinstance(value,bool) and isinstance(value,(int,float)) and math.isfinite(value)
def count(value,positive=False):return type(value)is int and value>=(1 if positive else 0)
def checked_input(path):
 p=Path(path);need(not any(x in str(p).lower()for x in ('reserve','confirmation')),'PROTECTED_STATIC_PATH');q=p.resolve(strict=True);need(not any(x in str(q).lower()for x in ('reserve','confirmation')),'PROTECTED_STATIC_ALIAS');need(q.is_file(),'STATIC_FILE_REQUIRED');return q

def load_verified_static(root):
 root=Path(root);dp=checked_input(root/'evidence/qualification/operator-static-descriptors-v2/descriptors.root-r1.json');cp=checked_input(root/'config/preinvoke-catalog.json');dr,cr=dp.read_bytes(),cp.read_bytes();need(hashlib.sha256(dr).hexdigest()==DESCRIPTOR_SHA and hashlib.sha256(cr).hexdigest()==CATALOG_SHA,'STATIC_SOURCE_HASH');d,c=json.loads(dr),json.loads(cr);need(d['parser_sha256']==PARSER_SHA and d['source']['sha256']==CATALOG_SHA and d['parser_version']=='operator-static-descriptors-v2','PARSER_OR_SOURCE_IDENTITY');need(len(c['cells'])==len(d['cells'])==160,'STATIC_CELL_SCOPE');indexed={x['cell_id']:x for x in d['cells']};need(len(indexed)==160 and set(indexed)==set(c['cells']),'STATIC_CELL_IDENTITY');return {cid:join_cell(cid,c['cells'][cid],indexed[cid])for cid in sorted(indexed)}

def graph(nodes):
 need(isinstance(nodes,list) and bool(nodes),'EMPTY_GRAPH');by={};parents={}
 for n in nodes:
  i=n.get('node_id');need(count(i) and i not in by,'DUPLICATE_NODE');by[i]=n
 for i,n in by.items():
  ps=n.get('parent_ids');need(isinstance(ps,list) and len(ps)==len(set(ps)) and all(count(p) and p in by and p!=i for p in ps),'GRAPH_PARENT');parents[i]=ps
 children={i:[]for i in by}
 for i,ps in parents.items():
  for p in ps:children[p].append(i)
 state={};depth={}
 def visit(i):
  need(state.get(i)!=1,'GRAPH_CYCLE')
  if state.get(i)==2:return depth[i]
  state[i]=1;depth[i]=0 if not parents[i] else 1+max(visit(p)for p in parents[i]);state[i]=2;return depth[i]
 for i in by:visit(i)
 return {'nodes':by,'parents':parents,'children':children,'depth':depth,'order':sorted(by,key=lambda i:(depth[i],i))}

def estimate_features(node,key,prefix):
 p=node.get('precision',{}).get(key);need(isinstance(p,dict),'PRECISION_MISSING');status=p.get('status');need(status in ('EXACT','INEXACT','ABSENT','UNSUPPORTED'),'PRECISION_STATUS');available=status in ('EXACT','INEXACT');value=p.get('value');comparison=node.get('numeric_comparison',{}).get(key);need(comparison!='MISMATCH','ESTIMATE_NUMERIC_MISMATCH')
 if available:need(count(value) and comparison=='MATCH' and node.get('static_features',{}).get(key)==value,'ESTIMATE_VALUE_NOT_VERIFIED')
 else:need(value is None and comparison in ('NOT_COMPARABLE',None),'MISSING_ESTIMATE_VALUE')
 return {'node_est_output_'+prefix:value if available else None,prefix+'_available':int(available),prefix+'_inexact':int(status=='INEXACT'),prefix+'_unsupported':int(status=='UNSUPPORTED')}

def join_cell(cell_id,catalog,descriptor):
 need(descriptor.get('cell_id')==cell_id and descriptor.get('identities')==catalog.get('identities') and descriptor.get('plan_sha256')==catalog.get('plan_sha256') and descriptor.get('plan_fingerprint')==catalog.get('plan_fingerprint'),'CELL_DESCRIPTOR_IDENTITY');g=graph(catalog['nodes']);ds={n['node_id']:n for n in descriptor['nodes']};need(len(ds)==len(descriptor['nodes']) and set(ds)==set(g['nodes']),'DESCRIPTOR_NODE_SET');output=[];global_features=catalog['features']
 for i,n in g['nodes'].items():
  d=ds[i];need(all(d.get(k)==n.get(k)for k in ('name','family','partition_count')),'NODE_DESCRIPTOR_IDENTITY');need(d['depth']==g['depth'][i] and d['parent_count']==len(g['parents'][i]) and d['child_count']==len(g['children'][i]),'GRAPH_DESCRIPTOR_MISMATCH');need(d.get('availability',{}).get('static_feature_availability')==n.get('static_feature_availability')=='WORKER_PRECOLLECTION','STATIC_AVAILABILITY')
  f={k:global_features[k]for k in ('input_rows','input_bytes','memory_mb','target_partitions')};need(all(number(x) and x>=0 for x in f.values()),'STATIC_GLOBAL_FEATURE');need(count(n['partition_count'],True),'NODE_PARTITIONS');need(count(f['input_rows'])and count(f['input_bytes'])and count(f['memory_mb'],True)and count(f['target_partitions'],True),'STATIC_COUNT_OR_RESOURCES');need(all(d['availability'].get(k)==d['precision'][k]['status']for k in ('estimated_rows','estimated_bytes')),'QUALITY_AVAILABILITY_MISMATCH');f.update(partition_count=n['partition_count'],node_depth=d['depth'],node_child_count=d['child_count'],node_parent_count=d['parent_count']);f.update(estimate_features(d,'estimated_rows','rows'));f.update(estimate_features(d,'estimated_bytes','bytes'));need(set(f)==set(NODE_FEATURES),'NODE_FEATURE_SCHEMA');output.append({'node_id':i,'name':n['name'],'family':n['family'],'parent_ids':list(g['parents'][i]),'features':f})
 return {'cell_id':cell_id,'nodes':output,'graph':g,'plan_sha256':catalog['plan_sha256'],'identities':catalog['identities'],'provenance':'STATIC_JOIN_REQUIRES_EXTERNAL_HASH_BINDING_NOT_MEASURED_TARGETS'}

def component_weights(rows,auxiliary_mass,family=None):
 need(number(auxiliary_mass) and auxiliary_mass in (0,0.25,0.5),'AUXILIARY_MASS_GRID');need(family is None or family in FAMILIES,'FAMILY_SCOPE');selected=[r for r in rows if r.get('eligible')is True and (family is None or r['family']==family)];groups={'main':{},'auxiliary':{}};seen=set()
 for r in selected:
  kind=r.get('source_kind');need(kind in groups and isinstance(r.get('cell_id'),str),'COMPONENT_SOURCE_KIND');key=(kind,r['cell_id'],r['node_id']);need(key not in seen,'DUPLICATE_COMPONENT_NODE');seen.add(key);groups[kind].setdefault(r['cell_id'],[]).append(r)
 M,A=len(groups['main']),len(groups['auxiliary']);need(M>0,'NO_MAIN_COMPONENT_CELLS');effective=auxiliary_mass if A else 0;weighted=[];totals={}
 for kind,cells in groups.items():
  if kind=='auxiliary' and effective==0:continue
  mass=(1 if kind=='main' else effective*M/A)/(1+effective)
  for cid,items in sorted(cells.items()):
   totals[kind+':'+cid]=mass
   for r in items:weighted.append((r,mass/len(items)))
 need(math.isclose(sum(w for _,w in weighted),M,rel_tol=1e-12),'WEIGHT_MASS')
 return weighted,{'main_cells':M,'auxiliary_cells':A,'effective_auxiliary_mass':effective,'total_weight':float(M),'cell_weight_totals':totals,'family_eligible':family is None or M>=5,'normalization':'sum weights = main-cell count; auxiliary/main mass ratio=lambda'}

def _value(value,name,logs,nullable):
 if value is None:need(name in nullable,'UNDECLARED_MISSING_FEATURE');return None
 need(number(value),'NONFINITE_OR_BOOLEAN_FEATURE')
 if name in logs:need(value>=0,'NEGATIVE_LOG_FEATURE');return math.log1p(value)
 return float(value)

def fit_preprocessor(features,names,weights,log_names=(),nullable=()):
 need(bool(features) and len(features)==len(weights) and bool(names) and all(isinstance(n,str)and n for n in names) and len(names)==len(set(names)),'PREPROCESSOR_SHAPE');need(all(number(w)and w>0 for w in weights),'POSITIVE_WEIGHT_REQUIRED');w=np.asarray(weights,dtype=float);need(np.isfinite(w).all() and np.all(w>0) and math.isfinite(float(w.sum())),'POSITIVE_WEIGHT_REQUIRED');logs=set(log_names);nullable=set(nullable);need(logs<=set(names) and nullable<=set(names),'FEATURE_POLICY');columns=[];impute=[];all_missing=[]
 for name in names:
  raw=[_value(f[name],name,logs,nullable)for f in features];known=[i for i,x in enumerate(raw)if x is not None];fill=float(np.average([raw[i]for i in known],weights=w[known]))if known else 0.0;need(math.isfinite(fill),'NONFINITE_IMPUTATION');impute.append(fill);all_missing.append(not known);columns.append([fill if x is None else x for x in raw])
 x=np.asarray(columns,dtype=float).T;mean=np.average(x,axis=0,weights=w);std=np.sqrt(np.average((x-mean)**2,axis=0,weights=w));std[std==0]=1;need(np.isfinite(mean).all() and np.isfinite(std).all(),'NONFINITE_PREPROCESSOR_STATE')
 return {'features':list(names),'log1p':sorted(logs),'nullable':sorted(nullable),'imputation':impute,'all_missing':all_missing,'mean':mean.tolist(),'std':std.tolist(),'weight_sum':float(w.sum())}

def transform(preprocessor,features):
 names=preprocessor.get('features');need(isinstance(names,list) and bool(names) and all(isinstance(n,str)and n for n in names) and len(names)==len(set(names)),'PREPROCESSOR_FEATURE_SHAPE')
 logs=preprocessor.get('log1p');nullable=preprocessor.get('nullable');need(isinstance(logs,list) and isinstance(nullable,list) and all(isinstance(n,str)for n in logs+nullable) and len(logs)==len(set(logs)) and len(nullable)==len(set(nullable)) and set(logs)<=set(names) and set(nullable)<=set(names),'PREPROCESSOR_FEATURE_POLICY')
 for key in ('imputation','mean','std'):
  values=preprocessor.get(key);need(isinstance(values,list) and len(values)==len(names) and all(number(x)for x in values),'PREPROCESSOR_NUMERIC_STATE')
 need(all(x>0 for x in preprocessor['std']),'PREPROCESSOR_POSITIVE_STD')
 vals=[]
 for j,name in enumerate(names):
  x=_value(features[name],name,set(logs),set(nullable));vals.append(preprocessor['imputation'][j]if x is None else x)
 with np.errstate(over='ignore',invalid='ignore',divide='ignore'):
  result=(np.asarray(vals,dtype=float)-preprocessor['mean'])/preprocessor['std']
 need(np.isfinite(result).all(),'NONFINITE_STANDARDIZED_FEATURE');return result

def fit_ridge(features,targets,weights,names,alpha,log_names=(),nullable=()):
 need(number(alpha) and alpha>0,'POSITIVE_RIDGE_ALPHA');need(len(features)==len(targets)==len(weights),'RIDGE_SHAPE');need(all(number(t)and t>=0 for t in targets),'NONNEGATIVE_TARGET');p=fit_preprocessor(features,names,weights,log_names,nullable);w=np.asarray(weights,dtype=float);z=np.asarray([transform(p,f)for f in features]);y=np.log1p(np.asarray(targets,dtype=float));intercept=float(np.average(y,weights=w));beta=np.linalg.solve(z.T@(w[:,None]*z)+alpha*np.eye(len(names)),z.T@(w*(y-intercept)));need(np.isfinite(beta).all()and math.isfinite(intercept),'NONFINITE_RIDGE_STATE');return {'preprocessor':p,'intercept':intercept,'coefficients':beta.tolist(),'alpha':alpha,'objective':'sum(w*log1p residual^2)+alpha*L2; intercept unpenalized','regression_parameter_count':len(names)+1}

def predict(model,features):
 z=transform(model['preprocessor'],features);coefficients=model.get('coefficients');need(isinstance(coefficients,list) and len(coefficients)==len(z) and all(number(x)for x in coefficients) and number(model.get('intercept')),'PREDICTION_MODEL_STATE')
 with np.errstate(over='ignore',invalid='ignore'):
  score=model['intercept']+float(z@np.asarray(coefficients,dtype=float))
 need(number(score),'NONFINITE_PREDICTION_SCORE');return max(0,math.expm1(min(700,max(-20,score))))

def fit_component(rows,auxiliary_mass,alpha,family=None):
 weighted,receipt=component_weights(rows,auxiliary_mass,family);need(receipt['family_eligible'],'FAMILY_REQUIRES_FIVE_MAIN_CELLS');need(all(number(r['target_ns'])and r['target_ns']>0 for r,_ in weighted),'COMPONENT_MEASURED_POSITIVE_TARGET');model=fit_ridge([r['features']for r,_ in weighted],[r['target_ns']for r,_ in weighted],[w for _,w in weighted],NODE_FEATURES,alpha,LOG_FEATURES,NULLABLE);return model,receipt

def query_summaries(nodes,predicted_work,supported_names,*,memory_mb,target_partitions):
 need(count(memory_mb,True) and count(target_partitions,True),'QUERY_RESOURCE_SETTINGS');g=graph(nodes);known={i for i,n in g['nodes'].items()if n['name']in supported_names};need(bool(known),'NO_SUPPORTED_PREDICTIONS');need(set(predicted_work)==known and all(number(x)and x>=0 for x in predicted_work.values()),'PREDICTED_WORK_SCOPE');family_counts={f:0 for f in FAMILIES};sums={f:0.0 for f in FAMILIES}
 for i,n in g['nodes'].items():
  family=n['family']if n['family']in FAMILIES else 'other';family_counts[family]+=1
  if i in known:sums[family]+=predicted_work[i]
 complete=len(known)==len(g['nodes']);path_value=None
 if complete:
  work={}
  for i in g['order']:work[i]=predicted_work[i]+max((work[p]for p in g['parents'][i]),default=0)
  path_value=max(work.values())
 return {'memory_mb':memory_mb,'target_partitions':target_partitions,'predicted_sum_work_ns':sum(predicted_work.values()),'predicted_max_work_ns':max(predicted_work.values()),'operator_count':len(nodes),'unsupported_operator_count':len(nodes)-len(known),**{f+'_operator_count':family_counts[f]for f in FAMILIES},**{'predicted_supported_'+f+'_work_ns':sums[f]for f in FAMILIES},'predicted_path_work_ns':path_value,'path_proxy_available':int(complete),'plan_max_depth':max(g['depth'].values()),'plan_root_count':sum(not p for p in g['parents'].values()),'plan_leaf_count':sum(not c for c in g['children'].values()),'plan_shared_node_count':sum(len(p)>1 for p in g['parents'].values())}


def fit_main_wall(rows,names,alpha):
    """Main-cell rows only; path missingness imputed inside this training fit."""
    need(bool(rows) and all(r.get('source_kind')=='main' for r in rows),'MAIN_WALL_ROWS_ONLY')
    need(len({r['cell_id'] for r in rows})==len(rows),'ONE_WALL_ROW_PER_MAIN_CELL')
    nullable={'predicted_path_work_ns'} & set(names)
    logs={name for name in names if name.endswith('_work_ns')}
    return fit_ridge([r['features'] for r in rows],[r['target_ns'] for r in rows],[1.0]*len(rows),names,alpha,logs,nullable)
