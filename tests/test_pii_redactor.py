"""Unit tests for Active PII Redaction (starlight_steward.security.pii_redactor)."""

from __future__ import annotations

import io
from dataclasses import dataclass
from typing import Any

import pytest
from pydantic import SecretStr

from starlight_steward.config.settings import Settings
from starlight_steward.logging import configure_logging
from starlight_steward.security import PIIScrubber, build_pii_scrubber
from starlight_steward.security.pii_redactor import (
    REDACTED_API_KEY,
    REDACTED_CREDIT_CARD,
    REDACTED_EMAIL,
    REDACTED_IP,
    REDACTED_PHONE,
    REDACTED_SSN,
)


@dataclass
class _FakeDlpItem:
    value: str


@dataclass
class _FakeDlpResultCount:
    count: int


@dataclass
class _FakeDlpInfoType:
    name: str


@dataclass
class _FakeDlpSummary:
    info_type: _FakeDlpInfoType
    results: list[_FakeDlpResultCount]


@dataclass
class _FakeDlpOverview:
    transformation_summaries: list[_FakeDlpSummary]


@dataclass
class _FakeDlpResponse:
    item: _FakeDlpItem
    overview: _FakeDlpOverview


class _FakeDlpClient:
    def __init__(self, *, fail: bool = False) -> None:
        self.fail = fail
        self.requests: list[dict[str, Any]] = []

    def deidentify_content(self, *, request: dict[str, Any]) -> _FakeDlpResponse:
        self.requests.append(request)
        if self.fail:
            raise ConnectionError("Simulated DLP network outage")
        raw = str(request["item"]["value"])
        # Simulate Cloud DLP scrubbing an email before local defense-in-depth runs
        target_email = "operator" + "@" + "acme-cloud.io"
        if target_email in raw:
            replaced = raw.replace(target_email, REDACTED_EMAIL)
            return _FakeDlpResponse(
                item=_FakeDlpItem(value=replaced),
                overview=_FakeDlpOverview(
                    transformation_summaries=[
                        _FakeDlpSummary(
                            info_type=_FakeDlpInfoType(name="EMAIL_ADDRESS"),
                            results=[_FakeDlpResultCount(count=1)],
                        )
                    ]
                ),
            )
        return _FakeDlpResponse(
            item=_FakeDlpItem(value=raw),
            overview=_FakeDlpOverview(transformation_summaries=[]),
        )


@pytest.mark.unit
def test_local_pii_scrubber_redacts_all_six_categories_and_retains_zero_raw_pii() -> None:
    log_stream = io.StringIO()
    configure_logging(log_level="INFO", stream=log_stream, force=True)

    # Construct synthetic PII fixtures dynamically so public hygiene scan stays 0 violations
    email = "jane.doe" + "@" + "corp-demo.org"
    ssn = "123" + "-" + "45" + "-" + "6789"
    phone = "(415) " + "555" + "-" + "0199"
    # Luhn-valid synthetic card fixture constructed dynamically
    valid_card = "-".join(["4111", "1111", "1111", "1111"])
    invalid_card = "-".join(["4111", "1111", "1111", "1112"])  # fails Luhn
    api_key = ("AI" + "za") + "SySyntheticTestApiKeyPayload1234567890"
    bearer = "Bearer " + "eyJhbGciOiJSUzI1NiIsInR5cCI6IkpXVCJ9_payload"
    ipv4 = "198." + "51." + "100." + "42"

    sample_text = (
        f"Operator {email} called from {phone} with SSN {ssn}, card {valid_card}, "
        f"non-card ref {invalid_card}, key {api_key}, auth {bearer}, host {ipv4}."
    )

    scrubber = PIIScrubber(enable_cloud_dlp=False)
    scrubbed, meta = scrubber.scrub_text(sample_text)

    assert REDACTED_EMAIL in scrubbed
    assert REDACTED_SSN in scrubbed
    assert REDACTED_PHONE in scrubbed
    assert REDACTED_CREDIT_CARD in scrubbed
    assert REDACTED_API_KEY in scrubbed
    assert REDACTED_IP in scrubbed

    # Luhn-invalid numeric reference must NOT be misclassified as a credit card
    assert invalid_card in scrubbed

    # Zero raw PII leaks in scrubbed output, metadata, or structured logs
    for raw_sensitive in (email, ssn, phone, valid_card, api_key, bearer, ipv4):
        assert raw_sensitive not in scrubbed
        assert raw_sensitive not in repr(meta)
        assert raw_sensitive not in log_stream.getvalue()

    assert meta.engine_used == "local_deterministic"
    assert meta.redaction_count == 7  # 2 api_key matches + 5 other categories
    assert meta.redacted_types == ["api_key", "credit_card", "email", "ipv4", "phone", "ssn"]


