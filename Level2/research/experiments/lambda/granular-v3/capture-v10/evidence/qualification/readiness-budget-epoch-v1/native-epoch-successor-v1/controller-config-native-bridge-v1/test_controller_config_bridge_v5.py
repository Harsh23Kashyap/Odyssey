import ast,copy,hashlib,importlib.util,json,stat,tempfile,types,unittest
from pathlib import Path
from unittest.mock import Mock,patch
H=Path(__file__).resolve().parent;R=next(p for p in H.parents if(p/'python/record_command.py').is_file())
def load(name,path):s=importlib.util.spec_from_file_location(name,path);m=importlib.util.module_from_spec(s);s.loader.exec_module(m);return m
a=load('strict_config_candidate',H/'candidate-v5/python/hosted_native_adoption/hosted_native_adoption_candidate.py');g=load('actual_current_native_gate',R/'python/current_native_qualification_transition.py')
def sh(b):return hashlib.sha256(b).hexdigest()
def enc(x):return(json.dumps(x,sort_keys=True)+'\n').encode()
class VPath:
 def __init__(self,fs,rel=''):self.fs,self.rel=fs,rel
 def __truediv__(self,x):return VPath(self.fs,(self.rel+'/'+str(x)).strip('/'))
 def rglob(self,_):return [VPath(self.fs,x)for x in self.fs.data if x.startswith(self.rel+'/')]
 def relative_to(self,_):return Path(self.rel)
 def is_symlink(self):return self.rel in self.fs.links
 def is_file(self):return self.rel in self.fs.data
 def stat(self):return types.SimpleNamespace(st_size=len(self.fs.data[self.rel]),st_mode=stat.S_IFREG|self.fs.modes.get(self.rel,0o644))
 @property
 def parts(self):return Path(self.rel).parts
 @property
 def suffix(self):return Path(self.rel).suffix
class FullInventoryTests(unittest.TestCase):
 def setUp(self):
  self.fs=types.SimpleNamespace(data={'Cargo.toml':b'c','Cargo.lock':b'l','config/model-protocol.json':b'old'},links=set(),modes={});self.fs.data.update({'vendor/pkg/file-'+str(n):b'native'for n in range(24405)});self.root=VPath(self.fs);self.m={'path_count':24408,'members':[{'path':p,'bytes':len(b),'sha256':sh(b),'mode':420}for p,b in self.fs.data.items()],'excluded_build_outputs':['target','crates/granular-trace/target','crates/telemetry-fixed-heap/target','crates/telemetry-shared-ring/target'],'vendor_checksum_coverage':{'package_checksum_manifests':440,'declared_files':21302}}
 def check(self,bridge=None):
  with patch.object(a,'regular',side_effect=lambda root,rel:VPath(self.fs,rel)),patch.object(a,'digest',side_effect=lambda p:sh(self.fs.data[p.rel])),patch.object(a,'controller_config_bridge',side_effect=bridge or(lambda *x:{'strict_authority_fixture':True}))as call:return a.check_sources(self.root,self.m),call
 def test_all_24408_strict_rows_without_exception(self):r,call=self.check();self.assertEqual(r['members'],24408);self.assertIsNone(r['controller_config_bridge']);call.assert_not_called()
 def test_single_config_exception_is_delegated_once_and_reported(self):
  self.fs.data[a.CONTROLLER_CONFIG_PATH]=b'new';r,call=self.check();call.assert_called_once();self.assertIsNotNone(r['controller_config_bridge'])
 def test_unreviewed_config_cannot_pass(self):
  self.fs.data[a.CONTROLLER_CONFIG_PATH]=b'new'
  with self.assertRaisesRegex(a.Refused,'NO_REVIEW'):self.check(lambda *x:(_ for _ in ()).throw(a.Refused('NO_REVIEW')))
 def test_any_other_native_cargo_bytes_or_config_mode_refused(self):
  for name in ('Cargo.toml','Cargo.lock','vendor/pkg/file-0'):
   old=self.fs.data[name];self.fs.data[name]=b'drift'
   with self.assertRaisesRegex(a.Refused,'SOURCE_CHANGED'):self.check()
   self.fs.data[name]=old
  self.fs.modes[a.CONTROLLER_CONFIG_PATH]=0o600
  with self.assertRaisesRegex(a.Refused,'SOURCE_MODE_CHANGED'):self.check()
 def test_extra_missing_symlink_and_count_drift_refused(self):
  self.fs.data['vendor/extra']=b'x'
  with self.assertRaisesRegex(a.Refused,'PATHSET'):self.check()
  del self.fs.data['vendor/extra'];self.fs.links.add('vendor/pkg/file-0')
  with self.assertRaisesRegex(a.Refused,'SYMLINK'):self.check()
  self.fs.links.clear();self.m['path_count']=24407
  with self.assertRaisesRegex(a.Refused,'MEMBER_COUNT'):self.check()
