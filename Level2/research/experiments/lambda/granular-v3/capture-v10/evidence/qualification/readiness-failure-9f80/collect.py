from pathlib import Path
import json,hashlib,boto3
root=Path(__file__).resolve().parents[3]
base=root/'evidence/attempts/readiness/Q3-sf2-m10240-n1/9f80c58e-9b83-4dd6-8a16-6368ea23e671'
r=json.loads((base/'request.json').read_text()); client=boto3.Session(profile_name='edinburgh-shyam',region_name='us-west-1').client('s3')
out=Path(__file__).resolve().parent; prefix=r['artifact_prefix']+'/'
response=client.list_objects_v2(Bucket=r['artifact_bucket'],Prefix=prefix,MaxKeys=1000)
if response.get('IsTruncated'): raise ValueError('DIAGNOSTIC_LIST_CAP_EXCEEDED')
rows=[]
for obj in response.get('Contents',[]):
 row={'key':obj['Key'],'bytes':obj['Size'],'etag':obj['ETag']}
 if obj['Size']<=1024*1024 and obj['Key'].endswith(('.json','.jsonl')):
  reply=client.get_object(Bucket=r['artifact_bucket'],Key=obj['Key']); body=reply['Body']
  try:data=body.read(1024*1024+1)
  finally:body.close()
  sha=hashlib.sha256(data).hexdigest()
  if len(data)!=obj['Size'] or reply.get('Metadata',{}).get('sha256') not in (None,sha):raise ValueError('DIAGNOSTIC_IDENTITY_MISMATCH')
  dest=out/'objects'/sha;dest.parent.mkdir(exist_ok=True)
  if dest.exists() and dest.read_bytes()!=data:raise ValueError('LOCAL_IDENTITY_COLLISION')
  dest.write_bytes(data);row.update(sha256=sha,path=str(dest.relative_to(root)))
 rows.append(row)
(out/'index.json').write_text(json.dumps({'attempt_id':r['attempt_id'],'bucket':r['artifact_bucket'],'prefix':prefix,'scope':'bounded read-only failure diagnostics; no invocation; no reserve','objects':rows},indent=2)+'\n')
print(json.dumps({'objects':len(rows),'downloaded_controls':sum('path'in row for row in rows)}))
