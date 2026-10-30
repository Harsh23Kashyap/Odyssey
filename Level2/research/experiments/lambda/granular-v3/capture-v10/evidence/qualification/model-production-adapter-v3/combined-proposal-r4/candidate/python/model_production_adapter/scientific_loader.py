"""Load exact local scientific source bytes with private transitive imports."""
import builtins,hashlib,json,types
from pathlib import Path
H=Path(__file__).resolve().parent
class Closure:
 def __init__(self):
  self.base=H/'runtime/legacy';self.manifest=json.loads((self.base/'closure.json').read_bytes());self.cache={};self.manifest_sha256=hashlib.sha256((self.base/'closure.json').read_bytes()).hexdigest();self.verify()
 def verify(self):
  if hashlib.sha256((self.base/'closure.json').read_bytes()).hexdigest()!=self.manifest_sha256:raise ValueError('SCIENTIFIC_CLOSURE_MANIFEST_CHANGED')
  for item in [*self.manifest['modules'].values(),*self.manifest['provenance_only'].values()]:
   path=self.base/item['path']
   if not path.is_file()or path.is_symlink()or hashlib.sha256(path.read_bytes()).hexdigest()!=item['sha256']:raise ValueError('SCIENTIFIC_SOURCE_BYTES_CHANGED:'+item['path'])
 def importing(self,name,globals=None,locals=None,fromlist=(),level=0):
  if level==0 and name in self.manifest['modules']:return self.load(name)
  return builtins.__import__(name,globals,locals,fromlist,level)
 def load(self,name):
  self.verify()
  if name in self.cache:return self.cache[name]
  item=self.manifest['modules'][name];path=self.base/item['path'];module=types.ModuleType('_closed_science_'+name);module.__file__=str(path);module.__package__='';module.__dict__['__builtins__']={**vars(builtins),'__import__':self.importing};self.cache[name]=module;exec(compile(path.read_bytes(),str(path),'exec'),module.__dict__);return module

def load(root=None):
 closure=Closure();legacy=closure.load('legacy_science');legacy._private_loader=closure;legacy._scientific_source_closure_sha256=hashlib.sha256((closure.base/'closure.json').read_bytes()).hexdigest();return legacy
