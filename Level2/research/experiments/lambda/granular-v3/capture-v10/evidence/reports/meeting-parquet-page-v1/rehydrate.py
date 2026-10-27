import json,pathlib,hashlib,subprocess,sys,datetime
root=pathlib.Path.cwd();out=root/'evidence/reports/meeting-parquet-page-v1';a=root/'evidence/attempts/readiness/Q3-sf10-m10240-n1/b0fe236c-7545-4a24-b069-89aca8d5e700/artifact-index.json';idx=json.loads(a.read_text());chosen=next(x for x in idx['artifacts'] if x['source'].get('key','').endswith('trace-index.json'));data=(root/chosen['path']).read_bytes();assert len(data)==chosen['bytes'] and hashlib.sha256(data).hexdigest()==chosen['sha256'];(out/'trace-index.json').write_bytes(data)
receipts=out/'get-receipts.json';rows=json.loads(receipts.read_text()) if receipts.exists() else []
for n in map(int,sys.argv[1:]):
 assert len(rows)<3 and n not in [x['ordinal'] for x in rows]
 ref=next(x['remote_verification'] for x in idx['remote_only_trace_objects'] if x['source']['key'].endswith(f'chunk-{n:08d}.gtrace'))
 assert sum(x['bytes'] for x in rows)+ref['bytes']<=12*1024*1024
 dest=out/f'chunk-{n:08d}.gtrace';cmd=['aws','--profile','edinburgh-shyam','--region','us-west-1','s3api','get-object','--bucket',ref['bucket'],'--key',ref['key'],'--if-match',ref['etag']]
 if ref.get('version_id'):cmd+=['--version-id',ref['version_id']]
 cmd+=[str(dest)];start=datetime.datetime.now(datetime.timezone.utc).isoformat();r=subprocess.run(cmd,capture_output=True,text=True);assert r.returncode==0,r.stderr
 body=dest.read_bytes();actual=hashlib.sha256(body).hexdigest();assert len(body)==ref['bytes'] and actual==ref['sha256'];response=json.loads(r.stdout);assert response['ETag']==ref['etag']
 rows.append({'ordinal':n,'bytes':len(body),'sha256':actual,'source':ref,'request_command':cmd,'response':response,'started_utc':start,'finished_utc':datetime.datetime.now(datetime.timezone.utc).isoformat(),'verification':'FULL_GET_LENGTH_SHA256_AND_ETAG_MATCH'});receipts.write_text(json.dumps(rows,indent=2)+'\n');print(n,len(body),actual,flush=True)
