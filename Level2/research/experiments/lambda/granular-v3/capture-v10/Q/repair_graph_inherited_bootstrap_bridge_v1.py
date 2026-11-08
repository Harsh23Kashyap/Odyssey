"""Retain and validate the bootstrap's inherited bridge until exact successor emission."""
from pathlib import Path
import shutil,subprocess,sys
r=Path(__file__).resolve().parents[1];b=r/'Q/runtime99-cohort-observer-transition-v1/graph-issuer-v4';h=b/'history/pre-inherited-bootstrap-bridge-v1';h.mkdir();p=b/'emit_graph_pack_v4.py';shutil.copyfile(p,h/p.name);s=p.read_text();old="and 'runtime99_bridge_refs' not in cap,'CAP_BOOTSTRAP_STATE')";new="and isinstance(cap.get('runtime99_bridge_refs'),dict),'CAP_BOOTSTRAP_STATE')";assert s.count(old)==1;p.write_text(s.replace(old,new))
subprocess.run([sys.executable,'-B',str(p),'--manifest','Q/runtime99-cohort-observer-transition-v1/graph-issuer-v4/actual-input-manifest-v1.json','--manifest-sha256','7b92e877f5d6bb63601457ed7512f9eaa90e7d5ef86f880606b2958dc5a26d31','--cap-bootstrap-sha256','fd674865461a0c5ca73289bbc5f71d8411980ef520ee639746c6168ffe9ac889','--preview'],cwd=r,check=True)
