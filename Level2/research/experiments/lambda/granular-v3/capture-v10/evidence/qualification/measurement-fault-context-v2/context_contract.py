"""Reuse the reviewed no-reserve budget function with exact local module origins."""
from pathlib import Path
import hashlib,importlib.util,sys
HERE=Path(__file__).resolve().parent
PINS={'budget_adapter.py':'5b46860d7b3eae542f2c5d93b35cdc4a4cea38f81771de2d6588c704d1c2b4e1','fault_contract.py':'df1748ed512445a432ebb27399e9f991b4d61a93047706f9a5911901d4c15706'}
def need(v,c):
 if not v:raise RuntimeError(c)
def budget(controller):
 old=sys.path[:]
 try:
  for n,h in PINS.items():
   p=HERE/n;need(not p.is_symlink()and hashlib.sha256(p.read_bytes()).hexdigest()==h,'NO_RESERVE_BUDGET_SOURCE_CHANGED')
  existing=sys.modules.get('fault_contract');need(existing is None or Path(existing.__file__).resolve()==HERE/'fault_contract.py','FOREIGN_FAULT_CONTRACT')
  sys.path.insert(0,str(HERE));spec=importlib.util.spec_from_file_location('current_context_budget',HERE/'budget_adapter.py');m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m);return m.load(controller)
 finally:sys.path[:]=old
class ControllerView:
 def __init__(self,original,counter):self.original,self.counter=original,counter
 def __getattr__(self,name):return getattr(self.original,name)
 def shared_budget_summary(self,root,cfg):return self.counter(root,cfg)
