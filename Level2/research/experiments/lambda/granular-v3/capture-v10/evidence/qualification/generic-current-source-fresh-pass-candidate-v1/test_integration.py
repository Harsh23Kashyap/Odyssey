"""Actual candidate archive functions and genuine source_identity on temp fixtures only."""
import hashlib,importlib.util,json,sys,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
H=Path(__file__).resolve().parent;R=H.parents[2];P=H/'candidate/python';sys.path[:0]=[str(P),str(R/'python')]
def module(n,p):
 s=importlib.util.spec_from_file_location(n,p);m=importlib.util.module_from_spec(s);sys.modules[n]=m;s.loader.exec_module(m);return m
fresh=module('source_byte_pass',P/'source_byte_pass.py');candidate=module('generic_fresh_archive',P/'archive.py');sys.path.insert(0,str(R/'evidence/qualification/fresh-native-archive-adapter-fixture-v1'));fixture=module('native_fixture',R/'evidence/qualification/fresh-native-archive-adapter-fixture-v1/test_adapter.py');campaign=fixture.a.campaign;module('output_fixture_contract',R/'evidence/qualification/granular-complete-controller-model-successor-v5/candidate/python/output_fixture_contract.py')
class Integration(unittest.TestCase):
 def fixture(self,r,pending=False):return fixture.Adapter().fixture(r,pending)
 def invoke(self,r,**kw):
  with patch.object(campaign,'source_paths',candidate.source_paths):return candidate._verify_sources_fresh_report(r,**kw)
 def test_full_native_identity_membership_freeze_parity_and_fresh_passes(self):
  for pending in (False,True):
   with tempfile.TemporaryDirectory()as t:
    r=Path(t).resolve();self.fixture(r,pending);baseline=candidate.verify_sources(r)
    with patch.object(campaign,'source_paths',candidate.source_paths):identity=campaign.source_identity(r,allow_pending_approvals=pending)
    a=self.invoke(r);b=self.invoke(r);self.assertEqual(a['source_freeze_sha256'],baseline);self.assertEqual(a['native_source_identity'],identity);self.assertEqual(a['byte_pass']['counters'],b['byte_pass']['counters']);self.assertEqual(a['byte_pass']['counters']['content_hashes'],len(a['byte_pass']['unique_path_bindings']));self.assertLess(len(a['byte_pass']['unique_path_bindings']),len(a['byte_pass']['logical_requirements']))
 def test_live_archived_unknown_deleted_conflict_and_native_changes_refuse(self):
  for kind in ('live','archive','unknown','delete','conflict','config','vendor'):
   with self.subTest(kind=kind),tempfile.TemporaryDirectory()as t:
    r=Path(t).resolve();self.fixture(r);p=r/'evidence/source/freeze.json';doc=json.loads(p.read_bytes());row=next(x for x in doc['artifacts']if x['path']=='src/lib.rs')
    if kind=='live':(r/row['path']).write_bytes(b'changed')
    elif kind=='archive':(r/row['archived_path']).write_bytes(b'changed')
    elif kind=='unknown':(r/'src/new.rs').write_bytes(b'new')
    elif kind=='delete':(r/row['path']).unlink()
    elif kind=='conflict':doc['artifacts'].append(dict(row,sha256='0'*64));p.write_text(json.dumps(doc))
    elif kind=='config':(r/'config/campaign.json').write_text('{}')
    else:(r/'vendor/ordinary/src/sealed.rs').write_bytes(b'changed')
    for fn in (candidate.verify_sources,self.invoke):
     with self.assertRaises((ValueError,RuntimeError,FileNotFoundError)):fn(r)
 def test_symlink_and_protected_declared_before_body_read(self):
  for kind in ('symlink','protected'):
   with tempfile.TemporaryDirectory()as t:
    r=Path(t).resolve();self.fixture(r);p=r/'src/lib.rs'
    if kind=='symlink':body=r/'other';p.rename(body);p.symlink_to(body)
    else:
     p=r/'evidence/source/freeze.json';j=json.loads(p.read_bytes());j['artifacts'].append(dict(path='evidence/raw/reserve.jsonl',archived_path='evidence/raw/reserve.jsonl',bytes=0,sha256=hashlib.sha256(b'').hexdigest()));p.write_text(json.dumps(j))
    with self.assertRaises((ValueError,FileNotFoundError)):self.invoke(r)
 def test_during_pass_body_membership_freeze_mutation_refused(self):
  for kind in ('body','member','freeze'):
   with self.subTest(kind=kind),tempfile.TemporaryDirectory()as t:
    r=Path(t).resolve();self.fixture(r)
    def change(stage,path):
     if stage!='before_finalize':return
     if kind=='body':p=r/'src/lib.rs';raw=p.read_bytes();p.write_bytes(bytes([raw[0]^1])+raw[1:])
     elif kind=='member':(r/'src/new.rs').write_bytes(b'new')
     else:
      p=r/'evidence/source/freeze.json';p.write_bytes(p.read_bytes()+b' ')
    with self.assertRaises(ValueError):self.invoke(r,_test_hook=change)
 def test_default_legacy_optin_and_wrong_helper_path_refused(self):
  with tempfile.TemporaryDirectory()as t:
   r=Path(t).resolve();self.fixture(r)
   with patch.object(candidate,'verify_sources_fresh',side_effect=AssertionError('legacy default')):candidate.verify_sources(r)
   with self.assertRaisesRegex(ValueError,'OPT_IN_BOOL'):candidate.verify_sources(r,use_fresh_byte_pass=1)
   with patch.object(fresh,'__file__',str(r/'foreign.py')),self.assertRaisesRegex(ValueError,'ORIGIN'):self.invoke(r)
   with patch.object(campaign,'source_paths',candidate.source_paths):self.assertEqual(candidate.verify_sources(r,use_fresh_byte_pass=True),candidate.verify_sources(r))
 def test_actual_v5_eleven_dependency_closure_and_tamper(self):
  v5=module('presend_resolution',R/'evidence/qualification/granular-complete-controller-model-successor-v5/candidate/python/presend_resolution.py')
  with tempfile.TemporaryDirectory()as t:
   r=Path(t).resolve();self.fixture(r);(r/'python/presend_resolution.py').write_bytes((R/'evidence/qualification/granular-complete-controller-model-successor-v5/candidate/python/presend_resolution.py').read_bytes())
   for ref in v5.DEPENDENCY_REFS:
    raw=(R/ref['path']).read_bytes();self.assertEqual(hashlib.sha256(raw).hexdigest(),ref['sha256']);p=r/ref['path'];p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(raw)
   with patch.object(campaign,'source_paths',candidate.source_paths):candidate.freeze_sources(r)
   report=self.invoke(r);self.assertTrue(v5.dependency_paths(r)<=set(report['native_source_membership']));self.assertEqual(len(v5.dependency_paths(r)),11)
   p=r/v5.DEPENDENCY_REFS[0]['path'];p.write_bytes(p.read_bytes()+b' ')
   with self.assertRaises(ValueError):self.invoke(r)
 def test_cross_pass_same_size_mutation_is_never_reused(self):
  with tempfile.TemporaryDirectory()as t:
   r=Path(t).resolve();self.fixture(r);self.invoke(r);p=r/'src/lib.rs';raw=p.read_bytes();p.write_bytes(bytes([raw[0]^1])+raw[1:])
   with self.assertRaises(ValueError):self.invoke(r)