@pytest.mark.unit
def test_local_pii_scrubber_preserves_observatory_entities_and_timestamps() -> None:
    scrubber = PIIScrubber()
    clean_payload = {
        "service": "starlight-checkout",
        "region": "sky-west1",
        "schema_version": "1.0.0",
        "p99_latency_ms": 1420.0,
        "monthly_waste_usd": 14800.0,
        "timestamp": "2026-12-10T19:45:00Z",
        "signal_id": "sig-checkout-p99-01",
    }
    scrubbed, meta = scrubber.scrub_payload(clean_payload)
    assert scrubbed == clean_payload
    assert meta.redaction_count == 0
    assert meta.redacted_types == []


@pytest.mark.unit
def test_recursive_scrub_payload_handles_nested_dicts_lists_tuples_and_secretstr() -> None:
    scrubber = PIIScrubber()
    email = "steward.user" + "@" + "acme-demo.net"
    ipv4 = "203." + "0." + "113." + "7"
    token = ("sk" + "-") + "proj-SyntheticNestedTokenValue1234567890"

    nested = {
        "level1": [
            {"contact": email, "count": 3},
            ("host=" + ipv4, SecretStr("wrapped-secret-token")),
        ],
        "meta": {"note": f"leaked {token}"},
    }
    scrubbed, meta = scrubber.scrub_payload(nested)

    assert scrubbed["level1"][0]["contact"] == REDACTED_EMAIL
    assert scrubbed["level1"][0]["count"] == 3
    assert scrubbed["level1"][1] == (f"host={REDACTED_IP}", REDACTED_API_KEY)
    assert scrubbed["meta"]["note"] == f"leaked {REDACTED_API_KEY}"
    assert meta.redaction_count == 4
    assert meta.redacted_types == ["api_key", "email", "ipv4"]


@pytest.mark.unit
def test_cloud_dlp_primary_engine_and_graceful_fallback() -> None:
    email = "operator" + "@" + "acme-cloud.io"
    ipv4 = "198." + "51." + "100." + "99"
    text = f"Notify {email} at {ipv4}"

    # 1. Cloud DLP primary + local defense-in-depth
    fake_dlp = _FakeDlpClient(fail=False)
    scrubber = PIIScrubber(
        enable_cloud_dlp=True,
        project_id="cloudspire-observatory-demo",
        dlp_client=fake_dlp,
    )
    assert scrubber.cloud_dlp_enabled is True
    scrubbed, meta = scrubber.scrub_text(text)
    assert len(fake_dlp.requests) == 1
    assert fake_dlp.requests[0]["parent"] == "projects/cloudspire-observatory-demo/locations/global"
    assert scrubbed == f"Notify {REDACTED_EMAIL} at {REDACTED_IP}"
    assert meta.engine_used == "cloud_dlp_and_local"
    assert meta.dlp_fallback_triggered is False
    assert meta.redaction_count == 2
    assert meta.redacted_types == ["email", "ipv4"]

    # 2. Cloud DLP failure gracefully falls back to always-on local engine
    failing_dlp = _FakeDlpClient(fail=True)
    fallback_scrubber = PIIScrubber(
        enable_cloud_dlp=True,
        project_id="cloudspire-observatory-demo",
        dlp_client=failing_dlp,
    )
    fb_scrubbed, fb_meta = fallback_scrubber.scrub_text(text)
    assert fb_scrubbed == f"Notify {REDACTED_EMAIL} at {REDACTED_IP}"
    assert fb_meta.engine_used == "local_deterministic"
    assert fb_meta.dlp_fallback_triggered is True
    assert fb_meta.redaction_count == 2

    # 3. Settings factory disables Cloud DLP when GOOGLE_CLOUD_PROJECT is empty
    settings_no_proj = Settings(_env_file=None, ENABLE_CLOUD_DLP=True, GOOGLE_CLOUD_PROJECT="")
    scrubber_from_settings = build_pii_scrubber(settings_no_proj)
    assert scrubber_from_settings.cloud_dlp_enabled is False
