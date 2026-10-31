"""Read-only actual18c execution metadata validation; no descriptor generation."""
import importlib.util,json,hashlib
from pathlib import Path
R=Path(__file__).resolve().parents[3];Q=R/'evidence/qualification';p=Q/'granular-projection-descriptor-verifier-v1/verify_descriptor.py';s=importlib.util.spec_from_file_location('recorded_execution_verifier',p);m=importlib.util.module_from_spec(s);s.loader.exec_module(m)
base,inventory=m.load_base(R);path=R/'evidence/actions/18c386cb3540494db22e4067e137e9da/terminal.json';raw=path.read_bytes();ref={'path':str(path.relative_to(R)),'bytes':len(raw),'sha256':hashlib.sha256(raw).hexdigest()};terminal,provenance=m.execution_records(R,ref,base,inventory)
assert terminal['status']=='SUCCEEDED'and terminal['exit_code']==0
for output in terminal['outputs']:base.checked(R,output)
print('ACTUAL18C_EXECUTION_RECORDS_LOGS_4ORIGINALINPUTS_3OUTPUTS_VERIFIED_NO_DESCRIPTOR',json.dumps({'recorded_interpreter':provenance['recorded_interpreter'],'recorded_interpreter_exists_now':provenance['recorded_interpreter_exists_now'],'terminal_ref':ref},sort_keys=True))
