import subprocess,sys
from pathlib import Path
r=Path(__file__).resolve().parents[1]
subprocess.run([sys.executable,"-B","Q/runtime99-cohort-observer-transition-v1/source-package-v1/preserve_runtime99_source_package_v9_candidate.py","--execute","--root-review-sha256","436687996748eb666dba91106e875c482dd188765fc2ef9ef581c849a6866007"],cwd=r,timeout=3600,check=True)
