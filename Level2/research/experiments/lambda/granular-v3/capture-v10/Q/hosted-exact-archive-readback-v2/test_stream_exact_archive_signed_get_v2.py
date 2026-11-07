from __future__ import annotations
import gzip, hashlib, importlib.util, io, json, tarfile, tempfile, time, unittest
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import quote, urlencode

SCRIPT=Path(__file__).with_name('stream_exact_archive_signed_get_v2.py')
spec=importlib.util.spec_from_file_location('hosted_exact_archive_candidate_v2',SCRIPT)
mod=importlib.util.module_from_spec(spec); spec.loader.exec_module(mod)
TARGET_REL='Q/hosted-exact-archive-readback-v2/targets/current-retired-build-cache-v1.json'

def fixture_archive(payload=b'fixture data',expected_payload=None):
 expected=payload if expected_payload is None else expected_payload
 row={'path':'cache/one.bin','bytes':len(expected),'sha256':hashlib.sha256(expected).hexdigest(),'mode':0o640,'uid':501,'gid':20,'mtime_ns':1700000000123456789}
 manifest={'schema_version':'fixture','members':[row],'member_count':1,'logical_bytes':len(expected)}; embedded=(json.dumps(manifest,sort_keys=True,separators=(',',':'))+'\n').encode(); out=io.BytesIO()
 with gzip.GzipFile(fileobj=out,mode='wb',mtime=0) as gz:
  with tarfile.open(fileobj=gz,mode='w|') as tf:
   for name,body,mode in (('_retention/manifest.json',embedded,0o600),(row['path'],payload,row['mode'])):
    info=tarfile.TarInfo(name); info.size=len(body); info.mode=mode; info.uid=501; info.gid=20; info.mtime=row['mtime_ns']//1_000_000_000; tf.addfile(info,io.BytesIO(body))
 return out.getvalue(),manifest

def signed_url(target,now=None):
 now=time.time() if now is None else now; stamp=datetime.fromtimestamp(now,timezone.utc).strftime('%Y%m%dT%H%M%SZ'); obj=target['object']
 query={'response-content-encoding':'identity','X-Amz-Algorithm':'AWS4-HMAC-SHA256','X-Amz-Credential':'ASIAFIXTURE/'+stamp[:8]+'/us-west-1/s3/aws4_request','X-Amz-Date':stamp,'X-Amz-Expires':'900','X-Amz-SignedHeaders':'host;if-match;x-amz-expected-bucket-owner','X-Amz-Signature':'a'*64}
 return f"https://{obj['presigned_host']}/{quote(obj['key'],safe='/-._~')}?{urlencode(query)}"

class FakeResponse:
 def __init__(self,body,headers,status=200): self.body=io.BytesIO(body); self.headers=headers; self.status=status; self.closed=False
 def read(self,n=-1): return self.body.read(n)
 def getcode(self): return self.status
 def close(self): self.closed=True
class FakeOpener:
 def __init__(self,response): self.response=response; self.calls=[]
 def open(self,request,timeout): self.calls.append((request,timeout)); return self.response

