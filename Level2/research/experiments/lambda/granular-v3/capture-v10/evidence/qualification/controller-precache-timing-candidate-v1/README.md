# Controller pre-cache timing candidate v1

Status: isolated source-only qualification candidate. Nothing was installed or
deployed, and no live calibration state was touched.

## Proposed source change

In `python/controller.py::execute_attempt`, allocate `base` and `ControllerTimings`
before predispatch checks, with operation label
`invoke_including_cache_predispatch_v1`. Put the existing
`timed_call('remote_cache_predispatch', enforce_cache, root, config)` and unchanged
48 GiB free-space guard inside `with timer.activate():`. Leave the current body
starting at `request_prepare` in its existing order. In particular, request
construction/persistence, auditor preflight, prediction, admission, shared-budget
checks, DISPATCH fsync, SDK invoke, body drain and settlement remain ordered as
before. No guard threshold or outcome changes.

`candidate.py` is an isolated executable seam representing that boundary. Its
`continue_attempt` callback stands for the existing post-guard body; this packet
does not transplant or install the controller function. Review the candidate
against the recorded original source before any future integration.

## Tests

Run from the capture-v10 root:

```sh
python3 -m unittest discover -s evidence/qualification/controller-precache-timing-candidate-v1 -v
```

All 3 tests passed. They use real `ControllerTimings` in temporary directories,
with explicit cache, disk-usage, and continuation seams. Cache failure verifies
FAILED cache and parent spans, a sealed event stream, and no continuation. Success
verifies the measured cache span and continuation. Low free space verifies the
existing refusal and no continuation. No SDK or native/source/body validators were
called; success does not claim a full DISPATCH/SDK integration regression test.

## Limits and next gate

The event packet measures controller-side cache and disk-guard intervals only; it
does not include worker time or AWS billing. This candidate does not prove native
validator parity, full-source qualification, or runtime behavior. Before any
future installation: integrate against the current controller source, qualify and
freeze the complete source, establish native parity, independently review exact
source/config hashes, then renew the affected gates. This packet is not permission
to install during the live calibration batch.
