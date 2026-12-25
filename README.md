<div align="center">

[![English](https://img.shields.io/badge/EN-English-2563eb?style=flat-square)](https://github.com/neomundi-io/neomundi-python-sdk/blob/main/README.md) · [![Français](https://img.shields.io/badge/FR-Fran%C3%A7ais-2563eb?style=flat-square)](https://github.com/neomundi-io/neomundi-python-sdk/blob/main/README_FR.md)

# NeoMundi Python SDK

Measure a chatbot response in Python, find the observation in the console and check its signed contract.

[![Get an API key — 500 free observations](https://img.shields.io/static/v1?label=API&message=500%20free%20observations&color=1d4ed8&style=flat)](https://controltower.neomundi.io/welcome) [![Version du SDK Python / Python SDK version on PyPI](https://img.shields.io/pypi/v/neomundi?style=flat-square&label=PyPI)](https://pypi.org/project/neomundi/) [![Emerging in Awesome AI Agents](https://img.shields.io/badge/Emerging_in-Awesome_AI_Agents-0969da?style=flat-square)](https://nipunaranasinghe.github.io/awesome-ai-agents/#emerging?q=NeoMundi%20Python%20SDK)

</div>

## Install

Use Python 3.9 or later. The only runtime dependency is `httpx`.

```sh
python -m pip install --upgrade neomundi
```

## Make your first measurement

[Get a Control Tower key](https://controltower.neomundi.io/welcome) and enter it at the prompt.
This example sends one question and answer to NeoMundi and uses one observation.
Use the sample data for your first run. You do not need a model provider key.

```python
from getpass import getpass
from neomundi import NeoMundiClient

with NeoMundiClient(
    base_url="https://api.neomundi.io",
    api_key=getpass("Control Tower API key: "),
) as client:
    result = client.govern(
        llm_prompt="What is the capital of France?",
        llm_response="Paris.",
    )
    print(result.request_id, result.audit.measurement_version)
```

The terminal prints the `request_id` and measurement version. Keep both.
Find that ID in the [console](https://controltower.neomundi.io/welcome) to inspect the results and export the signed contract if available.

**Version note.** The published SDK 2.3.1 may emit a `RuntimeWarning` for measurement version 3.8.0. If you received an ID, there is no need to submit again. [REST qualification results](https://github.com/neomundi-io/neomundi-python-sdk/blob/main/docs/COMPATIBILITY_380.md).

<a id="trace"></a>
<a id="measure"></a>

## Integrate the SDK

| Your goal | Example or guide |
|---|---|
| Trace an application call | [`client.trace()` and ID correlation](https://github.com/neomundi-io/neomundi-python-sdk/blob/main/docs/USAGE.md#trace) |
| Read measured signals and missing values | [`client.govern()` and coverage](https://github.com/neomundi-io/neomundi-python-sdk/blob/main/docs/USAGE.md#measure) |
| Follow an answer during generation | [SSE streaming and errors](https://github.com/neomundi-io/neomundi-python-sdk/blob/main/docs/STREAMING.md) |
| Use an existing tool | [Python integrations](https://github.com/neomundi-io/neomundi-integrations) or [self-hosted n8n](https://github.com/neomundi-io/n8n-nodes-neomundi) |

<a id="verify"></a>

## Verify a signed contract

Save the exported JSON contract as `evidence.json`. Public verification sends only the ID, without the API key or the file, and consumes no observations.
The function below checks the ID and declared digest in the export against the signed contract held by the service.
It does not recompute the local file digest or establish the accuracy of the answer.

```python
import json
from pathlib import Path

def check_receipt(client, filename):
    contract = json.loads(Path(filename).read_text(encoding="utf-8"))
    request_id = contract["identity"]["request_id"]
    digest = contract["integrity"]["payload_hash"]
    receipt = client.verify(request_id)
    matches = (
        receipt.valid is True
        and receipt.signature_valid is True
        and receipt.payload_hash_match is True
        and receipt.raw.get("request_id") == request_id
        and isinstance(digest, str) and len(digest) == 64
        and receipt.raw.get("payload_hash") == digest
        and receipt.raw.get("stored_payload") == "available"
        and receipt.raw.get("verified_against") == "stored_signed_payload"
    )
    return receipt, matches
```

Define the function above before running the first example. Inside its `with` block, replace the `govern` call and the `print` line with the following.

```python
    verdict, matches = check_receipt(client, "evidence.json")
    print(verdict.valid, verdict.reason, matches)
```

`verdict.valid` can be `True`, `False` or `None`. A missing contract or an unusable receipt leaves the result undetermined (`None`).

## Documentation

- [Python guide, offline examples and qualification](https://github.com/neomundi-io/neomundi-python-sdk/blob/main/docs/USAGE.md) · [Pilot guide](https://github.com/neomundi-io/neomundi-python-sdk/blob/main/PILOT_INTEGRATION_GUIDE.md) · [Limitations](https://github.com/neomundi-io/neomundi-python-sdk/blob/main/KNOWN_LIMITATIONS.md)
- [Privacy and retention](https://github.com/neomundi-io/neomundi-io-data-protection). Some results can contain excerpts from the response. Avoid sensitive data.
- [Online reference](https://neomundi-python-sdk.readthedocs.io/) · [SDK Apache-2.0 license](https://github.com/neomundi-io/neomundi-python-sdk/blob/main/LICENSE) · [Licensing boundaries](https://github.com/neomundi-io/neomundi-python-sdk/blob/main/LICENSE_NOTICE.md)
