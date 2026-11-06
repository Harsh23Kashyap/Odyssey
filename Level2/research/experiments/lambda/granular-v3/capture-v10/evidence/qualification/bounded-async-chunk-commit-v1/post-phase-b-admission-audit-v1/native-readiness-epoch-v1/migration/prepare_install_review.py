"""Prepare external installer-only review draft, leaving immutable tested stage untouched."""
import argparse,copy,hashlib,importlib.util,json
from pathlib import Path
HERE=Path(__file__).resolve().parent
def module(p,name):
 spec=importlib.util.spec_from_file_location(name,p);m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m);return m
def main():
 p=argparse.ArgumentParser();p.add_argument("--root",type=Path,required=True);p.add_argument("--stage",type=Path,required=True);p.add_argument("--baseline",type=Path,required=True);p.add_argument("--baseline-action",required=True);p.add_argument("--suite-action",required=True);p.add_argument("--output",type=Path,required=True);a=p.parse_args();root=a.root.resolve()
 m=module(HERE/"migrate_exact_controller.py","installer_review");issuer=module(HERE/"issue_authority_and_patch.py","issuance_review")
 def file(path):
  path=path if path.is_absolute() else root/path;return m.safe_file(root,path.relative_to(root))
 def ref(path):return {"path":str(path.relative_to(root)),"bytes":path.stat().st_size,"sha256":m.file_sha(path)}
 stage=(a.stage if a.stage.is_absolute() else root/a.stage).resolve();manifest=stage/"patch-manifest.json";original=json.loads(file(manifest).read_text());issuer.need(m.validate_staged(root,stage)==m.file_sha(manifest),"STAGE")
 expected={Path(row["path"]).stem:row for row in original["files"]}
 baseline=file(a.baseline);issuer.validate_baseline(root,json.loads(baseline.read_text()),m.file_sha(manifest),expected)
 suite=root/"evidence/actions"/a.suite_action
 for action in (a.baseline_action,a.suite_action):issuer.successful_action(root,action)
 tests={"baseline_receipt":ref(baseline),"baseline_terminal":ref(root/"evidence/actions"/a.baseline_action/"terminal.json"),"suite_terminal":ref(suite/"terminal.json"),"suite_stdout":ref(suite/"command.stdout.log"),"suite_stderr":ref(suite/"command.stderr.log")}
 gate=next(row for row in original["files"] if row["path"]=="python/current_native_qualification_transition.py")
 authority_path=m.literal_string(file(Path(gate["staged_path"])).read_bytes(),"AUTHORITY_PATH");authority=file(Path(authority_path))
 out=copy.deepcopy(original);out["installer_sha256"]=m.file_sha(HERE/"migrate_exact_controller.py")
 out.update(original_pinned_manifest=ref(manifest),issued_authority_ref=ref(authority),final_tests=tests,installer_review_status="DRAFT_NOT_APPROVED")
 output=a.output if a.output.is_absolute() else root/a.output;issuer.need(output.resolve().is_relative_to(HERE) and not output.exists(),"UNIQUE_REVIEW_OUTPUT")
 # File is an explicitly unapproved review draft. Issued stage/source remain unchanged.
 output.write_bytes(m.encode(out))
 print(json.dumps({"status":"INSTALLER_ONLY_REVIEW_DRAFT_NOT_APPROVED","path":str(output.relative_to(root)),"sha256":m.file_sha(output),"installer_sha256":out["installer_sha256"],"original_pinned_manifest_sha256":out["original_pinned_manifest"]["sha256"],"production_and_test_bytes_unchanged":True,"execute":False}))
if __name__=="__main__":main()
