import ast,copy,hashlib,importlib.util,json,tempfile,unittest
from unittest.mock import patch
from pathlib import Path
HERE=Path(__file__).resolve().parent;ROOT=HERE.parents[2]
spec=importlib.util.spec_from_file_location('aux_prepare',HERE/'prepare_compatibility.py');p=importlib.util.module_from_spec(spec);spec.loader.exec_module(p)
spec=importlib.util.spec_from_file_location('aux_validator',HERE/'candidate/archive_auditor_session.py');v=importlib.util.module_from_spec(spec);spec.loader.exec_module(v)
def policy():
 source=(HERE/'candidate/campaign.py').read_text();tree=ast.parse(source);node=next(n for n in tree.body if isinstance(n,ast.FunctionDef)and n.name=='requires_worker_rebuild');ns={'Path':Path,'digest':lambda x:hashlib.sha256(x.read_bytes()).hexdigest()};exec(compile(ast.Module(body=[node],type_ignores=[]),'candidate-policy','exec'),ns);return ns['requires_worker_rebuild']
class Policy(unittest.TestCase):
 def test_only_exact_catalog_exempt_and_all_native_inputs_remain(self):
  f=policy()
  with tempfile.TemporaryDirectory()as td:
   r=Path(td);q=r/p.CATALOG;q.parent.mkdir();q.write_bytes((ROOT/'evidence/qualification/output-role-promotion-windowed-v2/rootview/config/output-fixture-catalog.json').read_bytes());self.assertFalse(f(r,q));self.assertTrue(f(r,r/'config/anything.json'));self.assertTrue(f(r,r/'config/campaign.json'));self.assertTrue(f(r,r/'src/lib.rs'));self.assertFalse(f(r,r/'python/campaign.py'))
   q.write_bytes(q.read_bytes()+b' ')
   with self.assertRaisesRegex(ValueError,'CATALOG_CHANGED'):f(r,q)
   q.unlink()
   with self.assertRaisesRegex(ValueError,'CATALOG_CHANGED'):f(r,q)
 def test_symlink_cannot_gain_catalog_exemption(self):
  f=policy()
  with tempfile.TemporaryDirectory()as td:
   r=Path(td);q=r/p.CATALOG;q.parent.mkdir();other=r/'config/other.json';other.write_bytes((ROOT/'evidence/qualification/output-role-promotion-windowed-v2/rootview/config/output-fixture-catalog.json').read_bytes());q.symlink_to(other)
   self.assertTrue(f(r,q),'resolved unrelated config remains a native input, never exempt')
   with self.assertRaisesRegex(ValueError,'SYMLINK'):p.safe(r,p.CATALOG)
 def test_preparer_refuses_dangling_permits_reserve_and_output(self):
  with tempfile.TemporaryDirectory()as td:
   root=Path(td).resolve();here=root/'issuer';here.mkdir()
   with patch.object(p,'HERE',here):
    for rel,code in [('evidence/control/stop-resumed.json','ACK_PRESENT'),('evidence/raw/reserve.jsonl','RESERVE_EXISTS'),('evidence/sealed-reserve/reserve.jsonl','RESERVE_EXISTS')]:
     q=root/rel;q.parent.mkdir(parents=True,exist_ok=True);q.symlink_to(root/'absent')
     with self.assertRaisesRegex(ValueError,code):p.prepare(root,here/'new',{})
     self.assertFalse((here/'new').exists());q.unlink()
    q=here/'new';q.symlink_to(root/'absent')
    with self.assertRaisesRegex(ValueError,'FRESH_DIRECT_CHILD'):p.fresh_output(q)
    q.unlink()
    with self.assertRaisesRegex(ValueError,'FRESH_DIRECT_CHILD'):p.fresh_output(here/'..'/'issuer'/'new')
 def args(self):
  side=json.loads((ROOT/'python/archive_auditor_binding.json').read_bytes());receipt=json.loads((ROOT/side['compatibility']['receipt_path']).read_bytes());prev={'python/controller.py':'a'*64};curr={'python/controller.py':'b'*64,p.CATALOG:p.CATALOG_SHA};receipt['controller_only_changed_paths']=[*curr,p.POLICY];return dict(receipt=receipt,previous=side['compatibility']['previous_worker_identity'],current=side['compatibility']['current_worker_identity'],worker_inputs_previous={'src/lib.rs':'c'*64},worker_inputs_current={'src/lib.rs':'c'*64},source_paths_previous=prev,source_paths_current=curr,policy_sidecar_path=p.POLICY)
 def test_validator_exact_catalog_and_acyclic(self):
  a=self.args();self.assertEqual(v.validate_worker_compatibility(**a)['status'],'IDENTICAL_WORKER_AND_QUERY_CLOSURE')
  for key in ('current_generation_sha256','current_source_freeze_sha256','current_build_manifest_sha256'):
   bad=copy.deepcopy(a);bad['receipt'][key]='d'*64
   with self.assertRaisesRegex(v.SessionAuditError,'RUNTIME_DERIVED'):v.validate_worker_compatibility(**bad)
 def test_other_config_and_catalog_tamper_native_or_identity_reject(self):
  a=self.args();a['source_paths_current'][p.CATALOG]='d'*64
  with self.assertRaisesRegex(v.SessionAuditError,'CATALOG_CHANGED'):v.validate_worker_compatibility(**a)
  a=self.args();a['source_paths_current']['config/other.json']='d'*64;a['receipt']['controller_only_changed_paths'].append('config/other.json')
  with self.assertRaises(v.SessionAuditError):v.validate_worker_compatibility(**a)
  a=self.args();a['worker_inputs_current']['src/lib.rs']='d'*64
  with self.assertRaisesRegex(v.SessionAuditError,'WORKER_INPUT'):v.validate_worker_compatibility(**a)
  a=self.args();a['current']['worker_zip_sha256']='d'*64
  with self.assertRaisesRegex(v.SessionAuditError,'IDENTITY_CHANGED'):v.validate_worker_compatibility(**a)
 def test_role_alias_and_catalog_stay_exact(self):
  with tempfile.TemporaryDirectory()as td:
   r=Path(td);w={'fixture_catalog_path':p.CATALOG,'fixture_catalog_sha256':p.CATALOG_SHA};wp=r/p.ROLE_PATHS['W'];wp.parent.mkdir(parents=True);wp.write_text(json.dumps(w));ws=p.sha(wp);tp=r/p.ROLE_PATHS['T'];tp.parent.mkdir(parents=True);tp.write_text(json.dumps({'output_role_manifest_sha256':ws}));inv={'W':{'path':p.ROLE_PATHS['W'],'sha256':ws},'T':{'path':p.ROLE_PATHS['T'],'sha256':p.sha(tp)}};p.validate_roles(r,inv)
   tp.write_text(json.dumps({'output_role_manifest_sha256':'0'*64}));inv['T']['sha256']=p.sha(tp)
   with self.assertRaisesRegex(ValueError,'T_W_ALIAS'):p.validate_roles(r,inv)
if __name__=='__main__':unittest.main()
