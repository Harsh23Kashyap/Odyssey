"""Analysis-only lineage around the exact existing weighted trainer; no new model."""
from pathlib import Path
import contextlib,copy,hashlib,math,inspect
TRAINER_SHA='99ef72315e64490a87728cdf402e4a55a12fe0e7c05f322d3dab12fb5223fe75'
CONTRACT='nested-fit-lineage-v2'
class LineageError(ValueError):pass
def need(v,c):
 if not v:raise LineageError(c)
def pathlib_source(module):return Path(module.__file__)
def cell_ids(rows):return sorted({r['cell_id'] for r in rows})
def resource(row):return (row['scale_factor'],row['memory_mb'],row['target_partitions'])
class Recorder:
 def __init__(self,trainer,rows,auxiliary):
  self.trainer=trainer;self.main={r['cell_id']:r for r in rows};self.aux={r['cell_id']:r for r in auxiliary};need(len(self.main)==len(rows) and len(self.aux)==len(auxiliary) and not(set(self.main)&set(self.aux)),'UNIQUE_DISJOINT_CELL_POPULATIONS_REQUIRED');need(self.main,'EMPTY_DISCOVERY_POPULATION');self.events=[];self.held=[];self.frames=[];self.diagnostic=[]
 def emit(self,kind,**fields):self.events.append({'event_id':len(self.events),'kind':kind,'fit_path':list(self.frames),**fields})
 def guard(self,rows,allow_aux=False):
  ids=set(cell_ids(rows));need(ids<=set(self.main)|(set(self.aux) if allow_aux else set()),'UNKNOWN_OR_AUXILIARY_WALL_TRAINING_CELL')
  for group in self.held:
   need(not ids.intersection(group),'HELD_CELL_IN_TRAINING')
   tuples=set() if any(group==entry[3] for entry in self.diagnostic) else {resource(self.main[c]) for c in group}
   need(not any(c in self.aux and resource(self.aux[c]) in tuples for c in ids),'RELATED_AUXILIARY_HELD_TUPLE_IN_TRAINING')
  for dimension,held_values,held_queries,held_ids in self.diagnostic:
   if dimension=='query':need(not any(c in self.aux and (self.aux[c].get('related_query_ids') is None or held_queries.intersection(self.aux[c]['related_query_ids']))for c in ids),'DIAGNOSTIC_RELATED_AUXILIARY_QUERY_IN_TRAINING')
   else:need(not any(c in self.aux and self.aux[c].get(dimension) in held_values for c in ids),'DIAGNOSTIC_RELATED_AUXILIARY_DIMENSION_IN_TRAINING')
 @contextlib.contextmanager
 def frame(self,kind,rows,auxiliary=()):
  self.guard(rows);self.guard(auxiliary,True);event=len(self.events);self.emit(kind,training_cell_ids=cell_ids(rows),auxiliary_cell_ids=cell_ids(auxiliary));self.frames.append(event)
  try:yield
  finally:self.frames.pop()
 @contextlib.contextmanager
 def diagnostic_scope(self,dimension,value,train,test,auxiliary):
  self.guard(train);self.guard(test);ti,hi=set(cell_ids(train)),set(cell_ids(test));need(not(ti&hi) and ti|hi==set(self.main),'DIAGNOSTIC_POPULATION_CHANGED');need(all(r[dimension]==value for r in test) and all(r[dimension]!=value for r in train),'DIAGNOSTIC_DIMENSION_SPLIT_CHANGED');event=len(self.events);self.emit('diagnostic_outer',dimension=dimension,held_value=value,training_cell_ids=sorted(ti),held_cell_ids=sorted(hi),auxiliary_cell_ids=cell_ids(auxiliary));self.held.append(hi);self.frames.append(event);self.diagnostic.append((dimension,{value},{r['query']for r in test},hi))
  try:self.guard(train);self.guard(auxiliary,True);yield
  finally:self.diagnostic.pop();self.frames.pop();self.held.pop()
 @contextlib.contextmanager
 def installed(self):
  m=self.trainer;names=('folds','fit_candidate','select_alpha','fit_operators','ridge_fit','operator_summary','stress_diagnostics');original={n:getattr(m,n) for n in names}
  def folds(rows,count=5):
   groups=original['folds'](rows,count);allids=set(cell_ids(rows));held_seen=[]
   for train,held in groups:
    ti,hi=set(cell_ids(train)),set(cell_ids(held));need(not(ti&hi) and ti|hi==allids,'FOLD_GROUP_LEAKAGE');held_seen.extend(hi)
   need(len(held_seen)==len(set(held_seen)) and set(held_seen)==allids,'FOLD_HELD_COVERAGE_CHANGED')
   def iterator():
    for number,(train,held) in enumerate(groups):
     self.guard(train);self.guard(held);hi=set(cell_ids(held));event=len(self.events);self.emit('fold',number=number,training_cell_ids=cell_ids(train),held_cell_ids=sorted(hi));self.held.append(hi);self.frames.append(event)
     try:yield train,held
     finally:self.held.pop();self.frames.pop()
   return iterator()
  def fit_candidate(rows,candidate,alpha,auxiliary=()):
   with self.frame('candidate_fit',rows,auxiliary):
    self.emit('candidate_settings',candidate=candidate,alpha=alpha);return original['fit_candidate'](rows,candidate,alpha,auxiliary)
  def select_alpha(rows,candidate,auxiliary=(),objective='handler_ns'):
   with self.frame('alpha_selection',rows,auxiliary):
    self.emit('selection_settings',candidate=candidate,objective=objective,alpha_grid=list(m.ALPHAS));return original['select_alpha'](rows,candidate,auxiliary,objective=objective)
  def fit_operators(rows,alpha):
   self.guard(rows,True);event=len(self.events);self.emit('component_fit',training_cell_ids=cell_ids(rows),alpha=alpha);self.frames.append(event)
   try:return original['fit_operators'](rows,alpha)
   finally:self.frames.pop()
  def ridge_fit(rows,names,target,alpha,sample_weights=None):
   self.guard(rows,allow_aux=target=='operator_work_ns');allowed=set(m.NODE_FEATURES if target=='operator_work_ns' else m.QUERY_SUMMARY_FEATURES if tuple(names)==tuple(m.QUERY_SUMMARY_FEATURES) else m.BASE);need(set(names)<=allowed,'POSTEXECUTION_OR_UNDECLARED_RIDGE_FEATURE')
   mass={}
   if target=='operator_work_ns':
    need(sample_weights is not None and len(sample_weights)==len(rows),'CELL_BALANCED_OPERATOR_WEIGHTS_REQUIRED')
    for row,w in zip(rows,sample_weights):need(math.isfinite(float(w)) and w>0,'INVALID_COMPONENT_WEIGHT');mass[row['cell_id']]=mass.get(row['cell_id'],0.)+float(w)
    need(all(abs(w-1.)<1e-10 for w in mass.values()),'UNEQUAL_COMPONENT_CELL_MASS')
   fitted=original['ridge_fit'](rows,names,target,alpha,sample_weights=sample_weights);need(fitted['training_cell_ids']==cell_ids(rows),'SCALER_TRAINING_OWNERSHIP_CHANGED');self.emit('ridge_fit',training_cell_ids=cell_ids(rows),features=list(names),target=target,alpha=alpha,component_cell_mass=mass,scaler_sha256=m.digest({'mean':fitted['mean'],'std':fitted['std']}));return fitted
  def operator_summary(model,row):
   # The existing inference function gets only original static descriptors.
   # Retaining training targets for regression does not make them prediction input.
   safe={k:copy.deepcopy(row[k]) for k in ('cell_id','features','memory_mb','target_partitions') if k in row};safe['nodes']=[{k:copy.deepcopy(node[k]) for k in ('node_id','name','family','partition_count','static_features','feature_availability','model_supported') if k in node} for node in row['nodes']];value=original['operator_summary'](model,safe);self.emit('component_prediction',cell_id=row['cell_id'],component_training_cells=model['pooled']['training_cell_ids'],feature_names=sorted(value));return value
  source=inspect.getsource(original['stress_diagnostics'])
  start=source.index('            try:\n');end=source.index('        output[dimension]',start)
  need(source.count('            safe_aux = filter_auxiliary(auxiliary, test, dimension)')==1,'DIAGNOSTIC_SOURCE_SEAM_CHANGED')
  source=source[:start]+'            with _lineage_diagnostic_scope(dimension,value,train,test,safe_aux):\n'+''.join('    '+line for line in source[start:end].splitlines(True))+source[end:]
  previous_scope=m.__dict__.get('_lineage_diagnostic_scope');had_scope='_lineage_diagnostic_scope' in m.__dict__
  wrappers=locals()
  try:
   for name in names:
    if name!='stress_diagnostics':setattr(m,name,wrappers[name])
   m.__dict__['_lineage_diagnostic_scope']=self.diagnostic_scope
   exec(compile(source,str(pathlib_source(m))+'#fit-lineage-diagnostics','exec'),m.__dict__)

   yield
  finally:
   for name,value in original.items():setattr(m,name,value)
   if had_scope:m.__dict__['_lineage_diagnostic_scope']=previous_scope
   else:m.__dict__.pop('_lineage_diagnostic_scope',None)

def audited_freeze(trainer,rows,auxiliary=(),**kwargs):
 path=Path(trainer.__file__);need(hashlib.sha256(path.read_bytes()).hexdigest()==TRAINER_SHA,'EXACT_WEIGHTED_TRAINER_REQUIRED');recorder=Recorder(trainer,rows,auxiliary)
 with recorder.installed():bundle=trainer.freeze(rows,auxiliary,**kwargs)
 need(not recorder.frames and not recorder.held and not recorder.diagnostic,'UNFINISHED_LINEAGE_SCOPE')
 receipt={'schema_version':1,'contract':CONTRACT,'trainer_sha256':TRAINER_SHA,'discovery_sha256':trainer.digest(rows),'auxiliary_sha256':trainer.digest(auxiliary),'model_sha256':bundle['model_sha256'],'events':recorder.events,'record_blocks':['discovery','auxiliary'],'confirmation_access':False,'reserve_access':False,'algorithm_changed':False,'predictions_use_realized_targets':False};receipt['receipt_sha256']=trainer.digest(receipt);return bundle,receipt
