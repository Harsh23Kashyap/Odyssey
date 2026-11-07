"""Issue exact root review for two audited recoverable archive encodings."""
import hashlib
import importlib.util
import json
import os
from pathlib import Path

base = Path(__file__).resolve().parent
helper = base / 'release_selected_archives_v1.py'
spec = importlib.util.spec_from_file_location('release_candidate', helper)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)
inventory = module.check()
stable = {k: v for k, v in inventory.items() if k != 'free_bytes_before'}
review = {
    'schema': 'selected-archive-cache-release-root-review-v1',
    'status': 'ROOT_APPROVED_EXACT_TWO_ARCHIVE_RELEASE',
    'inventory_sha256': hashlib.sha256(module.canonical(stable)).hexdigest(),
    'helper_sha256': hashlib.sha256(helper.read_bytes()).hexdigest(),
    'release_bytes': inventory['release_bytes'],
    'strict_source_sha256': module.STRICT_SHA,
    'execute_authorized': True,
    'basis': 'Exact local hashes and prior complete remote GET receipts; no direct current production dependency. Preserve all indices, receipts, source and native member bodies. Restore exact object and hash before any historical archive replay.',
    'campaign_admission': False, 'deployment_authorized': False,
    'dispatch_authorized': False, 'reserve_access': False,
}
assert review['release_bytes'] == 196437700
raw = module.canonical(review)
module.durable(base / 'root-review-v1.json', raw)
module.durable(base / 'reviewed-inventory-v1.json', module.canonical(stable))
print(json.dumps({'status': review['status'], 'review_sha256': hashlib.sha256(raw).hexdigest()}))
