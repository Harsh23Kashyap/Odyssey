python3 -B - <<'PY'
from pathlib import Path
import sys,os
C=Path('Level2/research/experiments/lambda/granular-v3/capture-v10').resolve();sys.path.insert(0,str(C/'python'));import actions
N=C/'evidence/qualification/current-output-w-hosted-v5';p=N/'test_W_v5_repair.py'
def f(r):
 (N/'test-before-exact-dataset-manifest-include.py').write_bytes(p.read_bytes());s=p.read_text().replace("{'testdata/output-fixture/W1000.json','testdata/output-fixture/W10000.json','testdata/output-fixture/W100000.json'})","{'config/dataset-manifest.json','testdata/output-fixture/W1000.json','testdata/output-fixture/W10000.json','testdata/output-fixture/W100000.json'})");p.write_text(s);actions.subprocess_checked([sys.executable,'-B',str(p)],C,r,name='six-W-v5-tests',env={**os.environ,'PYTHONDONTWRITEBYTECODE':'1'});return {'tests':6,'production_code_changed':False,'fixture_expectation_includes_actual_dataset_manifest':True}
print(actions.run_action(C,'correct-exact-overlay-include-inventory-test-and-rerun',[sys.executable,'-B',str(p)],f,inputs=[],why='Preserve failed test expectation; actual Rust also includes frozen dataset-manifest.json, retain strict exact path inventory.'))
PY