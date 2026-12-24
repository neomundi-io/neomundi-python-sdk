# Integrate and test the Python SDK

[English](USAGE.md) · [Français](USAGE_FR.md) · [First measurement](https://github.com/neomundi-io/neomundi-python-sdk/blob/main/README.md)

## Prepare the environment

The client requires an explicit URL and key. The first example below reads them from `NEOMUNDI_BASE_URL` and `NEOMUNDI_API_KEY`.
Use `https://api.neomundi.io` for the hosted service. HTTP is accepted only for local tests on `localhost`, `127.0.0.1` or `[::1]`.
Keep the key out of source control. For offline testing, see the examples at the end of this guide.

Replace `my_application(question)` in the trace block with your existing provider call. The following snippets assume an open client and measurements from your own application.

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/neomundi-io/neomundi-python-sdk/main/docs/assets/sdk-journey-en-dark.svg">
    <img alt="NeoMundi Python SDK journey: install the client, instrument an AI call, inspect the measured results and coverage, then verify supported technical evidence." src="https://raw.githubusercontent.com/neomundi-io/neomundi-python-sdk/main/docs/assets/sdk-journey-en-light.svg" width="100%">
  </picture>
</p>

| Step | API | What you get |
|---|---|---|
| **INSTALL** | `pip install neomundi` | One runtime dependency (`httpx`), Python 3.9+ |
| **TRACE** | `client.trace()` | Measured latency, your correlation id paired with the server's `request_id`, a log-safe record |
| **MEASURE** | `client.govern()` (REST) · `client.stream()` (SSE) | Measured signals, their coverage and the measurement version |
| **VERIFY** | `client.verify()` · `client.verify_audit_certificate()` · `verify_evidence_archive()` | Server-side hash and Ed25519 signature checks, plus archive integrity through the independent Evidence verifier |

## TRACE

```python
import os
from neomundi import NeoMundiClient

with NeoMundiClient(
    api_key=os.environ["NEOMUNDI_API_KEY"],
    base_url=os.environ["NEOMUNDI_BASE_URL"],
) as client:

    with client.trace(client_trace_id="order-4711", model_name="gpt-4o") as trace:
        answer, usage = my_application(question)      # your own provider call
        trace.record(
            prompt=question,
            response=answer,
            token_count=usage.total_tokens,           # the count your provider reported
        )

    record = trace.record_
    record.latency_ms     # measured around your block with time.monotonic()
    record.request_id     # the server's id, your correlation key
    record.acknowledged   # the server processed the measurement
    record.to_dict()      # log-safe: lengths only, no prompt or response text
```

- Closing a trace submits one measurement through `POST /v1/govern`.
- The trace is submitted once `token_count` is recorded, so every observation
  carries the count your provider actually reported.
- `submit=False` keeps the trace local: no network call, and `outcome` reads
  `not_submitted_local_only`. The client checks the key format (`ct_live_`,
  `ct_test_`, `ct_trial_`) at construction.
- Store the `(client_trace_id, request_id)` pair in your own logs to correlate
  traces with server records.
- On SSE, `record.registered` carries the server's persistence confirmation. On
  REST, read it with `record.result.get("log_persisted")`.

## MEASURE

```python
result = client.govern(
    token_count=128,                               # observed usage
    latency_ms=842.0,                              # measured latency
    llm_prompt="What is the capital of France?",
    llm_response="Paris.",
)
result.governance.decision          # ALLOW / FLAG
result.format_score("g_score")      # a missing score stays None
result.measured_signals             # signals that were measured
result.unmeasured_signals           # the rest, each with its reason
result.audit.measurement_version    # the version to compare observations on
result.token_count_source           # "caller_declared"
result.contract_version             # "neomundi.govern.rest/1.0"
```

- Pass the runtime metrics you measured. `token_count` and `latency_ms` are
  optional; the server names any omitted metric in
  `measurement.absent_runtime_metrics`.
- `llm_response` triggers the semantic checks. A metrics-only call reports
  `measurement.status: not_attempted`.
- A signal is published as a number only when it was measured; otherwise it is
  `None`, listed in `unmeasured_signals` with its reason.

For the SSE generation proxy, which calls your provider with your provider key,
see [the streaming guide](STREAMING.md):

```python
stream_result.log_persisted      # server-side registration confirmation
stream_result.log_write          # already_exists / already_exists_divergent / failed
stream_result.token_count_source # provider_usage, or chunk_count_fallback
stream_result.token_count_unit   # "tokens", or "chunks" on the fallback path
```

Check `token_count_unit` before comparing two stream observations.

## Certificates and archives

For an [exported contract](https://github.com/neomundi-io/neomundi-python-sdk/blob/main/README.md#verify), compare its ID and digest against the public receipt.
For an audit certificate, pass the `sha256` printed on the PDF to `client.verify_audit_certificate(audit_trail_id, sha256=printed_digest)`.

Use the independent Evidence verifier to check archive integrity.

```sh
python -m pip install neomundi-evidence-verify
```

```python
from neomundi import verify_evidence_archive

outcome = verify_evidence_archive("archive.zip")
outcome.exit_code              # 0-4, the verifier's own code
outcome.verification_performed # True when the verifier ran (codes 0-2)
outcome.passed                 # True / False / None
```

The SDK runs `neomundi-evidence` and republishes its verdict and exit code
as-is. To replay the published conformance corpus, clone the
[Evidence Gateway](https://github.com/neomundi-io/neomundi-evidence-gateway).

## Qualification

- **REST 3.8.0** — Both quickstarts returned five measured signals on
  2026-12-23. On 2026-12-24 the SDK parsed two authenticated readbacks
  without loss. Both deployed schemas matched the pinned files. The
  [evidence](COMPATIBILITY_380.md) includes local SSE replays.
  A live SSE run on this version remains open.

- **Live-qualified against production at measurement version `3.5.0`
  on 2026-11-26**: REST (four calls covering every runtime-metric combination)
  and SSE (one authenticated stream, integrity verified). Evidence in
  [`docs/evidence/`](https://github.com/neomundi-io/neomundi-python-sdk/tree/main/docs/evidence/).
- REST persistence verified in production on 2026-11-15.
- Offline test suite and deployed-schema parity run in CI on Python 3.9, 3.11,
  3.12 and 3.13.
- This source tree lists REST versions `3.3.0`, `3.3.1`, `3.5.0` and `3.8.0`
  in `models.VERIFIED_MEASUREMENT_VERSIONS`. REST and SSE share one
  warning per unlisted version per process. Compare measurements only
  within the same measurement version.

Details: [3.5.0 compatibility scope](COMPATIBILITY_350.md) ·
[verification results](VERIFICATION_V2.md).

## Built on this SDK

The integration library attaches the SDK to your framework's existing hooks.
Each integration's evidence level is computed by CI from a committed proof.

| Your stack | Package | Evidence |
|---|---|---|
| LangChain | [`langchain-neomundi`](https://pypi.org/project/langchain-neomundi/) | **E2** |
| LiteLLM | [`litellm-neomundi`](https://pypi.org/project/litellm-neomundi/) | **E2** |
| MLflow | [`mlflow-neomundi`](https://pypi.org/project/mlflow-neomundi/) | **E2** |
| Microsoft Agent Framework | [`agent-framework-neomundi`](https://pypi.org/project/agent-framework-neomundi/) | **E2** |
| OpenAI Agents SDK | [`openai-agents-neomundi`](https://pypi.org/project/openai-agents-neomundi/) | **E2** |
| OpenTelemetry | [`otel-neomundi`](https://pypi.org/project/otel-neomundi/) | **E2** |
| Langfuse | [`langfuse-neomundi`](https://pypi.org/project/langfuse-neomundi/) | **E2** |

The integrations keep your host application running, return an explicit
outcome for every run, and record an observation only when the provider
reports a token count. With `submit=False`, the OpenTelemetry, LiteLLM,
MLflow, OpenAI Agents and Agent Framework integrations run without any key.

**[Integration library](https://github.com/neomundi-io/neomundi-integrations)** ·
**[Catalogue](https://github.com/neomundi-io/neomundi-integrations/blob/main/CATALOG.md)**

## Data flows

`llm_prompt` and `llm_response` are processed in memory by the measurement
service, hosted in Switzerland. The platform stores the prompt's length and,
when the factuality score passes its threshold, response extracts in
`quality.suspect_phrases`. `rag_context` and `documents` are processed in
memory only. Three of the five signals run on models hosted on the service's
own machine; factuality and semantic instability use one subcontractor.
`TraceRecord` holds lengths only, so traces are safe to log.

Full detail and retention:
[data flows and confidentiality](https://github.com/neomundi-io/neomundi-io-data-protection).

## Documentation

- [SSE lifecycle, errors and integrity](STREAMING.md) · [Français](STREAMING_FR.md)
- [REST contract](CONTRAT_API.md) · [Measurement reference](LIMITES.md)
- [Verification results and live qualification](VERIFICATION_V2.md) · [3.5.0 compatibility scope](COMPATIBILITY_350.md)
- [Migration from v0.1](MIGRATION_V2.md) · [SDK audit](AUDIT_SDK_V2.md) · [Install/trace/measure/verify audit](AUDIT_INSTALL_TRACE_MEASURE_VERIFY.md)
- [REST pilot guide](https://github.com/neomundi-io/neomundi-python-sdk/blob/main/PILOT_INTEGRATION_GUIDE.md) · [Français](https://github.com/neomundi-io/neomundi-python-sdk/blob/main/PILOT_INTEGRATION_GUIDE_FR.md)
- [Technical notes](https://github.com/neomundi-io/neomundi-python-sdk/blob/main/KNOWN_LIMITATIONS.md)

## Offline tests

Every example runs offline against a mock transport.

```sh
git clone https://github.com/neomundi-io/neomundi-python-sdk.git
cd neomundi-python-sdk
python -m pip install -e ".[dev]"
python -m pytest tests
python examples/05_parcours_complet.py    # INSTALL -> TRACE -> MEASURE -> VERIFY
python -m build
```

The SDK version is a client version; compare observations on
`result.audit.measurement_version`.
