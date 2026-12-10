"""Tests for structured JSON logging, secret redaction, and no-bare-print enforcement."""

from __future__ import annotations

import ast
import io
import json
import subprocess
import sys
from pathlib import Path

import pytest
from pydantic import SecretStr

from starlight_steward.logging import (
    REDACTED_VALUE,
    bind_observatory_context,
    clear_observatory_context,
    configure_logging,
    get_logger,
)

REPO_ROOT = Path(__file__).resolve().parent.parent
PACKAGE_ROOT = REPO_ROOT / "starlight_steward"


@pytest.mark.unit
def test_structured_json_logging_and_redaction() -> None:
    stream = io.StringIO()
    configure_logging(log_level="DEBUG", stream=stream, force=True)
    clear_observatory_context()
    bind_observatory_context(trace_id="trace-cloudspire-01", api_key="should-hide")

    logger = get_logger("starlight_steward.test")
    logger.info(
        "synthetic_diagnostic",
        service="starlight-checkout",
        region="sky-west1",
        secret_name="GEMINI_API_KEY",
        secret_backend="env",
        secret_value="super-secret-value",
        wrapped=SecretStr("wrapped-secret-value"),
        nested={"authorization": "Bearer xyz", "safe_metric": 42},
    )
    clear_observatory_context()

    lines = [line for line in stream.getvalue().splitlines() if line.strip()]
    assert len(lines) == 1
    payload = json.loads(lines[0])

    assert payload["event"] == "synthetic_diagnostic"
    assert payload["level"] == "info"
    assert payload["service"] == "starlight-checkout"
    assert payload["region"] == "sky-west1"
    assert payload["trace_id"] == "trace-cloudspire-01"
    assert payload["secret_name"] == "GEMINI_API_KEY"
    assert payload["secret_backend"] == "env"
    assert payload["api_key"] == REDACTED_VALUE
    assert payload["secret_value"] == REDACTED_VALUE
    assert payload["wrapped"] == REDACTED_VALUE
    assert payload["nested"]["authorization"] == REDACTED_VALUE
    assert payload["nested"]["safe_metric"] == 42
    assert "super-secret-value" not in lines[0]
    assert "wrapped-secret-value" not in lines[0]
    assert "Bearer xyz" not in lines[0]


@pytest.mark.unit
def test_no_bare_print_statements_in_package() -> None:
    """Enforce zero bare print() calls anywhere inside starlight_steward/."""
    violations: list[str] = []

    for py_file in sorted(PACKAGE_ROOT.rglob("*.py")):
        tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=str(py_file))
        for node in ast.walk(tree):
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "print":
                rel = py_file.relative_to(REPO_ROOT)
                violations.append(f"{rel}:{node.lineno}")

    assert violations == [], f"Bare print() calls found: {violations}"


@pytest.mark.unit
def test_rich_console_isolated_to_cli_console() -> None:
    """Ensure rich.console imports stay strictly confined to starlight_steward/cli/console.py."""
    allowed_file = (PACKAGE_ROOT / "cli" / "console.py").resolve()
    violations: list[str] = []

    for py_file in sorted(PACKAGE_ROOT.rglob("*.py")):
        if py_file.resolve() == allowed_file:
            continue
        tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=str(py_file))
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom) and node.module and node.module.startswith("rich"):
                violations.append(f"{py_file.relative_to(REPO_ROOT)}:{node.lineno}")
            elif isinstance(node, ast.Import):
                for alias in node.names:
                    if alias.name.startswith("rich"):
                        violations.append(f"{py_file.relative_to(REPO_ROOT)}:{node.lineno}")

    assert violations == [], f"Rich imported outside cli/console.py: {violations}"


@pytest.mark.unit
def test_cold_import_of_canonical_agent_emits_only_valid_json_logs() -> None:
    """Verify cold import of starlight_steward.agent emits 100% structured JSON on stderr."""
    proc = subprocess.run(
        [sys.executable, "-c", "from starlight_steward.agent import root_agent, app; assert app.root_agent is root_agent"],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        check=True,
    )
    assert proc.stdout.strip() == ""
    for line in proc.stderr.splitlines():
        cleaned = line.strip()
        if not cleaned:
            continue
        parsed = json.loads(cleaned)
        assert isinstance(parsed, dict)
        assert "event" in parsed
        assert "timestamp" in parsed
