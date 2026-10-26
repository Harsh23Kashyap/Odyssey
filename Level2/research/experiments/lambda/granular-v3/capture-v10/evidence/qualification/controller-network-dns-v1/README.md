# Bounded AWS endpoint DNS retry adapter

This evidence-only adapter is prepared for review. It does not change the active Python controller and has not been run against AWS or any campaign entrypoint.

The wrapper uses `runpy.run_path` to run one explicitly named local `.py` entrypoint with its original target arguments. It temporarily replaces only `socket.getaddrinfo`; the requested host, service, family, type, protocol, flags, TLS host and resolver answers pass through unchanged.

## Retry and cache boundary

- The wrapper retries only `socket.gaierror` from `getaddrinfo` when the hostname ends in `.amazonaws.com` (case insensitive; a trailing DNS dot is accepted).
- It makes one initial resolver call and at most four retries, sleeping 0.25, 0.5, 1, then 2 seconds. Other hosts, errors, HTTP responses and AWS operations are never retried.
- Successful answers may be cached by the exact host/service/family/type/protocol/flags arguments for at most 30 seconds. No addresses are overridden. Cache records explicitly include the original lookup timestamp and cache age.
- Every retry, terminal DNS failure and cache hit is appended and fsynced as JSONL. Logs identify the hostname only by SHA-256 and exclude resolver arguments, credentials and environment values.
- The recorded action includes hashes of the adapter and target source files, the exact selected target arguments, and the DNS event log output. Inputs must remain inside the project; the DNS log is restricted to this adapter evidence directory.

## Invocation shape for later review

After separate review, the wrapper can launch the approved local entrypoint while preserving its normal parser and behavior:

```sh
python3 evidence/qualification/controller-network-dns-v1/dns_retry_adapter.py \
  --root <project-root> \
  --log evidence/qualification/controller-network-dns-v1/<unique-run-name>.jsonl \
  -- <approved-local-entrypoint.py> <original-arguments...>
```

The adapter creates a `run_action` record only when invoked this way. No target entrypoint was executed for this preparation. Five unit tests use a fake resolver, clock and sleeper; they do not perform DNS queries or wait in real time.
