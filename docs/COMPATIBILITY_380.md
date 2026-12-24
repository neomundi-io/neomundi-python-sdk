# REST qualification for measurement version 3.8.0

This source revision adds `3.8.0` to the SDK’s verified REST versions.
The published 2.3.1 wheel still warns on its first encounter with
`3.8.0`. Keep the actual measurement version with each observation.
Scores from different versions remain separate series.

## Live authenticated REST checks

The [sanitized report](evidence/rest_qualification_380_20261224.json)
records the UTC times when the summaries were written. It omits credentials,
identifiers, prompts and response bodies.

| Date (UTC) | Input | Result |
|---|---|---|
| 2026-12-23 | English and French quickstarts, one POST each with the 2.3.1 release candidate | Both complete, five signals each, persistence confirmed, zero parse warnings |
| 2026-12-24 | Two earlier observations retrieved over HTTPS and parsed with the published 2.3.1 wheel | Two HTTP 200 responses, both IDs matched, five signals each, zero parse warnings, one version warning across both reads |
| 2026-12-24 | The same two observations retrieved again and parsed with this source revision | Two HTTP 200 responses, both IDs matched, five signals each, zero parse and version warnings |

The GET pair is separate from the quickstarts. In each read the SDK preserved
the entire JSON value, including the named absence of `token_count` and
`latency_ms`. The harness passed each GET response to the SDK's REST parser.
These reads created no new observations.

## Contract and offline checks

Both deployed JSON schemas under `/v1/contracts/` matched the pinned REST
and SSE 1.0 files byte for byte. This covers all published definitions,
required fields, types and nullability. The schema check cannot identify
the running server revision or tell how every provider behaves.

The [local fixtures](https://github.com/neomundi-io/neomundi-python-sdk/tree/main/tests/fixtures/local_380/) came from the 3.8.0
backend with PostgreSQL and simulated providers. Identifiers, service and
model names, evaluator details and free text were replaced. The complete
case has five measured signals. With no checks attempted, both aggregates
are null and `require("g_final")` raises `AggregateWithheldError`.
The SDK keeps `log_persisted` and `log_write` in the raw data. Both were
null on retrieval. Missing, null, empty and named runtime metrics are
tested separately.

The local streaming check replayed two streams of 41 chunks and one chunk.
Both passed integrity checks. REST and SSE share a version guard, so this
change silences the 3.8.0 warning on both paths. Each future unlisted version
still produces one warning per process. The most recent authenticated
stream qualification remains [3.5.0](COMPATIBILITY_350.md). A live 3.8.0
stream and a live degraded response remain outside this evidence.

## Repeat the offline checks

With the SDK development dependencies installed, run from the repository root

```bash
python -m pytest tests/test_measurement_version_380.py tests/test_measurement_version_warning.py tests/test_streaming.py tests/test_wire_contract_deploye.py
```

These tests check the recorded evidence and replay fixtures through a
mock transport. They make no production requests. The release workflow
also runs the full offline suite against the installed wheel before
uploading the build artifacts.
