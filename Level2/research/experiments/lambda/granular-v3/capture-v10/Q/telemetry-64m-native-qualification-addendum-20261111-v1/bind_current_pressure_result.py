#!/usr/bin/env python3
"""Bind a freshly generated pressure report to active manifest and host receipt.
This is identity verification only; it cannot create admission or deployment authority.
"""
import argparse,hashlib,json
from pathlib import Path
CAP=Path(__file__).resolve().parents[2]
MANIFEST=CAP/"evidence/build/manifest.json"
def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def j(p):
 def hook(rows):
  d={}
  for k,v in rows:
   if k in d:raise ValueError("DUPLICATE_JSON_KEY")
   d[k]=v
  return d
 return json.loads(Path(p).read_text(),object_pairs_hook=hook,parse_constant=lambda _:(_ for _ in ()).throw(ValueError("NONFINITE_JSON")))
def main():
 a=argparse.ArgumentParser();a.add_argument("--report",type=Path,required=True);a.add_argument("--host-binding",type=Path,required=True);a.add_argument("--output",type=Path,required=True);x=a.parse_args()
 if x.output.exists() or x.output.is_symlink():raise SystemExit("OUTPUT_MUST_BE_NEW")
 m=j(MANIFEST);r=j(x.report);h=j(x.host_binding);manifest_sha=sha(MANIFEST)
 checks={"source_freeze":r.get("source_freeze_sha256")==m.get("source_freeze_sha256")==h.get("inputs",{}).get("source_freeze_sha256"),"build_manifest":r.get("build_manifest_sha256")==manifest_sha==h.get("inputs",{}).get("build_manifest_sha256"),"helper":r.get("helper_sha256")==m.get("extension_sha256")==h.get("inputs",{}).get("helper_sha256"),"launcher":r.get("launcher_sha256")==m.get("launcher_sha256")==h.get("inputs",{}).get("launcher_sha256"),"worker_package":h.get("inputs",{}).get("worker_package_sha256")==m.get("package_sha256"),"worker_binary":h.get("inputs",{}).get("worker_sha256")==m.get("bootstrap_sha256"),"layer_digest_nonempty":isinstance(m.get("telemetry_layer_sha256"),str) and len(m["telemetry_layer_sha256"])==64}
 if not all(checks.values()):raise SystemExit("PRESSURE_IDENTITY_MISMATCH:"+json.dumps(checks,sort_keys=True))
 out={"schema":"current-native-telemetry-pressure-binding-v1","status":"CURRENT_NATIVE_PRESSURE_IDENTITY_VERIFIED_NOT_ADMISSION","source_freeze_sha256":m["source_freeze_sha256"],"build_manifest_sha256":manifest_sha,"parent_native_build_sha256":m.get("previous_build_manifest_sha256"),"worker_sha256":m["bootstrap_sha256"],"helper_sha256":m["extension_sha256"],"launcher_sha256":m["launcher_sha256"],"worker_package_sha256":m["package_sha256"],"telemetry_layer_sha256":m["telemetry_layer_sha256"],"pressure_report_ref":{"path":str(x.report.resolve().relative_to(CAP)),"bytes":x.report.stat().st_size,"sha256":sha(x.report)},"host_binding_ref":{"path":str(x.host_binding.resolve().relative_to(CAP)),"bytes":x.host_binding.stat().st_size,"sha256":sha(x.host_binding)},"checks":checks,"campaign_admission":False,"deployment_authorized":False,"lambda_invoked":False,"physical_rss_hard_cap":False}
 x.output.parent.mkdir(parents=True,exist_ok=True)
 with x.output.open("x") as f:json.dump(out,f,indent=2,sort_keys=True);f.write("\\n")
 print(json.dumps(out,sort_keys=True))
if __name__=="__main__":main()
