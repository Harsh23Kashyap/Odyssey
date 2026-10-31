import contextlib,hashlib,importlib.util,json,sys,tempfile,types,unittest
from pathlib import Path
from unittest.mock import patch
H=Path(__file__).resolve().parent;R=H.parents[2];sys.path[:0]=[str(H/'candidate/python'),str(R/'python')]
def load(name,path):
 s=importlib.util.spec_from_file_location(name,path);m=importlib.util.module_from_spec(s);s.loader.exec_module(m);return m
v=load('presend_resolution',H/'candidate/python/presend_resolution.py');sys.modules['presend_resolution']=v;platform=load('candidate_presend_platform',H/'candidate/python/platform_logs.py');rec=load('rec_fixture',R/'evidence/qualification/credential-presend-recovery-candidate-v2/test_recover.py')
class Consumers(unittest.TestCase):
 def fixture(self,r):
  s,review,d=rec.Recovery().fixture(r);request_path=r/'attempt/request.json';request=json.loads(request_path.read_bytes());request['expected_identities']={};request_path.write_bytes(rec.m.encoded(request));d['request_sha256']=rec.m.sha(request_path.read_bytes());(r/'ledger.jsonl').write_bytes(rec.m.encoded(d));s['request_sha256']=d['request_sha256'];s['ledger_ref'].update(bytes=(r/'ledger.jsonl').stat().st_size,sha256=rec.m.sha((r/'ledger.jsonl').read_bytes()));s['attempt_namespace']=rec.m.namespace(r,'attempt');review['subject_sha256']=rec.m.sha(rec.m.encoded(s));rec.m.transact(r,s,review,'tx',rec.lock);target=r/'evidence/qualification/credential-presend-recovery-actual-v2';target.parent.mkdir(parents=True,exist_ok=True);(r/'tx').rename(target)
  subject=r/v.SUBJECT_PATH;subject.parent.mkdir(parents=True,exist_ok=True);subject.write_bytes(rec.m.encoded(s));tool=r/'evidence/qualification/credential-presend-recovery-candidate-v2/recover.py';tool.write_bytes((R/'evidence/qualification/credential-presend-recovery-candidate-v2/recover.py').read_bytes());row=json.loads((r/'ledger.jsonl').read_bytes().splitlines()[-1]);return s,d,row
 def test_actual_platform_join_and_proof_tamper_refusal(self):
  with tempfile.TemporaryDirectory()as t:
   r=Path(t);s,d,row=self.fixture(r)
   with patch.object(v,'SUBJECT_SHA',v.sha(v.encoded(s))):
    self.assertEqual(platform.join_reports([row],[],root=r)['joins'][0]['status'],'NOT_APPLICABLE_PROVEN_PRESEND')
    for field in ('attempt_cap_refunded','observation'):
     bad=dict(row);bad[field]=True if field=='attempt_cap_refunded'else {}
     with self.assertRaises(ValueError):platform.join_reports([bad],[],root=r)
    (r/'attempt/observation.json').write_bytes(b'{}')
    with self.assertRaisesRegex(ValueError,'NAMESPACE'):platform.join_reports([row],[],root=r)
 def test_bare_label_and_mismatched_root_review_rejected(self):
  with self.assertRaisesRegex(ValueError,'ROOT_PROOF'):platform.join_reports([{'record_type':'RESOLUTION','outcome':'PROVEN_NONEXECUTION_BEFORE_SEND'}],[])
  with tempfile.TemporaryDirectory()as t:
   r=Path(t);s,d,row=self.fixture(r);p=r/'evidence/qualification/credential-presend-recovery-actual-v2/intent.json';j=json.loads(p.read_bytes());j['review']['tool_sha256']='0'*64;p.write_bytes(v.encoded(j))
   with patch.object(v,'SUBJECT_SHA',v.sha(v.encoded(s))),self.assertRaisesRegex(ValueError,'REVIEW'):v.validate(r,row,d)
 def test_actual_excluded_issue_logic_synthetic_bound_io_seam(self):
  with tempfile.TemporaryDirectory()as t:
   r=Path(t);s,d,row=self.fixture(r);request=json.loads((r/'attempt/request.json').read_bytes());request['expected_identities']={};# expected field only needed by final descriptor; return mapping seam preserves actual original request
   def scoped(root,name,allow=False):return root/name
   def read(root,ref,allow=False):return v.checked(root,ref)
   f=types.SimpleNamespace(need=v.need);c=types.SimpleNamespace(digest=lambda x:v.sha(v.encoded(x)))
   p=types.SimpleNamespace(f=f,c=c,scoped=scoped,read_bound=read,file_sha=lambda x:v.sha(x.read_bytes()))
   record=dict(attempt_id=row['attempt_id'],cell_id=row['cell_id'],block='calibration',benchmark_eligible=False,query_success=None,correctness_success=None,stages_ns={},model_stages_ns=None,identities=None,spec={})
   pth=r/'freeze';pth.write_bytes(b'{}');freeze=dict(path='freeze',bytes=2,sha256=v.sha(b'{}'));ledger=r/'ledger.jsonl';lr=dict(path='ledger.jsonl',bytes=ledger.stat().st_size,sha256=v.sha(ledger.read_bytes()))
   with patch.dict(sys.modules,{'pipeline':p}):ex=load('synthetic_excluded_actual_logic',H/'candidate/python/model_production_adapter/excluded.py')
   with patch.object(v,'SUBJECT_SHA',v.sha(v.encoded(s))):
    result=ex.issue(r,lr,row['attempt_id'],record,freeze,{},evidence_mode='SYNTHETIC_ONLY');self.assertEqual(result['native_issuer']['category'],'PROVEN_NONEXECUTION_BEFORE_SEND')
    bad=dict(row,attempt_cap_refunded=True);lines=ledger.read_bytes().splitlines();ledger.write_bytes(lines[0]+b'\n'+v.encoded(bad));lr.update(bytes=ledger.stat().st_size,sha256=v.sha(ledger.read_bytes()))
    with self.assertRaises(ValueError):ex.issue(r,lr,row['attempt_id'],record,freeze,{},evidence_mode='SYNTHETIC_ONLY')
 def test_remote_rejection_unchanged(self):
  self.assertEqual(platform.join_reports([{'record_type':'RESOLUTION','attempt_id':'a','outcome':'DEFINITE_REJECTION_NO_EXECUTION'}],[])['joins'][0]['status'],'NOT_APPLICABLE_DEFINITE_REJECTION')
 def test_offline_exact_archived_source_without_original_cache(self):
  with tempfile.TemporaryDirectory()as t:
   r=Path(t);p=r/'object';p.write_bytes(b'original source');ref={'path':'/nonexistent/old/cache/credentials.py','bytes':15,'sha256':v.sha(p.read_bytes())};mapped=dict(ref,path='object')
   with patch.dict(v.OFFLINE,{ref['path']:mapped}):
    self.assertEqual(v.checked(r,ref),b'original source');p.write_bytes(b'tampered source')
    with self.assertRaisesRegex(ValueError,'REF_CHANGED'):v.checked(r,ref)
 def test_changed_source_provenance_and_duplicate_terminal_refused(self):
  for kind in ('source','provenance','duplicate'):
   with self.subTest(kind=kind),tempfile.TemporaryDirectory()as t:
    r=Path(t);s,d,row=self.fixture(r)
    if kind=='source':(r/'trace').write_bytes(b'tamper')
    elif kind=='provenance':row['provenance']['original_record_hashes']=[]
    else:
     with(r/'ledger.jsonl').open('ab')as f:f.write(v.encoded(row))
    with patch.object(v,'SUBJECT_SHA',v.sha(v.encoded(s))),self.assertRaises(ValueError):v.validate(r,row,d)
 def test_receipt_leaf_symlinks_refused(self):
  for leaf in ('intent.json','terminal.json'):
   with self.subTest(leaf=leaf),tempfile.TemporaryDirectory()as t:
    r=Path(t);s,d,row=self.fixture(r);p=r/'evidence/qualification/credential-presend-recovery-actual-v2'/leaf;foreign=r/('foreign-'+leaf);p.rename(foreign);p.symlink_to(foreign)
    with patch.object(v,'SUBJECT_SHA',v.sha(v.encoded(s))),self.assertRaisesRegex(ValueError,'SYMLINK'):v.validate(r,row,d)
 def test_changed_canonical_source_uses_exact_archived_bytes(self):
  with tempfile.TemporaryDirectory()as t:
   r=Path(t);canonical=r/'python/controller.py';canonical.parent.mkdir();canonical.write_bytes(b'future controller');saved=r/'history/controller';saved.parent.mkdir();saved.write_bytes(b'original');ref=dict(path='python/controller.py',bytes=8,sha256=v.sha(b'original'));mapping=dict(ref,path='history/controller')
   with patch.dict(v.OFFLINE,{ref['path']:mapping}):
    self.assertEqual(v.checked(r,ref),b'original');saved.write_bytes(b'tampered')
    with self.assertRaisesRegex(ValueError,'REF_CHANGED'):v.checked(r,ref)
