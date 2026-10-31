"""Local evidence issuer. Does not install source, issue gates or call AWS."""
import argparse
import ast
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import sys

BASE='evidence/qualification/'
ADAPTER=BASE+'calibration-epoch-controller-candidate-v4/epoch_candidate.py'
ADAPTER_SHA='e60ea10eec2ae14857a672ef918b2d42b53de09c3efa6309315234d28e1960b1'

def need(ok,code):
    if not ok:raise ValueError(code)

def regular(root,relative):
    root=Path(root).resolve();rel=Path(relative)
    need(not rel.is_absolute() and '..' not in rel.parts,'RELATIVE_PATH_REQUIRED')
    need(not any('reserve' in p.lower() or 'confirmation' in p.lower() for p in rel.parts),'PROTECTED_PATH')
    target=root
    for part in rel.parts:
        target=target/part;need(not target.is_symlink(),'SYMLINK')
    return target

def ref(root,path):
    p=regular(root,path);raw=p.read_bytes()
    return {'path':str(p.relative_to(Path(root).resolve())),'bytes':len(raw),'sha256':hashlib.sha256(raw).hexdigest()}

def exclusive_json(root,path,value):
    p=regular(root,path);p.parent.mkdir(parents=True,exist_ok=True)
    raw=(json.dumps(value,sort_keys=True,indent=2,allow_nan=False)+'\n').encode()
    # Never overwrite, including identical reruns. Inspect existing artifact explicitly.
    with p.open('xb') as stream:stream.write(raw);stream.flush();os.fsync(stream.fileno())
    fd=os.open(p.parent,os.O_RDONLY)
    try:os.fsync(fd)
    finally:os.close(fd)
    return ref(root,path)

def load_module(root,path,sha):
    actual=ref(root,path);need(actual['sha256']==sha,'SOURCE_HASH_CHANGED')
    spec=importlib.util.spec_from_file_location('epoch_issuer_dependency_'+sha[:12],regular(root,path));module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module);return module

def make_policy(root,previous_index,previous_freeze,previous_build):
    refs={}
    def add(path):refs[path]=ref(root,path)
    paths=[str(Path(__file__).resolve().relative_to(Path(root).resolve())),ADAPTER,BASE+'calibration-epoch-controller-candidate-v4/historical-source-map.json',BASE+'calibration-epoch-controller-candidate-v3/historical-source-map.json',
       BASE+'calibration-epoch-controller-candidate-v3/original-controller.py',BASE+'calibration-epoch-controller-candidate-v3/original-config.json',
       BASE+'calibration-prefix-native-review-v1/run_cell_prefix_binding.py',BASE+'calibration-prefix-native-review-v1/native-binder-historical-all-v2/terminal.json',
       BASE+'calibration-prefix-native-review-v1/actual-cell-prefix-bindings-v1.json',BASE+'calibration-cell-prefix-binding-v1/cell_prefix_binding.py',
       BASE+'calibration-native-proof-binder-v2/binder.py',BASE+'calibration-native-proof-binder-v2/source-identities.json',
       BASE+'measurement-context32-cap9-v4/cap_policy.py',BASE+'calibration-r4-recovery-v1/owner-decision.approved.json',previous_index,previous_freeze,previous_build]
    for path in paths:add(path)
    need(refs[ADAPTER]['sha256']==ADAPTER_SHA,'ADAPTER_CHANGED')
    binding=json.loads(regular(root,BASE+'calibration-prefix-native-review-v1/actual-cell-prefix-bindings-v1.json').read_bytes())
    for r in binding['proof_refs']:
        add(r['path']);need(refs[r['path']]==r,'PROOF_CHANGED')
    first=json.loads(regular(root,binding['proof_refs'][0]['path']).read_bytes())
    for pair in first['historical_snapshot_provenance']:add(pair['snapshot_ref']['path'])
    tree=ast.parse(regular(root,BASE+'measurement-context32-cap9-v4/cap_policy.py').read_bytes())
    recovery=next(ast.literal_eval(n.value) for n in tree.body if isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id=='RECOVERY_REFS' for t in n.targets))
    for path,sha in recovery.items():add(path);need(refs[path]['sha256']==sha,'RECOVERY_CHANGED')
    old=json.loads(regular(root,previous_freeze).read_bytes())
    for r in old['artifacts']:
        if r['path']=='python/archive_auditor_binding.json':continue
        add(r['archived_path']);need(refs[r['archived_path']]['sha256']==r['sha256'],'PREVIOUS_SOURCE_CHANGED')
    return {'schema_version':1,'block':'calibration','adapter_ref':refs[ADAPTER],
       'historical_source_refs':[refs[k] for k in sorted(refs)],
       'original_binding_ref':refs[BASE+'calibration-prefix-native-review-v1/actual-cell-prefix-bindings-v1.json'],
       'previous_generation_index_ref':refs[previous_index],'previous_source_freeze_ref':refs[previous_freeze],
       'previous_build_manifest_ref':refs[previous_build]}

