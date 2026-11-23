"""Copied scanner cap wiring; synthetic ledger and mocked authority, no real approval."""
import ast,json,tempfile,unittest,hashlib,os,stat,types,sys,importlib.util
from pathlib import Path
from unittest.mock import Mock,patch
P=Path(__file__).resolve().parents[1]/'python/fresh_qualification_budget_policy.py';CELL='Q6-sf10-m3072-n2-off';BASE='Q/settled-engine-memory-e39203c5-v1/'
class ScannerTests(unittest.TestCase):
 def run_scan(self,count):
  with tempfile.TemporaryDirectory() as directory:
   root=Path(directory);ledger=root/'evidence/raw/overhead.jsonl';ledger.parent.mkdir(parents=True);decision=root/BASE/'owner-q6-cap16-approval.json';decision.parent.mkdir(parents=True);decision.touch()
   rows=[]
   for i in range(count):
    rows.extend([{'record_type':'DISPATCH','attempt_id':str(i),'block':'overhead','cell_id':CELL,'request_path':'synthetic','request_sha256':'a'*64},{'record_type':'OUTCOME','attempt_id':str(i),'block':'overhead','cell_id':CELL}])
   ledger.write_text(''.join(json.dumps(r)+'\n' for r in rows));effective={'overhead':2291,'validated-sentinel':True};base={'overhead':2291}
   def need(ok,reason):
    if not ok:raise ValueError(reason)
   ns={'Path':Path,'os':os,'stat':stat,'json':json,'hashlib':hashlib,'_need':need,'BudgetPolicyError':ValueError,'MAX_LEDGER_BYTES':1024*1024,'MAX_LEDGER_LINE_BYTES':16384,'MAX_ATTEMPT_ID_CHARS':128,'_canonical_parts':lambda s:Path(s).parts,'_approved_overhead_caps':lambda r:{CELL:12},'_validate_config':Mock(),'_load_documents':lambda r:{'base_allocations':base},'_overlay_validated_contract_allocations':Mock(return_value=(effective,{}))}
   spec=importlib.util.spec_from_file_location('scanner_candidate',P);module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
   for name,value in ns.items():setattr(module,name,value)
   ns['_scan_ledger']=module._scan_ledger
   def apply(r,config,caps,*,effective_allocations):
    self.assertEqual(caps[CELL],12);self.assertIs(effective_allocations,effective);return {CELL:16}
   descriptor={'ledger_path':'evidence/raw/overhead.jsonl','baseline_prefix_bytes':0,'baseline_prefix_sha256':hashlib.sha256(b'').hexdigest(),'baseline_row_count':0,'baseline_dispatch_count':0,'baseline_dispatches_by_cell':{},'approved_cells':[],'additional_per_cell':0,'block_local_cap':8}
   with patch.dict(sys.modules,{'q6_cap16_extension':types.SimpleNamespace(apply_q6_cap16=apply,BASE=BASE)}):return ns['_scan_ledger'](root,'overhead',descriptor,{CELL},config={})
 def test_scanner_accepts13_under_exact_cap16_path(self):self.assertEqual(self.run_scan(13)['counts'][CELL],13)
 def test_scanner_accepts_absolute_boundary16(self):self.assertEqual(self.run_scan(16)['counts'][CELL],16)
 def test_scanner_rejects17_even_with_amendment(self):
  with self.assertRaisesRegex(ValueError,'CELL_CAP_EXCEEDED'):self.run_scan(17)
if __name__=='__main__':unittest.main(verbosity=2)
