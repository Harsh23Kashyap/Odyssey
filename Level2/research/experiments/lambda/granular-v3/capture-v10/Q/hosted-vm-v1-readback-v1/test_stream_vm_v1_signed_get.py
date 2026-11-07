import datetime as dt
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import sys
import urllib.error
import unittest
from unittest import mock

SOURCE=Path(__file__).with_name("stream_vm_v1_signed_get.py")
spec=importlib.util.spec_from_file_location("hosted_vm_v1_readback",SOURCE)
mod=importlib.util.module_from_spec(spec);sys.modules[spec.name]=mod;spec.loader.exec_module(mod)

class Headers(dict):
    def get(self,key,default=None):
        for k,v in self.items():
            if k.lower()==key.lower(): return v
        return default

class FakeResponse:
    def __init__(self,chunks,*,status=200,etag='"747fe0d080fba2d13abf891e18175979"',length="4",request_id="request-test"):
        self.status=status; self.headers=Headers({"ETag":etag,"Content-Length":length,"x-amz-request-id":request_id,"Content-Encoding":"identity"})
        self.chunks=list(chunks);self.closed=False
    def getcode(self): return self.status
    def getheader(self,k): return self.headers.get(k)
    def read(self,n): return self.chunks.pop(0) if self.chunks else b""
    def close(self): self.closed=True

class FakeOpener:
    def __init__(self,response=None,error=None): self.response=response;self.error=error;self.calls=[]
    def open(self,request,timeout):
        self.calls.append((request,timeout))
        if self.error: raise self.error
        return self.response

def signed_url(*,host=None,path=None,signed_headers="host;if-match;x-amz-expected-bucket-owner",when=None,expires="900"):
    now=when or dt.datetime.now(dt.timezone.utc)
    stamp=now.strftime("%Y%m%dT%H%M%SZ")
    credential=f"ASIA0000000000000001/{stamp[:8]}/us-west-1/s3/aws4_request"
    query=[("X-Amz-Algorithm","AWS4-HMAC-SHA256"),("X-Amz-Credential",credential),
           ("X-Amz-Date",stamp),("X-Amz-Expires",expires),("X-Amz-SignedHeaders",signed_headers),
           ("X-Amz-Signature","a"*64),("response-content-encoding","identity")]
    return "https://"+(host or mod.PRESIGNED_HOST)+(path or "/"+mod.KEY)+"?"+__import__("urllib.parse",fromlist=["urlencode"]).urlencode(query)

