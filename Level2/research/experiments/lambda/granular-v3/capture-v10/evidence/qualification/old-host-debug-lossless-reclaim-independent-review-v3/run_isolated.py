"""Explicit temporary-root free-space seam; unchanged V3 tests and production guards."""
import sys,os,tempfile,types,unittest
from pathlib import Path
from unittest.mock import patch
Q=Path(__file__).resolve().parents[1];D=Q/'old-host-debug-lossless-reclaim-tool-v3';sys.path.insert(0,str(D));import tool
original=os.statvfs;tempbase=Path(tempfile.gettempdir()).resolve()
def enough_for_temp(path):
 p=Path(path).resolve()
 if p.is_relative_to(tempbase):return types.SimpleNamespace(f_bavail=tool.MIN+tool.MARGIN+10*1024*1024,f_frsize=1)
 return original(path)
with patch.object(os,'statvfs',side_effect=enough_for_temp):result=unittest.TextTestRunner(verbosity=2).run(unittest.defaultTestLoader.discover(str(D),pattern='test_*.py'))
raise SystemExit(not result.wasSuccessful())
