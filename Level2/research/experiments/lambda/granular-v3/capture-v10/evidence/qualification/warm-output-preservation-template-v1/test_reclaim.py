import importlib.util, tempfile, os, hashlib, stat
from pathlib import Path
import pytest
import sys

sys.path.insert(0,str(Path(__file__).resolve().parent))
SPEC=importlib.util.spec_from_file_location("reclaim",Path(__file__).with_name("reclaim.py"))
r=importlib.util.module_from_spec(SPEC); SPEC.loader.exec_module(r)

def row_for(p,rel):
    st=p.stat()
    return {"path":rel,"bytes":st.st_size,"sha256":hashlib.sha256(p.read_bytes()).hexdigest(),
      "mode":stat.S_IMODE(st.st_mode),"dev":st.st_dev,"inode":st.st_ino,"mtime_ns":st.st_mtime_ns}

def event(row,kind,key="bucket/key"):
    return {"event":kind,"path":row["path"],"bytes":row["bytes"],"sha256":row["sha256"],
      "dev":row["dev"],"inode":row["inode"],"mtime_ns":row["mtime_ns"],
      "archive_key":key,"archive_member_path":row["path"],"utc_ns":1}

def test_classify_requires_exact_start_done_before_absence(tmp_path):
    p=tmp_path/"object.body";p.write_bytes(b"tiny fixture")
    row=row_for(p,"scenario/on-warm20/capture/uploaded-objects/object.body")
    present={row["path"]}
    assert r.classify([row],[],present,"bucket/key")["pending"]=={row["path"]}
    with pytest.raises(r.ReclaimError,match="DONE_WITHOUT_START"):
        r.classify([row],[event(row,"DONE")],set(),"bucket/key")
    assert r.classify([row],[event(row,"STARTED"),event(row,"DONE")],set(),"bucket/key")["done"]=={row["path"]}
    with pytest.raises(r.ReclaimError,match="DONE_PATH_REAPPEARED"):
        r.classify([row],[event(row,"STARTED"),event(row,"DONE")],present,"bucket/key")

def test_classify_rejects_tampered_archive_binding_and_out_of_scope_path(tmp_path):
    p=tmp_path/"x";p.write_bytes(b"x")
    row=row_for(p,"scenario/off-fresh2/capture/uploaded-objects/x.body")
    bad=event(row,"STARTED");bad["archive_key"]="other"
    with pytest.raises(r.ReclaimError,match="JOURNAL_BINDING"):
        r.classify([row],[bad],{row["path"]},"bucket/key")
    bad=event(row,"STARTED");bad["path"]="scenario/on-warm20/capture/report.json"
    with pytest.raises(r.ReclaimError,match="JOURNAL_PATH_OUT_OF_SCOPE"):
        r.classify([row],[bad],{row["path"]},"bucket/key")

def test_member_identity_checks_inode_mode_length_and_hash(tmp_path):
    p=tmp_path/"file.body";p.write_bytes(b"same bytes")
    row=row_for(p,"scenario/failure-trace_cap/capture/uploaded-objects/file.body")
    assert r.member_matches(p,row)
    p.write_bytes(b"changed")
    assert not r.member_matches(p,row)

def test_only_supported_scope_api_and_execution_gate():
    assert r.RECLAIM_REVIEW_STATUS=="ROOT_APPROVED_EXACT_WARM_BODY_RECLAIM"
    with pytest.raises(r.ReclaimError,match="EXPLICIT_REVIEWED_EXECUTION_REQUIRED"):
        r.need(False,"EXPLICIT_REVIEWED_EXECUTION_REQUIRED")


def test_durable_and_jsonl_round_trip_real_newlines(tmp_path):
    receipt=tmp_path/"receipt.json"
    r.durable(receipt,{"status":"READY","value":7})
    assert r.read_json(receipt)=={"status":"READY","value":7}
    assert receipt.read_bytes().endswith(b"\n")
    journal=tmp_path/"events.jsonl"
    row={"path":"scenario/on-warm20/capture/uploaded-objects/x.body","bytes":1,
      "sha256":"0"*64,"dev":1,"inode":2,"mtime_ns":3,"archive_key":"k",
      "archive_member_path":"scenario/on-warm20/capture/uploaded-objects/x.body"}
    r.append_event(journal,{"event":"STARTED",**row})
    r.append_event(journal,{"event":"DONE",**row})
    assert len(journal.read_text().splitlines())==2
    assert [e["event"] for e in r.load_events(journal)]==["STARTED","DONE"]


