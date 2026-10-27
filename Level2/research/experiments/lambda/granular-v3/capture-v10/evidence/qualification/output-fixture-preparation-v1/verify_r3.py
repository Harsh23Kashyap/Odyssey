from pathlib import Path
import json
from prepare_fixtures import ROOT,canonical_json,sha256,validate_manifest,atomic_create
here=Path(__file__).resolve().parent;folder=here/'actual-fixtures-r3';path=folder/'manifest.json';manifest=json.loads(path.read_bytes());validate_manifest(manifest,folder,ROOT)
report={'status':'R3_FULL_PROVENANCE_VERIFIED_OFFLINE','manifest_sha256':sha256(path),'validator_source_sha256':sha256(here/'prepare_fixtures.py'),'fixtures':[{'identity':r['identity'],'artifact_sha256':r['artifact_sha256'],'artifact_bytes':r['artifact_bytes'],'logical_digest_sha256':r['logical_digest_sha256'],'schema':r['schema'],'native_types':r['native_types']} for r in manifest['fixtures']],'historical_manifests_present_unmodified_by_r3_command':{name:sha256(here/name/'manifest.json') for name in ('actual-fixtures-r1','actual-fixtures-r2')},'aws_calls':0,'campaign_invocations':0,'archive_status':'NOT_ARCHIVED','object_version_ids':None}
atomic_create(folder/'provenance-verification.json',canonical_json(report));print(json.dumps(report,sort_keys=True))
