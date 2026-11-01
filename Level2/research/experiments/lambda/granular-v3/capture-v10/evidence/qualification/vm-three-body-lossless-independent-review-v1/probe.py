"""Synthetic reference-only census probe; never opens actual VM bodies."""
from pathlib import Path
import importlib.util,tempfile,json
from unittest.mock import patch
H=Path.cwd()/'evidence/qualification/vm-three-body-lossless-candidate-v1';s=importlib.util.spec_from_file_location('vm',H/'operations.py');o=importlib.util.module_from_spec(s);s.loader.exec_module(o)
verifier=o.p.old_verifier(o.ROOT)
with tempfile.TemporaryDirectory()as t:
 root=Path(t).resolve();scope=root/'evidence/qualification';scope.mkdir(parents=True);(root/'evidence/source').mkdir();(root/'evidence/build').mkdir();proof=scope/'old-guest-proof.json';proof.write_text(json.dumps({'path':o.p.PATHS[0],'status':'HISTORICAL_BODY_REFERENCE'}));plan={'files':[{'path':n,'sha256':str(i)*64}for i,n in enumerate(o.p.PATHS,1)]}
 with patch.object(o,'ROOT',root),patch.object(o.p,'old_verifier',return_value=verifier):hits=o.references(plan)
 assert hits==[]
 print(json.dumps({'path_only_VM_historical_reference_ignored':True,'synthetic_metadata':json.loads(proof.read_bytes()),'hits':hits,'actual_VM_body_opened':False},indent=2))
