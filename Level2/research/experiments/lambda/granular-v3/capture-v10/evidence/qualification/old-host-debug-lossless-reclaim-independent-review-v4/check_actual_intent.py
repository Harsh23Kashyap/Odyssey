"""Actual immutable pack metadata only; no archive body/source hash, lock or reclaim."""
import importlib.util,json
from pathlib import Path
C=Path(__file__).resolve().parents[3];R=C.parents[5];Q=C/'evidence/qualification';p=Q/'old-host-debug-lossless-reclaim-tool-v4/tool.py';s=importlib.util.spec_from_file_location('finite_actual_pack_metadata_only',p);m=importlib.util.module_from_spec(s);s.loader.exec_module(m)
plan=json.loads((Q/'old-host-debug-headroom-plan-v1/files.json').read_bytes());D=Q/'old-host-debug-preservation-actual-v1';rr=m.ref(R,D/'archive-receipt.json');receipt=json.loads((D/'archive-receipt.json').read_bytes());actual=m.verified_pack_intent(R,plan,rr,receipt,m.index_for(plan));independent=json.loads((Q/'old-host-debug-preservation-independent-assessment-v1/assessment.json').read_bytes());assert actual==independent['pack_intent_ref'];print('ACTUAL_PACK_INTENT_MATCHES_INDEPENDENT_PRESERVATION_PROOF',json.dumps(actual,sort_keys=True))
