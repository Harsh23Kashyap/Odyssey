#!/usr/bin/env python3
"""Exact-manifest gate around the reviewed finalization-actor package reviewer."""
import argparse
import subprocess
import sys
from pathlib import Path

from ops_common import HERE, ROOT, checked_build

TEMPLATE = ROOT / 'evidence/qualification/memory-probe/full-bootstrap-finalization-actor-v1/review_build.py'


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--build-action', required=True)
    parser.add_argument('--expected-manifest-sha256', required=True)
    args = parser.parse_args()
    checked_build(args.build_action, args.expected_manifest_sha256)
    if TEMPLATE.is_symlink() or not TEMPLATE.is_file():
        raise ValueError('REVIEWED_PACKAGE_REVIEW_TEMPLATE_MISSING')
    output = HERE / 'package-review-v1.json'
    if output.exists() or output.is_symlink():
        raise ValueError('PACKAGE_REVIEW_OUTPUT_ALREADY_EXISTS')
    subprocess.run([sys.executable, str(TEMPLATE), '--build-action', args.build_action,
                    '--output', str(output)], cwd=ROOT, check=True)


if __name__ == '__main__':
    main()
