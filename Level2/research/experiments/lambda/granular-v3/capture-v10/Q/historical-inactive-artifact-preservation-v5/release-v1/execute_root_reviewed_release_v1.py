"""Execute the exact reviewed V5 local release once under the campaign lock."""
import hashlib
import json
import sys
import types
from pathlib import Path

root = Path.cwd()
sys.path.insert(0, str(root / 'python'))
from actions import campaign_lock

rel = 'Q/historical-inactive-artifact-preservation-v5/release-v1/release_local_cache_v5.py'
body = (root / rel).read_bytes()
assert hashlib.sha256(body).hexdigest() == 'a22ce60d4a00280030510b8402ea185682e7f27f02326e8f3c411c1095d136e5'
mod = types.ModuleType('root_pinned_release_v5')
mod.__file__ = str(root / rel)
exec(compile(body, mod.__file__, 'exec'), mod.__dict__)
with campaign_lock(root):
    result = mod.release(root, 'de1193d20ffc3fa29c39a5de956c17d2035b06210a17600f8c5a79bbed8fc70b', True)
print(json.dumps(result, sort_keys=True))
