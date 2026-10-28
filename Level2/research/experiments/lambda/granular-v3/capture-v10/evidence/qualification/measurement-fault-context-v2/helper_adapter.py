"""Exact current context fault adapter; no generic phase widening."""
import hashlib,importlib.util,pathlib
from fault_contract import need
HERE=pathlib.Path(__file__).resolve().parent
SHA='90a0c789dbf6c8813dc2d594fbc7848cd09a8d7a4eaa505e016daa4b18fb7854'
def load(root):
 p=HERE/'fault_adapter.py';need(p.is_file()and not p.is_symlink()and hashlib.sha256(p.read_bytes()).hexdigest()==SHA,'FAULT_CURRENT_HELPER_CHANGED')
 spec=importlib.util.spec_from_file_location('fault_current_context_helper',p);m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
 original=m.attribute_command_actions
 def only_faults(root,stdout,target_rel,args,*rest,**kw):
  need(target_rel=='python/campaign.py'and args==['--root',str(pathlib.Path(root).resolve()),'faults','--limit','1'],'FAULT_ADAPTER_ARGV_SCOPE')
  return original(root,stdout,target_rel,args,*rest,**kw)
 m.attribute_command_actions=only_faults;return m
