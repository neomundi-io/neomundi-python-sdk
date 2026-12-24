"""Production evidence and offline replay cover distinct parts of 3.8.0."""

from __future__ import annotations

import hashlib
import json
import warnings
from pathlib import Path

import pytest
from conftest import FIXTURES, RequestRecorder, json_responder, load_fixture, make_client

from neomundi import API_CONTRACT, AggregateWithheldError, GovernResult, models


def test_rest_declaration_has_authenticated_evidence_and_matching_schemas():
    path = Path(__file__).parents[1] / "docs/evidence/rest_qualification_380_20261224.json"
    proof = json.loads(path.read_text(encoding="utf-8"))
    version = proof["measurement_version"]
    assert version == "3.8.0" and version in API_CONTRACT["verified_measurement_versions"]
    assert proof["authenticated_scope_checked"] is True
    posts = proof["authenticated_quickstarts"]
    assert {row["guide"] for row in posts} == {"README.md", "README_FR.md"}
    for row in posts:
        assert row["version"] == version and row["status"] == "complete"
        assert row["persisted"] is True and row["request_id_present"] is True
        assert row["measured_signals"] == 5 and row["parse_warnings"] == 0
    reads = proof["authenticated_readbacks"]["responses"]
    assert len(reads) == 2
    for row in reads:
        assert row["http"] == 200 and row["request_id_matches"] is True
        assert row["measurement_version"] == version and row["status"] == "complete"
        assert row["lossless"] is True and row["parse_warnings"] == 0
        assert row["signals"] == 5
        assert row["absent_runtime_metrics"] == ["token_count", "latency_ms"]
    assert [row["version_warnings"] for row in reads] == [1, 0]
    candidate = proof["candidate_readbacks"]
    assert candidate["same_observations"] is True
    assert candidate["measurement_versions"] == [version, version]
    assert candidate["http_statuses"] == [200, 200]
    assert candidate["measured_signals"] == [5, 5]
    assert candidate["matches_requested_ids"] == candidate["lossless"] == [True, True]
    assert candidate["version_warnings"] == candidate["parse_warnings"] == [0, 0]
    for name, digest in proof["deployed_schema_sha256"].items():
        assert hashlib.sha256((FIXTURES / "contracts" / name).read_bytes()).hexdigest() == digest
    assert proof["deployed_schema_sha256"] == API_CONTRACT["wire_contracts"]
    assert proof["live_sse_380_verified"] is False
    assert API_CONTRACT["stream_verification"] == "live_authenticated_stream_20261126"


@pytest.mark.parametrize("status", ["complete", "not_attempted"])
def test_local_rest_and_readback_are_lossless(status, monkeypatch):
    monkeypatch.setattr(models, "_warned_versions", set())
    payload = load_fixture(f"local_380/{status}.json")
    recorder = RequestRecorder()
    with make_client(json_responder(payload), recorder=recorder) as client:
        with warnings.catch_warnings():
            warnings.simplefilter("error", RuntimeWarning)
            if status == "complete":
                result = client.govern(
                    token_count=100, latency_ms=10.0, llm_prompt="Test", llm_response="Example"
                )
            else:
                result = client.govern(token_count=42, latency_ms=120.0)
    assert recorder.count == 1 and recorder.last.url.path == "/v1/govern"
    assert result.audit.measurement_version == "3.8.0"
    assert result.measurement.status == status
    assert result.to_dict() == payload and result.parse_warnings == []
    assert sorted(result.unknown_fields) == ["log_persisted", "log_write"]
    assert result.get("log_persisted") is True and result.get("log_write") == "inserted"
    # The local GET differed only in its two null persistence fields.
    stored = dict(payload, log_persisted=None, log_write=None)
    read = GovernResult.from_dict(stored)
    assert read.to_dict() == stored and read.parse_warnings == []
    assert read.request_id == result.request_id
    if status == "complete":
        assert len(result.measured_signals) == 5 and result.aggregates_publishable is True
        assert result.g_final == read.g_final == payload["g_final"]
    else:
        assert result.measured_signals == [] and result.measurement.checks_attempted == 0
        assert result.g_score is None and result.g_final is None
        assert result.aggregates_publishable is False
        with pytest.raises(AggregateWithheldError):
            result.require("g_final")


@pytest.mark.parametrize("value", [[], ["token_count", "latency_ms"], None, "absent"])
def test_runtime_metric_presence_survives_380_replay(value):
    payload = load_fixture("local_380/complete.json")
    key = "measurement.absent_runtime_metrics"
    if value == "absent":
        del payload["measurement"]["absent_runtime_metrics"]
    else:
        payload["measurement"]["absent_runtime_metrics"] = value
    with make_client(json_responder(payload)) as client:
        result = client.govern()
    assert result.field_present(key) == (value != "absent")
    assert result.get(key, "absent") == value
    assert result.to_dict() == payload and result.parse_warnings == []
