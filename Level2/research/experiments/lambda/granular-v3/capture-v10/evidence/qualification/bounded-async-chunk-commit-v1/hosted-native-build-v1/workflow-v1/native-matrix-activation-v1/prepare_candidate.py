#!/usr/bin/env python3
"""Deterministic inactive native matrix workflow candidate transformation."""
import hashlib,json
from pathlib import Path
HERE=Path(__file__).resolve().parent
SOURCE=HERE.parent/"workflows/native-build-candidate.yml"
RUN="41995213269"
CANONICAL=".github/workflows/edinburgh-granular-v3-native-build.yml"
def transform(text):
    start=text.index("on:\n");end=text.index("permissions:\n",start)
    text=text[:start]+("on:\n  push:\n    branches:\n      - codex/lambda-granular-v3-r10\n    paths:\n      - "+CANONICAL+"\n  workflow_dispatch:\n")+text[end:]
    old="jobs:\n  native:\n    runs-on: ubuntu-24.04\n"
    new="concurrency:\n  group: granular-v3-native-matrix-${{ github.ref }}\n  cancel-in-progress: false\njobs:\n  native:\n    strategy:\n      fail-fast: false\n      max-parallel: 2\n      matrix:\n        mode: [build, native-tests]\n    runs-on: ubuntu-24.04\n"
    if text.count(old)!=1:raise ValueError("JOB_TEMPLATE")
    text=text.replace(old,new,1)
    if text.count("inputs.mode")!=7 or text.count("inputs.toolchain_run_id")!=3:raise ValueError("INPUT_TEMPLATE")
    text=text.replace("inputs.mode","matrix.mode")
    text=text.replace('"${{ inputs.toolchain_run_id }}"','"'+RUN+'"')
    text=text.replace("hosted-native-toolchain-${{ inputs.toolchain_run_id }}","hosted-native-toolchain-"+RUN)
    text=text.replace("run-id: ${{ inputs.toolchain_run_id }}",'run-id: "'+RUN+'"')
    text=text.replace('assert re.fullmatch(r"[0-9]{1,20}",os.environ["TOOLCHAIN_RUN_ID"]), "INVALID_TOOLCHAIN_RUN_ID"','assert os.environ["TOOLCHAIN_RUN_ID"]=="'+RUN+'", "INVALID_TOOLCHAIN_RUN_ID"')
    text=text.replace("name: hosted-native-result-${{ github.run_id }}","name: hosted-native-result-${{ github.run_id }}-${{ matrix.mode }}")
    if "${{ inputs." in text:raise ValueError("INPUT_REFERENCE_REMAINS")
    return text
def main():
    before=SOURCE.read_bytes();after=transform(before.decode()).encode()
    (HERE/"native-build-matrix-candidate.yml").write_bytes(after)
    (HERE/"candidate-transformation.json").write_text(json.dumps({"schema":"inactive-native-matrix-transformation-v1","status":"CANDIDATE_ONLY_NOT_ACTIVATED","source_sha256":hashlib.sha256(before).hexdigest(),"candidate_sha256":hashlib.sha256(after).hexdigest(),"proposed_canonical_path":CANONICAL,"fixed_toolchain_run":int(RUN),"matrix":["build","native-tests"],"max_parallel":2,"job_timeout_minutes":120,"job_count":2,"aggregate_max_job_minutes":240,"aws_credentials_on_runner":False,"production_build_authorized":False,"lambda_dispatch_authorized":False,"campaign_admission":False},indent=2,sort_keys=True)+"\n")
if __name__=="__main__":main()
