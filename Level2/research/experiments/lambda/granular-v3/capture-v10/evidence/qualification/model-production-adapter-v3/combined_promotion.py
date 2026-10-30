"""Build one offline merged proposal. No active install, lock, gate or ledger writes."""
import ast,difflib,hashlib,json,shutil
from pathlib import Path
H=Path(__file__).resolve().parent
INSTALL_FILES=('pipeline.py','scientific_loader.py','auxiliary.py','native_issuer.py','excluded.py','operations_hook.py','issuer-pins.json','controller_bridge.py','cli.py','promotion.py','runtime/schema4.py','runtime/core.py','runtime/foundation.py','runtime/adapter-pins.json','analysis/model-protocol.json')
def sha(path):return hashlib.sha256(Path(path).read_bytes()).hexdigest()
def prepare(root,output):
 root=Path(root).resolve();output=Path(output)
 if output.exists()or output.is_symlink():raise ValueError('FRESH_COMBINED_PROPOSAL_REQUIRED')
 source=root/'evidence/qualification/auxiliary-source-compatibility-v1/candidate';subjects=json.loads((source.parent/'source-subjects.json').read_bytes());actual={r['target']:r for r in subjects['files']};output.mkdir(parents=True);target=output/'candidate';target.mkdir();before={};after={}
 for path in source.glob('*.py'):
  dest=target/'python'/path.name;dest.parent.mkdir(parents=True,exist_ok=True);
  expected=actual['python/'+path.name]
  if sha(path)!=expected['sha256']or path.stat().st_size!=expected['bytes']:raise ValueError('FROZEN_AUX_SUBJECT_DRIFT')
  shutil.copy2(path,dest);before[str(dest.relative_to(target))]=sha(root/'python'/path.name)if(root/'python'/path.name).exists()else None
 catalog=subjects['catalog'];catalog_source=root/catalog['source']
 if sha(catalog_source)!=catalog['sha256']:raise ValueError('EXACT_OUTPUT_CATALOG_DRIFT')
 catalog_target=target/catalog['target'];catalog_target.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(catalog_source,catalog_target)
 controller=target/'python/controller.py';text=controller.read_text();spec=__import__('importlib.util',fromlist=['spec_from_file_location']);module_spec=spec.spec_from_file_location('exact_confirmation_hunk',H/'promotion.py');module=spec.module_from_spec(module_spec);module_spec.loader.exec_module(module)
 if text.count(module.OLD)!=1:raise ValueError('AUX_CONTROLLER_CONFIRMATION_SEAM_DRIFT')
 controller.write_text(text.replace(module.OLD,module.NEW))
 campaign=target/'python/campaign.py';text=campaign.read_text();needle='    command = args.command\n'
 if text.count(needle)!=1:raise ValueError('AUX_CAMPAIGN_DISPATCH_SEAM')
 text=text.replace(needle,needle+"    if command in ('model-freeze4','model-report4','model-replay4'):\n        from model_production_adapter.operations_hook import execute\n        return execute(args, root, config, directory, require_gate, verify_sources)\n")
 text=text.replace("'status', 'render-journal'])","'status', 'render-journal', 'model-freeze4', 'model-report4', 'model-replay4'])")
 text=text.replace("    parser.add_argument('--auxiliary-role-manifest', type=Path)","    parser.add_argument('--auxiliary-role-manifest', type=Path)\n    parser.add_argument('--aux-model-input-manifest', type=Path)")
 text=text.replace("else args.command\n        if gate_path","else {'model-freeze4':'freeze','model-report4':'report','model-replay4':'model-replay4'}.get(args.command,args.command)\n        if gate_path")
 text=text.replace("unconditionally_gated = ('prepare',","unconditionally_gated = ('model-freeze4','model-report4','model-replay4','prepare',")
 text=text.replace("'validation', 'sources',","'validation', 'model-inputs', 'sources',")
 campaign.write_text(text)

 for relative in INSTALL_FILES:
  dest=target/'python/model_production_adapter'/relative;dest.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(H/relative,dest)
 for path in (H/'runtime/legacy').rglob('*'):
  if path.is_file()and '__pycache__'not in path.parts:
   dest=target/'python/model_production_adapter/runtime/legacy'/path.relative_to(H/'runtime/legacy');dest.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(path,dest)
 (target/'python/model_production_adapter/__init__.py').write_text('"""Qualified offline modeling; no implicit cloud invocation."""\n')
 # Exact installed model paths, no wildcard/path-prefix exemption.
 package_paths=sorted(str(p.relative_to(target))for p in (target/'python/model_production_adapter').rglob('*')if p.is_file());auditor=target/'python/archive_auditor_session.py';text=auditor.read_text();marker='    delta = receipt.get("controller_only_changed_paths")'
 if text.count(marker)!=1:raise ValueError('AUX_SOURCE_DELTA_SEAM_DRIFT')
 text=text.replace(marker,'    allowed_controller_paths.update('+repr(package_paths)+')\n'+marker);auditor.write_text(text)
 # Renew inherited scientific adapter against all final overridden original subjects.
 pins=json.loads((H/'runtime/adapter-pins.json').read_bytes())
 for relative in list(pins):
  proposed=target/relative
  if proposed.is_file():pins[relative]=sha(proposed)
 # Do not introduce a receipt/manifest/pins self-cycle. New model source is bound
 # independently by the full source inventory and bundle implementation pins.
 (target/'python/model_production_adapter/runtime/adapter-pins.json').write_text(json.dumps(pins,indent=2,sort_keys=True)+'\n')
 issuer=json.loads((H/'issuer-pins.json').read_bytes())
 for relative in list(issuer):
  proposed=target/relative
  if proposed.is_file():issuer[relative]=sha(proposed)
 (target/'python/model_production_adapter/issuer-pins.json').write_text(json.dumps(issuer,indent=2,sort_keys=True)+'\n')
 rows=[]
 for path in sorted(target.rglob('*')):
  if not path.is_file():continue
  relative=str(path.relative_to(target));original=root/relative;before_sha=sha(original)if original.is_file()else None;rows.append({'path':relative,'previous_sha256':before_sha,'candidate_sha256':sha(path),'bytes':path.stat().st_size})
  if path.suffix=='.py':ast.parse(path.read_text())
  old=original.read_text()if original.is_file()else '';diff=''.join(difflib.unified_diff(old.splitlines(True),path.read_text().splitlines(True),fromfile='a/'+relative,tofile='b/'+relative));dest=output/'diffs'/(relative+'.diff');dest.parent.mkdir(parents=True,exist_ok=True);dest.write_text(diff)
 # Native signature policy is deliberately the existing exact auxiliary exception.
 namespace={'Path':Path,'digest':sha};tree=ast.parse((target/'python/campaign.py').read_text());function=next(n for n in tree.body if isinstance(n,ast.FunctionDef)and n.name=='requires_worker_rebuild');exec(compile(ast.Module(body=[function],type_ignores=[]),'unchanged-aux-native-policy','exec'),namespace)
 if any(namespace['requires_worker_rebuild'](target,target/row['path'])for row in rows):raise ValueError('MODEL_PROPOSAL_ADDS_NATIVE_INPUT')
 result={'status':'COMBINED_PROPOSAL_NOT_INSTALLED_OR_ADMITTED','subjects':rows,'auxiliary_subjects_sha256':sha(source.parent/'source-subjects.json'),'aux_controller_base_sha256':sha(source/'controller.py'),'merged_controller_sha256':sha(controller),'exact_model_paths':package_paths,'protocol_active_config_added':False,'native_input_signature_changed_by_model_delta':False,'existing_exact_output_catalog_exemption_preserved':True,'runtime_adapter_pins_renewed_against_combined_overrides':True,'source_compatibility_receipt_issued':False,'gates_or_budgets_changed':False,'remaining':['source closure and byte inventory under settled root','full compatibility preparer with exact output catalog and old40 readiness','postfreeze canonical proof/qualification/wrapper renewal','model-input authority/sidecar generation and closure before actual model phase']};(output/'combined-source.pending.json').write_text(json.dumps(result,indent=2,sort_keys=True)+'\n');return result
