"""Update the study guide from the actual v22 receipts."""
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
project = ROOT.parents[5]
path = project / 'Level2/reports/study-guide/edinburgh-study-guide.html'
text = path.read_text()
marker = 'id="approved-three-cell-20261106"'
start = text.index(marker) + len(marker)
end = text.index('</div>', start)
replacement = '''><p><b>Current continuation, 7 November:</b> Public local verification passed all 807 Python tests and the reviewed hosted-native evidence checks (action <code>d2f40cc6</code>, inner <code>963b6f89</code>). The new source freeze contains 46,004 entries, SHA-256 <code>e6be8f2f…fb7e1</code>. The strict source-transition gate passed (<code>40383359</code>) and independent native-preserving build validation passed (<code>9057ddcb</code>). The candidate retains the existing native binary; canonical build publication and archive/bridge renewal are pending. Earlier source closure <code>d279a914…f1c03</code> remains preserved, but it does not cover the new successor. Readiness remains 37/40, with 118 dispatches and 118 settlements; no new query was dispatched. W functional run <code>42305368965</code> passed all six positive and five negative cases in its local Linux fixture. Its complete 75,998,994-byte official ZIP is retained and SHA-verified; S3 preservation is pending. This is local functional evidence, not Lambda memory or performance qualification. Campaign admission remains false and the reserve remains unopened.</p>'''
old = text[start:end]
before = Path(__file__).resolve().parent / 'study-checkpoint-before-v22.html'
with before.open('x') as stream:
    stream.write(old)
path.write_text(text[:start] + replacement + text[end:])
print(str(path))
