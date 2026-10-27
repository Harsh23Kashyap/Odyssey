"""Read-only exact V6 scope validation for the original recovered session; no network."""
import hashlib,importlib.util,json,pathlib
ROOT=pathlib.Path(__file__).resolve().parents[3]
SID='ae812e30-e50a-489e-a9c7-8c71a257f80f'
EXPECTED={'adace5ad-5727-4ffc-81ef-85443f0fe1e9','b8731b38-cc9b-4662-9518-9b2c3f368d0c'}
DRIVER='evidence/qualification/partial-audit-continuation-v1/bounded-readiness-driver-v6/run_bounded_readiness.py'
SHA='d45d33d7c7289eb24544daa9f7082450dc266f5fb6a7b94ba43e8fa832f72d7a'
def main():
 p=ROOT/DRIVER;assert hashlib.sha256(p.read_bytes()).hexdigest()==SHA,'PINNED_V6_CHANGED'
 s=importlib.util.spec_from_file_location('original_recovered_session_v6',p);m=importlib.util.module_from_spec(s);s.loader.exec_module(m)
 ledger=ROOT/m.ANALYSIS_LEDGER_RELATIVE;raw=ledger.read_bytes();rows=[json.loads(l)for l in raw.splitlines()]
 ds=[r for r in rows if r.get('record_type')=='DISPATCH'and(r.get('session_id')or r.get('attempt_id'))==SID];ts=[r for r in rows if r.get('record_type')in('OUTCOME','RESOLUTION')and(r.get('session_id')or r.get('attempt_id'))==SID]
 assert len(ds)==len(ts)==1,'EXACT_RECOVERED_DISPATCH_AND_TERMINAL_REQUIRED'
 t=ts[0];p=m._rooted_regular_file(ROOT,t['evidence_path'],'RECOVERY_EVIDENCE_UNSAFE');assert hashlib.sha256(p.read_bytes()).hexdigest()==t['evidence_sha256'],'RECOVERY_EVIDENCE_HASH_MISMATCH';e=json.loads(p.read_bytes())
 assert e.get('status')=='ROOT_RECONCILED_CLOSED_SUCCESS'and e.get('worker_or_auditor_invocations_performed')==0,'RECOVERED_SCHEMA_REQUIRED'
 found=m.validate_nonreserve_session(ROOT,ds[0],t,e,SID,EXPECTED);assert found==EXPECTED,'EXACT_TWO_QUERY_SET_REQUIRED'
 print(json.dumps({'status':'ORIGINAL_RECOVERED_SESSION_STRICT_V6_SCOPE_VERIFIED','session_id':SID,'query_ids':sorted(found),'driver_sha256':SHA,'terminal_evidence_path':str(p.relative_to(ROOT)),'terminal_evidence_sha256':t['evidence_sha256'],'analysis_ledger_snapshot_sha256':hashlib.sha256(raw).hexdigest(),'worker_invocations':0,'lambda_invocations':0,'aws_calls':0,'ledger_writes':0,'http_invoke_response':'NOT_RECOVERED_NOT_ASSERTED'},sort_keys=True))
if __name__=='__main__':main()
