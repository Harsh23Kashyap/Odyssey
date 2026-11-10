"""Read one identified trace chunk for an illustrative page example."""
from pathlib import Path
import datetime
import hashlib
import json
import sys

import boto3
from botocore.config import Config

folder = Path(__file__).resolve().parent
root = folder.parents[1]
output = folder / 'chunk-107-v1'
observation = json.loads((root / 'Q/worked-join-example-20261110-v1/outcome.raw.json').read_bytes())
index = observation['observation']['trace_index']
chunk = index['chunks'][107]
assert chunk['bytes'] <= 4 * 1024 * 1024
inventory = json.loads((root / observation['artifact_index_path']).read_bytes())
reference = next(item['remote_verification'] for item in inventory['remote_only_trace_objects']
                 if item['remote_verification']['sha256'] == chunk['sha256'])
client = boto3.Session(profile_name='edinburgh-shyam', region_name='us-west-1').client(
    's3', config=Config(connect_timeout=5, read_timeout=15,
                       retries={'total_max_attempts': 1}, s3={'addressing_style': 'path'}))
response = client.get_object(Bucket=reference['bucket'], Key=reference['key'], IfMatch=reference['etag'])
raw = response['Body'].read()
assert len(raw) == chunk['bytes'] and hashlib.sha256(raw).hexdigest() == chunk['sha256']
(output / chunk['filename']).write_bytes(raw)
sys.path.insert(0, str(root / 'python'))
from trace_reader import events

subset = dict(index, chunks=[chunk])
decoded = list(events(output, subset))
(output / 'trace-index-subset.json').write_text(json.dumps(subset, indent=2) + '\n')
ends = [event for event in decoded if event['boundary'] == 'parquet.codec.decompress' and event['kind'] == 2]
result = {
    'status': 'MIDDLE_CHUNK_VERIFIED_AND_DECODED',
    'utc': datetime.datetime.now(datetime.timezone.utc).isoformat(),
    'attempt_id': observation['attempt_id'], 'cell_id': observation['cell_id'],
    'chunk': chunk, 'remote_reference': reference, 'events_decoded': len(decoded),
    'codec_end_events': len(ends), 'whole_trace_reverified': False,
    'script_sha256': hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
    'reader_sha256': hashlib.sha256((root / 'python/trace_reader.py').read_bytes()).hexdigest(),
    'cloud_dispatch': False, 'reserve_access': False,
}
for end in ends:
    selected = [event for event in decoded if event['page_id'] == end['page_id'] and
                (event['boundary'].startswith('parquet.page.') or event['boundary'].startswith('parquet.codec.'))]
    names = {event['boundary'] for event in selected}
    begins = [event for event in selected if event['boundary'] == 'parquet.codec.decompress'
              and event['kind'] == 1 and event['span_id'] == end['span_id']]
    if {'parquet.page.sizes', 'parquet.codec.bytes'} <= names and len(begins) == 1:
        result.update(example_page_id=end['page_id'], page_events=selected)
        break
(output / 'result.json').write_text(json.dumps(result, indent=2) + '\n')
print(json.dumps({key: value for key, value in result.items() if key not in ('page_events', 'remote_reference')}))
