import importlib.util,tempfile,json,unittest
from pathlib import Path
from unittest.mock import patch
from types import SimpleNamespace
s=importlib.util.spec_from_file_location('strict_census',Path(__file__).with_name('reclaim.py'));m=importlib.util.module_from_spec(s);s.loader.exec_module(m)
class Census(unittest.TestCase):
 def test_unrelated_proof_inside_tool_namespace_refuses(self):
  with tempfile.TemporaryDirectory()as t:
   repo=Path(t).resolve();g=repo/'Level2/research/experiments/lambda/granular-v3';root=g/'capture-v10';here=root/'evidence/qualification/tool';here.mkdir(parents=True);name='Level2/research/experiments/lambda/granular-v3/crates/granular-trace/target/debug/a.rmeta';proof=here/'unrelated-proof.json';proof.write_text(json.dumps({'path':str(repo/name),'sha256':'a'*64}));inventory={'eligible_files':[{'path':name}],'proof_scan_scopes':[str(here.relative_to(repo))]}
   with patch.object(m,'HERE',here),patch.object(m,'ROOT',root):
    with self.assertRaisesRegex(ValueError,'CURRENT_HASH_BOUND_PROOF_NAMES_CANDIDATE'):m.refuse_current_proof_references(repo,inventory)
 def test_original_selection_metadata_requires_exact_sha(self):
  with tempfile.TemporaryDirectory()as t:
   repo=Path(t).resolve();root=repo/'Level2/research/experiments/lambda/granular-v3/capture-v10';p=root/m.FIXED_INVENTORY_REL;p.parent.mkdir(parents=True);p.write_text(json.dumps({'path':'target/debug/a.rmeta','sha256':'b'*64}));inventory={'eligible_files':[],'proof_scan_scopes':[str(p.parent.relative_to(repo))]}
   with patch.object(m,'ROOT',root):
    with self.assertRaisesRegex(ValueError,'ORIGINAL_SELECTION_METADATA_CHANGED'):m.refuse_current_proof_references(repo,inventory)
if __name__=='__main__':unittest.main()
