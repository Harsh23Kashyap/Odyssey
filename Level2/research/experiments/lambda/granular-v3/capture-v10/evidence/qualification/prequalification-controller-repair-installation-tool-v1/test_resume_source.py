"""Actual resume wrapper over interrupted core state; native budget code is not mocked."""
import hashlib,json,sys,tempfile,types,unittest
from pathlib import Path
from unittest.mock import patch
H=Path(__file__).resolve().parent;R=H.parents[2];sys.path[:0]=[str(H),str(R/'python')]
import protocol as p
import install as installer
import test_context as tc
from test_transaction import killed
class Resume(unittest.TestCase):
 def prepare(self,r):
  packet,plan,authority,paths,campaign,archive=tc.Context().fixture(r)
  # Invoke the actual native budget implementation against an isolated campaign.
  (r/'config').mkdir();(r/'config/campaign.json').write_text(json.dumps({'campaign_id':'fixture','attempt_ceiling':15584,'blocks':{b:{'cells':1,'cap':8}for b in (*p.BLOCKS,'reserve','confirmation')}}))
  (r/'src').mkdir();(r/'src/main.rs').write_text('original Rust');(r/'vendor').mkdir();(r/'vendor/lib.rs').write_text('original vendor')
  rows=[{'target':x['active_path'],'before_expected':x['before_ref'],'after_candidate_ref':x['candidate_ref'],'operation':'REPLACE'if x['before_ref']else 'CREATE'}for x in plan['source_files']]
  pointer='python/calibration_epoch_auditor_review.json';rows.append({'target':pointer,'before_expected':p.core.reference(r,r/pointer),'after_candidate_ref':authority['staged_pointer_ref'],'operation':'REPLACE'})
  artifacts=[]
  for name in sorted(p.automatic_source_names(r)):
   f=r/name;ref=p.core.reference(r,f);obj=r/'evidence/source/objects'/ref['sha256'];obj.parent.mkdir(parents=True,exist_ok=True);obj.write_bytes(f.read_bytes());artifacts.append(dict(ref,archived_path=str(obj.relative_to(r))))
  freeze=r/'evidence/source/freeze.json';freeze.write_text(json.dumps({'artifacts':artifacts}));paths['static:freeze']=freeze
  context={'schema_version':1,'status':'CAPTURED_PRE_QUALIFICATION_CONTROLLER_REPAIR_CONTEXT_NOT_CLOUD_ADMISSION','purpose':p.PURPOSE,'scientific_gate_waiver':False,'all_query_attempts_settled':True,'post_repair_gates':{n:'REQUIRES_POST_REPAIR_NATIVE_VALIDATION'for n in p.POST_REPAIR_GATES},'repair_resolution':{'SYNTHETIC_ONLY':True},'operations':rows,'source_authority':authority,'unchanged_before_refs':[],'source_freeze_sha256':p.core.reference(r,freeze)['sha256'],'original_freeze_ref':p.core.reference(r,freeze),'budget_snapshot':p.fresh_budget(r),'protected_paths':{k:str(v.relative_to(r))for k,v in paths.items()},'captured_state':p.capture_state(r,paths)}
  for key,name in [('builder_ref','build_context.py'),('installer_ref','install.py'),('protocol_ref','protocol.py'),('transaction_core_ref','transaction_core.py')]:context[key]=p.core.reference(r,packet/name)
  out=r/'context.json';out.write_text(json.dumps(context));cr=p.core.reference(r,out);expected={'context_ref':cr,'installer_ref':context['installer_ref'],'builder_ref':context['builder_ref'],'transaction_core_ref':context['transaction_core_ref'],'protocol_ref':context['protocol_ref'],**authority};review=r/'review.json';review.write_text(json.dumps(dict(expected,status='ROOT_APPROVED_EXACT_PRE_QUALIFICATION_CONTROLLER_REPAIR_CONTEXT')));rr=p.core.reference(r,review);authorization=dict(expected,actual_install_review_ref=rr)
  # Genuine SIGKILL after backup seal and first active replacement.
  directory=killed(r,rows,paths,authorization,'apply')
  return packet,plan,authority,paths,context,cr,rr,directory
 def test_wrapper_resume_accepts_exact_partial_source_and_fresh_native_budget(self):
  self.check(None)
 def test_wrapper_resume_refuses_native_drift_deleted_vendor_inserted_source_and_symlinks(self):
  for mutation in ('rust','vendor','insert','symlink','archive','ledger'):
   with self.subTest(mutation=mutation):self.check(mutation)
 def check(self,mutation):
  with tempfile.TemporaryDirectory()as t:
   r=Path(t).resolve();packet,plan,authority,paths,context,cr,rr,directory=self.prepare(r);first=r/context['operations'][0]['target'];before=first.read_bytes()
   if mutation=='rust':(r/'src/main.rs').write_text('changed Rust')
   elif mutation=='vendor':(r/'vendor/lib.rs').unlink()
   elif mutation=='insert':(r/'src/inserted.rs').write_text('new source')
   elif mutation=='symlink':f=r/'src/main.rs';f.unlink();f.symlink_to(r/'vendor/lib.rs')
   elif mutation=='archive':next((r/'evidence/source/objects').iterdir()).write_text('archive tampered')
   elif mutation=='ledger':paths['calibration'].write_text(paths['calibration'].read_text()+'{"record_type":"DISPATCH","attempt_id":"b"}\n')
   with patch.object(p,'HERE',packet),patch.object(p,'source_authority',return_value=(plan,authority)),patch.object(p,'EXPECTED_OPERATIONS',24),patch.object(p,'validate_repair_resolution',return_value={'SYNTHETIC_ONLY':True}),patch.object(p,'protected_paths',return_value=paths),patch.object(installer,'free',return_value=p.MIN_FREE+1),patch.object(installer,'__file__',str(packet/'install.py')):
    if mutation:
     with self.assertRaises((ValueError,FileNotFoundError)):installer.execute(r,cr['path'],cr['sha256'],rr['path'],rr['sha256'],resume=directory.name)
     self.assertEqual(first.read_bytes(),before);self.assertFalse((directory/'terminal.json').exists())
    else:
     result=installer.execute(r,cr['path'],cr['sha256'],rr['path'],rr['sha256'],resume=directory.name);self.assertEqual(result['status'],'INSTALLED_SOURCE_BYTES_ONLY_NOT_GATE_ADMISSION');self.assertEqual(len(context['operations']),24)
if __name__=='__main__':unittest.main()
