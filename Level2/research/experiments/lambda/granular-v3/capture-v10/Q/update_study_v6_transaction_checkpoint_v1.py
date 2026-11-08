"""Update the current study checkpoint with the actual failed suite and verified rollback."""
import re
from pathlib import Path
r=Path(__file__).resolve().parents[1];p=r.parents[4]/'reports/study-guide/edinburgh-study-guide.html';raw=p.read_text()
pattern=r'(<p id="checkpoint-w18-20261107">)(.*?)(</p>)'
m=re.search(pattern,raw,re.S);assert m
extra=' <b>Controller integration check, 8 November:</b> The canonical merged Python suite ran 861 tests and reported two failures and three errors. The installation transaction restored all eight original source files; the original source-freeze and build manifests were also hash-verified unchanged. The failing checks concern archive-index setup and historical source/reference fixtures; corrections are being investigated without weakening the production identity checks. This run did not qualify the new controller, deploy a worker, or dispatch a query. <a href="../../research/experiments/lambda/granular-v3/capture-v10/Q/runtime99-cohort-observer-transition-v1/install-transaction-v1/rollback-verification-v1.json">Verified rollback evidence</a>.'
assert 'Controller integration check, 8 November' not in m.group(2)
p.write_text(raw[:m.start(2)]+m.group(2)+extra+raw[m.end(2):]);print('Current study checkpoint updated from actual transaction and rollback evidence')
