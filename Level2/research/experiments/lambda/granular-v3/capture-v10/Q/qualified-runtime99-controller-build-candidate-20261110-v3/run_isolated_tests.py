import shutil
import sys
import tempfile
import unittest
from pathlib import Path

Q = Path(__file__).resolve().parent
CAP = Q.parents[1]

with tempfile.TemporaryDirectory(prefix='qualified-runtime99-v2-isolated-') as tmp:
    root = Path(tmp)
    (root / 'python').mkdir()
    (root / 'tests').mkdir()
    (root / 'config').mkdir()
    shutil.copy2(Q / 'staged/python/campaign.py', root / 'python/campaign.py')
    shutil.copy2(CAP / 'python/controller.py', root / 'python/controller.py')
    shutil.copy2(CAP / 'config/campaign.json', root / 'config/campaign.json')
    shutil.copy2(CAP / 'config/dataset-manifest.json', root / 'config/dataset-manifest.json')
    fixture_rel = Path('Q/qualified-runtime99-controller-build-candidate-20261110-v3')
    shutil.copytree(Q, root / fixture_rel)
    test_path = root / 'tests/test_campaign.py'
    shutil.copy2(Q / 'staged/tests/test_campaign.py', test_path)
    sys.path.insert(0, str(root / 'python'))
    sys.path.insert(0, str(root / 'tests'))
    sys.path.insert(2, str(CAP / 'python'))
    discovered = unittest.defaultTestLoader.discover(
        start_dir=str(root / 'tests'), pattern='test_campaign.py', top_level_dir=str(root / 'tests'))
    module = sys.modules['test_campaign']
    assert Path(module.campaign.__file__).resolve() == (root / 'python/campaign.py').resolve()
    def flatten(suite):
        for item in suite:
            if isinstance(item, unittest.TestSuite):
                yield from flatten(item)
            else:
                yield item
    focused = [test for test in flatten(discovered)
               if test.__class__ is module.QualifiedRuntime99ControllerBuildTests]
    suite = unittest.TestSuite(focused)
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    raise SystemExit(0 if result.wasSuccessful() else 1)
