"""Issue a bound review for four recoverable historical archive copies."""
import hashlib
import importlib.util
import json
from pathlib import Path

base = Path(__file__).resolve().parent
helper = base / 'release_four_archives_v1.py'
spec = importlib.util.spec_from_file_location('four_archive_release', helper)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)
inventory = module.check()
stable = {key: value for key, value in inventory.items() if key != 'free_bytes_before'}
assert inventory['item_count'] == 4 and inventory['release_bytes'] == 307546066
review = {
    'schema': 'qualification-archive-local-release-root-review-v1',
    'status': 'ROOT_APPROVED_EXACT_FOUR_ARCHIVE_RELEASE',
    'inventory_sha256': module.sha(module.canon(stable)),
    'helper_sha256': hashlib.sha256(helper.read_bytes()).hexdigest(),
    'release_bytes': inventory['release_bytes'],
    'strict_source_sha256': module.STRICT_SHA,
    'execute_authorized': True,
    'basis': 'Exact historical archive identities and prior full-object S3 verification. Retain sibling freeze documents, indices, all proof receipts, current source/CAS/native/toolchain inputs. Rehydrate exact objects and verify their hashes before historical archive replay.',
    'campaign_admission': False, 'deployment_authorized': False,
    'dispatch_authorized': False, 'reserve_access': False,
}
raw = module.canon(review)
module.durable(base / 'root-review-v1.json', raw)
module.durable(base / 'reviewed-inventory-v1.json', module.canon(stable))
print(json.dumps({'status': review['status'], 'review_sha256': module.sha(raw)}))