class SignedReadTests(unittest.TestCase):
    def test_manifest_is_bound_to_actual_prior_partial_read_receipts(self):
        manifest,raw=mod.load_manifest()
        prior=manifest["prior_execution_verified"]
        self.assertEqual(manifest["workflow_id"],408424526)
        self.assertEqual(manifest["candidate_files"]["workflow"],mod.WORKFLOW_REL)
        self.assertEqual(manifest["presigned_url"]["max_age_seconds"],300)
        baseline=manifest["historical_baseline"]
        for field in ("summary","workflow_snapshot"):
            ref=baseline[field]; body=(mod.CAP/ref["path"]).read_bytes()
            self.assertEqual(len(body),ref["bytes"])
            self.assertEqual(hashlib.sha256(body).hexdigest(),ref["sha256"])
        base=json.loads((mod.CAP/baseline["summary"]["path"]).read_text())
        self.assertEqual(base["status"],"HISTORICAL_BASELINE_ONLY_NOT_VM_V1_READBACK")
        self.assertEqual(base["historical_run"]["workflow_id"],408424526)
        self.assertEqual(prior["status"],"FAILED")
        self.assertEqual(prior["failure_type"],"ConnectionClosedError")
        self.assertEqual(prior["prior_network_calls_attempted"],14)
        self.assertEqual(prior["prior_get_attempts"],12)
        self.assertEqual(prior["prior_get_successes"],8)
        self.assertEqual(prior["prior_get_verified_bytes"],67108864)
        self.assertEqual(len(prior["prior_range_request_ids"]),8)
        self.assertEqual(prior["terminal"]["sha256"],"b12ffc1ce850705e6188fec67dea639afce7bda147427ec87e4cc76c3202f59f")

    def test_valid_url_scope_returns_no_signature_or_url(self):
        url=signed_url(); scope=mod.validate_presigned_url(url)
        self.assertEqual(scope["host"],mod.PRESIGNED_HOST)
        self.assertEqual(scope["signed_header_names"],["host","if-match","x-amz-expected-bucket-owner"])
        self.assertNotIn(url,json.dumps(scope)); self.assertNotIn("Signature",json.dumps(scope))
    def test_bad_host_and_path_refuse(self):
        with self.assertRaisesRegex(mod.SafeFailure,"PRESIGNED_URL_HOST_PATH_OR_SCHEME"):
            mod.validate_presigned_url(signed_url(host="evil.example"))
        with self.assertRaisesRegex(mod.SafeFailure,"PRESIGNED_URL_HOST_PATH_OR_SCHEME"):
            mod.validate_presigned_url(signed_url(path="/other/object"))
    def test_old_commit_with_fresh_capability_is_accepted(self):
        now=1_800_000_000
        env={"GITHUB_EVENT_NAME":"workflow_dispatch","GITHUB_REPOSITORY":mod.EXPECTED_REPOSITORY,
             "GITHUB_REF":"refs/heads/"+mod.EXPECTED_BRANCH,"GITHUB_SHA":"a"*40,
             "GITHUB_WORKFLOW_REF":f"{mod.EXPECTED_REPOSITORY}/{mod.WORKFLOW_REL}@refs/heads/{mod.EXPECTED_BRANCH}",
             "GITHUB_RUN_ID":"12345","GITHUB_RUN_ATTEMPT":"1"}
        completed=__import__("subprocess").CompletedProcess([],0,"a"*40,"")
        with mock.patch.dict(os.environ,env,clear=True), mock.patch.object(mod.subprocess,"run",return_value=completed), \
             mock.patch.object(mod,"git_head_epoch",return_value=now-86400), mock.patch.object(mod.time,"time",return_value=now):
            context=mod.validate_runner_context()
        self.assertEqual(context["head_commit_age_seconds"],86400)
        self.assertEqual(mod.validate_presigned_url(signed_url(when=dt.datetime.fromtimestamp(now,dt.timezone.utc)),now=dt.datetime.fromtimestamp(now,dt.timezone.utc))["expires_seconds"],900)

    def test_fresh_commit_does_not_make_stale_capability_valid(self):
        now=dt.datetime.now(dt.timezone.utc)
        stale=now-dt.timedelta(seconds=301)
        with self.assertRaisesRegex(mod.SafeFailure,"PRESIGNED_URL_AGE_CAP"):
            mod.validate_presigned_url(signed_url(when=stale,expires="900"),now=now)

    def test_expired_capability_refuses(self):
        now=dt.datetime.now(dt.timezone.utc)
        old=now-dt.timedelta(seconds=901)
        with self.assertRaisesRegex(mod.SafeFailure,"PRESIGNED_URL_EXPIRED_OR_FUTURE"):
            mod.validate_presigned_url(signed_url(when=old),now=now)
    def test_required_signed_headers_are_enforced(self):
        with self.assertRaisesRegex(mod.SafeFailure,"PRESIGNED_URL_SIGNED_HEADERS"):
            mod.validate_presigned_url(signed_url(signed_headers="host"))
    def test_request_pins_if_match_owner_and_identity_encoding(self):
        url=signed_url(); resp=FakeResponse([b"data"]); op=FakeOpener(resp)
        got=mod.download_attempt(url,opener=op,expected_bytes=4,expected_sha256=hashlib.sha256(b"data").hexdigest())
        self.assertEqual(got["status"],"FULL_SHA256_VERIFIED");self.assertEqual(got["request_id"],"request-test")
        req,timeout=op.calls[0]
        self.assertEqual(req.method,"GET");self.assertEqual(req.get_header("If-match"),mod.ETAG)
        self.assertEqual(req.get_header("X-amz-expected-bucket-owner"),mod.OWNER)
        self.assertEqual(req.get_header("Accept-encoding"),"identity");self.assertEqual(timeout,60)
        self.assertTrue(resp.closed)
    def test_redirect_is_not_followed_and_location_is_not_recorded(self):
        url=signed_url(); location="https://evil.example/secret"
        err=urllib.error.HTTPError(url,302,"Found",Headers({"Location":location,"x-amz-request-id":"redirect-id"}),None)
        op=FakeOpener(error=err)
        with self.assertRaises(mod.SafeFailure) as cm:
            mod.download_attempt(url,opener=op,expected_bytes=4,expected_sha256=hashlib.sha256(b"data").hexdigest())
        self.assertEqual(cm.exception.code,"HTTP_ERROR_NO_BODY_LOGGED")
        self.assertEqual(cm.exception.status,302);self.assertEqual(cm.exception.request_id,"redirect-id")
        self.assertEqual(len(op.calls),1);self.assertNotIn(location,str(cm.exception))
        handler=mod.NoRedirect();self.assertIsNone(handler.redirect_request(None,None,302,"Found",{},location))
    def test_truncated_body_keeps_received_count(self):
        url=signed_url();op=FakeOpener(FakeResponse([b"da",b""]))
        with self.assertRaises(mod.SafeFailure) as cm:
            mod.download_attempt(url,opener=op,expected_bytes=4,expected_sha256=hashlib.sha256(b"data").hexdigest())
        self.assertEqual(cm.exception.code,"TRUNCATED_BODY");self.assertEqual(cm.exception.bytes_received,2)
        self.assertEqual(cm.exception.request_id,"request-test")
    def test_wrong_whole_sha_refuses(self):
        url=signed_url();op=FakeOpener(FakeResponse([b"data"]))
        with self.assertRaises(mod.SafeFailure) as cm:
            mod.download_attempt(url,opener=op,expected_bytes=4,expected_sha256=hashlib.sha256(b"nope").hexdigest())
        self.assertEqual(cm.exception.code,"WHOLE_SHA256_MISMATCH");self.assertTrue(cm.exception.retryable)
    def test_wrong_etag_refuses_before_reading_body(self):
        url=signed_url();resp=FakeResponse([b"data"],etag='"wrong"');op=FakeOpener(resp)
        with self.assertRaises(mod.SafeFailure) as cm:
            mod.download_attempt(url,opener=op,expected_bytes=4,expected_sha256=hashlib.sha256(b"data").hexdigest())
        self.assertEqual(cm.exception.code,"ETAG_MISMATCH");self.assertEqual(resp.chunks,[b"data"])
    def test_retry_policy_caps_actual_fetch_calls_at_two(self):
        calls=[]
        def fail(attempt):
            calls.append(attempt)
            raise mod.SafeFailure("TRUNCATED_BODY",retryable=True)
        with self.assertRaisesRegex(mod.SafeFailure,"TRUNCATED_BODY"):
            mod.bounded_get_attempts(fail)
        self.assertEqual(calls,[1,2])
        calls=[]
        def permanent(attempt):
            calls.append(attempt)
            raise mod.SafeFailure("ETAG_MISMATCH",retryable=False)
        with self.assertRaisesRegex(mod.SafeFailure,"ETAG_MISMATCH"):
            mod.bounded_get_attempts(permanent)
        self.assertEqual(calls,[1])
    def test_transport_error_never_echoes_url_or_signature(self):
        url=signed_url();op=FakeOpener(error=OSError("failed request to "+url))
        with self.assertRaises(mod.SafeFailure) as cm:
            mod.download_attempt(url,opener=op,expected_bytes=4,expected_sha256=hashlib.sha256(b"data").hexdigest())
        safe=json.dumps({"code":cm.exception.code,"status":cm.exception.status,"request_id":cm.exception.request_id})
        self.assertNotIn(url,safe);self.assertNotIn("a"*64,safe)

if __name__=="__main__": unittest.main()
