import json,os,sys,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parent))
import test_frontdoor as front
cli=front.cli
sha=front.sha
class Capacity(unittest.TestCase):
 def population(self,count,block='discovery'):
  def ref(path):return {'path':path,'bytes':12345,'sha256':'a'*64}
  artifacts={k:ref('evidence/source/objects/'+str(i).zfill(64))for i,k in enumerate(['ledger','mapping','admission','source_freeze','protocol','records','feasibility','historical_manifest','billing_index']+['extra_'+str(x)for x in range(23)])}
  rows={}
  for i in range(count):
   aid='00000000-0000-4000-8000-'+str(i).zfill(12);base='evidence/attempts/'+block+'/Q18-sf10-m10240-n2/'+aid
   rows[aid]={'record_sha256':'b'*64,'request':ref(base+'/request.json'),'qualification':ref('evidence/derived/qualification/'+aid+'.json'),'archive_index':ref(base+'/artifact-index.json'),'identity_artifacts':{k:ref('evidence/source/objects/'+'a'*64)for k in ['build','config','sql','data','reference','telemetry']}}
  return {'schema':'STAGED_MODEL_INPUT_CLOSURE_V1','block':block,'campaign_id':'fixture','repetitions':10,'artifacts':artifacts,'attempts':rows}
 def test_full_charged_main_population_beyond_old_two_mib_bound_and_all_refs_retained(self):
  fixture=front.Frontdoor();fixture.setUp()
  try:
   doc=self.population(160*24);raw=(json.dumps(doc,sort_keys=True,separators=(',',':'))+'\n').encode();self.assertGreater(len(raw),2*1024**2);self.assertLess(len(raw),10*1024**2);f=fixture.r/fixture.refs['discovery']['path'];f.write_bytes(raw);fixture.refs['discovery'].update(bytes=len(raw),sha256=sha(raw));fixture.write();commands=fixture.plan(['freeze-model']+fixture.flags);self.assertEqual(commands[0][0],'model-freeze4');counts=cli['model_document_capacity'](doc);self.assertEqual(counts['reference_count'],3840*9+32);self.assertEqual(len(doc['attempts']),3840);print('SYNTHETIC_MAIN_3840_ROWS_34592_REFS_BYTES',len(raw))
  finally:fixture.tearDown()
 def test_auxiliary_and_calibration_count_support_and_receipt_authorities(self):
  for count,block in [(124*8,'auxiliary'),(634,'calibration')]:self.assertLessEqual(cli['model_document_capacity'](self.population(count,block))['reference_count'],cli['MODEL_REFERENCE_COUNT'])
  refs=[{'path':'evidence/qualification/receipt.json','bytes':1,'sha256':'a'*64}for _ in range(3840)];self.assertEqual(cli['model_document_capacity']({'receipts':refs})['reference_count'],3840)
 def test_row_reference_path_and_structure_bounds_fail_closed(self):
  for doc in [{'attempts':{str(i):None for i in range(3841)}},{'receipts':[None]*3841},{'artifacts':{str(i):None for i in range(33)}},{'refs':[{'path':'evidence/x','bytes':1,'sha256':'a'*64}]*(34592+1)},{'ref':{'path':'x'*513,'bytes':1,'sha256':'a'*64}},{'ref':{'path':'x','bytes':2**63,'sha256':'a'*64}}]:
   with self.assertRaises(ValueError):cli['model_document_capacity'](doc)
 def test_bounded_reader_pre_stat_before_open_and_growth_refused(self):
  with tempfile.TemporaryDirectory()as t:
   p=Path(t)/'ordinary';p.write_bytes(b'body')
   with p.open('r+b')as f:f.truncate(cli['MODEL_MANIFEST_CAP']+1)
   with patch('os.open',side_effect=AssertionError('oversized input opened')),self.assertRaisesRegex(ValueError,'BYTE_CAP'):cli['bounded_frontdoor_bytes'](p,cli['MODEL_MANIFEST_CAP'])
   p.write_bytes(b'body');original=os.fdopen
   def grow(fd,*args,**kwargs):p.write_bytes(b'body-more');return original(fd,*args,**kwargs)
   with patch('os.fdopen',grow),self.assertRaisesRegex(ValueError,'CHANGED'):cli['bounded_frontdoor_bytes'](p,1024)
if __name__=='__main__':unittest.main()
