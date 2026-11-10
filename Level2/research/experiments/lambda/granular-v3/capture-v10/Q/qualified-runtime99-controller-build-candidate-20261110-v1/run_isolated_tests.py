import importlib.util
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

CAP = Path('/Users/harshkashyap/Projects/Research/University of Edinburgh/Level2/research/experiments/lambda/granular-v3/capture-v10')
Q = CAP / 'Q/qualified-runtime99-controller-build-candidate-20261110-v1'
PYTHON = Path('/Users/harshkashyap/.cache/edinburgh-granular-v3/controller-runtime-v1/bin/python')

with tempfile.TemporaryDirectory(prefix='qualified-runtime99-isolated-') as tmp:
    root = Path(tmp)
    (root / 'python').mkdir()
    (root / 'tests').mkdir()
    (root / 'config').mkdir()
    shutil.copy2(Q / 'staged/python/campaign.py', root / 'python/campaign.py')
    shutil.copy2(CAP / 'python/controller.py', root / 'python/controller.py')
    shutil.copy2(CAP / 'config/campaign.json', root / 'config/campaign.json')
    shutil.copy2(CAP / 'config/dataset-manifest.json', root / 'config/dataset-manifest.json')
    test_path = root / 'tests/test_campaign.py'
    shutil.copy2(Q / 'staged/tests/test_campaign.py', test_path)
    sys.path.insert(0, str(root / 'python'))
    sys.path.insert(1, str(CAP / 'python'))
    spec = importlib.util.spec_from_file_location('isolated_test_campaign', test_path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    assert Path(module.campaign.__file__).resolve() == (root / 'python/campaign.py').resolve()
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(module.QualifiedRuntime99ControllerBuildTests)
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    raise SystemExit(0 if result.wasSuccessful() else 1)
