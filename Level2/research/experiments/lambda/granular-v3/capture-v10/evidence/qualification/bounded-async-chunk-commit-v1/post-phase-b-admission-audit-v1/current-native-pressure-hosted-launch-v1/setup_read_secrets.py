"""Configure short-lived read URLs for the five reviewed pressure inputs only."""
import importlib.util
import json
from pathlib import Path
HERE = Path(__file__).resolve().parent
SOURCE = HERE.parent / "current-bootstrap-hosted-launch-v1/setup_read_secrets.py"
def main():
    spec = importlib.util.spec_from_file_location("reviewed_setup", SOURCE)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    module.EXPECTED = json.loads((HERE / "download-inputs.json").read_text())["objects"]
    module.RECEIPT = HERE / "read-secret-setup-v1.json"
    module.main()
if __name__ == "__main__":
    main()
