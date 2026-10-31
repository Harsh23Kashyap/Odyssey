import gzip,hashlib,json,os,tarfile,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
import tool as t
def assessment(root,plan,out,receipt_ref):
 receipt=json.loads((root/receipt_ref['path']).read_bytes());snapshot=root/'tool-snapshot.py';snapshot.write_bytes(Path(t.__file__).read_bytes());action=root/'original-action.json';t.create(action,{'status':'SUCCEEDED','exit_code':0,'argv':['python3','-B',str(snapshot),'archive','--output',str(out)],'cwd':str(root)})
 unique={r['sha256']:r for r in plan['files']};value={'status':'INDEPENDENTLY_VERIFIED_COMPLETE_LOSSLESS_ARCHIVE_ORIGINALS_PRESERVED_NO_RECLAIM_APPROVAL','archive_ref':receipt['archive_ref'],'index_ref':receipt['index_ref'],'receipt_ref':receipt_ref,'pack_intent_ref':t.ref(root,out/'pack-intent.json'),'original_action_terminal_ref':t.ref(root,action),'decoded':{'unique_payloads':len(unique),'decoded_payload_bytes':sum(r['stat']['bytes']for r in unique.values()),'unexpected_members':0,'stream_only_no_extraction':True},'preservation':{'all_eight_original_bytes_modes_stats_preserved':True,'protected_refs_verified':plan['current_protected_refs'],'files_removed':0,'excluded_exporter_still_present':True},'selected_paths':[r['path']for r in plan['files']],'full_compressed_hash_verified':True};path=root/'assessment.json';t.create(path,value);return t.ref(root,path)
class Tool(unittest.TestCase):
 def setUp(self):
  floor=patch.object(t,'MIN',128*1024**2);floor.start();self.addCleanup(floor.stop)
 def fixture(self,root):
  rows=[]
  for i in range(8):
   p=root/('cache/bin'+str(i));p.parent.mkdir(exist_ok=True);p.write_bytes((str(i%6)*2000).encode());p.chmod(0o755);rows.append({'path':str(p.relative_to(root)),'stat':t.state(p),'sha256':t.sha(p),'proposed_pack_selection':True,'exclusions':[]})
  protected=root/'protected';protected.write_text('protected');return {'files':rows,'current_protected_refs':[t.ref(root,protected)]}
 def free(self):return t.MIN+t.MARGIN+10*1024*1024
 def prepare(self,root):
  plan=self.fixture(root);out=root/'archive';receipt=t.pack(root,plan,out,self.free,inspection=lambda *x:{'reference_hits':[],'compiler_or_linker_live':False,'selected_open_files':0,'git_tracked_selected_files':0});rr=t.ref(root,out/'archive-receipt.json');review={'independent_assessment_ref':assessment(root,plan,out,rr),'status':'ROOT_APPROVED_EXACT_EIGHT_OLD_HOST_RECLAIM','archive_receipt_ref':rr,'selected_paths':[r['path']for r in plan['files']],'tool_sha256':t.sha(Path(t.__file__))};t.create(root/'review.json',review);return plan,out,rr,t.ref(root,root/'review.json')
 def test_stream_verify_dedupe_restore_modes_and_no_deletion(self):
  with tempfile.TemporaryDirectory()as tmp:
   root=Path(tmp).resolve();plan,out,rr,review=self.prepare(root);self.assertTrue(t.verify_archive(out/'archive.tar.gz',t.index_for(plan)));self.assertEqual(json.loads((out/'archive-receipt.json').read_text())['unique_objects'],6);self.assertTrue(all((root/r['path']).exists()for r in plan['files']))
 def test_synthetic_restore_each_original_path_mode_and_bytes(self):
  with tempfile.TemporaryDirectory()as tmp:
   root=Path(tmp).resolve();plan,out,rr,review=self.prepare(root);index=t.index_for(plan);objects={}
   with tarfile.open(out/'archive.tar.gz','r|gz')as archive:
    for member in archive:
     if member.name.startswith('objects/'):objects[member.name.split('/')[1]]=archive.extractfile(member).read()
   restored=root/'restored'
   for row in index['rows']:
    path=restored/row['path'];path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes(objects[row['sha256']]);path.chmod(row['mode']);self.assertEqual(t.sha(path),row['sha256']);self.assertEqual(path.stat().st_mode&0o777,row['mode'])
 def test_space_compression_cap_mutation_symlink(self):
  for mode in ('space','cap','mutation','symlink'):
   with tempfile.TemporaryDirectory()as tmp:
    root=Path(tmp).resolve();plan=self.fixture(root)
    if mode=='mutation':(root/plan['files'][0]['path']).write_text('changed')
    if mode=='symlink':p=root/plan['files'][0]['path'];p.unlink();p.symlink_to(root/'protected')
    with patch.object(t,'CAP',1):
     # BoundedWriter default is captured, so enforce cap through its initializer seam.
     original=t.BoundedWriter
     with patch.object(t,'BoundedWriter',side_effect=lambda out,free:original(out,free,cap=1 if mode=='cap'else 1024*1024)):
      with self.assertRaises(ValueError):t.pack(root,plan,root/'archive',(lambda:t.MIN)if mode=='space'else self.free,inspection=lambda *x:{'reference_hits':[],'compiler_or_linker_live':False,'selected_open_files':0,'git_tracked_selected_files':0})
 def test_interrupted_reclaim_resume_and_foreign_recreation_preserved(self):
  with tempfile.TemporaryDirectory()as tmp:
   root=Path(tmp).resolve();plan,out,rr,review=self.prepare(root);tx=root/'tx'
   def crash(path):raise KeyboardInterrupt('synthetic crash after durable unlink')
   with self.assertRaises(KeyboardInterrupt):t.reclaim(root,plan,rr,review,tx,liveness=lambda *x:None,inspection=lambda *x:{'reference_hits':[],'compiler_or_linker_live':False,'selected_open_files':0,'git_tracked_selected_files':0},after_unlink=crash)
   t.reclaim(root,plan,rr,review,tx,liveness=lambda *x:None,inspection=lambda *x:{'reference_hits':[],'compiler_or_linker_live':False,'selected_open_files':0,'git_tracked_selected_files':0});self.assertTrue(all(not(root/r['path']).exists()for r in plan['files']))
   with self.assertRaisesRegex(ValueError,'TERMINAL'):t.reclaim(root,plan,rr,review,tx,liveness=lambda *x:None,inspection=lambda *x:{'reference_hits':[],'compiler_or_linker_live':False,'selected_open_files':0,'git_tracked_selected_files':0})
  with tempfile.TemporaryDirectory()as tmp:
   root=Path(tmp).resolve();plan,out,rr,review=self.prepare(root);tx=root/'tx'
   with self.assertRaises(KeyboardInterrupt):t.reclaim(root,plan,rr,review,tx,liveness=lambda *x:None,inspection=lambda *x:{'reference_hits':[],'compiler_or_linker_live':False,'selected_open_files':0,'git_tracked_selected_files':0},after_unlink=crash)
   foreign=root/plan['files'][0]['path'];foreign.write_text('foreign')
   with self.assertRaisesRegex(ValueError,'SOURCE_STAT'):t.reclaim(root,plan,rr,review,tx,liveness=lambda *x:None,inspection=lambda *x:{'reference_hits':[],'compiler_or_linker_live':False,'selected_open_files':0,'git_tracked_selected_files':0})
   self.assertEqual(foreign.read_text(),'foreign')
if __name__=='__main__':unittest.main()
