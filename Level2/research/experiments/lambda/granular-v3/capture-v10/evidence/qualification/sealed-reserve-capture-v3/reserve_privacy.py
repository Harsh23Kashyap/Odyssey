"""Owned reserve machine events retain original clocks privately, never as zero."""
from pathlib import Path
import contextlib,hashlib,json,time,types,os
from unittest.mock import patch
ADMISSION='evidence/qualification/in-region-archive-auditor-v1/deploy-stage-v1/admission.py'
def need(x,c):
 if not x:raise ValueError(c)
def raw(x):return (json.dumps(x,sort_keys=True,separators=(',',':'),allow_nan=False)+'\n').encode()
def sha(x):return hashlib.sha256(x).hexdigest()
def keep(target,data):
 target.parent.mkdir(parents=True,exist_ok=True)
 if target.exists():need(target.read_bytes()==data,'PRIVATE_ORIGINAL_CONFLICT');return
 with target.open('xb') as f:f.write(data);f.flush();os.fsync(f.fileno())
def append(target,value):
 target.parent.mkdir(parents=True,exist_ok=True)
 with target.open('ab') as f:f.write(raw(value));f.flush();os.fsync(f.fileno())

@contextlib.contextmanager
def installed(root,private,audit,controller):
 import archive,actions
 atomic=actions.atomic_create_json
 native_access=archive._reserve_access
 native_append=actions.append_jsonl
 original_append=controller.append_jsonl if hasattr(controller,'append_jsonl') else actions.append_jsonl
 def safe_access(audit_root,target,mode,status,source_root=None,**details):
  need(mode=='INTEGRITY_ONLY','RESERVE_OUTCOME_ACCESS_FORBIDDEN')
  originals=[]
  def capture(destination,value):
   need(Path(destination)==Path(audit_root)/'evidence/access-audit/reserve-access.jsonl','UNEXPECTED_NATIVE_ACCESS_DESTINATION')
   append(private/'native-access-originals.jsonl',value);originals.append(value)
  with patch.object(actions,'append_jsonl',capture):native_access(audit_root,target,mode,status,source_root=source_root,**details)
  need(len(originals)==1,'NATIVE_ACCESS_EVENT_MISSING')
  audit({'status':'ALLOWED' if status=='ALLOWED' else 'FAIL','mode':'INTEGRITY_ONLY','path_sha256':sha(str(target).encode()),'original_sha256':sha(raw(originals[0])),'consumes_independence':False})
 def safe_action(target,value):
  target=Path(target);parts=target.relative_to(root).parts if target.is_relative_to(root) else ()
  owned=(len(parts)==4 and parts[:2]==('evidence','actions') and parts[3] in ('started.json','terminal.json') and (value.get('operation')=='reserve' or '--block' in value.get('argv',[]) and 'reserve' in value.get('argv',[])))
  if owned:
   data=raw(value);copy=private/'inner-action-originals'/parts[2]/parts[3];keep(copy,data)
   value={k:v for k,v in value.items() if k not in ('started_utc_ns','completed_utc_ns','elapsed_ns')}
   value['sealed_original']={'path':str(copy.relative_to(root)),'sha256':sha(data)}
  return atomic(target,value)
 def safe_append(target,value):
  if Path(target)==root/'evidence/access-audit/related-reserve-count-access.jsonl':
   append(private/'related-count-originals.jsonl',value);value={'mode':'INTEGRITY_COUNTS_ONLY','status':'ALLOWED','original_sha256':sha(raw(value)),'consumes_independence':False}
  return original_append(target,value)
 with patch.object(archive,'_reserve_access',safe_access),patch.object(actions,'atomic_create_json',safe_action),patch.object(controller,'append_jsonl',safe_append,create=True):yield

def wrap_terminal(callback,root,private):
 closure=dict(zip(callback.__code__.co_freevars,(cell.cell_contents for cell in (callback.__closure__ or ()))))
 module=closure.get('admission_module');need(module is not None and Path(module.__file__).resolve()==root/ADMISSION and Path(module.ROOT).resolve()==root,'TERMINAL_ADMISSION_MODULE_ORIGIN')
 canonical=module.canonical
 def sealed_callback(sid,status,evidence):
  safe_rows=[]
  def sealed_canonical(value):
   if isinstance(value,dict) and value.get('record_type') in ('OUTCOME','RESOLUTION') and value.get('block')=='analysis' and value.get('attempt_id')==sid:
    original=canonical(value)+b'\n';copy=private/'session-terminal-originals'/(sid+'.json');keep(copy,original)
    value={k:v for k,v in value.items() if k!='terminal_utc_ns'};value['sealed_original']={'path':str(copy.relative_to(root)),'sha256':sha(original)};safe_rows.append(value)
   return canonical(value)
  with patch.object(module,'canonical',sealed_canonical):result=callback(sid,status,evidence)
  if isinstance(result,dict) and result.get('record') is not None and safe_rows:result=dict(result,record=safe_rows[-1])
  return result
 return sealed_callback
