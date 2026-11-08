# Bounded trace extraction result: no Parquet page in approved chunks

Current-generation attempt `3772403c-53a1-45b0-a022-eaa56a94a849` (`Q3-sf2-m10240-n1`) was read from the two exact trace keys in the approved candidate.

Both GETs succeeded with HTTP 200, one SDK attempt each, and full identity verification (expected and actual bytes/SHA-256 plus ETag). Total bytes: 2,780,992. The durable operation receipt is `Q/parquet-codec-example-v1/runs/4301d02cb0844956b9ea547a45550fd0/started.json`; cost forecast and terminal are saved alongside it.

Pinned `python/trace_reader.py` (8f2bef1fd2d20572a6d5d3e1ece985d55d09e364bad3fc0df4ecf9488e2d3501) decoded and per-chunk verified 15,801 trace records. Neither chunk contained a `parquet.*` boundary; there are zero codec/page candidates. These chunks therefore provide no real codec/page worked example.

The two-object authorization was exhausted. No further S3 GET was attempted. A real example requires a separately reviewed exact-key/byte budget for later chunk ordinals from this same attempt prefix.

Refs:
- `Q/parquet-codec-example-v1/candidate.json` SHA-256 `74b0eef4427e45504d91f5b34249cddfd681485b3e6436907c37cceeb3860389`
- `Q/parquet-codec-example-v1/candidate-result.json` SHA-256 `d2794f188c29fe29fc60e2966e3e5e97ba3e626b6595b6c295d1d41522cba30c`
- `Q/parquet-codec-example-v1/runs/4301d02cb0844956b9ea547a45550fd0/started.json` SHA-256 `cf23793e067696ac02a35fa538befb4897e9d7a6b2a17b9f0be36e1b41f4b492`
- `Q/parquet-codec-example-v1/runs/4301d02cb0844956b9ea547a45550fd0/cost-forecast.json` SHA-256 `d0e477356f9c0d64d106881714bf0e4a4568958dabd7e1884eb9da0649f3e832`
- `Q/parquet-codec-example-v1/runs/4301d02cb0844956b9ea547a45550fd0/get-receipts.json` SHA-256 `0074a0e0b4c26ce9f8f0cdb7252159fdba3e41ae6c33820e00348361e65cd189`
- `Q/parquet-codec-example-v1/runs/4301d02cb0844956b9ea547a45550fd0/terminal.json` SHA-256 `48fe3f043f29990b634c45b94761ee0e18e78ffdb2fd6740073f54180b7e6e9e`
- `python/trace_reader.py` SHA-256 `8f2bef1fd2d20572a6d5d3e1ece985d55d09e364bad3fc0df4ecf9488e2d3501`
