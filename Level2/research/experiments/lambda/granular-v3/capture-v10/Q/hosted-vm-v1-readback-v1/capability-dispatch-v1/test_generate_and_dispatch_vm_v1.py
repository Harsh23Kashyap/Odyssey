import datetime as dt
import hashlib
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import unittest

SOURCE=Path(__file__).with_name("generate_and_dispatch_vm_v1_v1.py")
spec=importlib.util.spec_from_file_location("vm_v1_capability_dispatch",SOURCE)
mod=importlib.util.module_from_spec(spec);sys.modules[spec.name]=mod;spec.loader.exec_module(mod)

class FakeRunner:
    def __init__(self, *, timeout=False, returncode=0):
        self.calls=[];self.timeout=timeout;self.returncode=returncode
    def __call__(self,args,**kwargs):
        self.calls.append((list(args),kwargs.get("input")))
        if self.timeout: raise subprocess.TimeoutExpired(args,kwargs.get("timeout",1))
        return subprocess.CompletedProcess(args,self.returncode,b"ok",b"")

def make_signed_url(*,when=None):
    when=when or dt.datetime.now(dt.timezone.utc)
    stamp=when.strftime("%Y%m%dT%H%M%SZ")
    credential=f"ASIA0000000000000001/{stamp[:8]}/us-west-1/s3/aws4_request"
    import urllib.parse
    query=urllib.parse.urlencode([("X-Amz-Algorithm","AWS4-HMAC-SHA256"),("X-Amz-Credential",credential),
        ("X-Amz-Date",stamp),("X-Amz-Expires","900"),
        ("X-Amz-SignedHeaders","host;if-match;x-amz-expected-bucket-owner"),
        ("X-Amz-Signature","a"*64),("response-content-encoding","identity")])
    return f"https://{mod.EXPECTED_HOST}/{mod.KEY}?{query}"

class CandidateTests(unittest.TestCase):
    def test_published_review_uses_repository_relative_cap_path(self):
        import base64
        calls=[]
        def runner(args,**kwargs):
            endpoint=args[-1];calls.append(endpoint)
            if "/commits/" in endpoint: body=b"a"*40
            elif "/contents/.github/" in endpoint: body=base64.b64encode(b"workflow")
            else:
                expected="/contents/Level2/research/experiments/lambda/granular-v3/capture-v10/"+mod.READBACK_REVIEW_REL+"?"
                self.assertIn(expected,endpoint)
                body=base64.b64encode(b"review")
            return subprocess.CompletedProcess(args,0,body,b"")
        got=mod.verify_published_sources({"published_head_sha":"a"*40},b"review",b"workflow",runner=runner)
        self.assertTrue(got["bytes_verified"]);self.assertEqual(len(calls),3)

    def test_offline_plan_check_binds_review_and_published_workflow_sources(self):
        plan,raw,review=mod.load_plan()
        self.assertEqual(plan["status"],"CANDIDATE_REQUIRES_ROOT_REVIEW_NOT_AUTHORIZED")
        self.assertEqual(plan["workflow_id"],408424526)
        self.assertEqual(plan["limits"]["github_read_calls_max"],4)
        self.assertEqual(review["status"],"ROOT_APPROVED_HOSTED_VM_V1_READBACK")
        self.assertEqual(plan["readback"]["registered_workflow"]["sha256"],
                         plan["readback"]["workflow_candidate_body"]["sha256"])
        self.assertEqual(len(hashlib.sha256(raw).hexdigest()),64)

    def test_fixed_head_request_and_presign_inputs(self):
        response={"ContentLength":mod.OBJECT_BYTES,"ETag":mod.ETAG,"VersionId":None,
                  "ResponseMetadata":{"HTTPStatusCode":200,"RequestId":"head-request-test"}}
        proof=mod.validate_head_response(response)
        self.assertEqual(proof["request_id"],"head-request-test")
        self.assertEqual(mod.get_params(),{"Bucket":mod.BUCKET_NAME,"Key":mod.KEY,"IfMatch":mod.ETAG,
            "ExpectedBucketOwner":mod.OWNER,"ResponseContentEncoding":"identity"})
        bad=dict(response);bad["ETag"]='"other"'
        with self.assertRaisesRegex(mod.CandidateFailure,"S3_HEAD_OBJECT_MISMATCH"):
            mod.validate_head_response(bad)
        class FakeS3:
            def __init__(self): self.call=None
            def generate_presigned_url(self,*args,**kwargs): self.call=(args,kwargs);return make_signed_url()
        s3=FakeS3();url,receipt=mod.make_capability(s3,response)
        self.assertEqual(s3.call[0],("get_object",))
        self.assertEqual(s3.call[1]["Params"],mod.get_params())
        self.assertEqual(s3.call[1]["ExpiresIn"],900)
        self.assertEqual(receipt["url_scope"]["signed_header_names"],["host","if-match","x-amz-expected-bucket-owner"])
        self.assertNotIn(url,json.dumps(receipt))

    def test_secret_value_is_stdin_only_and_command_has_no_body_value(self):
        runner=FakeRunner();state={"counts":{"secret_set_attempts":0}}
        url=make_signed_url()
        mod.set_secret_once(url,state,runner=runner)
        args,stdin=runner.calls[0]
        self.assertEqual(args,["gh",*mod.secret_set_command()])
        self.assertNotIn("--body",args);self.assertNotIn(url," ".join(args))
        self.assertEqual(stdin,url.encode())
        self.assertEqual(state["counts"]["secret_set_attempts"],1)
        self.assertEqual(state["github_secret_status"],"SET_ONCE")

    def test_dispatch_is_one_attempt_and_timeout_is_unknown_without_retry(self):
        state={"counts":{"dispatch_attempts":0}}
        runner=FakeRunner(timeout=True)
        with self.assertRaisesRegex(mod.CandidateFailure,"DISPATCH_OUTCOME_UNKNOWN_NO_RETRY"):
            mod.dispatch_once(state,mod.ROOT_REVIEW_SHA,runner=runner)
        self.assertEqual(len(runner.calls),1)
        args,_=runner.calls[0]
        self.assertIn("repos/Harsh23Kashyap/Odyssey/actions/workflows/408424526/dispatches",args)
        self.assertIn(f"inputs[root_review_sha256]={mod.ROOT_REVIEW_SHA}",args)
        self.assertEqual(state["counts"]["dispatch_attempts"],1)
        self.assertEqual(state["dispatch_outcome"],"UNKNOWN_TIMEOUT_NO_RETRY")

    def test_expired_or_old_capability_is_refused_before_use(self):
        old=dt.datetime.now(dt.timezone.utc)-dt.timedelta(seconds=301)
        class FakeS3:
            def generate_presigned_url(self,*args,**kwargs): return make_signed_url(when=old)
        response={"ContentLength":mod.OBJECT_BYTES,"ETag":mod.ETAG,"VersionId":None,
                  "ResponseMetadata":{"HTTPStatusCode":200,"RequestId":"head-request-test"}}
        with self.assertRaisesRegex(mod.CandidateFailure,"PRESIGNED_CAPABILITY_SCOPE_OR_FRESHNESS"):
            mod.make_capability(FakeS3(),response)

if __name__=="__main__": unittest.main()
