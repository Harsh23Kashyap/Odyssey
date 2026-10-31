"""Layer exact model hooks onto a separately frozen current-epoch auxiliary proposal."""
import ast
import difflib
import hashlib
import importlib.util
import json
import shutil
from pathlib import Path
H=Path(__file__).resolve().parent

def sha(path):return hashlib.sha256(Path(path).read_bytes()).hexdigest()
def load(path):
 spec=importlib.util.spec_from_file_location('model_layer_'+path.stem,path);module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module);return module

def replace_once(text,old,new,label):
 if text.count(old)!=1:raise ValueError('EXACT_MODEL_SEAM_'+label)
 return text.replace(old,new)

def prepare(root,base,output):
 root=Path(root).resolve();base=Path(base).resolve();output=Path(output)
 if output.exists()or output.is_symlink():raise ValueError('FRESH_OUTPUT_REQUIRED')
 proposal=root/'evidence/qualification/model-production-adapter-v3';original=load(proposal/'combined_promotion.py');promotion=load(proposal/'promotion.py')
 # Only the parent's explicit staged tree is copied. Never infer an old base.
 source_python=base/'python' if(base/'python').is_dir()else base
 for name in ('controller.py','campaign.py'):
  if not(source_python/name).is_file():raise ValueError('CURRENT_EPOCH_AUXILIARY_BASE_REQUIRED')
 if 'calibration_epoch'not in(source_python/'controller.py').read_text():raise ValueError('EPOCH_CONTROLLER_REQUIRED')
 output.mkdir(parents=True);target=output/'candidate';target.mkdir();(target/'python').mkdir()
 for path in source_python.glob('*.py'):shutil.copy2(path,target/'python'/path.name)
 if not(target/'python/archive_auditor_session.py').exists():shutil.copy2(root/'python/archive_auditor_session.py',target/'python/archive_auditor_session.py')
 controller=target/'python/controller.py';controller.write_text(replace_once(controller.read_text(),promotion.OLD,promotion.NEW,'CONFIRMATION'))
 campaign=target/'python/campaign.py';text=campaign.read_text()
 text=replace_once(text,'    command = args.command\n','    command = args.command\n    if command in (\'model-freeze4\',\'model-report4\',\'model-replay4\',\'model-refit4\'):\n        from model_production_adapter.operations_hook import execute\n        return execute(args, root, config, directory, require_gate, verify_sources)\n','DISPATCH')
 text=replace_once(text,"'status', 'render-journal'])","'status', 'render-journal', 'model-freeze4', 'model-report4', 'model-replay4', 'model-refit4'])",'CLI')
 text=replace_once(text,"    parser.add_argument('--auxiliary-role-manifest', type=Path)","    parser.add_argument('--auxiliary-role-manifest', type=Path)\n    parser.add_argument('--aux-model-input-manifest', type=Path)",'AUXILIARY_CLI')
 text=replace_once(text,'else args.command\n        if gate_path',"else {'model-freeze4':'freeze','model-report4':'report','model-replay4':'model-replay4','model-refit4':'model-refit4'}.get(args.command,args.command)\n        if gate_path",'GATE_NAME')
 text=replace_once(text,"unconditionally_gated = ('prepare',","unconditionally_gated = ('model-freeze4','model-report4','model-replay4','model-refit4','prepare',",'GUARD')
 text=replace_once(text,"'validation', 'sources',","'validation', 'model-inputs', 'sources',",'DIRECTORY');campaign.write_text(text)
 package=target/'python/model_production_adapter'
 for relative in original.INSTALL_FILES:
  dest=package/relative;dest.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(proposal/relative,dest)
 shutil.copytree(proposal/'runtime/legacy',package/'runtime/legacy',ignore=shutil.ignore_patterns('__pycache__','*.pyc'))
 (package/'__init__.py').write_text('"""Qualified offline modeling; no implicit cloud invocation."""\n');shutil.copy2(H/'refit.py',package/'refit.py')
 hooks=package/'operations_hook.py';text=hooks.read_text();text=replace_once(text,"p.f.need(args.manifest is not None,'MODEL_OPERATION_MANIFEST_REQUIRED')","p.f.need(command=='model-refit4' or args.manifest is not None,'MODEL_OPERATION_MANIFEST_REQUIRED')",'OPTIONAL_REFIT_MANIFEST');text=replace_once(text,"'model-replay4':('freeze-source','freeze','report')}","'model-replay4':('freeze-source','freeze','report'),'model-refit4':('freeze-source','freeze')}",'REFIT_GATES')
 text=replace_once(text,' bundle=p.m.load(model_path,old);store=p.m.validate(bundle,old)\n',' bundle=p.m.load(model_path,old);store=p.m.validate(bundle,old)\n if command==\'model-refit4\':\n  from .refit import reproduce\n  result=reproduce(p,root,bundle,store,catalog,old);output=Path(directory)/\'model-discovery-refit.json\';p.m.write_immutable(output,result);return {\'artifact_paths\':[output],\'refit\':result,\'worker_invocations\':0}\n','REFIT_ROUTE');hooks.write_text(text)
 text=hooks.read_text();text=replace_once(text,"relative=str(args.manifest.relative_to(root))if args.manifest.is_absolute()else str(args.manifest);authority=json.loads(p.scoped(root,relative,command!='model-freeze4').read_bytes());model_path=root/'evidence/models/frozen.json'","relative=None if command=='model-refit4' else (str(args.manifest.relative_to(root))if args.manifest.is_absolute()else str(args.manifest));authority=None if command=='model-refit4' else json.loads(p.scoped(root,relative,command!='model-freeze4').read_bytes());model_path=root/'evidence/models/frozen.json'",'REFIT_NO_AUTHORITY_READ');hooks.write_text(text)
 pipeline=package/'pipeline.py';text=pipeline.read_text();text=replace_once(text,"'operations_hook.py','native_issuer.py'","'operations_hook.py','refit.py','native_issuer.py'",'REFIT_SOURCE_PIN');pipeline.write_text(text)
 # Pin all proposed overrides of the original exact inputs. No self-hash cycle.
 for relative in ('runtime/adapter-pins.json','issuer-pins.json'):
  path=package/relative;pins=json.loads(path.read_bytes())
  for name in pins:
   if(target/name).is_file():pins[name]=sha(target/name)
  path.write_text(json.dumps(pins,indent=2,sort_keys=True)+'\n')
 rows=[]
 for path in sorted(target.rglob('*')):
  if not path.is_file():continue
  name=str(path.relative_to(target));old=root/name
  if path.suffix=='.py':ast.parse(path.read_text())
  rows.append({'path':name,'previous_sha256':sha(old)if old.is_file()else None,'sha256':sha(path),'bytes':path.stat().st_size})
  diff=''.join(difflib.unified_diff(old.read_text().splitlines(True)if old.is_file()else [],path.read_text().splitlines(True),fromfile='a/'+name,tofile='b/'+name));dest=output/'diffs'/(name+'.diff');dest.parent.mkdir(parents=True,exist_ok=True);dest.write_text(diff)
 result={'status':'STAGED_ONLY_NOT_INSTALLED_OR_ADMITTED','base_source_tree':str(base),'subjects':rows,'model_paths':sorted(str(p.relative_to(target))for p in package.rglob('*')if p.is_file()),'remaining':['Finite auditor source contract must bind all model subjects and real separate review','Normal source closure, compatibility, qualification and canonical renewal','Actual qualified discovery and auxiliary capture before fit','No post-confirmation model selection'],'worker_invocations':0}
 (output/'source-subjects.json').write_text(json.dumps(result,indent=2,sort_keys=True)+'\n');return result
