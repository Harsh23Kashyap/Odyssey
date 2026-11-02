# Local archive regeneration qualification

`regenerate.py` reproduces the preserved `tarfile` streaming producer locally and feeds compressed bytes through an eight-slot, 1 MiB bounded queue. It decodes the stream with `tarfile` streaming mode, validates every regular member and hardlink against the frozen source inventory, hashes the complete compressed stream, and rechecks the source inventory afterward. It does not create an archive file and makes no AWS calls. A metadata difference fails closed.

The saved remote gzip header JSON may provide `header_hex` or `header_base64`, plus `sha256`. Only the gzip MTIME is substituted. A private `tarfile.time` namespace is installed while `tarfile.open(..., mode='w|gz')` writes the ten-byte header, then restored before member emission. The caller must supply the original preservation `intent.json`, `complete-intent.json`, and saved header JSON.

Fake tests: `python3 -B -m unittest discover -s evidence/qualification/cache-archive-local-regeneration-v2 -p 'test_*.py' -v`
