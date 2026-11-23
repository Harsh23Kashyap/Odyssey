"""Isolated synthetic cache checks; never reads campaign/reserve data."""
from pathlib import Path
import json,hashlib,tempfile,unittest,importlib.util,sys,copy
from unittest.mock import patch
P=Path(__file__).resolve().parent;CAP=P.parents[1];sys.path.insert(0,str(CAP/'python'))
spec=importlib.util.spec_from_file_location('inactive_budget_cache',P/'candidate/fresh_qualification_budget_policy.py');m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
def row(kind,aid):
 d={'record_type':kind,'attempt_id':aid,'cell_id':'c1','block':'calibration'}
 if kind=='DISPATCH':d.update(request_path='synthetic',request_sha256='a'*64)
 return d
def encoded(d):return (json.dumps(d,sort_keys=True)+'\n').encode()
class CacheTests(unittest.TestCase):
 def setUp(self):
  m.clear_process_cache_for_tests();self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup);self.root=Path(self.temp.name).resolve();self.path=self.root/'evidence/raw/calibration.jsonl';self.path.parent.mkdir(parents=True);self.raw=encoded(row('DISPATCH','a1'))+encoded(row('OUTCOME','a1'));self.path.write_bytes(self.raw)
  self.desc={'ledger_path':'evidence/raw/calibration.jsonl','baseline_prefix_bytes':len(self.raw),'baseline_prefix_sha256':hashlib.sha256(self.raw).hexdigest(),'baseline_row_count':2,'baseline_dispatch_count':1,'baseline_dispatches_by_cell':{'c1':1},'approved_cells':[],'additional_per_cell':0,'block_local_cap':4}
 def scan(self):return m._scan_ledger(self.root,'calibration',self.desc,{'c1'})
 def append(self,d):
  with self.path.open('ab') as f:f.write(encoded(d))
 def test_unchanged_bytes_rehashed_without_json_reparse(self):
  self.scan()
  with patch.object(m,'_parse_line',side_effect=AssertionError('unexpected reparse')),patch.object(m,'_scan_ledger_uncached',side_effect=AssertionError('unexpected cold scan')):self.assertEqual(self.scan()['counts'],{'c1':1})
 def test_append_dispatch_then_outcome_counts_charged_once(self):
  self.scan();self.append(row('DISPATCH','a2'));a=self.scan();self.assertEqual(a['counts'],{'c1':2});self.assertNotIn('a2',a['terminals']);self.append(row('OUTCOME','a2'));b=self.scan();self.assertEqual(b['counts'],{'c1':2});self.assertIn('a2',b['terminals'])
 def test_prefix_overwrite_same_size_rejected(self):
  self.scan();self.path.write_bytes(self.raw.replace(b'a1',b'z1'))
  with self.assertRaisesRegex(ValueError,'VALIDATED_PREFIX_CHANGED'):self.scan()
 def test_truncation_rejected_without_refunding(self):
  self.scan();self.path.write_bytes(self.raw[:-1])
  with self.assertRaisesRegex(ValueError,'SIZE_REGRESSED'):self.scan()
 def test_torn_append_is_rejected_then_complete_append_accepted(self):
  self.scan();line=encoded(row('DISPATCH','a2'));self.path.write_bytes(self.raw+line[:-1])
  with self.assertRaisesRegex(ValueError,'LINE_INVALID'):self.scan()
  self.path.write_bytes(self.raw+line);self.assertEqual(self.scan()['counts'],{'c1':2})
 def test_duplicate_orphan_and_duplicate_terminal_rejected(self):
  for bad in [row('DISPATCH','a1'),row('OUTCOME','unknown'),row('RESOLUTION','a1')]:
   with self.subTest(kind=bad):
    m.clear_process_cache_for_tests();self.path.write_bytes(self.raw);self.scan();self.append(bad)
    with self.assertRaises(ValueError):self.scan()
 def test_absolute_cap_still_enforced_after_cached_appends(self):
  self.scan()
  for i in range(2,5):self.append(row('DISPATCH','a'+str(i)));self.append(row('OUTCOME','a'+str(i)));self.scan()
  self.append(row('DISPATCH','a5'))
  with self.assertRaisesRegex(ValueError,'CELL_CAP_EXCEEDED'):self.scan()
 def test_returned_collections_do_not_mutate_cached_counts(self):
  result=self.scan();result['counts']['c1']=0;result['dispatches'].clear();result['terminals'].clear();self.assertEqual(self.scan()['counts'],{'c1':1})
 def test_descriptor_change_forces_new_full_validation(self):
  self.scan();self.desc['baseline_prefix_sha256']='0'*64
  with self.assertRaisesRegex(ValueError,'BASELINE_PREFIX_MISMATCH'):self.scan()
 def test_order_change_rejects_old_cell(self):
  self.scan()
  with self.assertRaises(ValueError):m._scan_ledger(self.root,'calibration',self.desc,{'other'})
 def test_reserve_scope_rejected_before_open(self):
  desc=dict(self.desc,ledger_path='evidence/raw/reserve.jsonl')
  with patch.object(m.os,'open',side_effect=AssertionError('must not open')):
   with self.assertRaisesRegex(ValueError,'SCAN_SCOPE'):m._scan_ledger(self.root,'reserve',desc,{'c1'})
 def test_symlink_rejected_before_cached_read(self):
  self.scan();other=self.root/'copy';other.write_bytes(self.raw);self.path.unlink();self.path.symlink_to(other)
  with self.assertRaisesRegex(ValueError,'SYMLINK'):self.scan()
 def test_concurrent_mutation_refuses_cache_commit(self):
  self.scan();original=m.os.fstat;calls=0
  def changing(fd):
   nonlocal calls
   calls+=1
   if calls==2:self.append(row('DISPATCH','a2'))
   return original(fd)
  with patch.object(m.os,'fstat',side_effect=changing):
   with self.assertRaisesRegex(ValueError,'CHANGED_DURING_READ'):self.scan()
  self.assertEqual(self.scan()['counts'],{'c1':2})
 def test_clear_discards_process_cache(self):self.scan();m.clear_process_cache_for_tests();self.assertEqual(m._PROCESS_SCAN_CACHE,{})
 def test_overhead_authority_is_rechecked_even_on_cache_hit(self):
  raw=self.raw.replace(b'calibration',b'overhead');path=self.root/'evidence/raw/overhead.jsonl';path.write_bytes(raw);desc=dict(self.desc,ledger_path='evidence/raw/overhead.jsonl',baseline_prefix_bytes=len(raw),baseline_prefix_sha256=hashlib.sha256(raw).hexdigest())
  with patch.object(m,'_approved_overhead_caps',return_value={'c1':4}) as authority:
   m._scan_ledger(self.root,'overhead',desc,{'c1'});before=authority.call_count;m._scan_ledger(self.root,'overhead',desc,{'c1'});self.assertGreater(authority.call_count,before)
   authority.side_effect=ValueError('authority changed')
   with self.assertRaisesRegex(ValueError,'authority changed'):m._scan_ledger(self.root,'overhead',desc,{'c1'})
 def test_changed_overhead_cap_does_not_reuse_old_cached_admission(self):
  raw=self.raw.replace(b'calibration',b'overhead');path=self.root/'evidence/raw/overhead.jsonl';path.write_bytes(raw);desc=dict(self.desc,ledger_path='evidence/raw/overhead.jsonl',baseline_prefix_bytes=len(raw),baseline_prefix_sha256=hashlib.sha256(raw).hexdigest())
  with patch.object(m,'_approved_overhead_caps',return_value={'c1':4}) as authority:
   m._scan_ledger(self.root,'overhead',desc,{'c1'});authority.return_value={'c1':0}
   with self.assertRaisesRegex(ValueError,'CELL_CAP_EXCEEDED'):m._scan_ledger(self.root,'overhead',desc,{'c1'})
 def test_atomic_path_replacement_during_validation_rejected(self):
  import os
  self.scan();self.append(row('DISPATCH','a2'));replacement=self.root/'replacement';replacement.write_bytes(self.path.read_bytes()+encoded(row('OUTCOME','a2'))+encoded(row('DISPATCH','a3')));original=m._parse_line;changed=False
  def replacing(*args,**kwargs):
   nonlocal changed
   result=original(*args,**kwargs)
   if not changed:os.replace(replacement,self.path);changed=True
   return result
  with patch.object(m,'_parse_line',side_effect=replacing):
   with self.assertRaisesRegex(ValueError,'CHANGED'):self.scan()
 def test_public_validator_accepts_q6_13_and16_rejects17(self):
  import types
  q6='Q6-sf10-m3072-n2-off';base='Q/settled-engine-memory-e39203c5-v1/'
  for count in [13,16,17]:
   with self.subTest(count=count):
    root=self.root/str(count);root.mkdir();contract={'ledger_baselines':{}}
    for block in ['stress','calibration','overhead']:
     ids=list(m.OVERHEAD_APPROVED_CELLS)+[q6] if block=='overhead' else ['c1'];cell=q6 if block=='overhead' else 'c1';baseline_count=12 if block=='overhead' else 1;current_count=count if block=='overhead' else 1
     def pair(i):return b''.join(encoded(dict(row(kind,str(i)),block=block,cell_id=cell)) for kind in ['DISPATCH','OUTCOME'])
     prefix=b''.join(pair(i) for i in range(baseline_count));raw=b''.join(pair(i) for i in range(current_count));ledger=root/f'evidence/raw/{block}.jsonl';ledger.parent.mkdir(parents=True,exist_ok=True);ledger.write_bytes(raw);order_raw=json.dumps([{'cell_id':c} for c in ids]).encode();order=root/f'evidence/orders/{block}.json';order.parent.mkdir(parents=True,exist_ok=True);order.write_bytes(order_raw)
     contract['ledger_baselines'][block]={'ledger_path':f'evidence/raw/{block}.jsonl','order_path':f'evidence/orders/{block}.json','order_sha256':hashlib.sha256(order_raw).hexdigest(),'order_cell_count':len(ids),'baseline_prefix_bytes':len(prefix),'baseline_prefix_sha256':hashlib.sha256(prefix).hexdigest(),'baseline_row_count':baseline_count*2,'baseline_dispatch_count':baseline_count,'baseline_dispatches_by_cell':{cell:baseline_count},'approved_cells':list(m.OVERHEAD_APPROVED_CELLS) if block=='overhead' else ids,'additional_per_cell':8,'block_local_cap':8}
    owner=root/base/'owner-q6-cap16-approval.json';owner.parent.mkdir(parents=True);owner.write_text('{}')
    def cap16(root,config,caps,*,effective_allocations):
     self.assertEqual(caps[q6],12);self.assertEqual(effective_allocations['overhead'],2291);result=dict(caps);result[q6]=16;return result
    with patch.object(m,'_approved_overhead_caps',return_value={q6:12}),patch.object(m,'_validate_config'),patch.object(m,'_load_documents',return_value={'base_allocations':{'overhead':2291}}),patch.object(m,'_overlay_validated_contract_allocations',return_value=({'overhead':2291},{})),patch.dict(sys.modules,{'q6_cap16_extension':types.SimpleNamespace(apply_q6_cap16=cap16,BASE=base)}):
     if count==17:
      with self.assertRaisesRegex(ValueError,'CELL_CAP_EXCEEDED'):m._validate_ledgers(root,contract,config={})
     else:self.assertEqual(m._validate_ledgers(root,contract,config={})['overhead']['counts'][q6],count)
if __name__=='__main__':unittest.main(verbosity=2)
