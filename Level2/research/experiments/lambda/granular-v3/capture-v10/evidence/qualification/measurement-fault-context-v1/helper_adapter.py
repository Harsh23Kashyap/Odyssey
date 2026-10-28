"""Exact current context fault adapter; no generic phase widening."""
import hashlib,importlib.util,pathlib
from fault_contract import need
HERE=pathlib.Path(__file__).resolve().parent
SHA='4f37dc540fab469b6640f4cb55bc11c868126a368b3e21dfe8caa295de8bbe93'
def load(root):
 p=HERE/'fault_adapter.py';need(p.is_file()and not p.is_symlink()and hashlib.sha256(p.read_bytes()).hexdigest()==SHA,'FAULT_CURRENT_HELPER_CHANGED')
 spec=importlib.util.spec_from_file_location('fault_current_context_helper',p);m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
 original=m.attribute_command_actions
 def only_faults(root,stdout,target_rel,args,*rest,**kw):
  need(target_rel=='python/campaign.py'and args==['--root',str(pathlib.Path(root).resolve()),'faults','--limit','1'],'FAULT_ADAPTER_ARGV_SCOPE')
  return original(root,stdout,target_rel,args,*rest,**kw)
 m.attribute_command_actions=only_faults;return m
