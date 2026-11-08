"""Record independent root review and rerun focused corrected behavior checks."""
import hashlib,json,subprocess,sys
from pathlib import Path
cap=Path(__file__).resolve().parents[2];candidate=Path(__file__).resolve().parent
source=candidate/'python/campaign.py';base=cap/'python/campaign.py'
assert hashlib.sha256(source.read_bytes()).hexdigest()=='9b0dad6fc3a4ba5b7bbf0439993de7763c7662b607332863616a9a9e5231181f'
assert hashlib.sha256(base.read_bytes()).hexdigest()=='3e65a33fa6f0d8795ae8c1909d1ae5764afbf10bd3c1061edb3b671f59a9ba7a'
p=subprocess.run([sys.executable,'-B','-m','unittest','discover','-s',str(candidate/'tests'),'-v'],cwd=cap,text=True,capture_output=True)
out=candidate/'root-review-v1';out.mkdir(exist_ok=False)
(out/'tests.stdout.log').write_text(p.stdout);(out/'tests.stderr.log').write_text(p.stderr)
r={'status':'REVIEWED_ISOLATED_CANDIDATE_FOR_INTEGRATION_ONLY' if p.returncode==0 else 'REJECTED','exit_code':p.returncode,'candidate_sha256':hashlib.sha256(source.read_bytes()).hexdigest(),'base_sha256':hashlib.sha256(base.read_bytes()).hexdigest(),'reviewed_findings':['V1 undefined stress_module_ref regression corrected','Full qualification return exercised with historical and current proof roles','Historical exact proof evaluated before child collection','Other current gates and final qualification remain mandatory','Direct dispatch AST unchanged'],'installation':False,'campaign_admission':False,'worker_or_cloud_calls':False,'remaining':['Combined platform-scope correction review','Broader offline verification','Actual-byte source closure and strict controller transition']}
(out/'review.json').write_text(json.dumps(r,indent=2)+'\n');print(json.dumps(r));raise SystemExit(p.returncode)
