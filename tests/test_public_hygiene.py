"""Tests for scripts/check_public_hygiene.py public-repo hygiene scanner."""

from __future__ import annotations

import importlib.util
from pathlib import Path
from types import ModuleType

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPT_PATH = REPO_ROOT / "scripts" / "check_public_hygiene.py"


def _load_hygiene_module() -> ModuleType:
    spec = importlib.util.spec_from_file_location("check_public_hygiene", SCRIPT_PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    import sys

    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


@pytest.mark.unit
def test_repository_passes_public_hygiene_scan() -> None:
    mod = _load_hygiene_module()
    exit_code = mod.main(["--root", str(REPO_ROOT)])
    assert exit_code == 0


@pytest.mark.unit
def test_hygiene_scanner_detects_secrets_pii_and_internal_hostnames(tmp_path: Path) -> None:
    mod = _load_hygiene_module()

    # Construct synthetic trigger patterns dynamically so this test file stays 100% clean
    samples = {
        "google_key.txt": ("AI" + "za") + "SyDummySyntheticKeyValue1234567890123",
        "sk_key.txt": ("sk" + "-") + "proj-SyntheticDummyTokenValue123456789012",
        "oauth.txt": ("ya29" + ".") + "a0ARrdaM9SyntheticTokenPayload1234567890",
        "pem.txt": ("-----" + "BEGIN RSA ") + ("PRIVATE KEY" + "-----\nMIIE..."),
        "email.txt": "contact: " + "alice.real" + "@" + "acme-corp.io",
        "ssn.txt": "ssn=" + "123" + "-" + "45" + "-" + "6789",
        "internal.txt": "https://billing." + "prod." + "internal/v1",
        "rfc1918.txt": "host=" + "10." + "42." + "12." + "9",
    }

    for filename, content in samples.items():
        bad_file = tmp_path / filename
        bad_file.write_text(content, encoding="utf-8")
        findings = mod.scan_paths([bad_file], repo_root=tmp_path)
        assert len(findings) >= 1, f"Expected hygiene finding for {filename}"
        assert mod.main(["--root", str(tmp_path), str(bad_file)]) == 1
        # Ensure raw matched secret is redacted in preview
        for finding in findings:
            assert content not in finding.redacted_preview


@pytest.mark.unit
def test_hygiene_scanner_allows_synthetic_observatory_entities(tmp_path: Path) -> None:
    mod = _load_hygiene_module()
    clean_file = tmp_path / "observatory.md"
    clean_file.write_text(
        "\n".join(
            [
                "The Grand Cloudspire Observatory",
                "services: starlight-checkout, moonbeam-ledger, nebula-auth, phoenix-cache, aurora-stream",
                "regions: sky-west1, sky-east4, aether-central1",
                "GOOGLE_API_KEY=your-key-here",
                "contact: steward@cloudspire-observatory.synthetic",
                "loopback: 127.0.0.1",
            ]
        ),
        encoding="utf-8",
    )
    assert mod.main(["--root", str(tmp_path), str(clean_file)]) == 0
