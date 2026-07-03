#!/usr/bin/env python3
"""Export keynote HTML to PDF and PNG previews for layout review."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
HTML = ROOT / "docs/output/html/decks/ui-keynote-odyssey-datafusion-benchmark.html"
PDF = ROOT / "docs/output/pdf/Odyssey DataFusion Keynote.pdf"
PREVIEW_DIR = ROOT / "tmp/pdfs/keynote-review"
CHROME = Path("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome")


def main() -> None:
    if not HTML.is_file():
        raise SystemExit(f"Missing HTML: {HTML} — run build_keynote_brief.py first")
    if not CHROME.is_file():
        raise SystemExit(f"Chrome not found at {CHROME}")

    PDF.parent.mkdir(parents=True, exist_ok=True)
    PREVIEW_DIR.mkdir(parents=True, exist_ok=True)

    url = HTML.resolve().as_uri()
    subprocess.run(
        [
            str(CHROME),
            "--headless=new",
            "--disable-gpu",
            "--run-all-compositor-stages-before-draw",
            "--virtual-time-budget=10000",
            f"--print-to-pdf={PDF.resolve()}",
            "--no-pdf-header-footer",
            url,
        ],
        check=True,
    )
    print(f"Wrote {PDF} ({PDF.stat().st_size} bytes)")

    prefix = PREVIEW_DIR / "page"
    subprocess.run(
        ["pdftoppm", "-png", "-r", "144", str(PDF), str(prefix)],
        check=True,
    )
    pages = sorted(PREVIEW_DIR.glob("page-*.png"))
    print(f"Wrote {len(pages)} preview PNGs under {PREVIEW_DIR}")
    for p in pages[:3]:
        print(f"  {p.name}")


if __name__ == "__main__":
    main()
