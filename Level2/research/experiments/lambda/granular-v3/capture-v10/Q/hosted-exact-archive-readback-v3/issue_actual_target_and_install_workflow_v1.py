import json,hashlib,os,types
from pathlib import Path
from datetime import datetime,timezone
cap=Path.cwd(); repo=cap.parents[5]; base='Q/hosted-exact-archive-readback-v3/'
def ref(path,root=cap):
 b=(root/path).read_bytes(); return {'path':path,'bytes':len(b),'sha256':hashlib.sha256(b).hexdigest()}
def write(path,obj):
 p=cap/path; p.parent.mkdir(parents=True,exist_ok=True)
 with p.open('x') as f: json.dump(obj,f,sort_keys=True,indent=2); f.write('\n'); f.flush(); os.fsync(f.fileno())
 fd=os.open(p.parent,os.O_RDONLY); os.fsync(fd); os.close(fd)
reader=ref(base+'stream_exact_archive_signed_get_v3.py'); policy=ref(base+'candidate-policy-v3.json'); wf=ref(base+'workflow_hosted_exact_archive_candidate_v3.yml'); assert reader['sha256']=='a283135ece8b5f7cccbf3f791f697987e57f16809746a100385a900775bea564' and policy['sha256']=='538d1b8d8032a092d4fd7936f4d1bd554f45231bddc946889cbb11108cc6c1b4' and wf['sha256']=='e38d0ab5785a3de1806c05521e2a3d1f77c2ccd439a10d44e5bdde5fde5c25df'
registered='.github/workflows/edinburgh-granular-v3-native-package-retention.yml'; old=ref(registered,repo); assert old['sha256']=='7caaab66a2c1c095b787857a17c048fa16dcdd586f9e097a1297b2d8fde244f2'
installbase=base+'workflow-installation-v1/'; before=installbase+'registered-beforeimage-v2.yml'; p=cap/before; p.parent.mkdir(parents=True,exist_ok=False); p.open('xb').write((repo/registered).read_bytes()); fd=os.open(p,os.O_RDONLY); os.fsync(fd); os.close(fd)
write(installbase+'root-review.json',{'schema':'hosted-exact-v3-workflow-install-root-review-v1','reviewed_by':'root','reviewed_utc':datetime.now(timezone.utc).isoformat(),'beforeimage_ref':ref(before),'candidate_ref':wf,'reader_ref':reader,'policy_ref':policy,'local_workflow_install_authorized':True,'git_push_authorized':True,'dispatch_authorized':False,'lambda_invoked':False,'source_runtime_changed':False})
write(installbase+'STARTED.json',{'status':'STARTED','registered_beforeimage':old,'candidate_ref':wf,'query_invoked':False})
tmp=repo/(registered+'.granular-v3-tmp'); body=(cap/wf['path']).read_bytes()
with tmp.open('xb') as f: f.write(body); f.flush(); os.fsync(f.fileno())
os.chmod(tmp,0o644); os.replace(tmp,repo/registered); fd=os.open((repo/registered).parent,os.O_RDONLY); os.fsync(fd); os.close(fd); assert ref(registered,repo)['sha256']==wf['sha256']
write(installbase+'terminal.json',{'status':'LOCAL_V3_MANUAL_GET_WORKFLOW_INSTALLED_NOT_DISPATCHED','registered_ref':ref(registered,repo),'beforeimage_ref':ref(before),'query_invoked':False,'lambda_invoked':False})
v5='Q/historical-inactive-artifact-preservation-v5/'; upload=json.loads((cap/(v5+'upload-run-v1/result-v1.json')).read_text()); assert upload['archive_bytes']==389810336 and upload['archive_sha256']=='f144d03d1059921a4f65b211fdd4447fe31501cbc2501facc0a9a9358799000d' and upload['status']=='MULTIPART_COMPLETE_UPLOAD_ONLY_FULL_GET_PENDING'
obj={'bucket':upload['bucket'],'region':'us-west-1','expected_bucket_owner':'356764711652','key':upload['key'],'bytes':upload['archive_bytes'],'sha256':upload['archive_sha256'],'etag':upload['etag'],'version_id':upload['version_id'],'presigned_host':'harsh-lambda-full-v1-356764711652.s3.us-west-1.amazonaws.com'}
evidence=[ref(v5+x) for x in ('root-preservation-review-v1.json','upload-run-v1/result-v1.json','stream_preserve_inactive_artifacts_v5.py','upload-run-v1/operations.jsonl','prelaunch-storage-forecast-v1.json')]
target={'schema':'hosted-exact-archive-target-v1','status':'TARGET_BYTES_PINNED_PENDING_ROOT_REVIEW','campaign_id':'lambda-granular-v3-capture-r10','object':obj,'member_manifest_ref':ref(v5+'inventory-v5.json'),'member_count':22,'logical_bytes':391718533,'upload_evidence_refs':evidence}
tpath=base+'targets/historical-cache-v5.json'; write(tpath,target)
files={'reader':reader,'tests':ref(base+'test_stream_exact_archive_signed_get_v3.py'),'workflow_candidate':wf,'registered_workflow':ref(registered,repo),'registered_workflow_beforeimage':ref('Q/hosted-exact-archive-readback-v2/registered-workflow-beforeimage-v1.yml'),'pure_verifier':ref('Q/retired-build-cache-retention-v1/v2/verify_full_get_v2.py')}
review={'schema':'hosted-exact-archive-readback-root-review-v3','status':'ROOT_APPROVED_HOSTED_EXACT_ARCHIVE_READBACK_V3','reviewed_by':'root','reviewed_utc':datetime.now(timezone.utc).isoformat(),'campaign_id':'lambda-granular-v3-capture-r10','repository':'Harsh23Kashyap/Odyssey','branch':'codex/lambda-granular-v3-r10','workflow_id':408424526,'policy_ref':policy,'target_manifest_ref':ref(tpath),'target_object':obj,'member_manifest_ref':target['member_manifest_ref'],'upload_evidence_refs':evidence,'get_only_authorized':True,'reviewed_files':files,'local_removal':False,'campaign_admission':False,'deployment_authorized':False,'query_invoked':False,'aws_credentials_used':False,'head_authorized':False,'put_authorized':False,'delete_authorized':False,'lambda_invocation':False,'reserve_access':False,'workflow_installation_ref':ref(installbase+'terminal.json'),'max_hosted_runs':1,'max_runner_minutes':30,'runner_usage_forecast':'One hosted Linux readback job; max 30 minutes. Monetary runner charge not asserted; S3 full-read transfer forecast recorded separately.'}
rpath=base+'reviews/historical-cache-v5-root-review-v1.json'; write(rpath,review)
m=types.ModuleType('root_checked_v3_reader'); m.__file__=str(cap/reader['path']); exec(compile((cap/reader['path']).read_bytes(),m.__file__,'exec'),m.__dict__); pol,t,r,_=m.validate_review(cap,ref(rpath)['sha256'],tpath,ref(tpath)['sha256'],rpath); m.load_pure_verifier(cap,pol)
write(base+'local-actual-review-validation-v1.json',{'status':'ACTUAL_V5_TARGET_AND_V3_REVIEW_VALIDATED_LOCALLY_NOT_HOSTED_RUN','target_ref':ref(tpath),'review_ref':ref(rpath),'registered_workflow_ref':ref(registered,repo),'network_used':False,'query_invoked':False})
print(json.dumps({'status':'WORKFLOW_INSTALLED_AND_ACTUAL_REVIEW_TARGET_VALIDATED_NOT_DISPATCHED','review_ref':ref(rpath),'target_ref':ref(tpath),'workflow_ref':ref(registered,repo)}))
