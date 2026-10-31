"""Deterministic isolated composition; never writes active source or review pointers."""
import ast,difflib,hashlib,json,shutil
from pathlib import Path
H=Path(__file__).resolve().parent;R=H.parents[2];C=H/'candidate';Q=R/'evidence/qualification'
INPUTS={'auxiliary-complete-source-composition-v2':'1396c43a48db0eebd235b7ed3c35585660672945b5278718697dfa5bc099c018','model-holdouts-rich-composed-v1':'5f6f68af514e46e671722a0db17658beb71c4f5f419afd53125d5591ad26311b','native-model-population-assembler-candidate-v2':'e5b0a90f2f9df924a1a3f906f1a82690ec7f9d45bb602898ec337daec2220973','calibration-epoch-view-sharing-v1':'69a04f36f16167be429f8edc8b2f5e2d1e1bc60d346b37287942058630b0ee77'}
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def ref(p):return {'path':str(p.relative_to(R)),'bytes':p.stat().st_size,'sha256':sha(p)}
def save(path,value):
 p=H/path;p.parent.mkdir(parents=True,exist_ok=True)
 with p.open('x')as f:json.dump(value,f,sort_keys=True,indent=2);f.write('\n')
def functions(text):return {n.name:n for n in ast.parse(text).body if isinstance(n,(ast.FunctionDef,ast.AsyncFunctionDef))}
def main():
 assert not C.exists(),'FRESH_COMPOSITION_REQUIRED';inputs=[]
 for name,expected in INPUTS.items():
  inv=Q/name/'inventory.json'
  if expected is not None:assert sha(inv)==expected
  inputs.append(ref(inv));doc=json.loads(inv.read_bytes());files=doc['files']
  if isinstance(files,dict):files=[dict(row,path=str((Q/name/n).relative_to(R)))for n,row in files.items()]
  for row in files:assert ref(R/row['path'])==row
 shutil.copytree(Q/'auxiliary-complete-source-composition-v2/candidate',C)
 runtime=C/'python/model_production_adapter/runtime'
 for n in ('core.py','schema4.py'):shutil.copyfile(Q/'model-holdouts-rich-composed-v1/candidate/python/model_production_adapter/runtime'/n,runtime/n)
 sharing=(Q/'calibration-epoch-view-sharing-v1/candidate/python/controller.py').read_text();controller=C/'python/controller.py';text=controller.read_text();new=functions(sharing)
 for name in ('run_block','deployment_generation_cohort'):
  old=functions(text)[name];text=text.replace(ast.get_source_segment(text,old),ast.get_source_segment(sharing,new[name]),1)
 at=text.index('def deployment_generation_cohort');text=text[:at]+ast.get_source_segment(sharing,new['_cohort_from_validated_calibration_epoch'])+'\n\n\n'+text[at:];controller.write_text(text)
 package=C/'python/model_production_adapter'
 for n in ('pipeline.py','auxiliary.py'):shutil.copyfile(Q/'native-model-population-assembler-candidate-v2/candidate/python/model_production_adapter'/n,package/n)
 shutil.copyfile(Q/'native-model-population-assembler-candidate-v2/assembler.py',package/'population_assembler.py')
 native=(Q/'native-model-population-assembler-candidate-v2/native.py').read_text();assert native.count('from assembler import assemble,reference,need')==1;native=native.replace('from assembler import assemble,reference,need','from .population_assembler import assemble,reference,need');(package/'population.py').write_text(native)
 p=package/'pipeline.py';text=p.read_text();needle="'refit.py','native_issuer.py','excluded.py','issuer-pins.json'";assert text.count(needle)==1;text=text.replace(needle,"'refit.py','native_issuer.py','excluded.py','population.py','population_assembler.py','issuer-pins.json'");p.write_text(text)
 added={'python/model_production_adapter/population.py','python/model_production_adapter/population_assembler.py'}
 # Retain only the exact current c21 review metadata across the future pointer move.
 admission=C/'python/calibration_epoch_admission.py';text=admission.read_text();fn=functions(text)['prior_contract_dependency_paths'];node=next(n for n in fn.body if isinstance(n,ast.Assign)and any(isinstance(t,ast.Name)and t.id=='refs'for t in n.targets));values=ast.literal_eval(node.value)
 prior_pointer=json.loads((R/'python/calibration_epoch_auditor_review.json').read_bytes());prior_review=prior_pointer['review_ref'];assert prior_review=={'path':'evidence/qualification/calibration-epoch-controller-review-v1/review-recorder-fixture-contract-v1.json','bytes':2458,'sha256':'4431098f4f2c8c645fd28ee32184000d2961b1d64960b1f65a41c47c007806a2'};assert ref(R/prior_review['path'])==prior_review
 assert len(values)==2 and prior_review not in values;text=text.replace(ast.get_source_segment(text,node.value),repr(values+[prior_review]),1);admission.write_text(text)
 auditor=C/'python/archive_auditor_session.py';text=auditor.read_text();fn=functions(text)['validate_calibration_epoch_source_contract'];node=next(n for n in fn.body if isinstance(n,ast.Assign)and any(isinstance(t,ast.Name)and t.id=='extension'for t in n.targets));old=ast.get_source_segment(text,node.value);values=ast.literal_eval(node.value);text=text.replace(old,'{'+', '.join(repr(v)for v in sorted(values|added))+'}',1);auditor.write_text(text)
 for name in ('python/model_production_adapter/issuer-pins.json','python/model_production_adapter/runtime/adapter-pins.json'):
  p=C/name;values=json.loads(p.read_bytes());assert name not in values;values={k:sha(C/k if(C/k).is_file()else R/k)for k in values};p.write_text(json.dumps(values,sort_keys=True,indent=2)+'\n')
 contractpath=C/'python/calibration_epoch_auditor_contract.json';contract=json.loads(contractpath.read_bytes());managed=set(contract['managed_source_hashes'])|added;assert len(managed)==61;contract['managed_source_hashes']={n:sha(C/n)for n in sorted(managed)};contractpath.write_text(json.dumps(contract,sort_keys=True,indent=2)+'\n')
 rows=[]
 for p in sorted(C.rglob('*')):
  if not p.is_file():continue
  name=str(p.relative_to(C));active=R/name;before=None
  if active.is_file():
   dest=H/'before'/name;dest.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(active,dest);assert dest.read_bytes()==active.read_bytes();before=ref(active)
  row={'active_path':name,'candidate_ref':ref(p),'before_ref':before,'before_snapshot_ref':ref(H/'before'/name)if before else None,'changed':before is None or before['sha256']!=sha(p)};rows.append(row)
  if row['changed']:
   diff=''.join(difflib.unified_diff(active.read_text().splitlines(True)if before else [],p.read_text().splitlines(True),fromfile=name,tofile='candidate/'+name));dest=H/'diffs'/(name.replace('/','__')+'.patch');dest.parent.mkdir(exist_ok=True);dest.write_text(diff)
 for name in ('python/calibration_epoch_auditor_contract.json','python/calibration_epoch_auditor_review.json'):
  dest=H/'history'/Path(name).name;dest.parent.mkdir(exist_ok=True);shutil.copyfile(R/name,dest)
 pointer=json.loads((R/'python/calibration_epoch_auditor_review.json').read_bytes());shutil.copyfile(R/pointer['review_ref']['path'],H/'history/current-review.json')
 save(Path('composition.json'),{'schema_version':1,'status':'FUTURE_SOURCE_ONLY_COMPOSITION_NOT_REVIEWED_OR_INSTALLED','inputs':inputs,'managed_subject_count':61,'complete_candidate_files':len(rows),'new_managed_paths':sorted(added),'changed_paths':[v['active_path']for v in rows if v['changed']],'source_files':rows,'review_pointer':'ABSENT_PENDING_NEW_GENUINE_FINITE61_REVIEW','future_source_freeze_build_hashes':'NOT_CREATED','cloud_calls':0,'active_source_changed':False})
if __name__=='__main__':main()
