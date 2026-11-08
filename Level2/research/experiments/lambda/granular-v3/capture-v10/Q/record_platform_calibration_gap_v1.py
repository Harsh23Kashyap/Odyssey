"""Preserve incomplete platform-calibration evidence without claiming admission."""
from pathlib import Path
import hashlib,json,os
root=Path(__file__).resolve().parents[1]
a=root/'evidence/actions/0b3ad9abf7764ea68ed1ed5244287928/terminal.json';raw=a.read_bytes();r=json.loads(raw)['result'];assert r['platform_gate_eligible'] is False and r['current_cohort_runtime_done_complete'] is True
p=root/'evidence/platform/calibration/e24d9127dfd945d7b31ed1c550785f90/index.json';b=p.read_bytes();d=json.loads(b)
missing=[x for x in d['joins'] if x['status'] not in ('JOINED','NOT_APPLICABLE_PROVEN_PRESEND','NOT_APPLICABLE_DEFINITE_REJECTION')]
bad=[x for x in d['environment_integrity'] if not x['integrity_complete']]
out=root/'Q/platform-calibration-gap-checkpoint-v1';out.mkdir(exist_ok=False)
v={'status':'INCOMPLETE_NOT_ADMITTED','terminal_ref':{'path':str(a.relative_to(root)),'sha256':hashlib.sha256(raw).hexdigest()},'index_ref':{'path':str(p.relative_to(root)),'sha256':hashlib.sha256(b).hexdigest()},'current_runtime_done_complete':True,'current_attempt_count':len(r['current_cohort_attempt_ids']),'unresolved_report_joins':missing,'environment_integrity_failures':bad,'gate_written':False,'no_attempt_retried':True}
(out/'result.json').write_text(json.dumps(v,indent=2)+'\n')
text='\n\nPlatform-calibration collection completed but is **not admitted**. All 261 current-cohort runtime-done records are complete. The historical transport-ambiguity attempt remains request-ID unknown; the proven-presend attempt is correctly typed N/A. One environment retains a recorded invocation-drain failure/export error. The queued continuation stopped before dispatch. Normal overhead was then started independently under its actual readiness prerequisite; final qualification still requires resolving the platform gate. [Exact diagnostic checkpoint](capture-v10/Q/platform-calibration-gap-checkpoint-v1/result.json). No failed evidence was removed and no platform gate was promoted.\n'
with (root.parent/'ENGINEERING-JOURNAL.md').open('a') as f:f.write(text);f.flush();os.fsync(f.fileno())
guide=root.parents[4]/'reports/study-guide/edinburgh-study-guide.html';g=guide.read_text();old='Platform-calibration collection is active.';assert g.count(old)==1
guide.write_text(g.replace(old,'Platform-calibration collection finished without admission: all 261 current runtime-done records are complete, but a historical unknown request and an environment export failure still block its platform gate. Overhead is proceeding independently under its readiness prerequisite.'))
print(json.dumps(v))
