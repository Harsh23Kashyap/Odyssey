"""Prepare source-frozen recovery tests with copied, immutable fixture bytes."""
import base64,hashlib,json
from pathlib import Path
OUT=Path(__file__).resolve().parent;CAP=OUT.parents[1];stage=OUT/'staged';tests=stage/'tests';(tests/'fixtures').mkdir(parents=True,exist_ok=True);aid='2f495869-014d-4cc3-a224-35f142190820';raw={}
for line in (CAP/'evidence/raw/overhead.jsonl').read_bytes().splitlines():
 r=json.loads(line)
 if r.get('attempt_id')==aid and r.get('record_type') in ['DISPATCH','OUTCOME']:raw[r['record_type'].lower()]=line
outcome=json.loads(raw['outcome']);b=(CAP/outcome['artifact_index_path']).parent
for name,file in [('request','request.json'),('artifact_index','artifact-index.json'),('helper','helper-capture-join.json'),('auditor','trace-auditor-receipt.json')]:raw[name]=(b/file).read_bytes()
raw['preservation']=(OUT/'archive-check-result.json').read_bytes();raw['config']=(CAP/'config/campaign.json').read_bytes()
fixture={'schema_version':1,'scope':'Copied captured records for offline controller unit tests only; temporary-root receipts and mocked cloud interfaces cannot establish campaign admission or current AWS object validity.','raw_b64':{k:base64.b64encode(v).decode() for k,v in raw.items()},'raw_sha256':{k:hashlib.sha256(v).hexdigest() for k,v in raw.items()}}
fp=tests/'fixtures/recorder-capacity-loss-v1.json';fp.write_text(json.dumps(fixture,sort_keys=True,indent=2)+'\n');fsha=hashlib.sha256(fp.read_bytes()).hexdigest()
header='''"""No-cloud recovery checks; fixture bytes are source-frozen, not live data."""
import base64,copy,hashlib,json,sys,tempfile,unittest
from pathlib import Path
from contextlib import ExitStack
from types import SimpleNamespace
from unittest.mock import patch,Mock
CAP=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(CAP/'python'));sys.path.insert(0,str(CAP/'tests'))
import controller as m
import test_recorder_fail_stop as failstop
assess=m._recorder_review_assess;digest=m._recorder_review_digest;strict_json=m._recorder_review_strict_json
_fixture_bytes=(Path(__file__).parent/'fixtures/recorder-capacity-loss-v1.json').read_bytes()
assert hashlib.sha256(_fixture_bytes).hexdigest()=="'''+fsha+'''"
_fixture=json.loads(_fixture_bytes);RAW={k:base64.b64decode(v,validate=True) for k,v in _fixture['raw_b64'].items()}
assert all(hashlib.sha256(v).hexdigest()==_fixture['raw_sha256'][k] for k,v in RAW.items())
DOC={k:strict_json(v) for k,v in RAW.items()}
AID="'''+aid+'''"
'''
pure=(OUT/'test_capacity_loss_candidate.py').read_text();pure=pure[pure.index('class CapacityReviewTests'):pure.index("if __name__=='__main__':")];a=pure.index(' @classmethod');z=pure.index(' @staticmethod',a);pure=pure[:a]+''' @classmethod
 def setUpClass(cls):
  cls.args=[copy.deepcopy(DOC[k]) for k in ['dispatch','outcome','request','artifact_index','helper','auditor','preservation']]
  cls.args[6]['test_fixture_only']=True;cls.bind(cls.args)
'''+pure[z:]
body=(OUT/'test_staged_receipt_integration.py').read_text();body=body[body.index('class ReceiptLoaderTests'):body.index("if __name__=='__main__':")];body=body.replace('RecorderFailStopTests()', 'failstop.RecorderFailStopTests()');a=body.index('  rows={};raws={}');z=body.index('  ledger=m.ledger_path(root,',a)
body=body[:a]+'''  rows={'DISPATCH':copy.deepcopy(DOC['dispatch']),'OUTCOME':copy.deepcopy(DOC['outcome'])};raws={'DISPATCH':RAW['dispatch'],'OUTCOME':RAW['outcome']}
  outcome=rows['OUTCOME'];base=Path(outcome['artifact_index_path']).parent
  for key,name in [('request','request.json'),('artifact_index','artifact-index.json'),('helper','helper-capture-join.json'),('auditor','trace-auditor-receipt.json')]:
   target=root/base/name;target.parent.mkdir(parents=True,exist_ok=True);target.write_bytes(RAW[key])
  (root/'config').mkdir();(root/'config/campaign.json').write_bytes(RAW['config']);config=copy.deepcopy(DOC['config']);(root/'evidence/source').mkdir(parents=True);(root/'evidence/source/freeze.json').write_text('{"fixture":true}\\n')
'''+body[z:]
body=body.replace("dest.write_bytes((OUT/'archive-check-result.json').read_bytes())","dest.write_bytes(RAW['preservation'])").replace("assessment=json.loads((OUT/'candidate-real-assessment-v3.json').read_text())","assessment={'raw_evidence_sha256':{k:hashlib.sha256(RAW[k]).hexdigest() for k in ['dispatch','outcome','request','artifact_index','helper','auditor','preservation']}}")
assert 'OUT/' not in body and "evidence/raw/overhead.jsonl').read_bytes()" not in body
output=tests/'test_recorder_capacity_review.py';output.write_text(header+'\n'+pure+'\n'+body+"\nif __name__=='__main__':unittest.main(verbosity=2)\n")
print(json.dumps({'test_file':str(output),'test_sha256':hashlib.sha256(output.read_bytes()).hexdigest(),'fixture_bytes':fp.stat().st_size,'fixture_sha256':fsha,'installed_source_changed':False}))
