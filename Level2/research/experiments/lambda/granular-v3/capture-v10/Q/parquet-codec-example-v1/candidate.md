# Parquet codec/page example candidate: `Q3-sf2-m10240-n1`

Current-generation readiness attempt `3772403c-53a1-45b0-a022-eaa56a94a849` was qualified and its trace audit is complete. The audit confirms page and codec events, but no raw chunk payload is available locally; only index, gzip metadata, and remote full-object proofs are present. **No codec/page example is asserted.**

Trace audit reports 3740 distinct pages and complete page identity coverage. Boundary counts: `parquet.codec.decompress`=7480, `parquet.codec.bytes`=3740, `parquet.page.sizes`=3740, `parquet.values.decode`=20232.

Two smallest ordinal chunk objects form a bounded possible follow-up (2 GETs; full object bytes, ETags, SHA-256, gzip metadata, and proof refs are listed in candidate.json). Total planned remote payload is capped by their exact expected object sizes; single SDK attempt per GET. Saved forecast used: archived tariff snapshot. Cost upper bound includes up to 16 MiB internet egress plus two S3 GET requests.

No S3 call was made: the dedicated controller-runtime venv was not located. The system interpreter has boto3, but I did not substitute it for the explicitly requested runtime. No STARTED remote-read receipt exists because no remote read was started.

After approved environment is located, read only the two listed exact keys, verify expected size and complete SHA-256, retain selected bytes, then run pinned `python/trace_reader.py` against an assembled temporary index. Select an actual event with its existing file/row-group/column/page identities and report codec, compressed and output sizes only where recorded. Never infer a probe side or page ID.

Source references:
- `evidence/attempts/readiness/Q3-sf2-m10240-n1/3772403c-53a1-45b0-a022-eaa56a94a849/trace/trace-index.json` SHA-256 `4f4fb8119017042bd8fa068f4c7893302bd4e794bd58bea5c55a10ac991254cb`
- `evidence/attempts/readiness/Q3-sf2-m10240-n1/3772403c-53a1-45b0-a022-eaa56a94a849/trace-audit.json` SHA-256 `02e8ae37b02f4d42658d9ff15ddde118f93b13c6a75597c159427c1d29334b92`
- `evidence/attempts/readiness/Q3-sf2-m10240-n1/3772403c-53a1-45b0-a022-eaa56a94a849/artifact-index.json` SHA-256 `82c13948b69ed4acdc9169b8dd294d944268630d6e53ac590c2d12788540b412`
- `evidence/raw/readiness.jsonl` SHA-256 `a0947d684ab57261ac4a21fbbbd23ae27fd3674267caac42a327e275c227789b`