class HostedArchiveV2Tests(unittest.TestCase):
 def setUp(self):
  self.policy=json.loads((SCRIPT.parent/'candidate-policy-v2.json').read_bytes())
  self.target=json.loads((mod.CAP/TARGET_REL).read_bytes())

 def test_actual_current_target_and_upstream_manifest_are_pinned(self):
  result=mod.validate_target(mod.CAP,self.policy,TARGET_REL,hashlib.sha256((mod.CAP/TARGET_REL).read_bytes()).hexdigest())
  self.assertEqual(result['target']['object']['bytes'],380930962)
  self.assertEqual(result['target']['object']['sha256'],'a5dc0468707c43c0bc2763a28b55b8b1cb479bfecd94c3e9ba7c3c99bcd892f0')
  self.assertEqual(len(result['member_manifest']['members']),1453)
  self.assertEqual(result['member_manifest']['logical_bytes'],827466899)
  self.assertEqual(len(result['target']['upload_evidence_refs']),3)

 def test_target_ref_and_fixed_object_policy_fail_closed(self):
  body=(mod.CAP/TARGET_REL).read_bytes(); digest=hashlib.sha256(body).hexdigest()
  with self.assertRaisesRegex(mod.Refusal,'TARGET_MANIFEST_SHA'):
   mod.validate_target(mod.CAP,self.policy,TARGET_REL,'0'*64)
  obj=dict(self.target['object']); obj['key']='campaigns/other-campaign/foreign.tar.gz'
  with self.assertRaisesRegex(mod.Refusal,'TARGET_KEY_SCOPE'):
   mod.validate_object_scope(obj,self.policy)
  obj=dict(self.target['object']); obj['bytes']=mod.MAX_ARCHIVE+1
  with self.assertRaisesRegex(mod.Refusal,'TARGET_COMPRESSED_CAP'):
   mod.validate_object_scope(obj,self.policy)
  obj=dict(self.target['object']); obj['expected_bucket_owner']='000000000000'
  with self.assertRaisesRegex(mod.Refusal,'TARGET_AWS_SCOPE'):
   mod.validate_object_scope(obj,self.policy)
  with tempfile.TemporaryDirectory() as td:
   with self.assertRaisesRegex(mod.Refusal,'PATH_FILE_UNAVAILABLE'):
    mod.safe_file(Path(td),'missing-review.json',1024)

 def test_two_gib_policy_is_explicit_and_bounded(self):
  limits=self.policy['limits']
  self.assertEqual(limits['compressed_bytes_max'],2*1024*1024*1024)
  self.assertEqual(limits['get_attempts_max'],1)
  self.assertEqual(limits['stream_chunk_bytes'],1024*1024)
  self.assertEqual(limits['hard_deadline_seconds'],1200)
  self.assertEqual(limits['logical_bytes_max'],8*1024*1024*1024)
  self.assertEqual(limits['aws_credentials_used'],False)

 def test_registered_workflow_beforeimage_and_manual_candidate_binding(self):
  before=mod.CAP/'Q/hosted-exact-archive-readback-v2/registered-workflow-beforeimage-v1.yml'
  old=before.read_bytes(); self.assertEqual(hashlib.sha256(old).hexdigest(),mod.BEFOREIMAGE_SHA)
  self.assertEqual(len(old),2687)
  body=(SCRIPT.parent/'workflow_hosted_exact_archive_candidate_v2.yml').read_text()
  self.assertIn('workflow_dispatch:',body); self.assertNotIn('push:',body); self.assertIn('timeout-minutes: 30',body)
  self.assertIn('actions: read',body); self.assertIn('contents: read',body)
  for version in range(1,5):
   self.assertIn(f'/Level2/research/experiments/lambda/granular-v3/capture-v10/Q/historical-inactive-artifact-preservation-v{version}/',body)

 def test_presigned_url_binds_host_key_headers_and_expiry(self):
  url=signed_url(self.target); scope=mod.validate_url(url,self.target)
  self.assertEqual(scope['host'],self.target['object']['presigned_host'])
  with self.assertRaisesRegex(mod.Refusal,'PRESIGNED_URL_ORIGIN'):
   mod.validate_url(url.replace(self.target['object']['presigned_host'],'other.invalid'),self.target)
  with self.assertRaisesRegex(mod.Refusal,'PRESIGNED_URL_STALE_OR_EXPIRED'):
   mod.validate_url(signed_url(self.target,time.time()-301),self.target)
  self.assertNotIn(self.target['object']['sha256'],url)

 def test_pinned_pure_verifier_full_stream_success_truncation_and_member_mismatch(self):
  verifier=mod.load_pure_verifier(mod.CAP,self.policy)
  raw,manifest=fixture_archive(); summary=verifier.verify_archive_stream(io.BytesIO(raw),manifest,len(raw),hashlib.sha256(raw).hexdigest())
  self.assertEqual(summary['members_verified'],1); self.assertEqual(summary['archive_sha256'],hashlib.sha256(raw).hexdigest())
  with self.assertRaises(Exception):
   verifier.verify_archive_stream(io.BytesIO(raw[:-6]),manifest,len(raw)-6,hashlib.sha256(raw[:-6]).hexdigest())
  corrupted,bad=fixture_archive(b'xampered',b'expected')
  with self.assertRaisesRegex(RuntimeError,'TAR_MEMBER_SHA256_MISMATCH'):
   verifier.verify_archive_stream(io.BytesIO(corrupted),bad,len(corrupted),hashlib.sha256(corrupted).hexdigest())

 def test_fake_http_response_uses_one_conditional_get_and_verifies_members(self):
  raw,manifest=fixture_archive(b'four'); target={'object':dict(self.target['object'],bytes=0,sha256='0'*64,etag='"fixture"'),'member_count':1,'logical_bytes':4}
  target['object']['bytes']=len(raw); target['object']['sha256']=hashlib.sha256(raw).hexdigest(); target['object']['presigned_host']=mod.expected_host(target['object'])
  req=mod.build_request('https://unused.invalid',target); self.assertEqual(req.get_method(),'GET'); self.assertEqual(req.get_header('If-match'),'"fixture"'); self.assertEqual(req.get_header('X-amz-expected-bucket-owner'),mod.ACCOUNT)
  response=FakeResponse(raw,{'x-amz-request-id':'fixture-id','ETag':'"fixture"','Content-Length':str(len(raw)),'Content-Encoding':'identity'})
  opener=FakeOpener(response); returned=mod.open_one(opener,req); self.assertEqual(len(opener.calls),1); self.assertEqual(opener.calls[0][1],mod.SOCKET_TIMEOUT)
  before=(mod.MAX_ARCHIVE,)
  try:
   mod.MAX_ARCHIVE=max(mod.MAX_ARCHIVE,len(raw))
   state={'object':target['object'],'bytes_received':0,'last_progress_utc':None}
   with tempfile.TemporaryDirectory() as td:
    rid,status,etag,n,summary=mod.verify_response(returned,target,manifest,mod.load_pure_verifier(mod.CAP,self.policy),state,Path(td))
   self.assertEqual((rid,status,etag,n),('fixture-id',200,'"fixture"',len(raw))); self.assertEqual(summary['members_verified'],1)
  finally: mod.MAX_ARCHIVE=before[0]

if __name__=='__main__': unittest.main()