class AuthorityBindingTests(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.root=Path(self.tmp.name).resolve();self.paths=a.CONTROLLER_BRIDGE_PATHS;self.old={};self.new={}
  def put(rel,b):p=self.root/rel;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(b);p.chmod(0o644);return p
  self.put=put
  for name in self.paths:self.old[name]={'bytes':len(('old:'+name).encode()),'sha256':sh(('old:'+name).encode())};self.new[name]=('new:'+name).encode()
  old=b'old:'+a.CONTROLLER_CONFIG_PATH.encode();self.row={'path':a.CONTROLLER_CONFIG_PATH,'bytes':len(old),'sha256':sh(old),'mode':420};put('evidence/source/objects/'+sh(old),old)
  unbound=('AUTHORITY_PATH = '+repr(a.CONTROLLER_AUTHORITY_PATH)+'\nAUTHORITY_SHA256=None\nNORMALIZER_LITERAL=b"AUTHORITY_SHA256=None"\n').encode();self.new[a.CONTROLLER_GATE_PATH]=unbound
  active={'artifacts':[{'path':n,**row}for n,row in self.old.items()]}
  def ref(rel,doc):b=enc(doc);put(rel,b);return {'path':rel,'bytes':len(b),'sha256':sh(b)}
  self.ref=ref;active_ref=ref('active.json',active);proof=ref('proof.json',{});parent=ref('parent.json',{'native_v3_qualification':proof,'native_v3_verifier_result':proof,'full_archive_closure':proof});self.authority={'schema':'native-qualified-readiness-epoch-authority-v1','status':'ROOT_APPROVED_NATIVE_READINESS_EPOCH_AUTHORITY','normalized_gate_sha256':sh(unbound),'active_freeze':active_ref,'active_build':proof,'parent_native_authority':parent,'active_source_map_sha256':g.source_map_sha256(self.old),'readiness_epoch_controller_patches':{n:{'before':self.old[n],'after':({'bytes':len(unbound)+62,'normalized_sha256':sh(unbound)}if n==a.CONTROLLER_GATE_PATH else {'bytes':len(b),'sha256':sh(b)})}for n,b in self.new.items()}}
  auth=enc(self.authority);put(a.CONTROLLER_AUTHORITY_PATH,auth);self.new[a.CONTROLLER_GATE_PATH]=unbound.replace(b'\nAUTHORITY_SHA256=None\n',b'\nAUTHORITY_SHA256="'+sh(auth).encode()+b'"\n')
  for n,b in self.new.items():put(n,b)
  put('config/telemetry-allocation-contract-v2.json',enc({'contract_id':'synthetic'}));self.live=lambda:{'artifacts':[{'path':n,'bytes':len(b),'sha256':sh(b)}for n,b in self.new.items()]}
  self.delegate=Mock();self.gate=types.SimpleNamespace(MIB=g.MIB,load_authority=lambda root:self.authority,read_json=g.read_json,verify_immutable_parent_chain=self.delegate,source_rows=g.source_rows,source_map_sha256=g.source_map_sha256,exact_delta=g.exact_delta,verify_changed_source_bytes=g.verify_changed_source_bytes)
 def call(self):
  import sys
  sys.path.insert(0,str(R/'python'));import campaign
  loader=types.SimpleNamespace(exec_module=lambda mod:None)
  with patch.object(a.importlib.util,'spec_from_file_location',return_value=types.SimpleNamespace(loader=loader)),patch.object(a.importlib.util,'module_from_spec',return_value=self.gate),patch.object(campaign,'source_identity',side_effect=lambda *x,**k:self.live()):return a.controller_config_bridge(self.root,self.row)
 def test_exact_before_after_current_source_delta_and_parent_verification_called(self):
  r=self.call();self.assertEqual(r['status'],'LOCAL_CONTROLLER_CONFIG_BYTES_NATIVE_PROOF_CHECKED_NOT_ADMISSION');self.assertEqual(set(r['changed_controller_paths']),self.paths);self.delegate.assert_called_once();self.assertFalse(r['campaign_admission']);self.assertFalse(r['deployment_authorized']);self.assertEqual(r['full_successor_transition_review'],'REQUIRED_AFTER_FREEZE_AND_REKEY')
 def test_bad_cas_before_and_after_bytes_or_mode_refused(self):
  p=self.root/'evidence/source/objects'/self.row['sha256'];p.write_bytes(b'bad')
  with self.assertRaisesRegex(a.Refused,'ARCHIVED_BEFORE'):self.call()
  p.write_bytes(b'old:'+a.CONTROLLER_CONFIG_PATH.encode());(self.root/a.CONTROLLER_CONFIG_PATH).chmod(0o600)
  with self.assertRaisesRegex(a.Refused,'MODE_CHANGED'):self.call()
 def test_wrong_authority_pin_and_status_refused(self):
  p=self.root/a.CONTROLLER_AUTHORITY_PATH;p.write_bytes(p.read_bytes()+b' ')
  with self.assertRaisesRegex(a.Refused,'AUTHORITY_HASH'):self.call()
 def test_unlisted_current_source_delta_refused(self):
  self.new['src/unreviewed.rs']=b'bad';self.put('src/unreviewed.rs',b'bad')
  with self.assertRaisesRegex(g.TransitionError,'PATCH_SET_NOT_EXACT'):self.call()
if __name__=='__main__':unittest.main()
