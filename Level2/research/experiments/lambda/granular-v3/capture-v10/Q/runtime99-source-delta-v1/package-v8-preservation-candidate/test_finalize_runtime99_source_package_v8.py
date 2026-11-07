import hashlib, importlib.util, json, tempfile, types, unittest
from pathlib import Path

SCRIPT = Path(__file__).with_name("finalize_runtime99_source_package_v8_candidate.py")
spec = importlib.util.spec_from_file_location("v8finalizer_tested", SCRIPT)
mod = importlib.util.module_from_spec(spec); spec.loader.exec_module(mod)

def ref(path, raw): return {"path":path,"bytes":len(raw),"sha256":hashlib.sha256(raw).hexdigest()}

class FinalizerContractTests(unittest.TestCase):
    def fixture(self, root):
        archive_path = "Q/runtime99-source-delta-v1/package-v8-candidate/runtime99-source-delta-v8-candidate.tar.gz"
        archive = b"synthetic archive fixture"
        (root/archive_path).parent.mkdir(parents=True, exist_ok=True)
        (root/archive_path).write_bytes(archive)
        local = {
            "source_freeze_sha256":"75d130freeze", "build_manifest_sha256":"60f33build",
            "archive_ref":ref(archive_path,archive), "descriptor_ref":ref("descriptor.json",b"desc"),
            "manifest_ref":ref("manifest.json",b"manifest"), "audit_ref":ref("audit.json",b"audit"),
            "input_manifest_ref":ref("inputs.json",b"inputs"), "member_count":1,"raw_bytes":9,
            "proof_coverage":{"claims":False}, "members":[{"archive_member":"controls/evidence/source/freeze.json",
                "bytes":9,"sha256":"a"*64,"mode":420,"verified":True}],
        }
        uploader_raw=b"uploader"; uploader_ref=ref(mod.UPLOADER_REL,uploader_raw)
        paths=[archive_path,"manifest.json","audit.json","descriptor.json",mod.REVIEW_REL,mod.UPLOADER_REL]
        bodies={archive_path:archive,"manifest.json":b"manifest","audit.json":b"audit",
                "descriptor.json":b"desc",mod.REVIEW_REL:b"review",mod.UPLOADER_REL:uploader_raw}
        plan=[]
        for i,path in enumerate(paths):
            body=bodies[path]
            plan.append({"path":path,"object_name":Path(path).name,"bytes":len(body),"sha256":hashlib.sha256(body).hexdigest(),
                         "key":"k/"+str(i),"expected_bucket_owner":mod.ACCOUNT})
        review={"schema":"runtime99-source-package-v8-s3-preservation-review-v1",
            "status":"ROOT_APPROVED_RUNTIME99_V8_SOURCE_PACKAGE_S3_PRESERVATION_ONLY","campaign_id":mod.CAMPAIGN,
            "schema_version":8,"profile":mod.PROFILE,"region":mod.REGION,"bucket":mod.BUCKET,
            "account":mod.ACCOUNT,"principal_arn":mod.ARN,"source_freeze_sha256":local["source_freeze_sha256"],
            "build_manifest_sha256":local["build_manifest_sha256"],"descriptor_ref":local["descriptor_ref"],
            "package_input_manifest_ref":local["input_manifest_ref"],"uploader_ref":uploader_ref,"max_objects":6,
            "max_script_seconds":1800,"approved_object_refs":[{k:r[k] for k in ("path","object_name","bytes","sha256")} for r in plan if r["path"]!=mod.REVIEW_REL]}
        for flag in mod.FALSE_FLAGS: review[flag]=False
        review_raw=(json.dumps(review,sort_keys=True,indent=2)+"\n").encode(); reviewsha=hashlib.sha256(review_raw).hexdigest()
        proof_objects=[]
        for row in plan:
            proof_objects.append({"path":row["path"],"object_name":row["object_name"],"key":row["key"],
                "bytes":row["bytes"],"sha256":row["sha256"],"status":"FULL_GET_SHA256_VERIFIED",
                "complete_get_attempts":1,"conditional_put_attempts":0,"head_attempts":1,
                "head":{"not_found":True},"put":None,
                "get":{"http_status":200,"request_id":"req-"+row["object_name"],"content_length":row["bytes"],
                    "body_bytes":row["bytes"],"body_sha256":row["sha256"],"etag":"\"etag\"","version_id":None}})
        proof_objects[0]["archive_member_audit"]={"status":"ALL_V8_MEMBERS_VERIFIED","member_count":1,"raw_bytes":9}
        proof={"schema":"runtime99-source-package-v8-s3-preservation-progress-v1",
            "status":"FULL_REMOTE_V8_SOURCE_PACKAGE_AND_SIX_OBJECTS_VERIFIED_NOT_QUALIFICATION",
            "campaign_id":mod.CAMPAIGN,"schema_version":8,"root_review_sha256":reviewsha,
            "root_review_ref":ref(mod.REVIEW_REL,review_raw),"uploader_ref":uploader_ref,
            "descriptor_ref":local["descriptor_ref"],"manifest_ref":local["manifest_ref"],
            "local_audit_ref":local["audit_ref"],"input_manifest_ref":local["input_manifest_ref"],
            "archive_ref":local["archive_ref"],"source_freeze_sha256":local["source_freeze_sha256"],
            "build_manifest_sha256":local["build_manifest_sha256"],"profile":mod.PROFILE,"region":mod.REGION,
            "bucket":mod.BUCKET,"expected_account":mod.ACCOUNT,"expected_principal_arn":mod.ARN,
            "caller":{"account":mod.ACCOUNT,"arn":mod.ARN,"http_status":200,"request_id":"sts-1"},
            "object_plan":plan,"objects":proof_objects,
            "request_counts":{"object_count":6,"complete_get_attempts":6,"conditional_put_attempts":0},
            "archive_member_audit":proof_objects[0]["archive_member_audit"],"member_count":1,"raw_bytes":9,
            "proof_coverage":local["proof_coverage"]}
        for flag in mod.FALSE_FLAGS: proof[flag]=False
        class Uploader:
            MAX_ARCHIVE=1024
            @staticmethod
            def review_plan(root_arg, local_arg, review_sha): return review,review_raw,plan,{}
        return local,uploader_raw,review_raw,(json.dumps(proof).encode()),Uploader

    def test_valid_synthetic_full_get_closure(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp); local,uploader_raw,review_raw,proof_raw,uploader=self.fixture(root)
            result=mod.validate_remote(root,uploader,uploader_raw,local,review_raw,proof_raw)
            self.assertEqual(result["source_archive"]["full_get_sha256_verified"],True)
            self.assertIn("MEMBERS_VERIFIED",result["source_archive"]["member_audit"]["status"])
            self.assertEqual(result["member_count"],1)
            self.assertFalse(result["full_qualification_claim"])

    def test_wrong_source_build_binding_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp); local,uploader_raw,review_raw,proof_raw,uploader=self.fixture(root)
            proof=json.loads(proof_raw); proof["build_manifest_sha256"]="wrong"
            with self.assertRaisesRegex(mod.FinalizeError,"PROOF_SOURCE_BUILD_BINDING"):
                mod.validate_remote(root,uploader,uploader_raw,local,review_raw,json.dumps(proof).encode())

    def test_wrong_archive_get_hash_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp); local,uploader_raw,review_raw,proof_raw,uploader=self.fixture(root)
            proof=json.loads(proof_raw); proof["objects"][0]["get"]["body_sha256"]="0"*64
            with self.assertRaisesRegex(mod.FinalizeError,"OBJECT_COMPLETE_GET"):
                mod.validate_remote(root,uploader,uploader_raw,local,review_raw,json.dumps(proof).encode())

    def test_missing_review_full_get_refuses_before_write(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            self.assertFalse((root/mod.OUT_REL).exists())
            with self.assertRaises(FileNotFoundError): mod.read_rel(root,mod.REVIEW_REL,512*1024)
            self.assertFalse((root/mod.OUT_REL).exists())

if __name__=="__main__": unittest.main(verbosity=2)
