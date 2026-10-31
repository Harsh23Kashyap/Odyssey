import json,os,sys,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
import authority as a
from archive import freeze_sources
ROOT=Path(__file__).resolve().parents[3]
class Authority(unittest.TestCase):
 def fixture(self,root):
  (root/'python').mkdir();(root/'config').mkdir();(root/'src').mkdir();(root/'config/campaign.json').write_text('{"campaign_id":"synthetic"}');(root/'fixture-scope.json').write_text('{"scope":"SYNTHETIC_OPERATION_AUTHORITY_ONLY"}');(root/'config/small.json').write_bytes(b'fixed');(root/'config/frozen.json').write_bytes(b'frozen');(root/'src/native.rs').write_text('// frozen worker build input only')
  (root/'python/rust_debug.py').write_bytes((ROOT/'python/rust_debug.py').read_bytes());(root/'python/lazy.py').write_text('VALUE="verified-lazy"\n');(root/'python/app.py').write_text("import rust_debug\nCONST={'value':3}\ndef run():return read_data('fresh').decode()+':'+rust_debug.NORMALIZATION_VERSION\ndef lazy():\n import lazy\n return lazy.VALUE\ndef frozen():return read_data('frozen')\ndef default(v='original'):return v\nclosed=(lambda v:lambda:v)('original')\n")
  freeze_sources(root);return {'app':'python/app.py','lazy':'python/lazy.py','rust_debug':'python/rust_debug.py'},{'fresh':{'path':'config/small.json','mode':'FRESH_BODY'},'frozen':{'path':'config/frozen.json','mode':'FROZEN_BYTES'}},{'app':['run','lazy','frozen','default','closed']}
 def enter(self,root,args,limit=4):return a.isolated_operation(root,'synthetic-bounded',limit,*args,initial=('app',))
 def test_actual_project_capsule_lazy_and_immutable_data(self):
  with tempfile.TemporaryDirectory()as t:
   root=Path(t).resolve();args=self.fixture(root)
   with self.enter(root,args)as token:
    self.assertIn('fixed:',token.call('synthetic-bounded','app','run'));self.assertEqual(token.call('synthetic-bounded','app','lazy'),'verified-lazy');(root/'config/frozen.json').write_text('unused draft');self.assertEqual(token.call('synthetic-bounded','app','frozen'),b'frozen');self.assertFalse(token.describe()['dynamic_admission_integrated'])
 def test_real_native_lock_one_activation_and_release(self):
  with tempfile.TemporaryDirectory()as t:
   root=Path(t).resolve();args=self.fixture(root)
   with self.enter(root,args)as token:
    with self.assertRaisesRegex(RuntimeError,'ANOTHER_OPERATION'):
     with a.campaign_lock(root):pass
   with self.assertRaisesRegex(ValueError,'PROCESS_OR_RELEASED'):token.call('synthetic-bounded','app','run')
 def test_cross_operation_pid_limit_opaque_constructor(self):
  with tempfile.TemporaryDirectory()as t:
   root=Path(t).resolve();args=self.fixture(root)
   with self.enter(root,args,limit=1)as token:
    with self.assertRaisesRegex(ValueError,'CROSS_OPERATION'):token.call('different','app','run')
    with patch.object(a.os,'getpid',return_value=token._pid+1),self.assertRaisesRegex(ValueError,'PROCESS_OR_RELEASED'):token.describe()
    token.call('synthetic-bounded','app','run')
    with self.assertRaisesRegex(ValueError,'EXHAUSTED'):token.call('synthetic-bounded','app','run')
   with self.assertRaisesRegex(ValueError,'OPAQUE'):a.Authority(object(),root,'x',1,{}, {},{},())
 def test_live_small_body_mutation_and_symlink_refuse(self):
  for mode in ('body','symlink'):
   with self.subTest(mode=mode),tempfile.TemporaryDirectory()as t:
    root=Path(t).resolve();args=self.fixture(root)
    with self.enter(root,args)as token:
     path=root/'config/small.json'
     if mode=='body':path.write_bytes(b'other')
     else:path.unlink();path.symlink_to(root/'config/frozen.json')
     with self.assertRaisesRegex(ValueError,'BODY_CHANGED|SYMLINK'):token.call('synthetic-bounded','app','run')
 def test_lazy_archived_body_mutation_and_unknown_import_refuse(self):
  with tempfile.TemporaryDirectory()as t:
   root=Path(t).resolve();args=self.fixture(root)
   with self.enter(root,args)as token:
    ref=token._sources['python/lazy.py'];(root/ref['path']).write_bytes(b'VALUE="tampered"\n')
    with self.assertRaisesRegex(ValueError,'BODY_CHANGED'):token.call('synthetic-bounded','app','lazy')
    with self.assertRaisesRegex(ValueError,'UNDECLARED_IMPORT'):token._import('os')
 def test_unused_native_draft_not_adopted_next_activation_fails(self):
  with tempfile.TemporaryDirectory()as t:
   root=Path(t).resolve();args=self.fixture(root)
   with self.enter(root,args)as token:
    (root/'src/native.rs').write_text('// different unused draft');(root/'python/app.py').write_text('raise RuntimeError("new unverified code")');self.assertIn('fixed:',token.call('synthetic-bounded','app','run'))
   with self.assertRaisesRegex(ValueError,'FROZEN_SOURCE_CHANGED'):
    with self.enter(root,args):pass
 def test_code_global_alias_path_tamper_refuse(self):
  for mode in ('code','global','alias','path','default','closure','stdlib'):
   with self.subTest(mode=mode),tempfile.TemporaryDirectory()as t:
    root=Path(t).resolve();args=self.fixture(root)
    with self.enter(root,args)as token:
     if mode=='code':token._loaded['app'].run.__code__=(lambda:'bad').__code__
     elif mode=='global':token._loaded['app'].CONST['value']=4
     elif mode=='default':token._loaded['app'].default.__defaults__=('changed',)
     elif mode=='closure':token._loaded['app'].closed.__closure__[0].cell_contents='changed'
     elif mode=='stdlib':
      original=a.json.loads;self.addCleanup(setattr,a.json,'loads',original);a.json.loads=lambda*x:None
     elif mode=='alias':
      old=sys.modules.get('lazy');sys.modules['lazy']=object();self.addCleanup(lambda:sys.modules.pop('lazy',None)if old is None else sys.modules.__setitem__('lazy',old))
     else:sys.path.append('/unverified');self.addCleanup(lambda:sys.path.remove('/unverified'))
     with self.assertRaisesRegex(ValueError,'CHANGED'):token.call('synthetic-bounded','app','run')
 def test_genuine_static_verifier_not_boolean_and_actual_root_refuses(self):
  with tempfile.TemporaryDirectory()as t:
   root=Path(t).resolve();args=self.fixture(root)
   with patch.object(a,'verify_sources',return_value=True),self.assertRaisesRegex(ValueError,'STATIC_ADAPTER_CALLABLE_CHANGED'):
    with self.enter(root,args):pass
  with self.assertRaisesRegex(ValueError,'ACTUAL_CAMPAIGN_ACTIVATION_NOT_IMPLEMENTED'):
   with a.isolated_operation(a.ACTUAL,'x',1,{}, {},{}):pass
