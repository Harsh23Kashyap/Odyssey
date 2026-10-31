"""Emit a reviewed diff candidate only. Never install or mutate active sources."""
import difflib,hashlib,json
from pathlib import Path
H=Path(__file__).resolve().parent
OLD="""            from models import receipt
            with timer.measure('frozen_prediction_prepare_and_persist'):
                model = json.loads((root / 'evidence/models/frozen.json').read_text())
                snapshot = dict(request, feature_snapshots={'preinvoke': request['preinvoke_snapshot']})
                prediction = receipt(model, snapshot)
                atomic_create_json(base / 'prediction.json', prediction)
                append_jsonl(root / 'evidence/predictions/confirmation.jsonl', prediction)"""
NEW="""            from model_production_adapter.controller_bridge import prepare_prediction
            with timer.measure('frozen_prediction_prepare_and_persist'):
                model = json.loads((root / 'evidence/models/frozen.json').read_text())
                prediction = prepare_prediction(root, base, model, request)
                append_jsonl(root / 'evidence/predictions/confirmation.jsonl', prediction)"""
def prepare(root,output):
 root=Path(root);output=Path(output);source=(root/'python/controller.py').read_text();
 if source.count(OLD)!=1:raise ValueError('CONTROLLER_SEAM_DRIFT')
 if output.exists()or output.is_symlink():raise ValueError('FRESH_OUTPUT_REQUIRED')
 output.mkdir(parents=True);candidate=source.replace(OLD,NEW);(output/'controller.py.candidate').write_text(candidate);(output/'controller.diff').write_text(''.join(difflib.unified_diff(source.splitlines(True),candidate.splitlines(True),fromfile='a/python/controller.py',tofile='b/python/controller.py')));manifest={'status':'DIFF_ONLY_NOT_INSTALLED','controller_previous_sha256':hashlib.sha256(source.encode()).hexdigest(),'controller_candidate_sha256':hashlib.sha256(candidate.encode()).hexdigest(),'required_new_package':'python/model_production_adapter','runtime_legacy_pin_renewal_required':True,'source_compatibility_and_capture_readmission_required':True};(output/'promotion.pending.json').write_text(json.dumps(manifest,indent=2)+'\n');return manifest
