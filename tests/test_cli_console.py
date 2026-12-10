"""Tests for the Rich CLI console entry point (starlight-console)."""

from __future__ import annotations

from pathlib import Path

import pytest
from rich.console import Console

from starlight_steward.cli.console import main


def _run_console(argv: list[str]) -> tuple[int, str]:
    console = Console(record=True, width=120)
    exit_code = main(argv, console=console)
    return exit_code, console.export_text()


@pytest.mark.unit
def test_console_version_flag() -> None:
    code, output = _run_console(["--version"])
    assert code == 0
    assert "starlight-steward" in output
    assert "The Grand Cloudspire Observatory" in output


@pytest.mark.unit
def test_console_check_and_constitution_and_schemas() -> None:
    code_check, out_check = _run_console(["--check"])
    assert code_check == 0
    assert "Observatory Readiness Check" in out_check
    assert "Dual Lockfiles" in out_check

    code_const, out_const = _run_console(["--constitution"])
    assert code_const == 0
    assert "starlight-checkout" in out_const
    assert "ART-01" in out_const
    assert "ART-07" in out_const

    code_schemas, out_schemas = _run_console(["--schemas"])
    assert code_schemas == 0
    assert "steward_briefing" in out_schemas
    assert "synchronized" in out_schemas


@pytest.mark.unit
def test_console_export_schemas_to_temp_dir(tmp_path: Path) -> None:
    code, output = _run_console(["--export-schemas", str(tmp_path)])
    assert code == 0
    assert "Exported" in output
    assert (tmp_path / "index.json").exists()
    assert (tmp_path / "steward_briefing.schema.json").exists()


@pytest.mark.unit
def test_console_default_banner() -> None:
    code, output = _run_console([])
    assert code == 0
    assert "Starlight Steward" in output
    assert "--check" in output
