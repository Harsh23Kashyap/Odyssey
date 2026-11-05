#!/usr/bin/env python3
"""Inactive sparse control-checkout native workflow successor; full Rust archive unchanged."""
import hashlib,json,urllib.request
from pathlib import Path
HERE=Path(__file__).resolve().parent
CAPTURE=HERE.parents[5]
REPO=CAPTURE.parents[5]
CANONICAL=REPO/".github/workflows/edinburgh-granular-v3-native-build.yml"
CONTROL="Level2/research/experiments/lambda/granular-v3/capture-v10/evidence/qualification/bounded-async-chunk-commit-v1/hosted-native-build-v1/"
def transform(text):
 old="        with:\n          persist-credentials: false\n"
 new="        with:\n          persist-credentials: false\n          sparse-checkout-cone-mode: false\n          sparse-checkout: |\n            /"+CONTROL+"workflow-v1/\n            /"+CONTROL+"toolchain-provision-v1/\n"
 if text.count(old)!=1:raise ValueError("CHECKOUT_TEMPLATE")
 text=text.replace(old,new,1)
 marker="      - name: Validate the selected prior run identifier\n"
 prep="      - name: Prepare only unused ephemeral runner SDK headroom\n        run: python3 -B evidence/qualification/bounded-async-chunk-commit-v1/hosted-native-build-v1/workflow-v1/native-sparse-checkout-v1/prepare_hosted_headroom.py --receipt \"$RUNNER_TEMP/hosted-sdk-headroom.json\"\n"
 if text.count(marker)!=1:raise ValueError("PREPARATION_STEP_TEMPLATE")
 text=text.replace(marker,prep+marker,1)
 marker="      - name: Run the separately reviewed native driver\n"
 receipt="""      - name: Record actual disk capacity immediately before native driver
        run: |
          set +x
          python3 - <<'PY'
          import json, os, pathlib, shutil, subprocess, time
          temp=pathlib.Path(os.environ["RUNNER_TEMP"]); workspace=pathlib.Path(os.environ["GITHUB_WORKSPACE"])
          paths=[workspace/".git",workspace,temp/"verified-source",temp/"edinburgh-granular-v3-toolchain",temp/"toolchain-artifact"]
          def command(argv):
              p=subprocess.run(argv,stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=30)
              if len(p.stdout)>8192 or len(p.stderr)>8192: raise SystemExit("DISK_RECEIPT_OUTPUT_LIMIT")
              return {"argv":argv,"exit_code":p.returncode,"stdout":p.stdout.decode("utf-8",errors="replace"),"stderr":p.stderr.decode("utf-8",errors="replace")}
          usage=shutil.disk_usage(temp)
          row={"schema":"native-hosted-disk-preflight-v1","utc_ns":time.time_ns(),"bytes":{"total":usage.total,"used":usage.used,"free":usage.free},"unchanged_driver_start_floor_bytes":10*1024**3,"df":command(["df","-Pk",str(temp),str(workspace)]),"du":command(["du","-sk",*[str(p) for p in paths if p.exists()]]),"source_archive_exclusions_added":False,"lambda_invoked":False}
          (temp/"native-disk-preflight.json").write_text(json.dumps(row,sort_keys=True,indent=2)+"\\n")
          print("ACTUAL_DISK_PREFLIGHT_RECORDED",usage.free)
          PY
"""
 if text.count(marker)!=1:raise ValueError("DRIVER_STEP_TEMPLATE")
 text=text.replace(marker,receipt+marker,1)
 pathline="            ${{ runner.temp }}/driver-window.json\n"
 if text.count(pathline)!=1:raise ValueError("UPLOAD_TEMPLATE")
 text=text.replace(pathline,pathline+"            ${{ runner.temp }}/native-disk-preflight.json\n            ${{ runner.temp }}/hosted-sdk-headroom.json\n",1)
 return text
def main():
 raw=CANONICAL.read_bytes();out=transform(raw.decode()).encode()
 (HERE/"workflow-before.yml").write_bytes(raw);(HERE/"native-sparse-candidate.yml").write_bytes(out)
 (HERE/"candidate.json").write_text(json.dumps({"schema":"inactive-native-sparse-checkout-v1","status":"CANDIDATE_ONLY_NOT_ACTIVATED","source_sha256":hashlib.sha256(raw).hexdigest(),"candidate_sha256":hashlib.sha256(out).hexdigest(),"checkout_patterns":["/"+CONTROL+"workflow-v1/","/"+CONTROL+"toolchain-provision-v1/"],"source_rust_archive_unchanged":True,"driver_start_floor_bytes":10*1024**3,"driver_stop_floor_bytes":2*1024**3,"job_count":2,"max_job_minutes_each":120,"campaign_admission":False,"lambda_invoked":False},indent=2,sort_keys=True)+"\n")
if __name__=="__main__":main()
