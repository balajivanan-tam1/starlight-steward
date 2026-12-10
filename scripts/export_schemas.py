#!/usr/bin/env python3
"""Export all Starlight Steward Pydantic v2 contracts to JSON Schema Draft 2020-12.

Usage:
    uv run python scripts/export_schemas.py
    uv run python scripts/export_schemas.py --check
    uv run python scripts/export_schemas.py --output-dir schemas
"""

from __future__ import annotations

import argparse
from collections.abc import Sequence
from pathlib import Path

from starlight_steward.logging import configure_logging, get_logger
from starlight_steward.schemas.registry import (
    SCHEMA_REGISTRY,
    export_all_schemas,
    verify_exported_schemas,
)

_LOGGER = get_logger("scripts.export_schemas")


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Export or verify Starlight Steward JSON Schema Draft 2020-12 files.",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=Path("schemas"),
        help="Destination directory for *.schema.json and index.json (default: schemas).",
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="Verify that exported schemas match live Pydantic models without writing files.",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    configure_logging(log_level="INFO")
    args = _build_parser().parse_args(list(argv) if argv is not None else None)
    output_dir: Path = args.output_dir

    if args.check:
        mismatches = verify_exported_schemas(output_dir)
        if mismatches:
            _LOGGER.error(
                "schema_verification_failed",
                output_dir=str(output_dir),
                mismatch_count=len(mismatches),
                mismatches=mismatches,
            )
            return 1
        _LOGGER.info(
            "schema_verification_passed",
            output_dir=str(output_dir),
            schema_count=len(SCHEMA_REGISTRY),
        )
        return 0

    written = export_all_schemas(output_dir)
    _LOGGER.info(
        "schema_export_complete",
        output_dir=str(output_dir),
        files_written=len(written),
        schema_count=len(SCHEMA_REGISTRY),
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
