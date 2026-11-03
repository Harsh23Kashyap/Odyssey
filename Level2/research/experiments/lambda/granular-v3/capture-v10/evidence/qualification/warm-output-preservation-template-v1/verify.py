"""Read-only preflight for a separately root-reviewed WARM output manifest."""
import argparse, json
from pathlib import Path
import scope

MAX_RECEIPT=4*1024*1024

def read_receipt(path):
 p=Path(path)
 if p.is_symlink() or not p.is_file() or p.stat().st_size>MAX_RECEIPT:
  raise ValueError("RECEIPT_UNSAFE_OR_OVERSIZE")
 return json.loads(p.read_text())

def verify(manifest_path,review_path,root):
 manifest=read_receipt(manifest_path)
 review=read_receipt(review_path)
 source,rows=scope.verify_reviewed_tree(root,manifest,review)
 selected=scope.selected_members(rows,manifest.get("selected_scope","none"),manifest["scenario_id"])
 return {"status":"ROOT_REVIEWED_WARM_OUTPUT_SOURCE_VERIFIED",
  "namespace":manifest["namespace"],"run_id":manifest["run_id"],"scenario_id":manifest["scenario_id"],
  "source":str(source),"source_file_count":len(rows),
  "source_bytes":manifest["source_bytes"],"host_action":manifest["host_action"],
  "source_fixture_sha256":manifest["source_fixture_sha256"],
  "root_review_status":review["status"],"selected_scope":manifest.get("selected_scope","none"),
  "selected_count":len(selected),"selected_bytes":sum(r["bytes"] for r in selected),
  "archive_created":False,"source_modified":False,"cloud_called":False}

def main():
 parser=argparse.ArgumentParser()
 parser.add_argument("--manifest",required=True,type=Path)
 parser.add_argument("--review",required=True,type=Path)
 parser.add_argument("--root",required=True,type=Path)
 parser.add_argument("--verify-reviewed",action="store_true")
 args=parser.parse_args()
 if not args.verify_reviewed:parser.error("requires --verify-reviewed")
 print(json.dumps(verify(args.manifest,args.review,args.root),sort_keys=True))

if __name__=="__main__":main()
