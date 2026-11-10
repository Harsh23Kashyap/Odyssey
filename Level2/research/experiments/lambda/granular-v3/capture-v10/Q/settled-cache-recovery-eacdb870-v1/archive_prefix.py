import pathlib,json,hashlib,subprocess,datetime
p=pathlib.Path('Level2/research/experiments/lambda/granular-v3/capture-v10/Q/settled-cache-recovery-eacdb870-v1')
f=p/'overhead-710-prefix.jsonl.gz'; sha='57164b92d4ca694951b8cfe06ea7fd0bd22765732d406273188129eaefd59d4d'
assert f.stat().st_size==32122944 and hashlib.sha256(f.read_bytes()).hexdigest()==sha
key='campaigns/lambda-granular-v3-capture-r10/engineering/closed-prefixes/'+sha+'/overhead-710-prefix.jsonl.gz'
base=['aws','--profile','edinburgh-shyam','--region','us-west-1','--cli-connect-timeout','10','--cli-read-timeout','120','s3api']
result={'schema_version':1,'campaign_id':'lambda-granular-v3-capture-r10','bucket':'harsh-lambda-full-v1-356764711652','key':key,'sha256':sha,'bytes':f.stat().st_size,'started_utc':datetime.datetime.now(datetime.timezone.utc).isoformat(),'lambda_invocations':0}
def run(args):
 r=subprocess.run(base+args,capture_output=True,text=True);return {'exit_code':r.returncode,'stdout':r.stdout,'stderr':r.stderr}
result['put']=run(['put-object','--bucket',result['bucket'],'--key',key,'--body',str(f),'--if-none-match','*','--metadata','sha256='+sha])
if result['put']['exit_code'] and 'PreconditionFailed' not in result['put']['stderr']:
 result['status']='PUT_FAILED'
else:
 tmp=p/'remote-verification.gz'; assert not tmp.exists()
 result['get']=run(['get-object','--bucket',result['bucket'],'--key',key,str(tmp)])
 if result['get']['exit_code']==0:
  result['remote_sha256']=hashlib.sha256(tmp.read_bytes()).hexdigest();result['remote_bytes']=tmp.stat().st_size
  assert result['remote_sha256']==sha and result['remote_bytes']==result['bytes']
  result['status']='FULL_REMOTE_BYTES_VERIFIED';tmp.unlink()
 else:result['status']='GET_FAILED'
result['finished_utc']=datetime.datetime.now(datetime.timezone.utc).isoformat()
with (p/'s3-prefix-archive-result.json').open('x') as out:json.dump(result,out,indent=2)
print(result['status'])
