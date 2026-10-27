"""Read-only final transport code/context verification; never constructs a driver."""
from pathlib import Path
import importlib.util,json,sys,types
HERE=Path(__file__).resolve().parent;ROOT=HERE.parents[2];sys.path.insert(0,str(ROOT/'python'))
import controller
for name in ('stress_adapter','measurement_adapter'):
 spec=importlib.util.spec_from_file_location('verify_v15_'+name,HERE/(name+'.py'));module=importlib.util.module_from_spec(spec);sys.modules[spec.name]=module;spec.loader.exec_module(module)
 owner=types.SimpleNamespace(root=ROOT,qualification_sha=module.QUALIFICATION_SHA256,controller=controller)
 module.SupervisedReadinessDriver._verify_code_pins(owner)
print(json.dumps({'status':'ACTUAL_V15R2_BOTH_HELPER_CODE_PINS_VERIFIED','canonical_sha256':module.QUALIFICATION_SHA256,'aws_calls':0,'baseline_activated':False}))
