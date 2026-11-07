"""Preserve prior helper/review and add per-item active-use revalidation."""
import hashlib
import os
from pathlib import Path

root = Path(__file__).resolve().parents[1]
helper = root / 'Q/uv_stale_extraction_recovery_v1.py'
old = helper.read_bytes()
history = root / 'Q/uv-stale-extraction-recovery-v1/history'
history.mkdir(exist_ok=False)
with (history / 'helper-before-peritem-active-check-v1.py').open('xb') as stream:
    stream.write(old); stream.flush(); os.fsync(stream.fileno())
text = old.decode()
needle = "        assert tree_identity(path) == row, 'CACHE_CHANGED_SINCE_PLAN'\n"
assert text.count(needle) == 1
text = text.replace(needle, needle + '        no_active_use([path])\n')
assert text.count("OUT / 'root-review-v1.json'") == 1
text = text.replace("OUT / 'root-review-v1.json'", "OUT / 'root-review-v2.json'")
helper.write_text(text)
issuer = root / 'Q/issue_uv_temp_recovery_review_v1.py'
new_issuer = root / 'Q/issue_uv_temp_recovery_review_v2.py'
source = issuer.read_text()
assert source.count("base / 'root-review-v1.json'") == 1
with new_issuer.open('x') as stream:
    stream.write(source.replace("base / 'root-review-v1.json'", "base / 'root-review-v2.json'"))
    stream.flush(); os.fsync(stream.fileno())
print('PER_ITEM_ACTIVE_RECHECK_ADDED', hashlib.sha256(helper.read_bytes()).hexdigest())
