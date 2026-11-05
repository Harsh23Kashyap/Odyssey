"""Configure five pinned S3 reads for the reviewed rich-probe pressure matrix."""
import importlib.util,json
from pathlib import Path
HERE=Path(__file__).resolve().parent
def main():
 source=HERE.parent/"current-bootstrap-hosted-launch-v1/setup_read_secrets.py"
 spec=importlib.util.spec_from_file_location("setup",source); module=importlib.util.module_from_spec(spec); spec.loader.exec_module(module)
 module.EXPECTED=json.loads((HERE/"download-inputs.json").read_text())["objects"]
 module.RECEIPT=HERE/"read-secret-setup-v1.json"
 module.main()
if __name__=="__main__":main()
