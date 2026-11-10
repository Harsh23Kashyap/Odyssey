"""Read back and bind a hosted bootstrap fixture result to its GitHub run."""

import argparse
import hashlib
import json
from pathlib import Path, PurePosixPath
import shutil
import subprocess
import tarfile

import boto3

HERE = Path(__file__).resolve().parent
REPO = "Harsh23Kashyap/Odyssey"
MAX_RESULT = 64 * 1024**2


def fetch(run_id, expected_commit):
    def gh(*args):
        return subprocess.check_output(
            ["gh", "run", "view", str(run_id), "--repo", REPO, *args], timeout=30,
        )

    metadata = json.loads(gh("--json", "status,conclusion,headSha,jobs,url"))
    if metadata["status"] != "completed" or metadata["headSha"] != expected_commit:
        raise ValueError("hosted fixture run is not terminal at the expected commit")
    log = gh("--log")
    receipts = []
    for line in log.decode().splitlines():
        marker = '{"schema": "actual-bootstrap-pressure-upload-v1"'
        if marker in line:
            receipts.append(json.loads(line[line.index(marker):]))
    if len(receipts) != 1 or receipts[0]["run_id"] != str(run_id):
        raise ValueError("expected one result-upload receipt from this hosted run")
    receipt = receipts[0]
    if type(receipt["bytes"]) is not int or not 0 < receipt["bytes"] <= MAX_RESULT + 1024**2:
        raise ValueError("hosted archive size is outside its bound")
    if shutil.disk_usage(HERE).free < 51539607552 + receipt["bytes"] + MAX_RESULT:
        raise RuntimeError("local disk guard cannot accommodate fixture readback and extraction")

    locator = json.loads((HERE / "hosted-result-locator.json").read_text())
    s3 = boto3.Session(profile_name="edinburgh-shyam", region_name="us-west-1").client("s3")
    output = HERE / f"run-{run_id}"
    output.mkdir()
    (output / "github-run.json").write_text(json.dumps(metadata, indent=2) + "\n")
    (output / "github-run.log").write_bytes(log)
    (output / "upload-receipt.json").write_text(json.dumps(receipt, indent=2) + "\n")
    archive = output / "result.tar.gz"
    response = s3.get_object(Bucket=locator["bucket"], Key=locator["key"])
    body = response["Body"]
    total = 0
    digest = hashlib.sha256()
    try:
        if response["ContentLength"] != receipt["bytes"]:
            raise ValueError("S3 object size does not match the hosted upload")
        with archive.open("xb") as target:
            while block := body.read(1024**2):
                total += len(block)
                if total > receipt["bytes"]:
                    raise ValueError("S3 result exceeded the recorded size")
                digest.update(block)
                target.write(block)
    finally:
        body.close()
    if total != receipt["bytes"] or digest.hexdigest() != receipt["sha256"]:
        raise ValueError("S3 result digest or size mismatch")
    expanded = output / "verified-members"
    expanded.mkdir()
    members = {}
    expanded_size = 0
    with tarfile.open(archive, "r:gz") as bundle:
        for member in bundle:
            name = PurePosixPath(member.name)
            if (not member.isfile() or name.is_absolute() or ".." in name.parts
                    or member.name in members or not name.parts):
                raise ValueError("invalid fixture archive member")
            expanded_size += member.size
            if expanded_size > MAX_RESULT or len(members) >= 4096:
                raise ValueError("fixture archive expansion exceeds the hosted limits")
            target = expanded.joinpath(*name.parts)
            target.parent.mkdir(parents=True, exist_ok=True)
            with bundle.extractfile(member) as source, target.open("xb") as out:
                shutil.copyfileobj(source, out, length=1024**2)
            with target.open("rb") as source:
                members[member.name] = {
                    "bytes": target.stat().st_size,
                    "sha256": hashlib.file_digest(source, "sha256").hexdigest(),
                }
            if members[member.name]["bytes"] != member.size:
                raise ValueError("fixture archive member size mismatch")
    execution = json.loads((expanded / "execution.json").read_text())
    if (execution["github_run_id"] != str(run_id) or execution["github_sha"] != expected_commit
            or execution["status"] != receipt["execution_status"]):
        raise ValueError("hosted fixture execution identity mismatch")
    proof = {
        "schema": "actual-bootstrap-pressure-full-get-v1",
        "run_id": run_id,
        "github_sha": expected_commit,
        "bucket": locator["bucket"],
        "key": locator["key"],
        "bytes": total,
        "sha256": digest.hexdigest(),
        "members": members,
        "execution_status": execution["status"],
        "campaign_admission": False,
    }
    (output / "full-get-proof.json").write_text(json.dumps(proof, indent=2) + "\n")
    print(json.dumps({key: value for key, value in proof.items() if key != "members"}))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("run_id", type=int)
    parser.add_argument("expected_commit")
    args = parser.parse_args()
    fetch(args.run_id, args.expected_commit)