if __name__=='__main__':unittest.main()

class LeaseAndProof(unittest.TestCase):
 def test_real_kernel_lock_loss_invalidates_active_token(self):
  import fcntl
  original=fcntl.flock;owned=[]
  def observed(fd,flags):
   result=original(fd,flags)
   if flags==(fcntl.LOCK_EX|fcntl.LOCK_NB)and not owned:owned.append(fd)
   return result
  with tempfile.TemporaryDirectory()as t:
   root=Path(t).resolve();args=Authority().fixture(root)
   with patch.object(fcntl,'flock',observed):
    with a.isolated_operation(root,'op',2,*args,initial=('app',))as token:
     self.assertTrue(owned);original(owned[0],fcntl.LOCK_UN)
     with self.assertRaisesRegex(ValueError,'NATIVE_OWNED_LOCK_REQUIRED'):token.describe()
 def test_one_genuine_full_verification_no_boolean_adapter_cache(self):
  with tempfile.TemporaryDirectory()as t:
   root=Path(t).resolve();args=Authority().fixture(root);calls=[];prior=sys.getprofile()
   def observe(frame,event,value):
    if event=='call'and frame.f_code is a._VERIFY_CODE:calls.append(1)
   sys.setprofile(observe)
   try:
    with a.isolated_operation(root,'op',2,*args,initial=('app',))as token:
     token.call('op','app','run');token.call('op','app','run')
   finally:sys.setprofile(prior)
   self.assertEqual(len(calls),1)

class FrozenDeclarations(unittest.TestCase):
 def test_caller_declarations_cannot_change_consumed_authority_and_old_token_stays_dead(self):
  with tempfile.TemporaryDirectory()as t:
   root=Path(t).resolve();args=Authority().fixture(root)
   with a.isolated_operation(root,'op',2,*args,initial=('app',))as old:
    args[1]['fresh']['path']='config/frozen.json';args[0]['app']='python/lazy.py';args[2]['app'].append('unknown');self.assertIn('fixed:',old.call('op','app','run'))
   args=({'app':'python/app.py','lazy':'python/lazy.py','rust_debug':'python/rust_debug.py'},{'fresh':{'path':'config/small.json','mode':'FRESH_BODY'}},{'app':['run']})
   with a.isolated_operation(root,'op',2,*args,initial=('app',))as new:
    with self.assertRaisesRegex(ValueError,'PROCESS_OR_RELEASED'):old.call('op','app','run')
    self.assertIn('fixed:',new.call('op','app','run'))
