"""Synthetic census absolute-path regression; subprocess outputs mocked, no root lock."""
import sys,tempfile,json
from pathlib import Path
from unittest.mock import patch
Q=Path(__file__).resolve().parents[1];sys.path.insert(0,str(Q/'old-host-debug-lossless-reclaim-tool-v3'))
import tool as t
import test_tool
with tempfile.TemporaryDirectory()as tmp:
 root=Path(tmp).resolve();plan=test_tool.Tool().fixture(root);plan['files'][0]['path']='target/debug/selected-bin';scope=root/'scope';scope.mkdir();hit=scope/'new-absolute-reference.json';hit.write_text(json.dumps({'qualified_binary':str(root/'target/debug/selected-bin')}));plan['reference_scan_scopes']=['scope']
 def command(args,**kwargs):
  if args[0]=='rg':return type('Result',(),{'returncode':0,'stderr':'','stdout':str(hit)+'\n'})()
  return type('Result',(),{'returncode':1 if args[0].endswith('lsof')else 0,'stderr':'','stdout':''})()
 with patch.object(t.subprocess,'run',side_effect=command):
  try:t.fresh_inspection(root,plan,[])
  except ValueError as error:assert str(error).startswith('NEW_OR_CHANGED_REFERENCE_HIT:')
  else:raise AssertionError('unknown absolute reference accepted')
 print('PRIOR_ABSOLUTE_REFERENCE_REPRO_NOW_REFUSED_BEFORE_WRITE')
