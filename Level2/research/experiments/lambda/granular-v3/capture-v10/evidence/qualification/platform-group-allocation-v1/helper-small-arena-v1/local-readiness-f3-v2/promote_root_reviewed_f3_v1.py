from pathlib import Path
import json,hashlib,os,sys,datetime
R=Path('.').resolve();B=R/'evidence/qualification/platform-group-allocation-v1/helper-small-arena-v1/local-readiness-f3-v2';C=B/'local-readiness-candidate-f3-v2-clean.json';CANON=R/'evidence/qualification/telemetry-allocation-x86.json'
C_SHA='0c9c96a4b5cfd3f17bc110151236aa9a85f49b37a3a03b1b500e0703ebb0c15d';OLD_SHA='1b1ae89234f32af3618c1cad3becb67bc2bb49ce912abe4eb252b6de39a5d501'
def sha(p):
 h=hashlib.sha256()
 with p.open('rb') as f:
  for block in iter(lambda:f.read(8*1024*1024),b''):h.update(block)
 return h.hexdigest()
def atomic(path,data):
 temporary=path.with_name(path.name+'.f3-promotion-tmp');fd=os.open(temporary,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
 with os.fdopen(fd,'wb') as f:f.write(data);f.flush();os.fsync(f.fileno())
 os.replace(temporary,path)
def execute(directory):
 assert sha(C)==C_SHA and sha(CANON)==OLD_SHA and not (B/'promotion-result-v1.json').exists()
 d=json.loads(C.read_text());assert d['canonical_receipt_precondition_sha256']==OLD_SHA and d['main_campaign_admitted'] is False and d['physical_rss_hard_cap'] is False
 assert d['source_freeze_sha256']=='f3ed100778e539375e2363cea72c846b230b4018f3effacc1e2ac0edb7f02705' and d['build_manifest_sha256']=='eaa172c70e78112f4bf7a881b34a17450e871924eafc2a3a38d6af17dae7f3a9'
 assert 'controller_only_rebind' not in d and d['full_truststore_pressure_evidence']['helper_sha256']=='197369b9434606ae21c5221d56aa7a613d9122f45bd9ef048c6773e6e2702219'
 refs=d['evidence']+d['historical_context']['evidence_refs']
 for row in refs:
  rel=Path(row['path']);assert not rel.is_absolute() and '..' not in rel.parts
  p=R/rel;assert p.is_file() and not p.is_symlink() and p.resolve().is_relative_to(R) and p.stat().st_size==row['bytes'] and sha(p)==row['sha256'],row['path']
 from campaign import gate_is_current,require_telemetry_allocation_qualification
 assert gate_is_current(R,'build')
 allocation=json.loads((R/'config/telemetry-allocation-contract-v2.json').read_text())
 old=CANON.read_bytes();history=R/'evidence/qualification/history'/('telemetry-allocation-x86.json.'+OLD_SHA+'.json');history.parent.mkdir(exist_ok=True)
 if history.exists():assert sha(history)==OLD_SHA
 else:
  with history.open('xb') as f:f.write(old);f.flush();os.fsync(f.fileno())
 d['candidate_only']=False;d['root_review']={'method':'Independent current source/test/runtime review plus full evidence rehash and unchanged production gate validation','candidate_sha256':C_SHA,'prior_canonical_sha256':OLD_SHA,'evidence_refs_checked':len(refs),'main_campaign_admitted':False}
 payload=(json.dumps(d,sort_keys=True,indent=2)+'\n').encode()
 # Validate candidate with the normal gate without mutating canonical first.
 from unittest.mock import patch
 original_read=Path.read_text
 def read(path,*args,**kwargs):
  return payload.decode() if path.resolve()==CANON.resolve() else original_read(path,*args,**kwargs)
 with patch.object(Path,'read_text',read):require_telemetry_allocation_qualification(R,allocation)
 atomic(CANON,payload)
 try:require_telemetry_allocation_qualification(R,allocation)
 except BaseException:atomic(CANON,old);raise
 result={'status':'CURRENT_F3_LOCAL_READINESS_ACCEPTED_NOT_MAIN_ADMISSION','candidate_sha256':C_SHA,'canonical_sha256':sha(CANON),'prior_canonical_sha256':OLD_SHA,'evidence_refs_checked':len(refs),'main_campaign_admitted':False,'physical_rss_hard_cap':False,'created_utc':datetime.datetime.now(datetime.timezone.utc).isoformat()}
 out=B/'promotion-result-v1.json'
 with out.open('x') as f:json.dump(result,f,indent=2)
 return {'artifact_paths':[out,CANON,history],'status':result['status']}
if __name__=='__main__':
 sys.path.insert(0,str(R/'python'))
 from actions import run_action
 result=run_action(R,'promote-current-f3-local-readiness-root-reviewed',sys.argv,execute,inputs=[Path(__file__).resolve(),C,CANON],why='Accept exact current f3 local readiness evidence after independent root review, preserve prior canonical, validate unchanged allocation gate, rollback on error; no main admission/deployment/Lambda dispatch.')
 print(json.dumps({'action_id':result['action_id'],'status':result['status'],'result':result.get('result')},default=str))
