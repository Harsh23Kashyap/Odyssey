"""Append verified source-renewal results to the canonical engineering journal."""
from datetime import datetime, timezone
from pathlib import Path
HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
journal = ROOT.parent / 'ENGINEERING-JOURNAL.md'
now = datetime.now(timezone.utc).isoformat()
entry = f'''

### V22 source renewal — {now}

The public local verification passed using the existing reviewed hosted-native adoption route: outer action `d2f40cc61cc5497986276bedaa5ebe2b`, inner action `963b6f89803c4ca9980bc7e47467e786`. All 807 Python tests passed in 53.708 seconds. Native test provenance remains hosted evidence; this does not claim fresh local Rust execution or cloud measurement.

Preparation and independent-reference gates were refreshed first (outer `b50ec88a1cbd41079778b529157fe4d2`). The preceding historical `--reuse-identical-native-tests` attempt failed closed because that adapter compares against an older source ancestry and rejects `config/model-protocol.json`; its 807 Python tests passed, but the overall attempt is failed evidence. The supported hosted-adoption route was then used without changing either verifier.

Source freeze outer action `cef868c1d1f94215859ba2a67dcb3c05` succeeded. The actual freeze is 15,145,652 bytes, 46,004 entries, SHA-256 `e6be8f2f3ce1e73fa1928bd407ef0ad751ac559b328a0a1da520f5f0b24fb7e1`. The proposed metadata build is 12,278 bytes, SHA-256 `ad368d561a38fcb5b78212fb6c65758ce329f2f37dd880b74705fe189d1b9504`; it is the exact three-field rekey of retained native build2731. Canonical build8f has not yet been replaced.

Source issuance `03281745379446ed80d4555b4d034a72` preserved the prior selectors and installed the new candidate, but the strict gate rejected an omitted review patch-map update. The rejected review bytes are retained at `capture-v10/Q/runtime99-controller-allowlist-v22/source-review-incomplete-patch-map-v1.json`. Action `40383359c81f4910a380c43e8f5c5239` corrected that exact field and replayed the unchanged strict gate successfully. The raw result is `capture-v10/Q/runtime99-controller-allowlist-v22/strict-source-transition-result-v1.json`, SHA-256 `6d1a63d3cba1ab1c5f58d02798480ba1295831bbc5004b95fc1323ff0a8fa8fa`.

These results establish local source qualification and a strict native-preserving transition only. Build publication, full source/archive closure, bridge/cap graph renewal and ordinary cloud gates remain required before any readiness query. No Lambda query was dispatched during this renewal; the reserve remains unopened. Overall completion percentage and remaining time remain unverified until qualification establishes a defensible campaign estimate.
'''
with journal.open('a') as stream:
    stream.write(entry)
print(str(journal))