def current_generation(root):
    from controller import build_artifact_path
    from deployment_generation import resolve_generation
    from campaign import configuration
    config=configuration(root)
    gen=resolve_generation(root,config,build_artifact_path(root,'worker_package_path','worker.zip'),build_artifact_path(root,'telemetry_layer_path','telemetry-layer.zip'))
    return config,gen

def admission(root,args):
    return load_module(root,args.admission_source,args.admission_sha256)

def generation_fields(gen):
    return {k:getattr(gen,k) for k in ('source_freeze_sha256','build_manifest_sha256','worker_package_sha256','telemetry_layer_sha256','function_prefix')}

def creation_intent(root,args,write):
    from archive import verify_sources
    from campaign import require_gate
    config,gen=current_generation(root);a=admission(root,args);p=a.policy(root)
    need(verify_sources(root)==gen.source_freeze_sha256,'SOURCE_FREEZE_CHANGED')
    for gate in ('verify-local','freeze-source','build'):require_gate(root,gate)
    a.source_paths(root);equiv=a.verify_native_input_equivalence(root,p,gen)
    old=json.loads(a.read(root,p['previous_generation_index_ref']))
    original=a.adapter(root,p);original.load_binding(root,p['original_binding_ref'])
    names=[gen.function_prefix+'-m'+str(m) for m in config['matrix']['memory_mb']]
    value={'schema_version':1,'block':'calibration','source_freeze_sha256':gen.source_freeze_sha256,
       'build_manifest_sha256':gen.build_manifest_sha256,'worker_package_sha256':gen.worker_package_sha256,
       'telemetry_layer_sha256':gen.telemetry_layer_sha256,'function_names':names,'native_input_equivalence':equiv}
    original.validate_creation_intent(value,frozen_source=gen.source_freeze_sha256,frozen_build=gen.build_manifest_sha256,expected_functions=names,previous_functions=[r['function_name'] for r in old['functions']])
    if write:
        output=exclusive_json(root,str((gen.directory/'creation-intent.json').relative_to(root)),value)
        a.validate_creation_source(root,config,gen)
        return {'status':'CREATION_INTENT_ISSUED','invoke_allowed':False,'output':output}
    return {'status':'READ_ONLY_CREATION_PREFLIGHT','invoke_allowed':False,'generation':generation_fields(gen),'native_input_equivalence':equiv}

def equivalence(root,args,write):
    from actions import run_action
    from deployment_generation import load_generation_index,generation_index_path
    from campaign import require_gate
    config,gen=current_generation(root);a=admission(root,args);p=a.policy(root)
    a.validate_creation_source(root,config,gen)
    for gate in ('deploy','readiness','stress'):require_gate(root,gate)
    index=load_generation_index(gen,config)
    inputs=[regular(root,'evidence/source/freeze.json'),regular(root,'evidence/build/manifest.json'),generation_index_path(gen)]
    inputs.extend(regular(root,p[k]['path']) for k in ('previous_source_freeze_ref','previous_build_manifest_ref','previous_generation_index_ref'))
    result={'status':'PASS','generation':generation_fields(gen),'worker_package_sha256':gen.worker_package_sha256,
       'telemetry_layer_sha256':gen.telemetry_layer_sha256,'native_input_equivalence':a.verify_native_input_equivalence(root,p,gen),
       'scope':'Exact archived/current worker-source maps and runtime package bytes; not proof original allocation fault is fixed.'}
    if not write:return {'status':'READ_ONLY_EQUIVALENCE_PREFLIGHT','invoke_allowed':False,'evidence':result}
    path=gen.directory/'native-equivalence.json'
    need(not path.exists(),'EQUIVALENCE_ALREADY_EXISTS')
    def action(_directory):
        # Recompute after STARTED rather than turning preflight into successful evidence.
        a.validate_creation_source(root,config,gen)
        actual=dict(result,native_input_equivalence=a.verify_native_input_equivalence(root,p,gen))
        exclusive_json(root,str(path.relative_to(root)),actual)
        return dict(actual,artifact_paths=[path])
    terminal=run_action(root,'calibration-epoch-native-equivalence',sys.argv,action,inputs=inputs,
       why='Recompute native source/artifact equivalence from actual frozen bytes for a separately qualified fresh calibration generation.')
    need(terminal['status']=='SUCCEEDED','EQUIVALENCE_ACTION_FAILED')
    return {'status':'NATIVE_EQUIVALENCE_ISSUED','invoke_allowed':False,'equivalence_ref':ref(root,str(path.relative_to(root))),
       'action_ref':ref(root,'evidence/actions/'+terminal['action_id']+'/terminal.json')}

