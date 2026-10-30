"""Bounded DNS and certificate-verified HTTPS diagnosis; no AWS SDK or mutation."""
import concurrent.futures,datetime,json,subprocess
from pathlib import Path
hosts=['sts.us-west-1.amazonaws.com','us-west-1.signin.aws.amazon.com','example.com']
def probe(host):
 answer=subprocess.run(['dig','+time=2','+tries=1','@1.1.1.1',host,'A','+short'],capture_output=True,text=True,timeout=5)
 ips=[v for v in answer.stdout.splitlines() if v and all(c in '0123456789.' for c in v)]
 results=[]
 for ip in ips[:2]:
  p=subprocess.run(['curl','-4','-sSI','--connect-timeout','4','--max-time','6','--resolve',host+':443:'+ip,'https://'+host],capture_output=True,text=True,timeout=8)
  results.append(dict(address=ip,exit_code=p.returncode,result=(p.stdout+p.stderr)[:500]))
 return dict(host=host,addresses=ips,https=results)
if __name__=='__main__':
 with concurrent.futures.ThreadPoolExecutor(max_workers=3) as ex:rows=list(ex.map(probe,hosts))
 print(json.dumps(dict(time_utc=datetime.datetime.now(datetime.timezone.utc).isoformat(),scope='READ_ONLY_NO_AUTH_NO_SDK_NO_INVOKE',certificate_verification=True,results=rows),indent=2))
