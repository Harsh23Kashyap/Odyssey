import sys
sys.dont_write_bytecode=True
import copy,hashlib,importlib.util,json,shutil,tempfile,types,unittest
from pathlib import Path
HERE=Path(__file__).resolve().parent;ROOT=HERE.parents[2]
spec=importlib.util.spec_from_file_location('reviewed_t_issuer',HERE/'issue_t_role.py');issuer=importlib.util.module_from_spec(spec);spec.loader.exec_module(issuer)
class IssuerTests(unittest.TestCase):
 def actual(self):
  packet=HERE/'proposal-r1';view=packet/'rootview';index=json.loads((HERE/'inputs.json').read_bytes());return packet,view,index
 def test_actual_copied_view_real_w_and_t_loaders_and_claims(self):
  packet,view,index=self.actual();manifest=json.loads((packet/'auxiliary-t-role-candidate.json').read_bytes());qual=json.loads((packet/'local-prequalification-proposal.json').read_bytes());cfg=json.loads((view/'config/campaign.json').read_bytes());report=json.loads((packet/'proposal-validation.json').read_bytes())
  with issuer.loaders(view,index['source_modules']) as modules:
   output=modules['worker_roles'].load_output_role(view,cfg,issuer.FIXED_W,main_identity=manifest['main_identity']);role=modules['auxiliary_roles'].load_t_role(view,{'path':issuer.FIXED_T,'sha256':issuer.sha(view/issuer.FIXED_T)},json.loads((view/'config/workloads.json').read_bytes()),manifest['main_identity'],output);summary=issuer.verify_w_local(view)
  closure=json.loads((HERE/'controller-source-closure.json').read_bytes());self.assertEqual(len(closure['files']),6);self.assertTrue(closure['source_renewal_pending'])
  for row in closure['files']:self.assertEqual(issuer.sha(ROOT/row['source_path']),row['sha256'])
  self.assertEqual(len(role['cells']),112);self.assertEqual(len({r['reference']['path'] for r in role['cells'].values()}),28);self.assertEqual(sorted(output['functions']),[1769,10240]);self.assertEqual(summary['positive_cases'],6);self.assertEqual(summary['negative_cases'],5);self.assertFalse(qual['claims']['aws_t_tested']);self.assertFalse(qual['claims']['aws_w_tested']);self.assertFalse(qual['bootstrap_helper_memory_qualified']);self.assertEqual(report['ordinary_campaign_qualification'],'NOT_ISSUED')
  for row in index['files']:
   p=view/row['logical_path'];self.assertEqual(issuer.sha(p),row['sha256']);self.assertEqual(p.stat().st_nlink,1)
 def minimal_t_view(self,target):
  packet,view,index=self.actual();manifest=json.loads((packet/'auxiliary-t-role-candidate.json').read_bytes());qual=json.loads((packet/'local-prequalification-proposal.json').read_bytes());paths={'config/workloads.json',manifest['qualification']['path']}
  paths.update(r['path'] for r in qual['evidence']);paths.update(r['path'] for r in qual['local_t_witness_chain'].values())
  for row in manifest['cells']:paths.update((row['preinvoke_plan']['path'],row['reference']['path']))
  for n in index['source_modules']:paths.add('python/'+n)
  for rel in paths:
   p=target/rel;p.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(view/rel,p)
  with issuer.loaders(view,index['source_modules']) as modules:output=modules['worker_roles'].load_output_role(view,json.loads((view/'config/campaign.json').read_bytes()),issuer.FIXED_W,main_identity=manifest['main_identity'])
  return manifest,qual,output,index
 def test_real_evidence_alias_and_overclaim_substitutions_fail_closed(self):
  for case in ('w-alias','aws-t-claim','memory-claim','bare-reference'):
   with self.subTest(case=case),tempfile.TemporaryDirectory() as td:
    root=Path(td);m,q,output,index=self.minimal_t_view(root)
    if case=='w-alias':m['output_role_manifest_sha256']='foreign'
    if case=='aws-t-claim':q['claims']['aws_t_tested']=True
    if case=='memory-claim':q['bootstrap_helper_memory_qualified']=True
    if case=='bare-reference':
     ref=m['cells'][0]['reference'];p=root/ref['path'];doc=json.loads(p.read_bytes());doc['identity']=m['cells'][0]['cell']['template_id'];p.write_text(json.dumps(doc));h=issuer.sha(p)
     for row in m['cells']:
      if row['reference']['path']==ref['path']:row['reference']['sha256']=h
    qp=root/m['qualification']['path'];qp.write_text(json.dumps(q));m['qualification']['sha256']=issuer.sha(qp);mp=root/'synthetic-mutated-manifest.json';mp.write_text(json.dumps(m))
    with issuer.loaders(root,index['source_modules']) as modules,self.assertRaises(ValueError):modules['auxiliary_roles'].load_t_role(root,{'path':mp.name,'sha256':issuer.sha(mp)},json.loads((root/'config/workloads.json').read_bytes()),m['main_identity'],output)
 def test_module_isolation_and_finally_restore(self):
  _,view,index=self.actual();names=('worker_roles','layer_boundary','auxiliary_roles','t_witness');prior={n:sys.modules.get(n) for n in names};present={n:n in sys.modules for n in names};foreign={n:types.ModuleType(n) for n in names}
  try:
   sys.modules.update(foreign)
   with self.assertRaisesRegex(RuntimeError,'synthetic'):
    with issuer.loaders(view,index['source_modules']) as modules:
     for n in names:self.assertIsNot(modules[n],foreign[n])
     raise RuntimeError('synthetic')
   for n in names:self.assertIs(sys.modules[n],foreign[n])
  finally:
   for n in names:
    if present[n]:sys.modules[n]=prior[n]
    else:sys.modules.pop(n,None)
 def test_paths_and_copies_refuse_protected_symlink_or_replaced_source(self):
  with tempfile.TemporaryDirectory() as td:
   root=Path(td);(root/'data').write_bytes(b'exact');(root/'alias').symlink_to(root/'data')
   for rel in ('../escape','evidence/raw/reserve.jsonl','evidence/confirmation/secret','alias'):
    with self.assertRaises(ValueError):issuer.rooted(root,rel)
   view=root/'view';view.mkdir();row={'source_path':'data','logical_path':'data','sha256':issuer.sha(root/'data'),'bytes':5};states={'data':issuer.stamp(root/'data')};(root/'data').unlink();(root/'data').write_bytes(b'exact')
   with self.assertRaisesRegex(ValueError,'REPLACED'):issuer.copy_exact(root,view,row,states)
 def test_create_once_destination_preserves_prior_packet(self):
  packet,_,_=self.actual();before=issuer.sha(packet/'proposal-validation.json')
  with self.assertRaisesRegex(ValueError,'FRESH_DESTINATION'):issuer.prepare(ROOT,packet)
  self.assertEqual(issuer.sha(packet/'proposal-validation.json'),before)
if __name__=='__main__':unittest.main()
