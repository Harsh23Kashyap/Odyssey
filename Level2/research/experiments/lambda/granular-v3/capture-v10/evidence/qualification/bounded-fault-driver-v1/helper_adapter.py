"""Pin V8; extend only the exact child-operation tuple for faults-only use."""
import pathlib,hashlib,importlib.util,inspect
from fault_contract import need
PATH='evidence/qualification/partial-audit-continuation-v1/bounded-readiness-driver-v8/run_bounded_readiness.py'
SHA='99bb82e4b27ed66e476536cf2f9792d7cf19d799eec33eb09c7e970fa11d62ae'
def load(root):
 p=pathlib.Path(root)/PATH;need(p.is_file()and not p.is_symlink()and hashlib.sha256(p.read_bytes()).hexdigest()==SHA,'V8_HELPER_CHANGED')
 spec=importlib.util.spec_from_file_location('fault_private_v8_helper',p);m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
 source=inspect.getsource(m.attribute_command_actions);old='("readiness", "stress", "render-journal")';need(source.count(old)==1,'FAULT_ADAPTER_SEAM_CHANGED')
 namespace=dict(m.__dict__);exec(compile(source.replace(old,'("faults",)',1),str(p)+'#faults-only', 'exec'),namespace)
 adapted=namespace['attribute_command_actions'];original=m.attribute_command_actions
 def only_faults(root,stdout,target_rel,args,*rest,**kw):
  need(target_rel=='python/campaign.py'and args==['--root',str(pathlib.Path(root).resolve()),'faults','--limit','1'],'FAULT_ADAPTER_ARGV_SCOPE')
  return adapted(root,stdout,target_rel,args,*rest,**kw)
 m.attribute_command_actions=only_faults
 return m
