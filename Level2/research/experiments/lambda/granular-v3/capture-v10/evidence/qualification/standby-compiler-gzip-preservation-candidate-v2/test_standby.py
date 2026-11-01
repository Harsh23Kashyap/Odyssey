import copy,importlib.util,json,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
HERE=Path(__file__).resolve().parent;s=importlib.util.spec_from_file_location('standby',HERE/'standby.py');t=importlib.util.module_from_spec(s);s.loader.exec_module(t)
class Tests(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.r=Path(self.tmp.name).resolve();self.m,self.g,self.v,self.old,self.ops=t.deps(t.ROOT)
 def test_largest_first_minimal_prefix(self):
  rows=[{'path':p,'stat':{'allocated_bytes':n}}for p,n in [('c',5),('b',7),('a',9)]];selected,required,total=t.choose(rows,t.FLOOR+1-12,1);self.assertEqual([x['path']for x in selected],['a','b']);self.assertEqual((required,total),(12,16))
 def test_no_deficit_selects_nothing(self):self.assertEqual(t.choose([],t.FLOOR+100,1),([],0,0))
 def test_insufficient_available_or_invalid_margin(self):
  with self.assertRaisesRegex(ValueError,'INSUFFICIENT'):t.choose([{'path':'x','stat':{'allocated_bytes':1}}],t.FLOOR-100,1)
  with self.assertRaisesRegex(ValueError,'MARGIN'):t.choose([],t.FLOOR,0)
 def test_metadata_pins_reject_foreign_docs_before_payload(self):
  path=self.r/t.METADATA[0][0];path.parent.mkdir(parents=True);path.write_bytes(b'{}')
  with self.assertRaisesRegex(ValueError,'FIXED_METADATA_PIN'):t.metadata(self.r,self.m)
 def test_nlink_normalization_and_rejection(self):
  row={'stat':{'nlink':1,'mode':0o100644,'flags':0}};self.assertEqual(t.normal(row)['mode'],0o644);row['stat']['nlink']=2
  with self.assertRaisesRegex(ValueError,'SINGLE_LINK'):t.normal(row)
 def fixture_plan(self):
  p=self.r/'target/debug/deps/fixture.rlib';p.parent.mkdir(parents=True);p.write_bytes(b'fixture');st=self.m.metadata(p);origin={'path':t.METADATA[0][0],'sha256':t.METADATA[0][1],'bytes':0};candidate={'path':str(p.relative_to(self.r)),'stat':dict(st,nlink=1,mode=p.stat().st_mode),'metadata_manifest_ref':origin};tool=self.r/'tool.py';tool.write_bytes((HERE/'standby.py').read_bytes());lib=self.r/t.LIB;lib.parent.mkdir(parents=True);lib.write_bytes(b'fixturelib');row={'path':candidate['path'],'stat':st,'metadata_manifest_ref':origin,'historical_gid_status':'RECORDED','bytes':st['bytes'],'sha256':t.digest(p)};plan={'schema':'EXACT_STANDBY_SUBSET_GZIP_PLAN_V1','tool_ref':self.m.reference(self.r,tool),'lib_ref':self.m.reference(self.r,lib),'metadata_refs':[],'context_refs':[],'protected_refs':[],'source_freeze_sha256':'fixture','observations':[{k:row[k]for k in ('path','stat','metadata_manifest_ref','historical_gid_status')}],'rows':[row],'observed_free_bytes':t.FLOOR,'floor_bytes':t.FLOOR,'margin_bytes':1,'required_estimated_allocated_bytes':1,'selected_estimated_allocated_bytes':st['allocated_bytes'],'allocation_is_not_net_free':True};return p,tool,candidate,plan
 def test_plan_metadata_source_exclusion_and_hash_tamper(self):
  p,tool,candidate,plan=self.fixture_plan()
  with patch.object(t,'__file__',str(tool)),patch.object(t,'metadata',return_value=([],{candidate['path']:candidate},[],[],{})),patch.object(t,'exclusions',return_value=(set(),set())),patch.object(self.m,'protected',return_value=None),patch.object(self.m,'source_authority',return_value='fixture'),patch.object(self.g,'quiet_batched',return_value=None):
   self.assertEqual(len(t.validate_plan(self.r,self.m,self.g,plan,True)),1)
   with patch.object(t,'exclusions',return_value=({p},set())),self.assertRaisesRegex(ValueError,'ELIGIBILITY'):t.validate_plan(self.r,self.m,self.g,plan,False)
   bad=copy.deepcopy(plan);bad['rows'][0]['sha256']='0'*64
   with self.assertRaisesRegex(ValueError,'BODY'):t.validate_plan(self.r,self.m,self.g,bad,True)
 def test_missing_proof_or_root_review_refuses(self):
  with self.assertRaisesRegex(ValueError,'DISTINCT_RECLAIM'):t.validate_proof(self.r,self.m,self.g,self.v,{}, {}, {}, {})
 def test_reused_ops_nontransient_classification(self):
  error=RuntimeError('decoderfatal');self.assertFalse(self.ops.retryable(error,{'http_status':403}));self.assertFalse(self.ops.retryable(error,{'http_status':200}));self.assertTrue(self.ops.retryable(error,{'http_status':503}));self.assertEqual(self.v.MAX_OPERATIONS,3564)
 def test_dependency_pin_refuses_foreign_scope(self):
  p=self.r/t.LIB;p.parent.mkdir(parents=True);p.write_bytes(b'foreign')
  with self.assertRaisesRegex(ValueError,'LIB_PIN'):t.deps(self.r)
 def test_actual_manifest_recorded_key_shapes_with_tiny_real_metadata(self):
  # Only fixed manifest JSON keys read, never selected original payloads/stat here.
  historical=json.loads((t.ROOT/t.METADATA[0][0]).read_bytes())['selection'][0]['stat'];project=json.loads((t.ROOT/t.METADATA[1][0]).read_bytes())['selection'][0]['stat'];self.assertEqual(set(historical)-set(project),{'gid'})
  p=self.r/'tiny.rlib';p.write_bytes(b'tiny');actual=self.m.metadata(p);recorded=dict(actual,nlink=1,mode=p.stat().st_mode);recorded.pop('gid');entry={'stat':recorded,'metadata_manifest_ref':{'path':t.METADATA[1][0],'sha256':t.METADATA[1][1]}}
  self.assertTrue(t.recorded_identity_equal(self.g,actual,entry));self.assertIn('gid',actual);self.assertNotIn('gid',entry['stat'])
  for key in ('uid','mtime_ns','ctime_ns','bytes','inode','dev','flags','mode'):
   changed=dict(actual,**{key:actual[key]+1})
   with self.subTest(key=key):self.assertFalse(t.recorded_identity_equal(self.g,changed,entry))
  bad=dict(entry,metadata_manifest_ref={'path':t.METADATA[0][0],'sha256':t.METADATA[0][1]})
  with self.assertRaisesRegex(ValueError,'GID_ABSENCE'):t.recorded_identity_equal(self.g,actual,bad)
 def test_future_selected_full_gid_is_exact(self):
  p,tool,candidate,plan=self.fixture_plan();candidate['metadata_manifest_ref']={'path':t.METADATA[1][0],'sha256':t.METADATA[1][1]};candidate['stat'].pop('gid');plan['observations'][0].update(metadata_manifest_ref=candidate['metadata_manifest_ref'],historical_gid_status='NOT_RECORDED');plan['rows'][0].update(metadata_manifest_ref=candidate['metadata_manifest_ref'],historical_gid_status='NOT_RECORDED')
  with patch.object(t,'__file__',str(tool)),patch.object(t,'metadata',return_value=([],{candidate['path']:candidate},[],[],{})),patch.object(t,'exclusions',return_value=(set(),set())),patch.object(self.m,'protected',return_value=None):
   self.assertEqual(len(t.validate_plan(self.r,self.m,self.g,plan,False)),1)
   bad=copy.deepcopy(plan);bad['rows'][0]['stat']['gid']+=1;bad['observations'][0]['stat']['gid']+=1
   with self.assertRaisesRegex(ValueError,'CURRENT_SELECTED'):t.validate_plan(self.r,self.m,self.g,bad,False)
if __name__=='__main__':unittest.main()