def epoch_manifest(root,args,write):
    from deployment_generation import load_generation_index,generation_index_path
    from campaign import require_gate
    config,gen=current_generation(root);a=admission(root,args)
    a.validate_creation_source(root,config,gen)
    for gate in ('deploy','readiness','stress'):require_gate(root,gate)
    load_generation_index(gen,config)
    action_ref=ref(root,args.equivalence_action);terminal=json.loads(regular(root,args.equivalence_action).read_bytes())
    eq_ref=ref(root,str((gen.directory/'native-equivalence.json').relative_to(root)))
    eq=json.loads(regular(root,eq_ref['path']).read_bytes())
    need(terminal.get('status')=='SUCCEEDED' and terminal.get('operation')=='calibration-epoch-native-equivalence' and terminal.get('result')==eq,'ACTUAL_EQUIVALENCE_ACTION_REQUIRED')
    need(eq['generation']==generation_fields(gen),'EQUIVALENCE_GENERATION_CHANGED')
    value={'schema_version':1,'block':'calibration','status':'REVIEWED_CALIBRATION_EPOCH_ADMITTED',
      'generation':generation_fields(gen),'deployment_index_ref':ref(root,str(generation_index_path(gen).relative_to(root))),
      'native_equivalence_ref':eq_ref,'native_equivalence_action_ref':action_ref,
      'config_ref':ref(root,'config/campaign.json'),'source_freeze_ref':ref(root,'evidence/source/freeze.json'),
      'build_manifest_ref':ref(root,'evidence/build/manifest.json')}
    a.validate_equivalence_action(root,value,eq)
    # This issuer never substitutes a synthetic success receipt for native action evidence.
    from controller import read_records,ledger_path
    records=read_records(ledger_path(root,'calibration'))
    order=json.loads(regular(root,'evidence/orders/calibration.json').read_bytes())
    preview=a.validate_epoch_document(root,config,order,records,gen,value)
    if not write:return {'status':'READ_ONLY_EPOCH_PREFLIGHT_FULLY_VALIDATED','invoke_allowed':False,'manifest':value,'carried_cells':len(preview.carried),'charged_dispatches':len(preview.charged)}
    output=exclusive_json(root,str((gen.directory/'calibration-epoch.json').relative_to(root)),value)
    view=a.load_admitted_epoch(root,config,order,records,generation=gen)
    return {'status':'EPOCH_ISSUED_AND_REVALIDATED','output':output,'carried_cells':len(view.carried),'charged_dispatches':len(view.charged),'invoke_allowed':False,'note':'Normal campaign command, locked budget check and fresh per-dispatch admission remain mandatory.'}

def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command',choices=['policy','creation-intent','native-equivalence','epoch'])
    parser.add_argument('--root',type=Path,required=True)
    parser.add_argument('--write',action='store_true',help='Explicit exclusive issuance; default is read-only preflight.')
    parser.add_argument('--output');parser.add_argument('--previous-index');parser.add_argument('--previous-freeze');parser.add_argument('--previous-build')
    parser.add_argument('--admission-source');parser.add_argument('--admission-sha256');parser.add_argument('--equivalence-action')
    args=parser.parse_args(argv);root=args.root.resolve(strict=True)
    sys.path.insert(0,str(root/'python'))
    if args.command=='policy':
        need(all((args.previous_index,args.previous_freeze,args.previous_build)),'PREVIOUS_IDENTITIES_REQUIRED')
        value=make_policy(root,args.previous_index,args.previous_freeze,args.previous_build)
        if args.write:
            need(bool(args.output) and args.output!='python/calibration_epoch_binding.json','CANDIDATE_OUTPUT_REQUIRED_NO_ACTIVE_INSTALL')
            result={'status':'STATIC_POLICY_CANDIDATE_ISSUED','output':exclusive_json(root,args.output,value)}
        else:result={'status':'READ_ONLY_POLICY_PREFLIGHT','source_refs':len(value['historical_source_refs']),'invoke_allowed':False}
    else:
        need(bool(args.admission_source) and bool(args.admission_sha256),'REVIEWED_ADMISSION_SOURCE_REQUIRED')
        functions={'creation-intent':creation_intent,'native-equivalence':equivalence,'epoch':epoch_manifest}
        result=functions[args.command](root,args,args.write)
    print(json.dumps(result,sort_keys=True));return result
if __name__=='__main__':main()