def test_archive_core_writer_proof_binds_to_reclaimer_authority(tmp_path):
    import base64, io
    spec=importlib.util.spec_from_file_location("archive_core",Path(__file__).with_name("archive_core.py"))
    ac=importlib.util.module_from_spec(spec);spec.loader.exec_module(ac)
    source=tmp_path/"on-warm20-run001-output"; cap=source/"scenario/on-warm20/capture/uploaded-objects"
    cap.mkdir(parents=True); member=cap/"tiny.body";member.write_bytes(b"proof fixture")
    row=row_for(member,"scenario/on-warm20/capture/uploaded-objects/tiny.body")
    source_st=source.stat()
    manifest={"namespace":r.scope.NAMESPACE,"run_id":"on-warm20-run001","scenario_id":"on-warm20",
      "source_rel":"fixture","host_action":"a"*32,"host_action_receipt_sha256":"b"*64,
      "source_fixture_sha256":"c"*64,"source_bytes":row["bytes"],"file_count":1,
      "source_dev":source_st.st_dev,"source_inode":source_st.st_ino,
      "source_mode":stat.S_IMODE(source_st.st_mode),"source_mtime_ns":source_st.st_mtime_ns,
      "terminal_receipts":[],"selected_scope":"scenario/on-warm20/capture/uploaded-objects/*.body"}
    canonical=r.scope.review_payload(manifest)["manifest_sha256"]
    raw_manifest=b'{}';manifest_file_sha=hashlib.sha256(raw_manifest).hexdigest()
    class FakeS3:
      def __init__(self):self.parts={}
      def create_multipart_upload(self,**kw):return {"UploadId":"tiny-upload","ResponseMetadata":{"RequestId":"create1"}}
      def upload_part(self,**kw):
        self.parts[kw["PartNumber"]]=kw["Body"]
        check=base64.b64encode(hashlib.sha256(kw["Body"]).digest()).decode()
        return {"ETag":"etag-part","ChecksumSHA256":check,"ResponseMetadata":{"RequestId":"part1"}}
      def complete_multipart_upload(self,**kw):return {"ETag":"etag-complete","ResponseMetadata":{"RequestId":"complete1"}}
      def get_object(self,**kw):
        body=b"".join(self.parts[i] for i in sorted(self.parts))
        return {"ContentLength":len(body),"Body":io.BytesIO(body),"ETag":"etag-remote",
          "VersionId":"v1","ResponseMetadata":{"RequestId":"get1"}}
    run_dir=tmp_path/"writer-run";run_dir.mkdir();fake=FakeS3()
    proof=ac.archive_output(s3=fake,source=source,rows=[row],
      source_identity={"dev":source_st.st_dev,"inode":source_st.st_ino,"mode":stat.S_IMODE(source_st.st_mode),
        "mtime_ns":source_st.st_mtime_ns},bucket="fixture-bucket",key="fixture/key",expected_owner="000000000000",
      run_dir=run_dir,manifest_sha256=canonical,manifest_file_sha256=manifest_file_sha,
      root_review_sha256="d"*64,scenario_id="on-warm20",run_id="on-warm20-run001",
      selected_scope=manifest["selected_scope"],selected_count=1,selected_bytes=row["bytes"],
      identity={"account":"000000000000"},headroom=lambda:None)
    assert proof["status"]==r.REMOTE_STATUS
    assert proof["manifest_file_sha256"]==manifest_file_sha and proof["manifest_sha256"]==canonical
    assert r.validate_archive_binding(proof,manifest,manifest_file_sha,"d"*64,[row])==canonical
    proof["selected_count"]=2
    with pytest.raises(r.ReclaimError,match="REMOTE_MANIFEST_BINDING"):
      r.validate_archive_binding(proof,manifest,manifest_file_sha,"d"*64,[row])
