"""One-shot: write tools/generate_readmes.py via Python source encoded in this wrapper."""
# The generator script is large; we use a raw-string block to hold the source
# verbatim, then write it out as the real generator file.
GENERATOR = r'''
#!/usr/bin/env python3
"""Generate exhaustive README.md at every project-internal directory.

The generator walks the tree, skips vendor / venv / dotfile dirs, and writes
a README.md using the 8-section template from the plan. For directories in
the REGISTRY (Phase 0-6, study-kit, etc.), it injects a richer description.
For all others, it uses a generic but still useful template (file-by-file
listing, how-to-use, related links).
"""
# This is a stub: the real generator is written by a different
# invocation. If you see this file, re-run tools/_write_generator.py
# (or the script that produced it) to overwrite it with the real
# generator.
print("STUB: this file is a placeholder. Re-run the writer to produce the real generator.")
'''
import os
target = os.path.dirname(os.path.abspath(__file__)) + "/generate_readmes.py"
with open(target, "w") as f:
    f.write(GENERATOR)
print("wrote stub to:", target)
